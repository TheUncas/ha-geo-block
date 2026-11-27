"""Run the TLS reverse proxy for the built-in Home Assistant app mode."""

from contextlib import closing
from hashlib import sha256
from http.client import HTTPConnection, HTTPException
from ipaddress import ip_network
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess

from tcp_log import tcp_listeners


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


def lan_networks(options: dict) -> list[str]:
    entries = options.get("allowed_lan_networks", [])
    if not isinstance(entries, list):
        raise ValueError("allowed_lan_networks must be a list of local CIDR networks")
    private = [ip_network(cidr) for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")]
    networks = []
    for entry in entries:
        if not isinstance(entry, str) or not re.fullmatch(r"[0-9A-Fa-f:.]+/[0-9]+", entry):
            raise ValueError("allowed_lan_networks requires explicit IPv4 or IPv6 CIDR prefixes")
        try:
            network = ip_network(entry)
        except ValueError as err:
            raise ValueError(f"Invalid CIDR in allowed_lan_networks: {entry}") from err
        if not any(network.version == block.version and network.subnet_of(block) for block in private):
            raise ValueError(f"allowed_lan_networks requires an RFC 1918 or IPv6 ULA network: {entry}")
        if str(network) not in networks:
            networks.append(str(network))
    return networks


def render_proxy_config(options: dict, core_port: int, use_ssl_backend: bool) -> str:
    domain = options.get("domain", "")
    if not isinstance(domain, str) or len(domain) > 253 or not all(
        re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", label)
        for label in domain.split(".")
    ):
        raise ValueError("Set domain to the public DNS hostname only (for example, example.duckdns.org)")
    domain = domain.lower()
    cert, key = certificate_paths(options)
    networks = lan_networks(options)
    logging = options.get("log_connections", False)
    stream, public_listen, lan_listen = tcp_listeners(logging, bool(networks))
    scheme = "https" if use_ssl_backend else "http"
    upstream_tls = f"""
            proxy_ssl_server_name on;
            proxy_ssl_name {domain};
            proxy_ssl_trusted_certificate /etc/ssl/certs/ca-certificates.crt;
            proxy_ssl_verify on;
            proxy_ssl_verify_depth 4;""" if use_ssl_backend else ""

    def server(listen: str, guard: str, log_format: str) -> str:
        access_log = f"/dev/stdout {log_format}" if logging else "off"
        return f"""    server {{
        {listen}
        http2 on;
        server_name {domain};
        ssl_certificate {cert.as_posix()};
        ssl_certificate_key {key.as_posix()};
        ssl_protocols TLSv1.2 TLSv1.3;
        access_log {access_log};
        {guard}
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
"""

    servers = server(public_listen, "include /share/geo_block/server.conf;", "geo_block_request")
    lan_rules = ""
    if networks:
        ranges = "".join(f"        {network} allowed;\n" for network in networks)
        lan_rules = f"""    geo $geo_block_lan_decision {{
        default blocked;
{ranges}    }}
"""
        if logging:
            lan_rules += """    map $geo_block_lan_decision $geo_block_lan_country {
        default unknown;
        allowed local;
    }
    log_format geo_block_lan_request '$time_iso8601 geo_block ip=$remote_addr country=$geo_block_lan_country '
                                     'decision=$geo_block_lan_decision status=$status listener=lan';
"""
        servers += server(lan_listen, "if ($geo_block_lan_decision = blocked) { return 403; }", "geo_block_lan_request")
    return f"""{stream}daemon off;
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
{lan_rules}{servers}}}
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
