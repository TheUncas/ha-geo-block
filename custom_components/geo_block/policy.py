"""Compile a local DB-IP Country Lite CSV into an NGINX geo lookup."""

import csv
import gzip
from ipaddress import ip_address, summarize_address_range
from pathlib import Path
from tempfile import TemporaryDirectory


def write_policy(database: Path, countries: set[str], output_dir: Path) -> None:
    """Publish complete includes, keeping the previous policy on bad input."""
    output_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output_dir) as staging:
        rules = Path(staging, "http.conf")
        found: set[str] = set()
        with rules.open("w", encoding="ascii", newline="\n") as out:
            if countries:
                out.write("# Country ranges derived from DB-IP (https://db-ip.com), "
                          "CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/).\n")
            out.write("geo $geo_block_denied {\n    default 0;\n")
            if countries:
                with gzip.open(database, "rt", encoding="utf-8", newline="") as source:
                    for line, row in enumerate(csv.reader(source), 1):
                        if len(row) != 3:
                            raise ValueError(f"Expected three CSV fields in {database}, line {line}")
                        first, last, country = row
                        if country not in countries:
                            continue
                        start, end = ip_address(first), ip_address(last)
                        if start.version != end.version or start > end:
                            raise ValueError(f"Invalid IP range in {database}, line {line}")
                        for network in summarize_address_range(start, end):
                            out.write(f"    {network} 1;\n")
                        found.add(country)
            out.write("}\n")
        if missing := countries - found:
            raise ValueError(f"No IP ranges found for {', '.join(sorted(missing))} in {database}")
        guard = Path(staging, "server.conf")
        guard.write_text("if ($geo_block_denied) { return 403; }\n", encoding="ascii")
        # The server directive is constant. All changing rules live in one atomic replacement.
        guard.replace(output_dir / guard.name)
        rules.replace(output_dir / rules.name)
