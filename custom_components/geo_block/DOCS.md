# Set up Geo Block

Geo Block can serve your public Home Assistant HTTPS site using its built-in NGINX proxy. It can also generate rules for an existing NGINX installation. Both modes check the client IP on dashboard, app, API, webhook and WebSocket requests. Blocked HTTP requests receive **403** before they reach Home Assistant.

## Generate your country rules

1. Install **Geo Block** from the Home Assistant app store. [Add the repository](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FTheUncas%2Fha-geo-block)
2. In **Geo Block → Configuration**, fill **Allowed countries** to restrict access to those countries, or leave it empty to allow every country outside **Blocked countries**. Enter two-letter codes. Turn on **Log connections** if you want the client IP and country for requests through the proxy, then save.
3. Choose a proxy mode below before starting the app. When either country list or logging is active, Geo Block uses `/share/dbip-country-lite.csv.gz` if present. Otherwise it downloads the monthly DB-IP Country Lite CSV over HTTPS, checks it while building the rules, and saves it at that path for offline use.

For example, `allowed_countries: ["FR"]` permits only IPs mapped to France. An IP without a country match receives **403**. A country on both lists is always blocked. Clearing the allowed list restores block-list-only filtering; clearing both lists permits everyone. When first applying an allowed list, keep a direct LAN session available since a private IP seen by the proxy can be unlocated.

For an offline first start, download the compressed **CSV** edition on another computer and copy it to Home Assistant’s shared folder as `dbip-country-lite.csv.gz`. The country ranges come from DB-IP under CC BY 4.0. [Download the CSV](https://db-ip.com/db/download/ip-to-country-lite) · [IP Geolocation by DB-IP](https://db-ip.com) · [License](https://creativecommons.org/licenses/by/4.0/)

If you previously installed the manual integration, copy its database to the shared folder and transfer its countries into the app before starting it. Remove the `geo_block:` entry from Core’s `configuration.yaml` and restart Core so the app owns the rules. You can keep the existing NGINX includes.

## Use the built-in proxy

Keep DuckDNS running for your hostname and certificate renewals. Keep a direct LAN session open during setup so you can make changes even if the allowlist denies your test connection.

1. In **Geo Block → Configuration**, set **Proxy mode** to **built_in** and **Public hostname** to the name on your certificate, such as `ha-example.duckdns.org`. Enter the hostname without a scheme, port or path. The default certificate and key filenames are `fullchain.pem` and `privkey.pem` inside the Home Assistant SSL folder. Leave **Home Assistant Core port** at **0** to detect both the Core port and whether it uses HTTPS. If Core uses HTTPS, it must present a certificate valid for the public hostname, with a publicly trusted chain.
2. In the app's **Configuration → Network** section, show disabled ports if the list is empty, then assign a free host port to **443/tcp**. For example, enter **8443** to run alongside another proxy while you test. Save. The port is initially blank so installing or updating the app leaves existing listeners available.
3. In **Settings → System → Network → HTTP server → Reverse proxy**, turn on **Trust X-Forwarded-For** and add the proxy's address under **Trusted proxies**. The standard Home Assistant OS app network is `172.30.33.0/24`. Save, then confirm the change after Core restarts. Before Core 2026.8, add `use_x_forwarded_for: true` and `trusted_proxies: [172.30.33.0/24]` inside your existing `http:` block, check the configuration and restart Core. [Home Assistant HTTP settings](https://www.home-assistant.io/integrations/http/#reverse-proxies)
4. Start Geo Block, check its **Log** for successful startup and enable **Start on boot**. Update the router's existing public HTTPS forward to the Home Assistant host on the port assigned in step 2. Keep your usual external port. Make sure public IPv4 and IPv6 traffic use this proxy and close any separate public route to Core. An independent tunnel or direct Core connection bypasses the rules.
5. With phone Wi-Fi off, open the usual public URL from an allowed country. Sign in and open a dashboard. From an unlisted country, the same URL and `/api/` should return **403**. With logging enabled, compare both decisions in **Geo Block → Log**.

This mode is designed for a router forwarding directly to Geo Block. It uses the connecting IP for both filtering and logging. If another proxy, CDN or tunnel receives traffic first, use the external mode on the proxy that can identify the visitor. Home Assistant services using separate network ports, such as WebRTC media, continue to use their own network paths.

After saving country or logging changes, restart **Geo Block** to apply them. The built-in proxy automatically reloads renewed certificate files. To roll back a migration, use your LAN session to restore the previous router destination and stop the built-in proxy.

## Activate at your DuckDNS proxy

Choose **external** for an existing NGINX installation. This is the default for compatibility. Start **Geo Block** and wait for **Rules ready for NGINX** in its log. The app finishes and shows **Stopped** in this mode.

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

After enabling **Log connections**, restart **Geo Block** in built-in mode, or run Geo Block and restart your proxy in external mode. Open the **Log** tab of the app serving HTTPS and look for `geo_block ip=`. The proxy writes one entry per completed HTTP request on the protected site. A WebSocket connection appears when it closes. A client that disconnects during the TLS handshake never reaches this HTTP log.

```text
2026-11-27T12:00:00+00:00 geo_block ip=192.0.2.7 country=FR decision=allowed status=200
```

The example uses a sample IP. `country` is the two-letter DB-IP code. `ZZ` means DB-IP marked the range as unlocated, and `unknown` means no range matched. The log uses the same client address as the block rule. `decision` records what Geo Block did. An allowed request can still receive a 403 from Home Assistant.

Logging is off by default. Enabling it loads country ranges for all IPv4 and IPv6 clients. In a test with the November 2026 database, the proxy used about 200 MiB with logging on. The entries go to the proxy’s standard output and follow its log retention. If you customized NGINX, make sure your protected server and locations inherit the HTTP-level access logs. A more specific `access_log` directive overrides them.

## Update or remove

The app reuses the saved database. To pick up a newer monthly edition, rename the saved gzip as a backup and restart Geo Block to download a fresh copy, or replace the gzip yourself. In external mode, restart the external NGINX after Geo Block reports success.

To disable filtering, clear both country lists and apply them the same way. Before uninstalling a built-in proxy, switch your public traffic to its intended destination. For external NGINX, remove the Geo Block includes and restart the proxy before deleting the generated files.
