# Klipper on HA

Eine Home-Assistant-App für den **Monoprice MP Delta Pro**. Klipper und Moonraker laufen auf dem HAOS-Rechner. Mainsail öffnet sich direkt in Home Assistant. Optional zeigt KlipperScreen die Bedienoberfläche auf dem originalen Touchdisplay an.

**Aktuell unterstützt die App genau den unten beschriebenen Umbau.** Auch bei einem baugleichen Drucker können Firmware, Verdrahtung und Kalibrierung abweichen. Die App startet bei einer Neuinstallation im Diagnosemodus.

## Installation

Die [Versionshinweise](mp_delta_pro/CHANGELOG.md) beschreiben die Änderungen der einzelnen App-Versionen.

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

Die Zeile **Schicht** zeigt die aktuelle Schicht und die Gesamtzahl an. Fehlen diese Angaben in Klipper, wertet die App die Schichtmarkierungen in der Druckdatei aus. Die [Dokumentation](mp_delta_pro/DOCS.md) beschreibt die unterstützten Markierungen und die lokalen Korrekturen der ersten Schicht.

Für ein eigenes Dashboard kannst du [Dashboard.json](Dashboard.json) in den Rohkonfigurationseditor eines **neuen, leeren Dashboards** kopieren. JSON ist gültiges YAML. Ersetze `APP_SLUG` durch den Namen hinter `/app/` in der Adresse der installierten App, bei lokaler Installation also `local_mp_delta_pro`. Falls Home Assistant bereits gleichnamige Sensoren hat, gleiche die Entitäts-IDs mit deinem Gerät ab.

### Optionaler Druckstart für Administratoren

[Dashboard.json](Dashboard.json) bleibt eine reine Anzeige. Für die Dateiauswahl und einen manuellen Druckstart gibt es [Dashboard-Druckstart.json](Dashboard-Druckstart.json). Beide zeigen bei ausgeschalteten Heizungen `-` als Sollwert. Die Startkarte benötigt eine aktuelle HAOS-Version mit App-Ingress und ein angemeldetes Administratorkonto.

1. Kopiere [klipper-on-ha-files.js](klipper-on-ha-files.js) in den Ordner `www` der Home-Assistant-Konfiguration. Der Ordner muss beim Start von Home Assistant vorhanden sein.
2. Füge unter **Einstellungen → Dashboards → Ressourcen** die URL `/local/klipper-on-ha-files.js?v=71b000e9942b` als JavaScript-Modul hinzu. Bei einem Kartenupdate ersetze die Datei und aktualisiere die vorhandene URL. Lade die Seite komplett neu.
3. Ersetze in der zweiten Vorlage beide Vorkommen von `APP_SLUG` durch den Slug der installierten App. Kopiere die Vorlage in die Rohkonfiguration eines neuen Dashboards. Verwende keine persönlichen Zugangsdaten oder temporären Ingress-URLs.
4. Lade in Mainsail ausschließlich selbst geprüfte, für deine Konfiguration geslicte G-Code-Dateien hoch. Die Karte liest die Dateiliste in der offenen Ansicht alle 15 Sekunden. STL- und 3MF-Modelle müssen zuerst geslicet werden.
5. Prüfe am Gerät den Aufbau einschließlich abgenommenem Messsensor, das freie Druckbett und den Fahrweg. Wähle eine Datei, bestätige die Aufsicht und tippe auf **Druck starten**. Die Auswahl läuft nach 60 Sekunden ab. Es gibt keine Warteschlange und keinen automatischen Wiederholungsversuch.

Die Karte verwendet den von Home Assistant für den angemeldeten Benutzer bereitgestellten App-Zugang und die [Druckauftrags-API von Moonraker](https://moonraker.readthedocs.io/en/latest/external_api/printer/#start-a-print-job). MQTT übermittelt weiterhin ausschließlich Statusdaten. Die Karte prüft vor dem Start unter anderem den Dateinamen, Änderungszeit, Größe, Leerlauf, Temperaturdaten und Freigabe des Messmodus. Sie prüft weder den Inhalt der Datei noch die physische Montage. Ältere Dateien können eine manuell vorbereitete Startposition benötigen.

Die Karte lässt einen Start bei Restwärme und während des Vorheizens zu. Ob ein Warmstart möglich ist und wann eine Referenzfahrt nötig ist, hängt vom jeweiligen Startmakro und der Druckdatei ab. Ein App-Update ersetzt die separat installierte Karte nicht.

## Von einer lokalen Installation wechseln

Home Assistant verwaltet die lokale App und die Version aus dem Repository als getrennte Installationen. Sichere vor dem Wechsel die Konfiguration und Druckdaten. Stoppe die lokale Instanz am kalten, ruhenden Drucker und deaktiviere ihren Autostart. Stelle sicher, dass immer nur ein Host auf die Druckerplatine zugreift. Überprüfe die neue Installation zuerst im Diagnosemodus.

## Quellcode und Lizenzen

Die Lizenzhinweise der jeweiligen Komponenten gelten weiter. Die enthaltenen Klipper- und Lerdge-TFT-Anpassungen unterliegen der [GNU GPL v3](mp_delta_pro/klipper/COPYING), bei entsprechendem SPDX-Vermerk auch späteren Versionen. Das Repository enthält die Anpassungen als Quellcode und Patches. Der Build lädt die festgelegten Upstream-Versionen separat herunter und prüft die Archive.

- [Klipper, Lerdge-TFT und Druckprofile](mp_delta_pro/klipper/README.md)
- [Moonraker, Mainsail und nginx](mp_delta_pro/web/README.md)
- [KlipperScreen und Displayübertragung](mp_delta_pro/screen/README.md)
- [Änderungsprotokoll](mp_delta_pro/CHANGELOG.md)
