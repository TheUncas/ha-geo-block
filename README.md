![Geo Block. A duck guards the road to a little house on a globe, coffee in wing.](assets/geo-block.jpg)

# Geo Block for Home Assistant

Choose which countries can reach Home Assistant. Geo Block can host the HTTPS proxy for your DuckDNS hostname or generate rules for your existing NGINX. The same rules cover dashboard traffic, API requests, webhooks, and WebSocket connections.

[![Add Geo Block to your Home Assistant app store](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FTheUncas%2Fha-geo-block)

Open the badge, select **Add**, then find **Geo Block** in **Settings → Apps → Install app** and select **Install**. You can also paste `https://github.com/TheUncas/ha-geo-block` into the app store’s **⋮ → Repositories** dialog. [App setup guide](custom_components/geo_block/DOCS.md)

[Guide en français avec exemples — DuckDNS, accès Wi-Fi sur 8123 et journal des IP](custom_components/geo_block/DOCS.md#installation-avec-duckdns)

## What happens at the gate?

| Incoming client | What the client sees |
| --- | --- |
| 🛑 Its IP maps to a country on your block list | NGINX returns **403 Forbidden** before the request reaches Home Assistant. |
| 🏡 Its country is on the allowed list and passes the block list | NGINX forwards the request to Home Assistant. |
| 🌍 Its country is outside a nonempty allowed list, or its IP is unmapped | NGINX returns **403** when an allowed list is active. |
| 🗺️ The allowed list is empty | The block list applies. Other countries and unmapped addresses pass through. |

## Choose your countries

In **Geo Block → Configuration**, enter two-letter country codes. Fill **Allowed countries** to accept only those countries. Leave it empty to use **Blocked countries** alone. A block always takes priority. This example allows only France, and you can keep existing blocks in place.

```yaml
allowed_countries: ["FR"]
blocked_countries: ["US", "DE"]
```

If you use DuckDNS and want one app to enforce these rules, choose **built_in**, enter your hostname, assign an HTTPS port and follow the one-time Home Assistant and router steps. Geo Block reads your certificate from the SSL folder and discovers Core's port and protocol. When either country list or connection logging is active, it downloads the **DB-IP Country Lite CSV** if needed and reuses it offline. [Set up the built-in proxy](custom_components/geo_block/DOCS.md#use-the-built-in-proxy)

Already using NGINX with Geo Block? **external** remains the default. Generate the rules and reload your proxy as before. [Use an existing proxy](custom_components/geo_block/DOCS.md#activate-at-your-duckdns-proxy)

Want to keep using port **8123** on Wi-Fi while restricting your public URL by country? The built-in proxy can serve a separate LAN port for the private networks you choose. [Set up the LAN listener](custom_components/geo_block/DOCS.md#keep-lan-clients-on-port-8123)

Enable **Log connections** and restart Geo Block to see each peer IP as it connects to the built-in proxy. The log also shows the country or LAN classification, decision and HTTP status when a request finishes. [Read the connection log](custom_components/geo_block/DOCS.md#see-who-connected)

The country data comes from [DB-IP](https://db-ip.com) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

Using Home Assistant Container without an app store? The manual Core integration is also available. [Manual installation](INSTALL.md)

## Run the operational tests

From this repository, use Docker, Python 3.11+ and OpenSSL. The commands below build a Chromium test client and run two independent checks. Each run starts fresh HTTP and HTTPS Home Assistant Core instances on an isolated Docker network, creates test credentials and signs in to the dashboard. The tests use synthetic country ranges and certificates. They publish no host ports.

```shell
docker build -f tests/browser.Dockerfile -t geo-block-test-browser tests
python tests/live_core.py --browser-image geo-block-test-browser
python tests/live_core.py --browser-image geo-block-test-browser
```

## Coffee for the gatekeeper ☕

If Geo Block earns a spot in your homelab, you can buy the maintainer a coffee.

<a href="https://buymeacoffee.com/theuncas"><img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" width="180" alt="Buy TheUncas a coffee"></a>
