"""Exercise the generated includes with a real NGINX and a local upstream."""

import gzip
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "geo_block"))
from policy import write_policy


NGINX = os.environ.get("NGINX_BIN") or shutil.which("nginx")


@unittest.skipUnless(NGINX, "Set NGINX_BIN or install nginx to run the live proxy test")
class NginxTest(unittest.TestCase):
    def test_country_filter_at_proxy(self):
        self.check_country_filter_at_proxy(None)

    def test_only_allowed_countries_at_proxy(self):
        self.check_country_filter_at_proxy({"US", "FR"})

    def test_all_allowed_countries_are_also_blocked(self):
        self.check_country_filter_at_proxy({"FR"})

    def check_country_filter_at_proxy(self, allowed_countries):
        forwarded = []

        class Upstream(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def do_GET(self):
                forwarded.append(self.path)
                if self.headers.get("Upgrade") == "websocket":
                    self.send_response(101)
                    self.send_header("Upgrade", "websocket")
                    self.send_header("Connection", "Upgrade")
                    self.send_header("Sec-WebSocket-Accept", "s3pPLMBiTxaQ9kYGzzhZRbK+xOo=")
                else:
                    self.send_response(200)
                    self.send_header("Content-Length", "0")
                self.end_headers()

        upstream = ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
        self.addCleanup(upstream.server_close)
        threading.Thread(target=upstream.serve_forever, daemon=True).start()
        self.addCleanup(upstream.shutdown)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "logs").mkdir()
            (root / "temp").mkdir()
            database = root / "fixture.csv.gz"
            with gzip.open(database, "wt", encoding="ascii") as csv:
                csv.write("127.0.0.1,127.0.0.1,US\n127.0.0.2,127.0.0.2,FR\n"
                          "127.0.0.3,127.0.0.3,DE\n::1,::1,FR\n")
            write_policy(database, {"FR"}, root / "rules", allowed_countries=allowed_countries)
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                port = listener.getsockname()[1]
            clients = [
                ("127.0.0.1", port, "127.0.0.2", "127.0.0.1", True),
                ("127.0.0.1", port, "127.0.0.1", "127.0.0.2",
                 allowed_countries is not None and "US" not in allowed_countries),
                ("127.0.0.1", port, "127.0.0.3", "127.0.0.1", bool(allowed_countries)),
                ("127.0.0.1", port, "127.0.0.4", "127.0.0.1", bool(allowed_countries)),
            ]
            ipv6_listen = ""
            if socket.has_ipv6:
                with socket.socket(socket.AF_INET6) as listener:
                    listener.bind(("::1", 0))
                    ipv6_port = listener.getsockname()[1]
                ipv6_listen = f"listen [::1]:{ipv6_port};"
                clients.append(("::1", ipv6_port, "::1", "127.0.0.1", True))
            (root / "nginx.conf").write_text(f"""
daemon off;
master_process off;
events {{}}
http {{
    server {{
        listen 127.0.0.1:{port};
        {ipv6_listen}
        include rules/server.conf;
        location / {{
            proxy_pass http://127.0.0.1:{upstream.server_port};
            proxy_http_version 1.1;
            proxy_set_header Upgrade $http_upgrade;
            proxy_set_header Connection $http_connection;
        }}
    }}
    include rules/http.conf;
}}
""", encoding="ascii")
            command = [NGINX, "-p", root.as_posix() + "/", "-c", "nginx.conf"]
            subprocess.run([*command, "-t"], cwd=root, check=True, capture_output=True)
            nginx = subprocess.Popen(command, cwd=root)
            try:
                deadline = time.monotonic() + 5
                while True:
                    try:
                        with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                            break
                    except OSError as error:
                        if nginx.poll() is not None or time.monotonic() >= deadline:
                            log = (root / "logs" / "error.log").read_text()
                            self.fail(f"NGINX did not accept the test connection: {error}\n{log}")
                        time.sleep(0.05)

                for path, allowed_status in (("/auth/authorize", 200), ("/api/", 200), ("/api/websocket", 101)):
                    for host, listen_port, source, forged, blocked in clients:
                        with self.subTest(path=path, source=source):
                            headers = {"X-Forwarded-For": forged}
                            if path == "/api/websocket":
                                headers.update({"Connection": "Upgrade", "Upgrade": "websocket",
                                                "Sec-WebSocket-Version": "13",
                                                "Sec-WebSocket-Key": "dGhlIHNhbXBsZSBub25jZQ=="})
                            client = HTTPConnection(host, listen_port, timeout=3, source_address=(source, 0))
                            before = len(forwarded)
                            try:
                                client.request("GET", path, headers=headers)
                                response = client.getresponse()
                                self.assertEqual(response.status, 403 if blocked else allowed_status)
                                self.assertEqual(forwarded[before:], [] if blocked else [path])
                                response.close()
                            finally:
                                client.close()
            finally:
                nginx.terminate()
                try:
                    nginx.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    nginx.kill()
                    nginx.wait(timeout=5)
