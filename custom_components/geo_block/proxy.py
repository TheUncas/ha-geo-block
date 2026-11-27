"""Run the TLS reverse proxy for the built-in Home Assistant app mode."""

from contextlib import closing
from hashlib import sha256
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess


def resolve_core_endpoint(options: dict) -> tuple[int, bool]:
    port = options.get("core_port", 0)
    if type(port) is not int or not 0 <= port <= 65535:
        raise ValueError("core_port must be 0 (automatic) or a TCP port from 1 to 65535")
    if port:
        tls = options.get("use_ssl_backend", True)
        if type(tls) is not bool:
            raise ValueError("use_ssl_backend must be true or false")
        return port, tls

    try:
        with closing(HTTPConnection("supervisor", timeout=10)) as supervisor:
            headers = {}
            if socket_path := os.environ.get("SUPERVISOR_SOCKET"):
                # Supervisor identifies this app by its dedicated socket.
                supervisor.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                supervisor.sock.settimeout(supervisor.timeout)
                supervisor.sock.connect(socket_path)
            else:
                headers["Authorization"] = "Bearer " + os.environ["SUPERVISOR_TOKEN"]
            supervisor.request("GET", "/core/info", headers=headers)
            response = supervisor.getresponse()
            if response.status != 200:
                raise ValueError(f"Supervisor returned HTTP {response.status}")
            info = json.load(response)["data"]
            port, tls = info["port"], info["ssl"]
            if type(port) is not int or not 1 <= port <= 65535 or type(tls) is not bool:
                raise ValueError("invalid port or ssl value")
            return port, tls
    except (OSError, HTTPException, KeyError, TypeError, ValueError) as err:
        raise ValueError(f"Could not discover Core via Supervisor ({err}). "
                         "Set core_port and use_ssl_backend manually, or restart Geo Block when Supervisor is ready.") from err


def certificate_paths(options: dict) -> tuple[Path, Path]:
    paths = []
    for key, default in (("certfile", "fullchain.pem"), ("keyfile", "privkey.pem")):
        value = options.get(key, default)
        if not isinstance(value, str) or not all(
            re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]*", part) for part in value.split("/")
        ):
            raise ValueError(f"{key} must name a certificate file relative to /ssl")
        paths.append(Path("/ssl") / value)
    return paths[0], paths[1]


def render_proxy_config(options: dict, core_port: int, use_ssl_backend: bool) -> str:
    domain = options.get("domain", "")
    if not isinstance(domain, str) or len(domain) > 253 or not all(
        re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", label)
        for label in domain.split(".")
    ):
        raise ValueError("Set domain to the public DNS hostname only (for example, example.duckdns.org)")
    domain = domain.lower()
    cert, key = certificate_paths(options)
    access_log = "/dev/stdout geo_block_request" if options.get("log_connections") else "off"
    scheme = "https" if use_ssl_backend else "http"
    upstream_tls = f"""
            proxy_ssl_server_name on;
            proxy_ssl_name {domain};
            proxy_ssl_trusted_certificate /etc/ssl/certs/ca-certificates.crt;
            proxy_ssl_verify on;
            proxy_ssl_verify_depth 4;""" if use_ssl_backend else ""
    return f"""daemon off;
worker_processes auto;
pid /run/nginx.pid;
error_log stderr;
events {{}}
http {{
    include /share/geo_block/http.conf;
    map $http_upgrade $geo_block_connection {{
        default upgrade;
        ''      close;
    }}
    server {{
        listen 443 ssl;
        listen [::]:443 ssl;
        http2 on;
        server_name {domain};
        ssl_certificate {cert.as_posix()};
        ssl_certificate_key {key.as_posix()};
        ssl_protocols TLSv1.2 TLSv1.3;
        access_log {access_log};
        include /share/geo_block/server.conf;
        if ($http_host !~* "^{domain.replace('.', '[.]')}(:[0-9]+)?$") {{ return 421; }}
        client_max_body_size 0;
        location / {{
            proxy_pass {scheme}://homeassistant.local.hass.io:{core_port};{upstream_tls}
            proxy_http_version 1.1;
            proxy_set_header Host $http_host;
            proxy_set_header X-Forwarded-Host $http_host;
            proxy_set_header X-Forwarded-Proto $scheme;
            proxy_set_header X-Forwarded-For $remote_addr;
            proxy_set_header X-Real-IP $remote_addr;
            proxy_set_header Forwarded "";
            proxy_set_header X-Forwarded-Port "";
            proxy_set_header Upgrade $http_upgrade;
            proxy_set_header Connection $geo_block_connection;
            proxy_request_buffering off;
            proxy_buffering off;
            proxy_read_timeout 1d;
            proxy_send_timeout 1d;
        }}
    }}
}}
"""


def certificate_digest(paths: tuple[Path, Path]) -> tuple[bytes, bytes]:
    cert, key = paths
    return sha256(cert.read_bytes()).digest(), sha256(key.read_bytes()).digest()


def serve_nginx(command: list[str], certificates: tuple[Path, Path], check_interval: float = 60.0) -> int:
    """Keep serving the loaded pair until NGINX accepts a complete renewal."""
    loaded = certificate_digest(certificates)
    subprocess.run([*command, "-t"], check=True)
    print("Starting the built-in HTTPS proxy. Watching /ssl for certificate renewals.", flush=True)
    with subprocess.Popen(command) as nginx:
        def stop(signum, frame):
            nginx.terminate()

        previous = signal.signal(signal.SIGTERM, stop)
        try:
            while True:
                try:
                    return nginx.wait(timeout=check_interval)
                except subprocess.TimeoutExpired:
                    pass
                try:
                    current = certificate_digest(certificates)
                    if current != loaded:
                        subprocess.run([*command, "-t"], check=True)
                        nginx.send_signal(signal.SIGHUP)
                        loaded = current
                        print("Reloading the renewed TLS certificate.", flush=True)
                except (OSError, subprocess.CalledProcessError) as err:
                    print(f"Could not reload the TLS certificate. Will retry: {err}", flush=True)
        finally:
            signal.signal(signal.SIGTERM, previous)
            if nginx.poll() is None:
                nginx.terminate()


def start_proxy(options: dict) -> int:
    port, use_ssl = resolve_core_endpoint(options)
    config = Path("/etc/nginx/nginx.conf")
    config.write_text(render_proxy_config(options, port, use_ssl), encoding="ascii")
    return serve_nginx(["nginx", "-c", str(config)], certificate_paths(options))
