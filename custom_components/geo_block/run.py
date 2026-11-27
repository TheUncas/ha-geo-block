"""Generate the proxy rules when the user starts the Home Assistant app."""

import json
from pathlib import Path
import sys

from policy import write_policy


def main() -> None:
    options = json.loads(Path("/data/options.json").read_text(encoding="utf-8"))
    countries = {code.upper() for code in options["blocked_countries"]}
    try:
        write_policy(Path("/share/dbip-country-lite.csv.gz"), countries, Path("/share/geo_block"))
    except (OSError, ValueError, EOFError) as err:
        sys.exit(f"Could not generate country rules: {err}")
    selected = ", ".join(sorted(countries)) or "none"
    print(f"Rules ready for NGINX. Blocked countries: {selected}. Restart the proxy to apply.")


if __name__ == "__main__":
    main()
