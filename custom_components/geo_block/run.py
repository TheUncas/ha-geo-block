"""Generate country rules and start the configured Home Assistant proxy mode."""

import csv
from datetime import UTC, datetime, timedelta
from http.client import HTTPException
import json
from pathlib import Path
from shutil import copyfileobj
from subprocess import CalledProcessError
import sys
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import zlib

from policy import write_policy
from proxy import start_proxy


def download_database(target: Path) -> None:
    """Get a monthly DB-IP edition, including during a month rollover."""
    month = datetime.now(UTC).date().replace(day=1)
    for edition in (month, month - timedelta(days=1)):
        url = f"https://download.db-ip.com/free/dbip-country-lite-{edition:%Y-%m}.csv.gz"
        request = Request(url, headers={"User-Agent": "Geo-Block (+https://github.com/TheUncas/ha-geo-block)"})
        print(f"Downloading {url}", flush=True)
        try:
            with urlopen(request, timeout=30) as response, target.open("wb") as output:
                copyfileobj(response, output)
            return
        except HTTPError as err:
            err.close()
            if edition != month or err.code not in (404, 410):
                raise


def generate_rules(
    share: Path, countries: set[str], log_connections: bool = False,
    allowed_countries: set[str] | None = None,
) -> None:
    database = share / "dbip-country-lite.csv.gz"
    rules = share / "geo_block"
    if database.exists() or not (countries or allowed_countries or log_connections):
        write_policy(database, countries, rules, log_connections, allowed_countries)
        return

    with TemporaryDirectory(dir=share) as temporary:
        staging = Path(temporary)
        archive = staging / database.name
        download_database(archive)
        # Read through the gzip trailer and build both rules before publishing anything.
        write_policy(archive, countries, staging, log_connections, allowed_countries)
        if database.exists():  # A manual copy arrived while the download was running.
            write_policy(database, countries, rules, log_connections, allowed_countries)
            return
        rules.mkdir(exist_ok=True)
        archive.replace(database)
        for name in ("server.conf", "http.conf"):
            (staging / name).replace(rules / name)


def main() -> None:
    options = json.loads(Path("/data/options.json").read_text(encoding="utf-8"))
    mode = options.get("proxy_mode", "external")
    if mode not in ("external", "built_in"):
        sys.exit("proxy_mode must be external or built_in")
    if options.get("allowed_lan_networks") and mode != "built_in":
        sys.exit("Allowed LAN networks require built_in mode and the separate LAN port.")
    countries = {code.upper() for code in options.get("blocked_countries", [])}
    allowed = {code.upper() for code in options.get("allowed_countries", [])}
    log_connections = options.get("log_connections", False)
    try:
        generate_rules(Path("/share"), countries, log_connections, allowed)
    except (OSError, ValueError, EOFError, HTTPException, csv.Error, zlib.error) as err:
        sys.exit(f"Could not generate country rules: {err}\n"
                 "For offline setup, save the DB-IP Country Lite CSV gzip at "
                 "/share/dbip-country-lite.csv.gz and start Geo Block again. "
                 "https://db-ip.com/db/download/ip-to-country-lite")
    selected = ", ".join(sorted(countries)) or "none"
    if allowed:
        print("Only allowed countries: " + (", ".join(sorted(allowed - countries)) or "none (all are blocked)"))
    if mode == "built_in":
        print(f"Country rules ready. Blocked countries: {selected}.", flush=True)
        if log_connections:
            print("Connection logging enabled. This log shows each TCP peer at acceptance and each completed HTTP request.", flush=True)
        else:
            print("Connection logging disabled. Enable Log connections to see client IPs.", flush=True)
        try:
            sys.exit(start_proxy(options))
        except (OSError, ValueError, CalledProcessError) as err:
            sys.exit(f"Could not start the built-in HTTPS proxy: {err}")
    print(f"Rules ready for NGINX. Blocked countries: {selected}. Restart the proxy to apply.")
    if log_connections:
        print("After restarting the proxy, see NGINX Home Assistant SSL proxy → Log for client IPs and countries.")


if __name__ == "__main__":
    main()
