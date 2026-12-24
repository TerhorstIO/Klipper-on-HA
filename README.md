# Klipper on HA

Eine Home-Assistant-App für den **Monoprice MP Delta Pro**. Klipper und Moonraker laufen auf dem HAOS-Rechner. Mainsail öffnet sich direkt in Home Assistant. Optional zeigt KlipperScreen die Bedienoberfläche auf dem originalen Touchdisplay an.

**Aktuell unterstützt die App genau den unten beschriebenen Umbau.** Auch bei einem baugleichen Drucker können Firmware, Verdrahtung und Kalibrierung abweichen. Die App startet bei einer Neuinstallation im Diagnosemodus.

## Installation

[![Repository in Home Assistant hinzufügen](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FTerhorstIO%2FKlipper-on-HA)

1. Öffne den Link und bestätige das Repository. Alternativ trägst du im App-Store unter **⋮ → Repositories** die Adresse `https://github.com/TerhorstIO/Klipper-on-HA` ein.
2. Suche im App-Store nach **Klipper on HA** und wähle **Installieren**. Home Assistant baut das Image auf deinem Rechner. Dafür braucht der erste Build eine Internetverbindung und einige Minuten Zeit.
3. Lass die Optionen zunächst bei `mode: diagnose`, `usb_port: "off"` und `screen: false`. Starte die App und öffne die Weboberfläche. In der Diagnose werden nur die Geräteinformationen gelesen.
4. Folge der [Anleitung zur Inbetriebnahme](mp_delta_pro/DOCS.md) für die Zuordnung des Adapters, den kalten Verbindungstest und die Prüfung des Druckprofils. Lass die App während eines Drucks laufen und verschiebe Updates auf den kalten Leerlauf.

## Kompatibilität

| Bereich | Geprüfter Aufbau |
|---|---|
| Host | Home Assistant OS auf Intel oder AMD (`amd64`) |
| Drucker | Monoprice MP Delta Pro, Lerdge-X V1.0.4, 0,4-mm-Messingdüse |
| Firmware | Bereits vorhandener Klipper-Build „TFT-Tempo“ mit passendem MCU-Protokoll |
| USB-UART | CH340, Kennung `1a86:7523`, Revision `0264`, 3,3-V-Signalpegel, 1.500.000 Baud |
| Anschluss | Feste USB-Buchse `1-2` am Controller `0000:00:15.0`. Der Pfad ist Teil der Freigabe. |
| Display | Originales ST7796 mit Touch, optional |

Die App flasht keine Firmware. Bei jeder Verbindung wird die komplette Protokollbeschreibung der Platine einschließlich der Build-Kennung geprüft. Das Repository enthält eine anonymisierte Protokolldatei für Offline-Tests und die Erkennung des Startsignals. Die Live-Verbindung erfordert den exakten ursprünglichen Firmwarestand. Details stehen im [Klipper-Backend](mp_delta_pro/klipper/README.md).

Das mitgelieferte Druckprofil enthält die Geometrie, Temperaturregelung, Höhenprofile und Touchkalibrierung eines einzelnen Geräts. Prüfe diese Werte vor dem Betrieb. Für andere Rechner oder Druckermodelle müssen Portprüfung, Firmwareabgleich, Profil und Tests gemeinsam angepasst werden.

## Druckstatus im Dashboard

Optional kannst du den internen Mosquitto-Broker und die MQTT-Integration mit Geräteerkennung verwenden. Schalte im Druckprofil `mqtt_status` ein. Die App meldet 13 Sensoren an, unter anderem für Temperaturen, Fortschritt, Druckdatei und geschätzte Restzeit. Alle MQTT-Nachrichten dienen der Anzeige.

Für ein eigenes Dashboard kannst du [Dashboard.json](Dashboard.json) in den Rohkonfigurationseditor eines **neuen, leeren Dashboards** kopieren. JSON ist gültiges YAML. Ersetze `APP_SLUG` durch den Namen hinter `/app/` in der Adresse der installierten App, bei lokaler Installation also `local_mp_delta_pro`. Falls Home Assistant bereits gleichnamige Sensoren hat, gleiche die Entitäts-IDs mit deinem Gerät ab.

## Von einer lokalen Installation wechseln

Home Assistant verwaltet die lokale App und die Version aus dem Repository als getrennte Installationen. Sichere vor dem Wechsel die Konfiguration und Druckdaten. Stoppe die lokale Instanz am kalten, ruhenden Drucker und deaktiviere ihren Autostart. Stelle sicher, dass immer nur ein Host auf die Druckerplatine zugreift. Überprüfe die neue Installation zuerst im Diagnosemodus.

## Quellcode und Lizenzen

Die Lizenzhinweise der jeweiligen Komponenten gelten weiter. Die enthaltenen Klipper- und Lerdge-TFT-Anpassungen unterliegen der [GNU GPL v3](mp_delta_pro/klipper/COPYING), bei entsprechendem SPDX-Vermerk auch späteren Versionen. Das Repository enthält die Anpassungen als Quellcode und Patches. Der Build lädt die festgelegten Upstream-Versionen separat herunter und prüft die Archive.

- [Klipper, Lerdge-TFT und Druckprofile](mp_delta_pro/klipper/README.md)
- [Moonraker, Mainsail und nginx](mp_delta_pro/web/README.md)
- [KlipperScreen und Displayübertragung](mp_delta_pro/screen/README.md)
- [Änderungsprotokoll](mp_delta_pro/CHANGELOG.md)
