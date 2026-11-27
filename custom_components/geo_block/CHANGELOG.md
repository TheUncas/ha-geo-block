# Changelog

## 1.5.0

The built-in proxy can serve a separate HTTPS LAN port for explicit private networks. The public listener continues applying country rules. With **Log connections** enabled, the app shows each accepted TCP peer immediately, including connections that close before HTTP, and the access decision for completed requests. The Documentation tab explains how to keep port 8123 for local clients.

## 1.4.0

Choose **built_in** to serve your Home Assistant HTTPS site from Geo Block. It discovers Core's HTTP or HTTPS endpoint, loads your DuckDNS certificate, and applies your existing country rules to dashboard, API and WebSocket requests. The app reloads renewed certificates and can show country decisions in its own log. Choose an HTTPS host port and follow the one-time proxy trust and router setup in the Documentation tab. Existing installations keep **external** mode.

## 1.3.0

Added **Allowed countries**. Fill it to accept only the listed countries and deny unmapped IPs. **Blocked countries** takes priority over any overlap. Leave the allowed list empty to keep block-list-only filtering.

## 1.2.0

Turn on **Log connections** to see the IP, country, Geo Block decision and HTTP status for allowed and blocked requests in the NGINX proxy’s Log tab. Logging also works with an empty country block list.

## 1.1.1

Geo Block now downloads the DB-IP Country Lite CSV on first start when you select countries and the database is missing. It saves a verified copy in the shared folder for subsequent offline starts. Existing databases continue to work.

## 1.1.0

Added installation and country settings through the Home Assistant app store.
