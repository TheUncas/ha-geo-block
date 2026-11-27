"""Exercise the app's HTTPS listener with isolated loopback peers and disposable certificates."""

from contextlib import closing
import gzip
from http.client import HTTPConnection, HTTPSConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import socket
import socketserver
import ssl
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from unittest.mock import patch

APP = Path(__file__).resolve().parents[1] / "custom_components/geo_block"
sys.path.insert(0, str(APP))
from policy import write_policy
import proxy


class EndpointTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"SUPERVISOR_TOKEN": "test-token"}, clear=True))
        self.http = self.enterContext(patch.object(proxy, "HTTPConnection"))

    def supervisor_reply(self, data, status=200):
        response = BytesIO(json.dumps({"result": "ok", "data": data}).encode())
        response.status = status
        self.http.return_value.getresponse.return_value = response

    def test_discovery_reads_protocol_and_port_together(self):
        for port, tls in ((80, False), (9443, True)):
            with self.subTest(port=port, tls=tls):
                self.supervisor_reply({"port": port, "ssl": tls})
                self.assertEqual(proxy.resolve_core_endpoint({"core_port": 0, "use_ssl_backend": not tls}),
                                 (port, tls))
                self.assertEqual(self.http.call_args.args, ("supervisor",))
                self.http.return_value.request.assert_called_with("GET", "/core/info",
                                                                 headers={"Authorization": "Bearer test-token"})

    def test_invalid_discovery_response_does_not_select_an_endpoint(self):
        for data in ({}, {"port": 0, "ssl": False}, {"port": 65536, "ssl": True},
                     {"port": 443, "ssl": "false"}):
            with self.subTest(data=data):
                self.supervisor_reply(data)
                with self.assertRaisesRegex(ValueError, "core_port"):
                    proxy.resolve_core_endpoint({"core_port": 0})
        self.supervisor_reply({}, status=403)
        with self.assertRaisesRegex(ValueError, "HTTP 403"):
            proxy.resolve_core_endpoint({})

    def test_manual_endpoint_uses_configured_protocol_without_discovery(self):
        for tls in (True, False):
            self.assertEqual(proxy.resolve_core_endpoint({"core_port": 9443, "use_ssl_backend": tls}),
                             (9443, tls))
        self.assertEqual(proxy.resolve_core_endpoint({"core_port": 443}), (443, True))
        self.http.assert_not_called()

    def test_invalid_domain_and_certificate_paths(self):
        for option, value in (("domain", ""), ("domain", "home.test:443"), ("domain", "two names"),
                              ("certfile", "../cert.pem"), ("keyfile", "/private/key.pem")):
            with self.subTest(option=option, value=value):
                with self.assertRaises(ValueError):
                    proxy.render_proxy_config({"domain": "home.test", option: value}, 8123, True)


@unittest.skipUnless(hasattr(socketserver, "UnixStreamServer"), "Requires Unix domain sockets")
class SocketDiscoveryTest(unittest.TestCase):
    def test_unavailable_advertised_socket_fails_discovery(self):
        with TemporaryDirectory() as directory:
            env = {"SUPERVISOR_SOCKET": str(Path(directory) / "missing.sock"), "SUPERVISOR_TOKEN": "unused"}
            with patch.dict(os.environ, env, clear=True), patch.object(HTTPConnection, "request") as request:
                with self.assertRaisesRegex(ValueError, "core_port"):
                    proxy.resolve_core_endpoint({})
                request.assert_not_called()

    def test_discovery_over_supervisor_socket_without_token(self):
        requests = []

        class Supervisor(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                requests.append((self.path, self.headers.get("Authorization")))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"result":"ok","data":{"port":8443,"ssl":true}}')

        with TemporaryDirectory() as directory:
            path = str(Path(directory) / "supervisor.sock")
            with socketserver.UnixStreamServer(path, Supervisor) as server:
                server.timeout = 2
                worker = threading.Thread(target=server.handle_request)
                worker.start()
                try:
                    with patch.dict(os.environ, {"SUPERVISOR_SOCKET": path}, clear=True):
                        self.assertEqual(proxy.resolve_core_endpoint({}), (8443, True))
                finally:
                    worker.join(3)
        self.assertEqual(requests, [("/core/info", None)])


def make_certificate(root, stem):
    cert, key = root / f"{stem}.pem", root / f"{stem}.key"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-subj", "/CN=home.test", "-addext", "subjectAltName=DNS:home.test,IP:127.0.0.1,IP:::1",
                    "-keyout", str(key), "-out", str(cert)], check=True, capture_output=True)
    return cert, key


@unittest.skipUnless(sys.platform == "linux" and shutil.which("nginx") and shutil.which("openssl"),
                     "Requires Linux, NGINX and the OpenSSL CLI")
