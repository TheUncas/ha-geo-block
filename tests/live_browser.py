"""Drive the actual Home Assistant login and dashboard on the live_core test network."""

import os
from pathlib import Path
import subprocess

from playwright.sync_api import expect, sync_playwright


def main():
    origin = os.environ.get("GEO_TEST_ORIGIN", "https://geo.example.test")
    database = Path.home() / ".pki" / "nssdb"
    database.mkdir(parents=True, exist_ok=True)
    store = ["-d", f"sql:{database}"]
    subprocess.run(["certutil", *store, "-N", "--empty-password"], check=True)
    subprocess.run(["certutil", *store, "-A", "-n", "Geo Block test CA",
                    "-t", "C,,", "-i", os.environ["GEO_TEST_CA"]], check=True)

    with sync_playwright() as playwright:
        with playwright.chromium.launch() as browser:
            page = browser.new_page()
            page.set_default_timeout(45000)
            page.goto(origin + "/lovelace", wait_until="domcontentloaded")
            page.locator('input[type="text"], input:not([type])').filter(visible=True).first.fill("geo_test")
            password = page.locator('input[type="password"]').filter(visible=True)
            password.fill(os.environ["GEO_TEST_PASSWORD"])
            password.press("Enter")
            expect(page.locator("hui-root")).to_be_visible()
            page.wait_for_function("""() => {
              const hass = document.querySelector("home-assistant")?.hass;
              return hass?.connected && hass.user && hass.states;
            }""")
            assert page.evaluate("performance.getEntriesByType('navigation')[0].nextHopProtocol") == "h2"
            print(f"Chromium signed in at {origin}, rendered the Lovelace dashboard over HTTP/2, and connected to Core.")


if __name__ == "__main__":
    main()
