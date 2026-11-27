"""Regression checks for publishing the NGINX country policy."""

import gzip
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components/geo_block"))
from policy import write_policy


class PolicyTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name) / "output"
        self.database = Path(temporary.name) / "database.csv.gz"
        with gzip.open(self.database, "wt") as file:
            file.write("192.0.2.1,192.0.2.6,US\n"
                       "198.51.100.0,198.51.100.255,DE\n"
                       "2001:db8::,2001:db8::3,US\n")

    def test_inclusive_ranges_and_both_families(self):
        write_policy(self.database, {"US"}, self.directory)
        self.assertEqual((self.directory / "http.conf").read_text().splitlines(), [
            "# Country ranges derived from DB-IP (https://db-ip.com), CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/).",
            "geo $geo_block_denied {", "    default 0;",
            "    192.0.2.1/32 1;", "    192.0.2.2/31 1;",
            "    192.0.2.4/31 1;", "    192.0.2.6/32 1;",
            "    2001:db8::/126 1;", "}",
        ])

    def test_invalid_updates_keep_last_policy(self):
        write_policy(self.database, {"DE"}, self.directory)
        original = {file: file.read_bytes() for file in self.directory.iterdir()}
        with self.assertRaisesRegex(ValueError, "No IP ranges found for FR"):
            write_policy(self.database, {"US", "FR"}, self.directory)
        for logging in (False, True):
            with self.subTest(logging=logging), self.assertRaisesRegex(ValueError, "FR"):
                write_policy(self.database, {"US"}, self.directory, log_connections=logging,
                             allowed_countries={"FR"})
            self.assertEqual(original, {p: p.read_bytes() for p in self.directory.iterdir()})
        for data in [
            b"not gzip",
            gzip.compress(b"192.0.2.0,192.0.2.255,US\ninvalid row\n"),
            gzip.compress(b"192.0.2.0,::1,US\n"),
            gzip.compress(b"192.0.2.10,192.0.2.1,US\n"),
            gzip.compress(b"192.0.2.0,192.0.2.255,US\n")[:-8],
        ]:
            with self.subTest(data=data):
                self.database.write_bytes(data)
                with self.assertRaises((OSError, ValueError, EOFError)):
                    write_policy(self.database, {"US"}, self.directory)
                self.assertEqual(original, {p: p.read_bytes() for p in self.directory.iterdir()})

    def test_removing_country_and_disabling(self):
        write_policy(self.database, {"US", "DE"}, self.directory)
        write_policy(self.database, {"DE"}, self.directory)
        rules = self.directory / "http.conf"
        self.assertIn("198.51.100.0/24", rules.read_text())
        self.assertNotIn("192.0.2.", rules.read_text())
        self.database.unlink()
        write_policy(self.database, set(), self.directory)
        self.assertEqual(rules.read_text(), "geo $geo_block_denied {\n    default 0;\n}\n")

    def test_logging_rejects_invalid_or_empty_csv_before_replacing_rules(self):
        write_policy(self.database, {"DE"}, self.directory, log_connections=True)
        original = {p: p.read_bytes() for p in self.directory.iterdir()}
        for data in (b"192.0.2.1,192.0.2.1,XX;\n", b""):
            self.database.write_bytes(gzip.compress(data))
            with self.assertRaises(ValueError):
                write_policy(self.database, set(), self.directory, log_connections=True)
            self.assertEqual(original, {p: p.read_bytes() for p in self.directory.iterdir()})