class BuiltinProxyFixture(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.cert, self.key = make_certificate(self.root, "original")
        (self.root / "logs").mkdir()
        database = self.root / "countries.csv.gz"
        with gzip.open(database, "wt") as fixture:
            fixture.write("127.0.0.2,127.0.0.2,FR\n")
        write_policy(database, {"FR"}, self.root / "rules")
        self.trusted = ssl.create_default_context(cafile=self.cert)

    def start_proxy(self, backend_port, *, options=None, substitutions=()):
        with socket.socket() as public, socket.socket() as lan:
            public.bind(("127.0.0.1", 0))
            lan.bind(("127.0.0.1", 0))
            self.port = public.getsockname()[1]
            self.lan_port = lan.getsockname()[1]
        config = proxy.render_proxy_config({"domain": "home.test", **(options or {})}, backend_port, True)
        # Substitute the container's production addresses and mount points.
        for original, fixture in (
            ("listen 443", f"listen 127.0.0.1:{self.port}"),
            ("listen [::]:443", f"listen [::1]:{self.port}"),
            ("listen 8123", f"listen 127.0.0.1:{self.lan_port}"),
            ("listen [::]:8123", f"listen [::1]:{self.lan_port}"),
            ("/run/geo-block-public.sock", str(self.root / "public.sock")),
            ("/run/geo-block-lan.sock", str(self.root / "lan.sock")),
            ("homeassistant.local.hass.io:", "127.0.0.1:"),
            ("/ssl/fullchain.pem", str(self.cert)), ("/ssl/privkey.pem", str(self.key)),
            ("/etc/ssl/certs/ca-certificates.crt", str(self.cert)),
            ("/share/geo_block/", str(self.root / "rules") + "/"),
            ("/run/nginx.pid", str(self.root / "nginx.pid")),
            *substitutions,
        ):
            config = config.replace(original, fixture)
        conf = self.root / "nginx.conf"
        conf.write_text(config)
        log = self.enterContext((self.root / "app.log").open("a"))
        command = ["nginx", "-p", str(self.root), "-c", str(conf)]
        runner = ("import sys; from pathlib import Path; from proxy import serve_nginx; "
                  "sys.exit(serve_nginx(sys.argv[3:], (Path(sys.argv[1]), Path(sys.argv[2])), 0.1))")
        proc = subprocess.Popen([sys.executable, "-B", "-u", "-c", runner, str(self.cert),
                                 str(self.key), *command], cwd=APP, stdout=log, stderr=subprocess.STDOUT)
        self.addCleanup(proc.wait, 5)
        self.addCleanup(proc.terminate)
        deadline = time.monotonic() + 5
        while proc.poll() is None and time.monotonic() < deadline:
            try:
                # nginx -t also briefly binds the port; only workers complete TLS.
                with socket.create_connection(("127.0.0.1", self.port), timeout=0.3) as conn:
                    with self.trusted.wrap_socket(conn, server_hostname="home.test"):
                        return
            except OSError:
                time.sleep(0.05)
        self.fail((self.root / "app.log").read_text())

    def client(self, source="127.0.0.1", port=None):
        target = "::1" if ":" in source else "127.0.0.1"
        return self.enterContext(closing(HTTPSConnection(target, port or self.port, context=self.trusted,
                                                        timeout=3, source_address=(source, 0))))

    def start_backend(self, handler, cert, key, **proxy_options):
        backend = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.addCleanup(backend.server_close)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(cert, key)
        names = []
        tls.set_servername_callback(lambda sock, name, context: names.append(name))
        backend.socket = tls.wrap_socket(backend.socket, server_side=True)
        threading.Thread(target=backend.serve_forever, daemon=True).start()
        self.addCleanup(backend.shutdown)
        self.start_proxy(backend.server_port, **proxy_options)
        return names


class BuiltinProxyTest(BuiltinProxyFixture):
    def test_untrusted_core_certificate_returns_502(self):
        cert, key = make_certificate(self.root, "untrusted")
        names = self.start_backend(BaseHTTPRequestHandler, cert, key)
        client = self.client()
        client.request("GET", "/api/", headers={"Host": "home.test"})
        with client.getresponse() as response:
            self.assertEqual(response.status, 502)
        self.assertEqual(names, ["home.test"])
        self.assertIn("certificate verify error", (self.root / "app.log").read_text())

    def test_ha_traffic(self):
        received = []
        first_byte = threading.Event()
        finish_stream = threading.Event()

        class Backend(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def do_GET(self):
                received.append((self.path, self.headers))
                if self.path == "/api/websocket":
                    self.send_response(101)
                    self.send_header("Upgrade", "websocket")
                    self.send_header("Connection", "Upgrade")
                    self.send_header("Sec-WebSocket-Accept", "s3pPLMBiTxaQ9kYGzzhZRbK+xOo=")
                    self.end_headers()
                    self.wfile.write(b"\x81\x02ok")
                elif self.path == "/api/stream":
                    self.send_response(200)
                    self.send_header("Content-Length", "6")
                    self.end_headers()
                    self.wfile.write(b"one")
                    if finish_stream.wait(5):
                        self.wfile.write(b"two")
                else:
                    self.send_response(401)
                    self.send_header("Content-Length", "0")
                    self.end_headers()

            def do_POST(self):
                self.rfile.read(1)
                first_byte.set()
                size = len(self.rfile.read(int(self.headers["Content-Length"]) - 1)) + 1
                body = str(size).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server_names = self.start_backend(Backend, self.cert, self.key)
        browser = ssl.create_default_context(cafile=self.cert)
        browser.set_alpn_protocols(["h2", "http/1.1"])
        try:
            with socket.create_connection(("127.0.0.1", self.port), timeout=2) as conn:
                with browser.wrap_socket(conn, server_hostname="home.test") as tls:
                    self.assertEqual(tls.selected_alpn_protocol(), "h2")
        except OSError as err:
            self.fail(f"Browser TLS handshake failed: {err}\n{(self.root / 'app.log').read_text()}")
        authority = f"home.test:{self.port}"
        client = self.client()
        auth_path = "/auth/authorize?redirect_uri=https%3A%2F%2Fhome.test"
        client.request("GET", auth_path, headers={"Host": authority, "Authorization": "Bearer fixture",
                                                  "X-Forwarded-For": "192.0.2.10", "X-Forwarded-Proto": "http"})
        with client.getresponse() as response:
            self.assertEqual(response.status, 401)
        path, headers = received.pop()
        self.assertEqual(path, auth_path)
        self.assertEqual(headers["Host"], authority)
        self.assertEqual(headers["X-Forwarded-Host"], authority)
        self.assertEqual(headers["X-Forwarded-For"], "127.0.0.1")
        self.assertEqual(headers["X-Forwarded-Proto"], "https")
        self.assertEqual(headers["Authorization"], "Bearer fixture")
        self.assertEqual(server_names, ["home.test"])
        blocked = self.client("127.0.0.2")
        blocked.request("GET", "/api/", headers={"Host": authority})
        with blocked.getresponse() as response:
            self.assertEqual(response.status, 403)
        self.assertEqual(received, [])

        websocket = self.client()
        websocket.request("GET", "/api/websocket", headers={
            "Host": authority, "Connection": "Upgrade", "Upgrade": "websocket",
            "Sec-WebSocket-Version": "13", "Sec-WebSocket-Key": "dGhlIHNhbXBsZSBub25jZQ==",
        })
        with websocket.getresponse() as response:
            self.assertEqual(response.status, 101)
            self.assertEqual(response.fp.read(4), b"\x81\x02ok")
        self.assertEqual(received[-1][1]["Upgrade"].lower(), "websocket")
        self.assertEqual(received[-1][1]["Connection"].lower(), "upgrade")

        self.addCleanup(finish_stream.set)
        stream = self.client()
        stream.request("GET", "/api/stream", headers={"Host": authority})
        with stream.getresponse() as response:
            self.assertEqual(response.read(3), b"one")
            finish_stream.set()
            self.assertEqual(response.read(), b"two")

        upload = self.client()
        payload = b"x" * (2 * 1024 * 1024)
        upload.putrequest("POST", "/api/backup/upload", skip_host=True)
        upload.putheader("Host", authority)
        upload.putheader("Content-Length", len(payload))
        upload.endheaders(payload[:1])
        self.assertTrue(first_byte.wait(3), "Core should receive data while the upload is in progress")
        upload.send(payload[1:])
        with upload.getresponse() as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.read(), str(len(payload)).encode())

    def test_certificate_renewal_waits_for_matching_key(self):
        self.check_certificate_renewal(log_connections=False)

    def test_certificate_renewal_with_tcp_logging(self):
        self.check_certificate_renewal(log_connections=True)

    def check_certificate_renewal(self, log_connections):
        write_policy(self.root / "countries.csv.gz", {"FR"}, self.root / "rules", log_connections=log_connections)
        self.start_proxy(8123, options={"log_connections": log_connections})
        new_cert, new_key = make_certificate(self.root, "renewed")
        old_der = ssl.PEM_cert_to_DER_cert(self.cert.read_text())
        new_der = ssl.PEM_cert_to_DER_cert(new_cert.read_text())
        self.trusted.load_verify_locations(cafile=new_cert)

        def active_cert():
            with socket.create_connection(("127.0.0.1", self.port), timeout=2) as conn:
                with self.trusted.wrap_socket(conn, server_hostname="home.test") as tls:
                    return tls.getpeercert(binary_form=True)

        self.assertEqual(active_cert(), old_der)
        new_cert.replace(self.cert)
        deadline = time.monotonic() + 5
        while "mismatch" not in (self.root / "app.log").read_text().lower():
            self.assertLess(time.monotonic(), deadline, (self.root / "app.log").read_text())
            time.sleep(0.05)
        self.assertEqual(active_cert(), old_der)
        new_key.replace(self.key)
        deadline = time.monotonic() + 5
        while active_cert() != new_der:
            self.assertLess(time.monotonic(), deadline, (self.root / "app.log").read_text())
            time.sleep(0.05)
        blocked = self.client("127.0.0.2")
        blocked.request("GET", "/", headers={"Host": "home.test"})
        with blocked.getresponse() as response:
            self.assertEqual(response.status, 403)
        self.assertEqual("client 127.0.0.2:" in (self.root / "app.log").read_text(), log_connections)
