![Geo Block. A duck guards the road to a little house on a globe, coffee in wing.](assets/geo-block.jpg)

# Geo Block for Home Assistant

Choose which countries can reach your Home Assistant login. Geo Block turns a local IP-to-country database into rules for the NGINX proxy serving your DuckDNS hostname. The same rules cover dashboards, API requests, webhooks, and WebSocket connections.

[![Add Geo Block to your Home Assistant app store](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FTheUncas%2Fha-geo-block)

Open the badge, select **Add**, then find **Geo Block** in **Settings → Apps → Install app** and select **Install**. You can also paste `https://github.com/TheUncas/ha-geo-block` into the app store’s **⋮ → Repositories** dialog. [App setup guide](custom_components/geo_block/DOCS.md)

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

Start Geo Block to generate the rules. When either list or connection logging is active, it downloads the **DB-IP Country Lite CSV** if needed. Later starts use the saved copy offline. Follow the guide to load the rules into your DuckDNS hostname’s **NGINX Home Assistant SSL proxy** and test from your phone. [Set up the proxy](custom_components/geo_block/DOCS.md)

To see who connects, enable **Log connections**, start Geo Block, and restart NGINX. Open **NGINX Home Assistant SSL proxy → Log** for the client IP, country, decision, and HTTP status of each completed request. [Read the connection log](custom_components/geo_block/DOCS.md#see-who-connected)

The country data comes from [DB-IP](https://db-ip.com) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

Using Home Assistant Container without an app store? The manual Core integration is also available. [Manual installation](INSTALL.md)

## Coffee for the gatekeeper ☕

If Geo Block earns a spot in your homelab, you can buy the maintainer a coffee.

<a href="https://buymeacoffee.com/theuncas"><img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" width="180" alt="Buy TheUncas a coffee"></a>
