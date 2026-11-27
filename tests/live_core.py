"""Run the Geo Block image against two disposable Home Assistant Core instances.

Requires Docker, Python 3.11+, and OpenSSL (Git for Windows also provides it).
From the repository root: python tests/live_core.py
To test a prebuilt image: python tests/live_core.py --image IMAGE
No host ports, host HA configuration, or external services are used at runtime.
"""

import argparse
from contextlib import ExitStack
import gzip
import json
from pathlib import Path
import secrets
import shutil
import subprocess
from tempfile import TemporaryDirectory
import uuid


HERE = Path(__file__).resolve().parent
DOMAIN = "geo.example.test"


def docker(*args):
    result = subprocess.run(["docker", *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode:
        raise RuntimeError(f"docker {args[0]} failed:\n{result.stdout}{result.stderr}")
    if args[0] == "logs":
        return result.stdout + result.stderr
    return result.stdout.strip()


def certificates(root):
    openssl = shutil.which("openssl")
    if not openssl and (git := shutil.which("git")):
        openssl = Path(git).resolve().parents[1] / "usr" / "bin" / "openssl.exe"
    if not openssl or not Path(openssl).is_file():
        raise RuntimeError("Install OpenSSL or add its executable to PATH")
    ssl_dir = root / "ssl"
    ssl_dir.mkdir()
    (root / "extensions").write_text(f"subjectAltName=DNS:{DOMAIN}\nextendedKeyUsage=serverAuth\n")
    commands = [
        ["req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=Test CA",
         "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign,cRLSign",
         "-out", "ca.pem", "-keyout", "ca.key"],
        ["req", "-new", "-newkey", "rsa:2048", "-nodes", "-subj", f"/CN={DOMAIN}",
         "-out", "leaf.csr", "-keyout", "ssl/privkey.pem"],
        ["x509", "-req", "-in", "leaf.csr", "-CA", "ca.pem", "-CAkey", "ca.key", "-CAcreateserial",
         "-days", "2", "-extfile", "extensions", "-out", "ssl/fullchain.pem"],
    ]
    for command in commands:
        result = subprocess.run([openssl, *command], cwd=root, capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError(f"Could not generate test certificates: {result.stderr}")


def scenario(root, image, core_image, browser_image, https):
    network = "geo-block-test-" + uuid.uuid4().hex[:10]
    description = "HTTPS Core, Supervisor discovery" if https else "HTTP Core, explicit port"
    print(f"Testing {description}", flush=True)
    with ExitStack() as cleanup:
        # A documented test range avoids exhausting the host's default Docker address pool.
        docker("network", "create", "--internal", "--subnet", "192.0.2.0/28", network)
        cleanup.callback(docker, "network", "rm", network)

        def container(role, *args):
            name = f"{network}-{role}"
            docker("create", "--name", name, "--network", network, *args)
            cleanup.callback(docker, "rm", "-fv", name)
            return name

        fixture_password = "GEO_TEST_PASSWORD=" + secrets.token_urlsafe(32)
        allowed = container("allowed", "--env", fixture_password, "--entrypoint", "sleep", core_image, "infinity")
        blocked = container("blocked", "--volume", "/run/fixture", "--entrypoint", "python", core_image,
                            "/tmp/client.py", "supervisor")
        for client in (allowed, blocked):
            docker("cp", str(HERE / "live_core_client.py"), f"{client}:/tmp/client.py")
            docker("cp", str(root / "ca.pem"), f"{client}:/tmp/test-ca.pem")
            docker("start", client)
        ip_format = "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}"
        allowed_ip, blocked_ip = (docker("inspect", "-f", ip_format, client) for client in (allowed, blocked))

        core = container("core", "--network-alias", "homeassistant", "--network-alias", "homeassistant.local.hass.io",
                         core_image)
        discovery = ["--volumes-from", f"{blocked}:ro", "--env", "SUPERVISOR_SOCKET=/run/fixture/supervisor.sock"] if https else []
        proxy_ip = "192.0.2.14"
        proxy = container("app", "--ip", proxy_ip, "--network-alias", DOMAIN, *discovery, image)
        port = 8224 if https else 8223
        config = root / "config"
        config.mkdir(exist_ok=True)
        core_yaml = (
            "homeassistant:\n  name: Geo Block Fixture\n  time_zone: UTC\n  country: US\n"
            "frontend:\nlovelace:\napi:\nperson:\n"
            f"http:\n  server_port: {port}\n  use_x_forwarded_for: true\n  trusted_proxies:\n    - {proxy_ip}\n"
        )
        if https:
            core_yaml += "  ssl_certificate: /ssl/fullchain.pem\n  ssl_key: /ssl/privkey.pem\n"
            docker("cp", str(root / "ssl"), f"{core}:/")
        core_yaml += """webhook:
system_log:
automation:
  - alias: Geo Block test webhook
    triggers:
      - trigger: webhook
        webhook_id: geo_block_fixture
        allowed_methods: [POST]
        local_only: false
    actions:
      - event: geo_block_webhook_received
        event_data:
          marker: "{{ trigger.json.marker }}"
      - action: system_log.write
        data:
          level: warning
          message: "Geo Block fixture webhook received from {{ trigger.json.marker }}"
"""
        (config / "configuration.yaml").write_text(core_yaml, encoding="utf-8")
        docker("cp", str(config), f"{core}:/")

        data = root / "data"
        data.mkdir(exist_ok=True)
        (data / "options.json").write_text(json.dumps({
            "proxy_mode": "built_in", "domain": DOMAIN, "core_port": 0 if https else port,
            "use_ssl_backend": False, "allowed_countries": ["US"], "blocked_countries": ["FR"],
            "log_connections": True,
        }))
        share = root / "share"
        share.mkdir(exist_ok=True)
        with gzip.open(share / "dbip-country-lite.csv.gz", "wt") as fixture:
            fixture.write(f"{allowed_ip},{allowed_ip},US\n{blocked_ip},{blocked_ip},FR\n")
        for folder in (data, share, root / "ssl"):
            docker("cp", str(folder), f"{proxy}:/")
        if https:
            docker("cp", str(root / "ca.pem"), f"{proxy}:/etc/ssl/certs/ca-certificates.crt")
        docker("start", core)
        docker("start", proxy)

        try:
            for name, mode, own_ip, other_ip in ((allowed, "allowed", allowed_ip, blocked_ip),
                                                 (blocked, "blocked", blocked_ip, allowed_ip)):
                print(docker("exec", name, "python", "/tmp/client.py", mode, own_ip, other_ip), flush=True)
            if browser_image:
                browser = f"{network}-browser"
                docker("create", "--name", browser, "--network", f"container:{allowed}", "--env", fixture_password,
                       "--env", "GEO_TEST_CA=/tmp/test-ca.pem", "--entrypoint", "python", browser_image,
                       "/tmp/live_browser.py")
                cleanup.callback(docker, "rm", "-fv", browser)
                docker("cp", str(HERE / "live_browser.py"), f"{browser}:/tmp/live_browser.py")
                docker("cp", str(root / "ca.pem"), f"{browser}:/tmp/test-ca.pem")
                print(docker("start", "--attach", browser), flush=True)
                assert docker("inspect", "-f", "{{.State.ExitCode}}", browser) == "0", "Browser check failed"
            logs = docker("logs", proxy)
            for ip, decision, status in ((allowed_ip, "US decision=allowed", 200),
                                         (allowed_ip, "US decision=allowed", 101),
                                         (blocked_ip, "FR decision=blocked", 403)):
                entry = f"geo_block ip={ip} country={decision} status={status}"
                assert entry in logs, entry
                print(entry)
            if https:
                assert 'GET /core/info HTTP/1.1" 200' in docker("logs", blocked), "Supervisor discovery missing"
            core_logs = docker("logs", core)
            assert "Geo Block fixture webhook received from allowed" in core_logs, "Webhook did not reach Core"
            assert "Geo Block fixture webhook received from blocked" not in core_logs, "Blocked webhook reached Core"
        except Exception:
            for name in (proxy, core):
                subprocess.run(["docker", "logs", "--tail", "15", name])
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", help="Geo Block image, built from this checkout by default")
    parser.add_argument("--core-image", default="ghcr.io/home-assistant/home-assistant:2026.11.3")
    parser.add_argument("--browser-image", help="Additionally run the Chromium UI check with this image")
    args = parser.parse_args()
    image = args.image or docker("build", "-q", str(HERE.parent / "custom_components" / "geo_block"))
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        certificates(root)
        for https in (False, True):
            scenario(root, image, args.core_image, args.browser_image, https)
