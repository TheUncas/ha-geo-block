"""Check the HA proxy's stdout with real NGINX on Linux.

Run in a Linux environment with Python and nginx:
    python3 -B -m unittest discover -s tests -p test_connection_log.py -v
"""

from contextlib import closing
import gzip
from http.client import HTTPConnection
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components/geo_block"))
from policy import write_policy


@unittest.skipUnless(sys.platform == "linux" and shutil.which("nginx"), "Requires Linux NGINX")
class ConnectionLogTest(unittest.TestCase):
    def test_country_decisions_on_proxy_stdout(self):
        self.check_country_decisions(None)

    def test_allow_only_decisions_on_proxy_stdout(self):
        self.check_country_decisions({"US", "FR", "DE"})

    def check_country_decisions(self, allowed_countries):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "logs").mkdir()
            database = root / "countries.csv.gz"
            with gzip.open(database, "wt") as fixture:
                fixture.write("127.0.0.1,127.0.0.1,US\n127.0.0.2,127.0.0.2,FR\n"
                              "127.0.0.4,127.0.0.4,ZZ\n::1,::1,DE\n")
            write_policy(database, {"FR"}, root / "rules", log_connections=True,
                         allowed_countries=allowed_countries)

            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0))
                port = probe.getsockname()[1]
            # Resolve the real installation order. The server include appears
            # before the http include where the log format can be declared.
            (root / "nginx.conf").write_text(f"""
daemon off;
master_process off;
pid nginx.pid;
error_log stderr;
events {{}}
http {{
    server {{
        listen 127.0.0.1:{port} default_server;
        server_name origin.test;
        location / {{ return 204; }}
        location = /private {{ return 403; }}
        location = /api/websocket {{
            add_header Upgrade websocket always;
            add_header Sec-WebSocket-Accept s3pPLMBiTxaQ9kYGzzhZRbK+xOo= always;
            return 101;
        }}
    }}
    server {{
        listen 127.0.0.1:{port};
        listen [::1]:{port};
        server_name home.test;
        include rules/server.conf;
        location / {{
            proxy_http_version 1.1;
            proxy_set_header Upgrade $http_upgrade;
            proxy_set_header Connection $http_connection;
            proxy_set_header Host origin.test;
            proxy_pass http://127.0.0.1:{port};
        }}
    }}
    include rules/http.conf;
}}
""")
            command = ["nginx", "-p", str(root), "-c", str(root / "nginx.conf")]
            with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as proxy:
                try:
                    deadline = time.monotonic() + 5
                    while True:
                        try:
                            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                                break
                        except OSError:
                            if proxy.poll() is not None or time.monotonic() >= deadline:
                                proxy.terminate()
                                self.fail(proxy.communicate(timeout=5)[1])
                            time.sleep(0.05)

                    unlisted_status, unlisted_decision = (403, "blocked") if allowed_countries else (204, "allowed")
                    cases = [
                        ("127.0.0.1", "home.test", "/private?token=private-query", 403, "US", "allowed"),
                        ("127.0.0.2", "home.test", "/", 403, "FR", "blocked"),
                        ("127.0.0.3", "home.test", "/", unlisted_status, "unknown", unlisted_decision),
                        ("127.0.0.4", "home.test", "/", unlisted_status, "ZZ", unlisted_decision),
                        ("127.0.0.1", "home.test", "/api/websocket", 101, "US", "allowed"),
                        ("::1", "home.test", "/", 204, "DE", "allowed"),
                        ("127.0.0.2", "origin.test", "/", 204, None, None),
                    ]
                    expected = []
                    for ip, host, path, status, country, decision in cases:
                        address = "::1" if ":" in ip else "127.0.0.1"
                        headers = {"Host": host, "X-Forwarded-For": "127.0.0.2" if ip == "127.0.0.1" else "127.0.0.1"}
                        if path == "/api/websocket":
                            headers.update({"Upgrade": "websocket", "Connection": "Upgrade",
                                            "Sec-WebSocket-Version": "13", "Sec-WebSocket-Key": "dGhlIHNhbXBsZSBub25jZQ=="})
                        with closing(HTTPConnection(address, port, timeout=2, source_address=(ip, 0))) as client:
                            client.request("GET", path, headers=headers)
                            with client.getresponse() as response:
                                self.assertEqual(response.status, status, (ip, host, path))
                        if country is not None:
                            expected.append(f"geo_block ip={ip} country={country} decision={decision} status={status}")
                finally:
                    proxy.send_signal(signal.SIGQUIT)
                    try:
                        output, errors = proxy.communicate(timeout=5)
                    except subprocess.TimeoutExpired:
                        proxy.kill()
                        output, errors = proxy.communicate(timeout=5)
            self.assertNotIn("uninitialized", errors)
            entries = ["geo_block " + line.split("geo_block ", 1)[1]
                       for line in output.splitlines() if "geo_block " in line]
            self.assertCountEqual(entries, expected)
