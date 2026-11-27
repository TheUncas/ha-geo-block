# Geo Block

## Installation avec DuckDNS

Ce guide utilise le proxy intégré de Geo Block pour autoriser la France sur Internet et garder un accès Wi-Fi sur le port **8123**. DuckDNS continue de gérer le nom public et le renouvellement du certificat. Geo Block reçoit les connexions HTTPS, vérifie leur origine et transmet les requêtes autorisées à Home Assistant Core, qui demande toujours l’authentification habituelle. [English setup guide](https://github.com/TheUncas/ha-geo-block/blob/main/custom_components/geo_block/DOCS.md#set-up-geo-block)

**Exemple fictif utilisé tout au long du guide.** Le serveur Home Assistant a l’adresse `10.23.45.10`, le téléphone en Wi-Fi a l’adresse `10.23.45.27` et la box indique le réseau `10.23.45.0/24`. Remplacez `maison.example` par votre vrai nom DuckDNS et ces adresses par celles de votre réseau. Gardez un accès direct à Core pendant les essais.

Pour suivre ce guide, installez ou mettez à jour **Geo Block** en version **1.5.0 ou ultérieure** dans **Paramètres → Applications**. Si l’application est absente de la boutique, ajoutez son dépôt puis recherchez **Geo Block**. [Ajouter le dépôt](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FTheUncas%2Fha-geo-block)

### 1. Configurer les pays et le réseau local

Dans **Paramètres → Applications → Geo Block → Configuration**, choisissez **Mode du proxy → built_in** et activez **Journaliser les connexions**. Voici les champs à modifier en vue YAML. Conservez vos autres options et vos éventuels pays bloqués.

```yaml
proxy_mode: built_in
domain: maison.example
allowed_countries: ["FR"]
allowed_lan_networks: ["10.23.45.0/24"]
log_connections: true
core_port: 0
```

- **Depuis Internet**, seules les IP classées en France passent. Une IP sans pays connu reçoit un **403**. Un pays présent dans les deux listes reste bloqué.
- **Depuis le Wi-Fi**, le port local accepte les appareils du réseau indiqué. Pour tester avec le téléphone seul, utilisez `allowed_lan_networks: ["10.23.45.27/32"]`. Pour IPv6, indiquez votre préfixe privé ULA ou une adresse ULA avec `/128`. Une liste vide désactive le port local.
- **Certificat et Core.** Le champ **Nom d’hôte public** contient uniquement le nom couvert par le certificat. Les fichiers DuckDNS habituels sont `fullchain.pem` et `privkey.pem` dans le dossier SSL. Avec **Port de Home Assistant Core** à `0`, Geo Block détecte le port de Core et son protocole HTTP ou HTTPS. Si Core sert déjà HTTPS, son certificat doit être reconnu et valide pour ce nom.

### 2. Préparer le proxy, le DNS et la box

1. Dans Core, ouvrez **Paramètres → Système → Réseau → Serveur HTTP → Proxy inverse**. Activez la confiance dans `X-Forwarded-For` et ajoutez l’adresse de Geo Block aux **proxys de confiance**. Sur Home Assistant OS, le réseau standard des applications est `172.30.33.0/24`. Le sous-réseau Wi-Fi de l’étape 1 appartient au réglage **Réseaux locaux autorisés** de Geo Block. Enregistrez, reconnectez-vous après le redémarrage et confirmez sous cinq minutes. Avant Core 2026.8, ajoutez `use_x_forwarded_for: true` et `trusted_proxies: [172.30.33.0/24]` à la section `http:` existante, vérifiez la configuration et redémarrez Core. [Réglages HTTP de Home Assistant](https://www.home-assistant.io/integrations/http/#reverse-proxies)
2. Dans le **DNS local** de la box ou du serveur DNS utilisé par le Wi-Fi, créez un enregistrement **A** pour votre nom DuckDNS. Dans l’exemple, `maison.example` pointe vers `10.23.45.10` à la maison. Le certificat reste valable et le téléphone contacte le serveur directement. Si vous publiez aussi un enregistrement **AAAA** sur le LAN, vérifiez qu’il mène au proxy et que l’IPv6 du client figure dans un préfixe autorisé.
3. Dans **Geo Block → Configuration → Réseau**, affichez les ports désactivés si nécessaire et affectez les ports hôtes ci-dessous. Les nombres sont des exemples de ports libres. Enregistrez, démarrez ou redémarrez Geo Block et activez **Démarrer au démarrage**.

| Accès | Champ dans Geo Block | Port sur la machine Home Assistant | Adresse à essayer |
| --- | --- | --- | --- |
| Internet | `443/tcp` | `8443` | `https://maison.example` |
| Wi-Fi pendant l’essai | `8123/tcp` | `18123` | `https://maison.example:18123` |
| Wi-Fi après la migration | même champ `8123/tcp` | `8123` | `https://maison.example:8123` |

Dans cet exemple, la redirection de la box est **TCP externe 443 → 10.23.45.10 port 8443**. Si vous utilisez déjà un autre port externe, gardez-le dans la redirection et dans votre URL publique. Seul le port public de Geo Block doit être accessible depuis Internet, en IPv4 comme en IPv6. Les ports du LAN et de Core restent privés.

### 3. Tester en Wi-Fi avant de libérer 8123

Sur le téléphone en Wi-Fi, ouvrez `https://maison.example:18123/api/` dans un onglet privé. Sans jeton, **401 Unauthorized** est le résultat attendu. Dans **Geo Block → Journal**, cherchez l’IP du téléphone et `listener=lan`. Les lignes suivantes illustrent l’ouverture TCP puis la réponse HTTP.

```text
client 10.23.45.27:53421 connected to 0.0.0.0:8123
geo_block ip=10.23.45.27 country=local decision=allowed status=401 listener=lan
```

Le journal indique le port interne du proxy (`8123`), même pendant l’essai sur le port hôte `18123`. Vérifiez aussi que le tableau de bord s’ouvre après connexion. Passez à l’étape suivante une fois le test réussi.

### 4. Garder 8123 comme port Wi-Fi définitif

1. **Si Core occupe déjà 8123**, notez son port actuel et déplacez-le vers un port libre, par exemple **8124**, dans **Paramètres → Système → Réseau → Serveur HTTP → Port du serveur**. Avant Core 2026.8, modifiez `server_port` dans le bloc `http:` existant et redémarrez Core. Reconnectez-vous directement sur le LAN (exemples : `https://maison.example:8124` si Core utilise HTTPS ou `http://10.23.45.10:8124` s’il utilise HTTP). Confirmez sous cinq minutes si l’interface le demande. Si **8123 est déjà libre**, gardez le port actuel de Core. Tout réglage manuel du port Core dans Geo Block doit correspondre au port réellement utilisé.
2. Dans **Geo Block → Configuration → Réseau**, remplacez **18123** par **8123** dans le champ **8123/tcp**. Enregistrez et redémarrez Geo Block pour qu’il retrouve Core sur son nouveau port. Ouvrez `https://maison.example:8123` en Wi-Fi et utilisez cette adresse comme **URL interne** dans l’application mobile. L’URL externe et la redirection publique restent celles de l’étape 2.

### 5. Vérifier depuis Internet et lire les journaux

Coupez le Wi-Fi du téléphone et ouvrez `https://maison.example/api/` en données mobiles. Depuis une IP classée en France, le journal doit montrer **l’IP publique de sortie de l’opérateur**, `country=FR` et `decision=allowed`. Depuis un réseau dont le pays est exclu, la même requête doit recevoir **403**. Ces exemples utilisent des IP de documentation et des pays simulés.

```text
geo_block ip=198.51.100.23 country=FR decision=allowed status=401
geo_block ip=203.0.113.18 country=DE decision=blocked status=403
```

- **Seulement des messages de démarrage ?** Vérifiez **Journaliser les connexions**, redémarrez Geo Block et refaites une requête via son nom et son port. Une visite directe sur le port de Core contourne Geo Block, même si vous y consultez son journal. Si l’accès mobile fonctionne sans aucune entrée, vérifiez la destination de la redirection de la box.
- **Quelle IP est affichée ?** Chaque connexion TCP acceptée produit une ligne `client … connected to …`, même si TLS échoue ou si un WebSocket reste ouvert. Chaque requête HTTP terminée produit ensuite une ligne `geo_block ip=…`. Le statut HTTP d’un WebSocket apparaît à sa fermeture. Si l’IP affichée en Wi-Fi est celle de la box, vérifiez la résolution DNS locale : un détour par Internet ou un autre proxy peut masquer l’adresse de l’appareil.
- **403 en Wi-Fi ?** Vérifiez le port utilisé, l’IP source affichée et le préfixe saisi. **400 de Core après passage par le proxy ?** Vérifiez les proxys de confiance à l’étape 2. Si le navigateur signale un certificat invalide, ouvrez le nom DNS couvert par le certificat.
- **Base pays absente au premier démarrage ?** Geo Block télécharge la base DB-IP si nécessaire. Pour un démarrage hors ligne, placez la version **CSV compressée** dans `/share/dbip-country-lite.csv.gz`, puis redémarrez Geo Block. [Télécharger DB-IP Country Lite](https://db-ip.com/db/download/ip-to-country-lite)

**Retour arrière.** Depuis le LAN, connectez-vous directement au port de Core (8124 dans l’exemple). Dans Geo Block, effacez le port hôte du champ **8123/tcp**, videz **Réseaux locaux autorisés** et redémarrez Geo Block pour libérer le port. Si vous aviez déplacé Core, restaurez son port initial et confirmez le changement. Dans Geo Block, remettez **Port de Home Assistant Core** à `0` ou au port restauré et redémarrez l’application. Rétablissez l’URL interne précédente sur le téléphone. Si vous souhaitez aussi revenir à un ancien proxy public, vérifiez son fonctionnement et ses règles, puis redirigez la box vers ce proxy avant d’arrêter Geo Block.

### Variante pour un NGINX externe déjà en service

Si **NGINX Home Assistant SSL proxy** reçoit déjà vos connexions publiques et que vous souhaitez le conserver, choisissez **external** et laissez `allowed_lan_networks: []`. Ce mode génère les règles utilisées par l’autre application. Le port Wi-Fi dédié et le journal des ouvertures TCP décrits ci-dessus demandent le mode **built_in**.

1. Réglez les pays et la journalisation dans Geo Block, enregistrez et démarrez-le. Attendez **Rules ready for NGINX** dans son journal. L’état **Arrêté** est alors normal.
2. Dans l’application NGINX, conservez le nom DuckDNS et les paramètres de certificat. Si Core sert HTTPS, activez `use_ssl_backend`. Si vous n’avez aucune personnalisation NGINX, réglez les champs suivants dans sa configuration.

   ```yaml
   customize:
     active: true
     default: geo_block/server.conf
     servers: geo_block/http.conf
   ```

   Si des fichiers personnalisés sont déjà utilisés, ajoutez `include /share/geo_block/http.conf;` dans le fichier chargé par `customize.servers` et `include /share/geo_block/server.conf;` dans celui chargé par `customize.default`.
3. Redémarrez **NGINX Home Assistant SSL proxy**, testez l’URL publique depuis les données mobiles et consultez le **Journal** de cette application. À chaque modification des pays ou de la journalisation, relancez Geo Block puis redémarrez NGINX. En mode intégré, un redémarrage de Geo Block suffit.

## Set up Geo Block

Geo Block can serve your public Home Assistant HTTPS site using its built-in NGINX proxy. It can also generate rules for an existing NGINX installation. The built-in proxy has an optional second HTTPS port for named local networks. Both ports protect dashboard, app, API, webhook and WebSocket requests. Blocked HTTP requests receive **403** before they reach Home Assistant.

### Generate your country rules

1. Install **Geo Block** from the Home Assistant app store. [Add the repository](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FTheUncas%2Fha-geo-block)
2. In **Geo Block → Configuration**, fill **Allowed countries** to restrict access to those countries, or leave it empty to allow every country outside **Blocked countries**. Enter two-letter codes. Turn on **Log connections** if you want the client IP and country for requests through the proxy, then save.
3. Choose a proxy mode below before starting the app. When either country list or logging is active, Geo Block uses `/share/dbip-country-lite.csv.gz` if present. Otherwise it downloads the monthly DB-IP Country Lite CSV over HTTPS, checks it while building the rules, and saves it at that path for offline use.

For example, `allowed_countries: ["FR"]` permits only IPs mapped to France. An IP without a country match receives **403**. A country on both lists is always blocked. Clearing the allowed list restores block-list-only filtering; clearing both lists permits everyone. When first applying an allowed list, keep a direct LAN session available since a private IP seen by the proxy can be unlocated.

For an offline first start, download the compressed **CSV** edition on another computer and copy it to Home Assistant’s shared folder as `dbip-country-lite.csv.gz`. The country ranges come from DB-IP under CC BY 4.0. [Download the CSV](https://db-ip.com/db/download/ip-to-country-lite) · [IP Geolocation by DB-IP](https://db-ip.com) · [License](https://creativecommons.org/licenses/by/4.0/)

If you previously installed the manual integration, copy its database to the shared folder and transfer its countries into the app before starting it. Remove the `geo_block:` entry from Core’s `configuration.yaml` and restart Core so the app owns the rules. You can keep the existing NGINX includes.

### Use the built-in proxy

Keep DuckDNS running for your hostname and certificate renewals. Keep a direct LAN session open during setup so you can make changes even if the allowlist denies your test connection.

1. In **Geo Block → Configuration**, set **Proxy mode** to **built_in** and **Public hostname** to the name on your certificate, such as `ha-example.duckdns.org`. Enter the hostname without a scheme, port or path. The default certificate and key filenames are `fullchain.pem` and `privkey.pem` inside the Home Assistant SSL folder. Leave **Home Assistant Core port** at **0** to detect both the Core port and whether it uses HTTPS. If Core uses HTTPS, it must present a certificate valid for the public hostname, with a publicly trusted chain.
2. In the app's **Configuration → Network** section, show disabled ports if the list is empty, then assign a free host port to **443/tcp**. For example, enter **8443** to run alongside another proxy while you test. Save. The port is initially blank so installing or updating the app leaves existing listeners available.
3. In **Settings → System → Network → HTTP server → Reverse proxy**, turn on **Trust X-Forwarded-For** and add the proxy's address under **Trusted proxies**. The standard Home Assistant OS app network is `172.30.33.0/24`. Save, then confirm the change after Core restarts. Before Core 2026.8, add `use_x_forwarded_for: true` and `trusted_proxies: [172.30.33.0/24]` inside your existing `http:` block, check the configuration and restart Core. [Home Assistant HTTP settings](https://www.home-assistant.io/integrations/http/#reverse-proxies)
4. Start Geo Block, check its **Log** for successful startup and enable **Start on boot**. Update the router's existing public HTTPS forward to the Home Assistant host on the port assigned in step 2. Keep your usual external port. Make sure public IPv4 and IPv6 traffic use this proxy and close any separate public route to Core. An independent tunnel or direct Core connection bypasses the rules.
5. With phone Wi-Fi off, open the usual public URL from an allowed country. Sign in and open a dashboard. From an unlisted country, the same URL and `/api/` should return **403**. With logging enabled, compare both decisions in **Geo Block → Log**.

This mode is designed for a router forwarding directly to Geo Block. It uses the connecting IP for both filtering and logging. If another proxy, CDN or tunnel receives traffic first, use the external mode on the proxy that can identify the visitor. Home Assistant services using separate network ports, such as WebRTC media, continue to use their own network paths.

After saving country or logging changes, restart **Geo Block** to apply them. The built-in proxy automatically reloads renewed certificate files. To roll back a migration, use your LAN session to restore the previous router destination and stop the built-in proxy.

### Keep LAN clients on port 8123

The public listener (`443/tcp`) always applies the country rules. The separate LAN listener (`8123/tcp`) accepts only the source networks in **Allowed LAN networks** and forwards those clients to the usual Home Assistant login. Private IPs can use this listener even when the public allowlist contains a single country. An empty LAN list disables the listener.

1. In **Geo Block → Configuration**, use **built_in**, turn on **Log connections** and enter your LAN's actual network and prefix. As an example, `allowed_lan_networks: ["10.23.45.0/24"]` allows that one private subnet. To start with a single device, use its private IPv4 address followed by `/32`. IPv6 unique-local prefixes and individual ULA addresses with `/128` are also supported. Leave your public country rules in place.
2. In your LAN DNS, point the hostname on your certificate to the Home Assistant machine's LAN address. Local devices should use that hostname so HTTPS validates and Geo Block sees each device's IP directly. Use a local AAAA record only if it also leads to the proxy and the device uses an allowed IPv6 source. Hairpin NAT, a relay or another proxy may replace the device's IP with its own.
3. Keep Core on its current port for the first test. In **Geo Block → Configuration → Network**, show disabled ports and map **8123/tcp** to a free temporary host port, for example **18123**. Save and restart Geo Block. From Wi-Fi, open `https://YOUR-HOSTNAME:18123/api/` without a token. A **401** and a matching `listener=lan` log entry with your device's IP confirm that the request passed the LAN filter and reached Core.
4. If Core is using host port **8123**, move **Core** to a different free port such as **8124** under **Settings → System → Network → HTTP server → Server port**. On Core versions before 2026.8, change `server_port` under the existing `http:` settings and restart Core. Reconnect directly on the new Core port from your LAN and confirm the network change when prompted. In Geo Block, leave **Home Assistant Core port** at **0** for discovery, or update a manual override to the new port. Keep Core's proxy trust configured as described above. [Home Assistant HTTP server settings](https://www.home-assistant.io/integrations/http/#http-server-settings)
5. Set the Geo Block **8123/tcp** host mapping to **8123**, save and restart Geo Block. Set the browser or Companion app's internal URL to `https://YOUR-HOSTNAME:8123`. In your router, keep the external HTTPS forward aimed at the host port assigned to **443/tcp**. Keep the LAN listener and Core's new port private for both IPv4 and IPv6.

Verify once on Wi-Fi and once on mobile data. The LAN request should log the device's private IP and `listener=lan`; the public request should log the mobile exit IP and its country. To undo the LAN port move, reconnect to Core on its new port, clear the Geo Block LAN port mapping and restart Geo Block before moving Core back to 8123.

### Activate at your DuckDNS proxy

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

### See who connected

After enabling **Log connections**, restart **Geo Block** in built-in mode, or run Geo Block and restart your proxy in external mode. In **Geo Block → Log**, the built-in proxy reports the peer IP and port as soon as it accepts each TCP connection on either listener, even if TLS fails, no HTTP request follows, or a WebSocket stays open. Look for `client … connected to …`. These are TCP connections accepted by Geo Block; incomplete TCP handshakes and direct connections to Core are outside its view.

For each completed HTTP request look for `geo_block ip=`. The public listener records the country and decision. The LAN listener adds `listener=lan` and uses `country=local` when the address matches the configured LAN networks. HTTP/2 can carry several requests on one TCP connection. A WebSocket's HTTP status appears when it closes. In external mode, the generated rules supply the HTTP request entries in your external proxy's log.

```text
2026-11-27T12:00:00+00:00 geo_block ip=192.0.2.7 country=FR decision=allowed status=200
```

The example uses a sample IP. `country` is the two-letter DB-IP code. `ZZ` means DB-IP marked the range as unlocated, and `unknown` means no range matched. The log uses the same client address as the block rule. `decision` records what Geo Block did. An allowed request can still receive a 403 from Home Assistant.

Logging is off by default. Enabling it loads country ranges for all IPv4 and IPv6 clients. In a test with the November 2026 database, the proxy used about 200 MiB with logging on. The entries go to the proxy’s standard output and follow its log retention. If you customized NGINX, make sure your protected server and locations inherit the HTTP-level access logs. A more specific `access_log` directive overrides them.

### Update or remove

The app reuses the saved database. To pick up a newer monthly edition, rename the saved gzip as a backup and restart Geo Block to download a fresh copy, or replace the gzip yourself. In external mode, restart the external NGINX after Geo Block reports success.

To disable filtering, clear both country lists and apply them the same way. Before uninstalling a built-in proxy, switch your public traffic to its intended destination. For external NGINX, remove the Geo Block includes and restart the proxy before deleting the generated files.
