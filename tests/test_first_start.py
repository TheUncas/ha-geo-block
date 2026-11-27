"""Exercise the app's missing-database path without external network access."""

from datetime import UTC, datetime
import gzip
from io import BytesIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components/geo_block"))
import run


class FirstStartTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.share = Path(temp.name)
        self.cache = self.share / "dbip-country-lite.csv.gz"
        self.rules = self.share / "geo_block" / "http.conf"
        self.archive = gzip.compress(b"192.0.2.0,192.0.2.255,FR\n2001:db8::,2001:db8::3,FR\n")

    def test_download_once_then_generate_offline(self):
        with patch("run.urlopen", return_value=BytesIO(self.archive)) as fetch:
            run.generate_rules(self.share, set())
            self.assertFalse(self.cache.exists())
            fetch.assert_not_called()
            run.generate_rules(self.share, {"FR"})
            run.generate_rules(self.share, {"FR"})
            fetch.assert_called_once()
        self.assertEqual(self.cache.read_bytes(), self.archive)
        self.assertIn("192.0.2.0/24 1;", self.rules.read_text())
        self.assertIn("2001:db8::/126 1;", self.rules.read_text())

    def test_truncated_download_preserves_previous_policy_and_can_retry(self):
        run.generate_rules(self.share, set())
        before = {p: p.read_bytes() for p in self.rules.parent.iterdir()}
        with patch("run.urlopen", return_value=BytesIO(self.archive[:-8])):
            with self.assertRaises(EOFError):
                run.generate_rules(self.share, {"FR"})
        self.assertFalse(self.cache.exists())
        self.assertEqual(before, {p: p.read_bytes() for p in self.rules.parent.iterdir()})
        with patch("run.urlopen", return_value=BytesIO(self.archive)):
            run.generate_rules(self.share, {"FR"})
        self.assertEqual(self.cache.read_bytes(), self.archive)

    def test_allow_only_downloads_once_and_clearing_restores_default(self):
        with patch("run.urlopen", return_value=BytesIO(self.archive)) as fetch:
            run.generate_rules(self.share, set(), allowed_countries={"FR"})
            fetch.assert_called_once()
            self.assertEqual(self.cache.read_bytes(), self.archive)
            self.assertIn("192.0.2.0/24", self.rules.read_text())
            self.assertIn("2001:db8::/126", self.rules.read_text())
            run.generate_rules(self.share, set(), allowed_countries=set())
            fetch.assert_called_once()
        self.assertEqual(self.rules.read_text(), "geo $geo_block_denied {\n    default 0;\n}\n")

    def test_logging_with_no_blocked_countries_loads_country_data(self):
        with patch("run.urlopen", return_value=BytesIO(self.archive)) as fetch:
            run.generate_rules(self.share, set(), log_connections=True)
            fetch.assert_called_once()
        self.assertIn("192.0.2.0/24 FR;", self.rules.read_text())
        self.assertNotIn("FR 1;", self.rules.read_text())
        with patch("run.urlopen") as fetch:
            run.generate_rules(self.share, set(), log_connections=False)
            fetch.assert_not_called()
        self.assertNotIn("access_log", self.rules.read_text())
        self.assertNotIn("loggable", (self.rules.parent / "server.conf").read_text())

    def test_month_rollover_and_user_agent(self):
        missing = HTTPError("url", 404, "Not found", {}, None)
        with patch("run.datetime") as clock, patch("run.urlopen", side_effect=[missing, BytesIO(self.archive)]) as fetch:
            clock.now.return_value = datetime(2027, 1, 1, tzinfo=UTC)
            run.generate_rules(self.share, {"FR"})
        requests = [call.args[0] for call in fetch.call_args_list]
        self.assertEqual([req.full_url.rsplit("/", 1)[1] for req in requests], [
            "dbip-country-lite-2027-01.csv.gz", "dbip-country-lite-2026-12.csv.gz",
        ])
        self.assertIn("TheUncas/ha-geo-block", requests[0].get_header("User-agent"))

    def test_rate_limit_does_not_trigger_additional_requests(self):
        error = HTTPError("url", 429, "Too many requests", {}, None)
        with patch("run.urlopen", side_effect=error) as fetch:
            with self.assertRaises(HTTPError):
                run.generate_rules(self.share, {"FR"})
        fetch.assert_called_once()
        self.assertFalse(self.cache.exists())
        self.assertFalse(self.rules.exists())
