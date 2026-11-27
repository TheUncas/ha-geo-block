![Geo Block. A duck guards the road to a little house on a globe, coffee in wing.](assets/geo-block.jpg)

# Geo Block for Home Assistant

Choose which countries can’t reach your Home Assistant login. Geo Block turns a local IP-to-country database into rules for the NGINX proxy serving your DuckDNS hostname. The same rules cover dashboards, API requests, webhooks, and WebSocket connections.

**[Download Geo Block 1.0.0](https://github.com/TheUncas/ha-geo-block/releases/download/v1.0.0/geo-block-1.0.0.zip)** · [Installation guide](INSTALL.md)

## What happens at the gate?

| Incoming client | What the client sees |
| --- | --- |
| 🛑 Its IP maps to a country on your block list | NGINX returns **403 Forbidden** before the request reaches Home Assistant. |
| 🏡 Its IP maps to another country | NGINX forwards the request and Home Assistant handles login as usual. |
| 🗺️ Its IP is missing from the database | The request also goes through. A VPN is classified by its exit IP. |

## Bring your own block list

Add your two-letter country codes to `configuration.yaml`. For example, this blocks IP addresses mapped to the United States and Germany.

```yaml
geo_block:
  blocked_countries: ["US", "DE"]
```

You’ll need **Home Assistant Core 2026.11+**, a local **DB-IP Country Lite CSV**, and **NGINX** on your public access route. The guide shows where to put the database, which two files to include in NGINX, and how to test a block from your phone. [Set up Geo Block](INSTALL.md)

## Coffee for the gatekeeper ☕

If Geo Block earns a spot in your homelab, you can buy the maintainer a coffee.

<a href="https://buymeacoffee.com/theuncas"><img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" width="180" alt="Buy TheUncas a coffee"></a>
