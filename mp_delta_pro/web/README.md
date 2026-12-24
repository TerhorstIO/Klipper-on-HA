# Weboberfläche und API

Der Ordner enthält die Startdateien, Konfigurationen und Anpassungen für den lokalen Container. Der Build lädt folgende Projekte separat, prüft die Archive und behält die Versionsbindung in `build.sh`.

| Komponente | Stand | Verwendung |
|---|---|---|
| [Mainsail](https://github.com/mainsail-crew/mainsail/releases/tag/v2.20.0) | 2.20.0 | Deutsches Frontend aus dem offiziellen Release-Archiv |
| [Moonraker](https://github.com/Arksine/moonraker/tree/37f11fc3ac60741b4a0a01d73301402a10b91c5e) | 37f11fc3ac60 | API auf `127.0.0.1:7125`, lokaler Klipper-Socket |
| [nginx](https://packages.debian.org/bookworm/nginx) | Debian 12 | Proxy für HTTP, große Druckdateien und WebSockets |

Die Projekte Mainsail und Moonraker stehen unter der GPLv3. Die Änderungen an der Oberfläche sind in `ingress.py` nachvollziehbar. Der Build bricht bei unpassender Archiv-Prüfsumme oder geänderten Schlüsselstellen des JS-Bundles ab. `moonraker.lock` enthält die für Python 3.11 auf Linux x86-64 ausgewählten Python-Pakete und deren SHA-256-Prüfsummen.

## Laufzeit

- [Home Assistant Ingress](https://contributors.home-assistant.io/apps/guides/ingress/) leitet Verbindungen von `172.30.32.2` auf Port 8099 weiter. Keine Portfreigabe zum lokalen Netzwerk hinzufügen. Die Anmeldung und Zugriffsprüfung übernimmt Home Assistant. Die Klipper-Steuerung sollte Administratoren vorbehalten bleiben.
- Mainsail nutzt relative URLs, Hash-Navigation und den jeweiligen Sitzungspfad für WebSocket und API. Die App registriert keinen Service Worker im Home-Assistant-Ursprung.
- Im Testmodus lädt Moonraker das schreibgeschützte Profil aus dem Image. Die Bearbeitung des Konfigurationsordners über Moonraker ist gesperrt. Die Schreibfreigabe für G-Code-Dateien bleibt erhalten.
- Im Druckmodus wird `/config/moonraker.conf` bei Bedarf einmal angelegt. Beim Update bleibt eine vorhandene Konfiguration erhalten. Die Standarddatei begrenzt Uploads auf 256 MiB und deaktiviert automatisches Laden und Weiterdrucken der Warteschlange.
- Die Oberfläche kommuniziert direkt mit dem im Container laufenden Moonraker. Die gemeldeten Systemdaten beziehen sich auf dessen Umgebung. Systemdienste und Neustarts des HA-Servers werden über Home Assistant verwaltet.

## Prüfung nach einem Update

Am leeren, kalten Drucker den Testmodus verwenden. Mainsail über die App öffnen und den Verbindungsstatus kontrollieren. In den Browser-Entwicklertools sollten alle Ressourcen und der WebSocket unter dem jeweiligen Ingress-Pfad geladen werden. Die URL enthält eine Sitzungskennung und gehört nicht in Support-Anfragen. Eine Seite wie die Konsole öffnen und neu laden. Dann den Upload einer Testdatei ohne Druckstart prüfen. Die Anzeige mit dem Druckerstatus vergleichen und auf nicht mehr antwortende Komponenten achten.
