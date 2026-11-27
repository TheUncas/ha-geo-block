"""Check that TCP accepts are visible before either TLS or HTTP can finish."""

from http.server import BaseHTTPRequestHandler
import socket
import ssl
import time

from test_builtin_proxy import BuiltinProxyFixture, write_policy


class TcpAcceptTest(BuiltinProxyFixture):
    def test_upgraded_websocket_has_one_tcp_record_before_close(self):
        class Upgrade(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_GET(self):
                self.send_response_only(101)
                self.send_header("Connection", "Upgrade")
                self.send_header("Upgrade", "websocket")
                self.send_header("Sec-WebSocket-Accept", "s3pPLMBiTxaQ9kYGzzhZRbK+xOo=")
                self.end_headers()
                self.wfile.write(b"\x81\x02ok")
                self.rfile.read(1)

        write_policy(self.root / "countries.csv.gz", {"FR"}, self.root / "rules", log_connections=True)
        self.start_backend(Upgrade, self.cert, self.key, options={"log_connections": True})
        websocket = self.client("127.0.0.3")
        websocket.connect()
        peer_port = websocket.sock.getsockname()[1]
        websocket.request("GET", "/api/websocket", headers={
            "Host": "home.test", "Connection": "Upgrade", "Upgrade": "websocket",
            "Sec-WebSocket-Version": "13", "Sec-WebSocket-Key": "dGhlIHNhbXBsZSBub25jZQ==",
        })
        with websocket.getresponse() as response:
            self.assertEqual(response.status, 101)
            self.assertEqual(response.fp.read(4), b"\x81\x02ok")
            output = (self.root / "app.log").read_text()
            self.assertEqual(output.count(f"client 127.0.0.3:{peer_port} connected to"), 1)
            self.assertNotIn("geo_block ip=127.0.0.3 ", output)

    def test_idle_failed_tls_and_blocked_http(self):
        write_policy(self.root / "countries.csv.gz", {"FR"}, self.root / "rules", log_connections=True)
        self.start_proxy(8123, options={"log_connections": True, "allowed_lan_networks": ["10.19.23.0/24"]})
        log = self.root / "app.log"
        for target, source, port in (("127.0.0.1", "127.0.0.3", self.port), ("::1", "::1", self.lan_port)):
            with self.subTest(target=target), socket.create_connection(
                (target, port), source_address=(source, 0), timeout=2
            ) as idle:
                peer_port = idle.getsockname()[1]
                address = f"[{source}]" if ":" in source else source
                listener = f"[{target}]" if ":" in target else target
                event = f"client {address}:{peer_port} connected to {listener}:{port}"
                deadline = time.monotonic() + 3
                while event not in log.read_text():
                    self.assertLess(time.monotonic(), deadline, log.read_text())
                    time.sleep(0.02)
                self.assertNotIn(f"geo_block ip={source} ", log.read_text())
                # The failure happens after the accept record is already visible.
                with self.assertRaises(ssl.SSLCertVerificationError):
                    self.trusted.wrap_socket(idle, server_hostname="wrong.test")
            self.assertEqual(log.read_text().count(event), 1)

        client = self.client("127.0.0.2")
        client.request("GET", "/?secret=fixture", headers={"Host": "home.test", "Authorization": "Bearer fixture"})
        with client.getresponse() as response:
            self.assertEqual(response.status, 403)
        output = log.read_text()
        self.assertIn("geo_block ip=127.0.0.2 country=FR decision=blocked status=403", output)
        self.assertNotIn("secret=fixture", output)
        self.assertNotIn("Bearer fixture", output)
