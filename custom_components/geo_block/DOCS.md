# Set up Geo Block

Geo Block writes IPv4 and IPv6 country rules for the NGINX proxy serving your Home Assistant site. Blocked requests receive HTTP 403 before Home Assistant handles them. Permitted requests follow the usual login flow.

## Generate your country rules

1. Install **Geo Block** from the Home Assistant app store. [Add the repository](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FTheUncas%2Fha-geo-block)
2. In **Geo Block → Configuration**, fill **Allowed countries** to restrict access to those countries, or leave it empty to allow every country outside **Blocked countries**. Enter two-letter codes. Turn on **Log connections** if you want the client IP and country for requests through the proxy, then save.
3. Select **Start**, then open **Log**. When either country list or logging is active, the app uses `/share/dbip-country-lite.csv.gz` if present. Otherwise it downloads the monthly DB-IP Country Lite CSV over HTTPS, checks it while building the rules, and saves it at that path for offline use. Wait for **Rules ready for NGINX** and check the countries shown. The app finishing and showing **Stopped** is expected.

For example, `allowed_countries: ["FR"]` permits only IPs mapped to France. An IP without a country match receives **403**. A country on both lists is always blocked. Clearing the allowed list restores block-list-only filtering; clearing both lists permits everyone. When first applying an allowed list, keep a direct LAN session available since a private IP seen by the proxy can be unlocated.

For an offline first start, download the compressed **CSV** edition on another computer and copy it to Home Assistant’s shared folder as `dbip-country-lite.csv.gz`. The country ranges come from DB-IP under CC BY 4.0. [Download the CSV](https://db-ip.com/db/download/ip-to-country-lite) · [IP Geolocation by DB-IP](https://db-ip.com) · [License](https://creativecommons.org/licenses/by/4.0/)

If you previously installed the manual integration, copy its database to the shared folder and transfer its countries into the app before starting it. Remove the `geo_block:` entry from Core’s `configuration.yaml` and restart Core so the app owns the rules. You can keep the existing NGINX includes.

## Activate at your DuckDNS proxy

In **NGINX Home Assistant SSL proxy → Configuration**, keep your existing domain and certificate settings. If you have no custom NGINX includes yet, add these settings.

```yaml
customize:
  active: true
  default: geo_block/server.conf
  servers: geo_block/http.conf
```

If you already use custom includes, keep them. Add `include /share/geo_block/http.conf;` to a file loaded by `customize.servers` (the `http` context). Add `include /share/geo_block/server.conf;` to a file loaded by `customize.default` (the Home Assistant HTTPS `server`).

Restart **NGINX Home Assistant SSL proxy** from a local session. From a blocked public IP, opening the DuckDNS URL should return **403**. From an allowed IP, check that you can open the dashboard. Route public IPv4 and IPv6 access through this proxy. Direct Core ports and independent tunnels bypass its rules. [Official NGINX app setup](https://github.com/home-assistant/addons/blob/master/nginx_proxy/DOCS.md)

## See who connected

After enabling **Log connections**, start Geo Block to regenerate the rules and restart NGINX. Open **Settings → Apps → NGINX Home Assistant SSL proxy → Log** and look for `geo_block ip=`. The proxy writes one entry per completed HTTP request on the protected site. A WebSocket connection appears when it closes. A client that disconnects during the TLS handshake never reaches this HTTP log.

```text
2026-11-27T12:00:00+00:00 geo_block ip=192.0.2.7 country=FR decision=allowed status=200
```

The example uses a sample IP. `country` is the two-letter DB-IP code. `ZZ` means DB-IP marked the range as unlocated, and `unknown` means no range matched. The log uses the same client address as the block rule. `decision` records what Geo Block did. An allowed request can still receive a 403 from Home Assistant.

Logging is off by default. Enabling it loads country ranges for all IPv4 and IPv6 clients. In a test with the November 2026 database, the proxy used about 200 MiB with logging on. The entries go to the proxy’s standard output and follow its log retention. If you customized NGINX, make sure your protected server and locations inherit the HTTP-level access logs. A more specific `access_log` directive overrides them.

## Update or remove

After editing the country list, start Geo Block, check its log, then restart NGINX. The app reuses the saved database. To pick up a newer monthly edition, rename the saved gzip as a backup and start Geo Block to download a fresh copy, or replace the gzip yourself. Restart NGINX after the app reports success. Existing rules stay in effect until the proxy reloads.

To disable filtering, clear both country lists and apply them the same way. To uninstall, remove the Geo Block includes from NGINX and restart the proxy before deleting the generated files.
