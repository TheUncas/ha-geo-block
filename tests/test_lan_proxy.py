"""Verify the dedicated LAN policy and the public country filter side by side."""

from http.server import BaseHTTPRequestHandler
import gzip
import time
import unittest

from test_builtin_proxy import BuiltinProxyFixture, proxy, write_policy


class LanConfigTest(unittest.TestCase):
    def test_explicit_private_cidrs_only(self):
        entries = ["10.42.0.0/24", "172.16.10.9/32", "192.168.0.0/16", "FC00::/7", "fd12::9/128"]
        self.assertEqual(proxy.lan_networks({"allowed_lan_networks": entries}),
                         [entry.lower() for entry in entries])
        for invalid in (None, "10.0.0.0/8", [42], ["10.57.8.1"], ["10.57.8.1/24"],
                        ["172.0.0.0/8"], ["0.0.0.0/0"], ["::/0"], ["2001:db8::1/128"],
                        ["::ffff:10.57.8.1/128"], ["fe80::/10"], ["127.0.0.1/32"], ["fd01::%lo/128"]):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "allowed_lan_networks"):
                proxy.lan_networks({"allowed_lan_networks": invalid})

    def test_lan_listener_requires_networks(self):
        for logging in (False, True):
            for options in ({}, {"allowed_lan_networks": []}):
                config = proxy.render_proxy_config({"domain": "home.test", "log_connections": logging, **options},
                                                   8080, False)
                self.assertNotIn("listen 8123", config)
                self.assertNotIn("geo_block_lan", config)
                self.assertNotIn("geo-block-lan.sock", config)


class LanProxyTest(BuiltinProxyFixture):
    maxDiff = None

    def check_listeners(self, logging):
        database = self.root / "countries.csv.gz"
        with gzip.open(database, "wt") as fixture:
            fixture.write("127.0.0.1,127.0.0.1,DE\n127.0.0.3,127.0.0.3,FR\n")
        write_policy(database, set(), self.root / "rules", logging, {"FR"})

        forwarded = []

        class Core(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                forwarded.append((self.path, self.headers["X-Forwarded-For"]))
                self.send_response(401)
                self.end_headers()

        self.start_backend(Core, self.cert, self.key,
                           options={"allowed_lan_networks": ["10.0.0.1/32", "10.0.0.2/32", "fd01::1/128"],
                                    "log_connections": logging},
                           # Model each approved peer with an address bindable on loopback.
                           substitutions=(("10.0.0.1/32", "127.0.0.1/32"), ("10.0.0.2/32", "127.0.0.2/32"),
                                          ("fd01::1/128", "::1/128")))
        cases = [
            # Country-mapped, unmapped and IPv6 local peers must all reach Core's authentication.
            (self.lan_port, "127.0.0.1", "home.test", 401, "local", "allowed"),
            (self.lan_port, "127.0.0.2", "home.test", 401, "local", "allowed"),
            (self.lan_port, "::1", "home.test", 401, "local", "allowed"),
            (self.lan_port, "127.0.0.3", "home.test", 403, "unknown", "blocked"),
            (self.lan_port, "127.0.0.4", "home.test", 403, "unknown", "blocked"),
            (self.lan_port, "127.0.0.2", "wrong.test", 421, "local", "allowed"),
            (self.port, "127.0.0.1", "home.test", 403, "DE", "blocked"),
            (self.port, "127.0.0.2", "home.test", 403, "unknown", "blocked"),
            (self.port, "127.0.0.3", "home.test", 401, "FR", "allowed"),
        ]
        expected_logs = []
        for port, peer, host, status, country, decision in cases:
            with self.subTest(port=port, peer=peer, host=host):
                client = self.client(peer, port)
                client.request("GET", "/api/", headers={"Host": host, "X-Forwarded-For": "127.0.0.1"})
                with client.getresponse() as response:
                    self.assertEqual(response.status, status)
                    response.read()
                suffix = " listener=lan" if port == self.lan_port else ""
                expected_logs.append(f"geo_block ip={peer} country={country} decision={decision} status={status}{suffix}")
        self.assertEqual(forwarded, [("/api/", peer) for _, peer, _, status, _, _ in cases if status == 401])
        log_path = self.root / "app.log"
        deadline = time.monotonic() + 2
        while logging and (log := log_path.read_text()).count("geo_block ip=") < len(expected_logs):
            self.assertLess(time.monotonic(), deadline, log)
            time.sleep(0.02)
        log = log_path.read_text()
        entries = ["geo_block " + line.split("geo_block ", 1)[1] for line in log.splitlines() if "geo_block " in line]
        self.assertCountEqual(entries, expected_logs if logging else [])

    def test_tls_listeners(self):
        self.check_listeners(False)

    def test_logged_tls_listeners(self):
        self.check_listeners(True)
