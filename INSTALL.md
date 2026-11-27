# Manual Core integration installation

For Home Assistant OS, you can install **Geo Block** from the app store and manage your country lists in the app’s Configuration tab. Follow this page if you prefer the YAML custom integration. Choose one installation method, since both write the same NGINX files. [App installation guide](https://github.com/TheUncas/ha-geo-block/blob/v1.3.0/custom_components/geo_block/DOCS.md)

Allow only selected countries or block specific countries before requests reach Home Assistant. The integration prepares IP rules from a local database. The **NGINX Home Assistant SSL proxy** applies them to the whole Home Assistant HTTPS site on your DuckDNS hostname, including login, dashboards, webhooks, the REST API and WebSocket handshakes.

A blocked IPv4 or IPv6 address receives **HTTP 403** after the TLS handshake. With a nonempty allowed list, only IPs mapped to an allowed country can proceed to Home Assistant authentication. An explicit block takes priority. An unmapped IP is denied when the allowed list is active and permitted when it is empty. Lookups use NGINX’s client address (`$remote_addr`) and happen locally.

## Install with the DuckDNS and NGINX apps

1. In **Settings → Apps**, check that **NGINX Home Assistant SSL proxy** serves your DuckDNS hostname. DuckDNS supplies the hostname and can renew its certificate. If your router currently forwards directly to Home Assistant, set up the proxy with your DuckDNS certificate and point the public HTTPS port at it. If you use another NGINX installation, use the two include directives below in the corresponding contexts. [Official proxy setup](https://github.com/home-assistant/addons/blob/master/nginx_proxy/DOCS.md#how-to-use)
2. Extract the [manual integration ZIP](https://github.com/TheUncas/ha-geo-block/releases/download/v1.3.0/geo-block-1.3.0.zip) into `/config`. Use Home Assistant Core 2026.11 or later with a writable `/share` directory shared with NGINX.
3. Download the **CSV** edition of **DB-IP Country Lite**. Save the compressed file as `/config/dbip-country-lite.csv.gz`. [IP Geolocation by DB-IP](https://db-ip.com/db/download/ip-to-country-lite)
4. Add a top-level entry to `/config/configuration.yaml`. The example allows only France. Omit `allowed_countries` or set it to `[]` to use only the block list. Quote each two-letter code so YAML treats it as text.

   ```yaml
   geo_block:
     allowed_countries: ["FR"]
     blocked_countries: ["US", "DE"]
   ```

   To also log all client IPs and countries, set `log_connections: true` under `geo_block`. This works with an empty block list if the database is present. For a different database filename, set `database` under `geo_block`. Relative paths start at `/config`.

5. Restart Home Assistant Core. Confirm that `/share/geo_block/http.conf` and `/share/geo_block/server.conf` exist. If setup fails, check **Settings → System → Logs** for `geo_block` before changing the proxy.
6. In **NGINX Home Assistant SSL proxy → Configuration**, keep your existing domain and TLS options. If customization was previously off, use these exact filenames, then restart the NGINX app from a local session.

   ```yaml
   customize:
     active: true
     default: geo_block/server.conf
     servers: geo_block/http.conf
   ```

   If you already have custom includes, keep them. In a file loaded by `customize.servers` (NGINX `http` context), add `include /share/geo_block/http.conf;`. In a file loaded by `customize.default` (the Home Assistant HTTPS `server`), add `include /share/geo_block/server.conf;` once. Apply that same server include to any other public NGINX virtual host serving Home Assistant. [Official proxy configuration](https://github.com/home-assistant/addons/blob/master/nginx_proxy/DOCS.md)

## Verify coverage

With logging enabled, open **NGINX Home Assistant SSL proxy → Log** after the restart. Look for `geo_block ip=`. The proxy logs each completed request with the IP, country, rule decision and HTTP status. A WebSocket appears when the connection closes. [Connection log details](https://github.com/TheUncas/ha-geo-block/blob/v1.3.0/custom_components/geo_block/DOCS.md#see-who-connected)

Open the DuckDNS URL from an allowed network and confirm the dashboard can log in and update. From a network whose public exit IP is in a blocked country, request the same URL or `/api/`. It should return **403** before login. For a reversible test, temporarily include the country of your mobile connection, turn off phone Wi-Fi, and keep your local Home Assistant session available to restore the list.

The router must send public Home Assistant traffic through the protected proxy for both IPv4 and IPv6. A separate public Core port or a Home Assistant Cloud tunnel is a separate entry point. If there is another proxy in front of NGINX, configure NGINX to recover the client address from that trusted proxy. You can verify which address NGINX sees in its access log. VPN connections are classified by their exit IP.

## Update or remove

After editing the countries or replacing the database with a newer monthly CSV, restart Core to regenerate the files, check for setup errors, then restart the NGINX app to activate the new rules. NGINX continues enforcing its loaded policy while Core restarts. A missing or unreadable database or a country with no matching ranges leaves the previous files in place.

To turn filtering off, clear both country lists and repeat the two restarts. To uninstall, remove the two NGINX include references and restart the proxy before deleting the integration, its YAML entry and `/share/geo_block`.
