"""Compile a local DB-IP Country Lite CSV into an NGINX geo lookup."""

import csv
import gzip
from ipaddress import ip_address, summarize_address_range
from pathlib import Path
from tempfile import TemporaryDirectory


# The stock proxy parses its HTTPS server before its custom http-level include.
# Define the format and its consumer together, and mark only the guarded server.
_CONNECTION_LOG = """map $server_name $geo_block_loggable { default 0; }
map $geo_block_denied $geo_block_decision { default allowed; 1 blocked; }
log_format geo_block_request '$time_iso8601 geo_block ip=$remote_addr country=$geo_block_country '
                             'decision=$geo_block_decision status=$status';
access_log /var/log/nginx/access.log combined;
access_log /dev/stdout geo_block_request if=$geo_block_loggable;
"""


def write_policy(database: Path, countries: set[str], output_dir: Path, log_connections: bool = False) -> None:
    """Publish complete includes, keeping the previous policy on bad input."""
    output_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output_dir) as staging:
        rules = Path(staging, "http.conf")
        found: set[str] = set()
        with rules.open("w", encoding="ascii", newline="\n") as out:
            if countries or log_connections:
                out.write("# Country ranges derived from DB-IP (https://db-ip.com), "
                          "CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/).\n")
            if log_connections:
                out.write("geo $geo_block_country {\n    default unknown;\n")
            else:
                out.write("geo $geo_block_denied {\n    default 0;\n")
            if countries or log_connections:
                with gzip.open(database, "rt", encoding="utf-8", newline="") as source:
                    for line, row in enumerate(csv.reader(source), 1):
                        if len(row) != 3:
                            raise ValueError(f"Expected three CSV fields in {database}, line {line}")
                        first, last, country = row
                        if not log_connections and country not in countries:
                            continue
                        if not (len(country) == 2 and country.isascii() and country.isalpha() and country.isupper()):
                            raise ValueError(f"Invalid country code in {database}, line {line}")
                        start, end = ip_address(first), ip_address(last)
                        if start.version != end.version or start > end:
                            raise ValueError(f"Invalid IP range in {database}, line {line}")
                        value = country if log_connections else "1"
                        for network in summarize_address_range(start, end):
                            out.write(f"    {network} {value};\n")
                        found.add(country)
            out.write("}\n")
            if missing := countries - found:
                raise ValueError(f"No IP ranges found for {', '.join(sorted(missing))} in {database}")
            if log_connections:
                if not found:
                    raise ValueError(f"No country ranges in {database}")
                out.write("map $geo_block_country $geo_block_denied {\n    default 0;\n")
                for country in sorted(countries):
                    out.write(f"    {country} 1;\n")
                out.write("}\n" + _CONNECTION_LOG)
        guard = Path(staging, "server.conf")
        marker = "set $geo_block_loggable 1;\n" if log_connections else ""
        guard.write_text(marker + "if ($geo_block_denied) { return 403; }\n", encoding="ascii")
        guard.replace(output_dir / guard.name)
        rules.replace(output_dir / rules.name)
