# Changelog

## 1.3.0

Added **Allowed countries**. Fill it to accept only the listed countries and deny unmapped IPs. **Blocked countries** takes priority over any overlap. Leave the allowed list empty to keep block-list-only filtering.

## 1.2.0

Turn on **Log connections** to see the IP, country, Geo Block decision and HTTP status for allowed and blocked requests in the NGINX proxy’s Log tab. Logging also works with an empty country block list.

## 1.1.1

Geo Block now downloads the DB-IP Country Lite CSV on first start when you select countries and the database is missing. It saves a verified copy in the shared folder for subsequent offline starts. Existing databases continue to work.

## 1.1.0

Added installation and country settings through the Home Assistant app store.
