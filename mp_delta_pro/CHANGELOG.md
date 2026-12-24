# Änderungen

## 0.1.5

KlipperScreen und die übrigen App-Dienste übernehmen die Zeitzone von Home Assistant mit Sommer- und Winterzeit. Fehlt eine gültige Zone, verwendet die App UTC.

Bei aktivem KlipperScreen fragt die App das Lerdge-X-Touchdisplay im Leerlauf alle 20 statt 50 ms ab und prüft das Bild nach einem Tipp früher. Bei Druck und Pause bleibt die bisherige Abfragerate erhalten. Ein Tipp auf das dunkle Display weckt es weiterhin nur auf.

## 0.1.4

Die App liest die Option für MQTT zusammen mit den anderen Optionen beim Start. Der eingeschränkte Benutzer braucht keinen Zugriff auf die Supervisor-Datei `options.json`.

## 0.1.3

Die App heißt jetzt **Klipper on HA**. Bestehende Installationen behalten ihren internen Namen. Das optionale Feld `mqtt_status` aktiviert 13 Sensoren über MQTT Discovery. Der Druckbetrieb bleibt unabhängig vom MQTT-Dienst. Es gibt keine MQTT-Fernsteuerung. Das unterstützte Druckermodell bleibt der MP Delta Pro mit der dokumentierten Lerdge-X-Konfiguration.

## 0.1.2

Klipper wartet jetzt auch dann auf das Startsignal der Platine, wenn sie beim ersten Start der App lange ausgeschaltet bleibt. Nach einem Verbindungsverlust im kalten Leerlauf darf nur Klippy neu verbinden. Eine weitere Abschaltanforderung, ein MCU-Fehler, eine veränderte Konfiguration oder ein gewechselter USB-Adapter sperrt den Versuch. Bei einer abweichenden MCU-Konfiguration ist eine manuelle Prüfung erforderlich.

Die Spiegelung wartet auf die Initialisierung des Displays. Nach einem Abbruch meldet sie Touch neu an und überträgt das vollständige Bild. Bei einem Ausfall von KlipperScreen, Mainsail oder Moonraker startet die App nur den betroffenen Dienst mit zunehmenden Wartezeiten neu. Die bisherigen Temperaturgrenzen und Druckprofile sind unverändert.

## 0.1.1

Moonraker kann im Testmodus seine letzte funktionierende Konfiguration sichern. Unter `/opt/mp` ist dafür nur die einzelne Datei `.moonraker-test.conf.bkp` für den App-Benutzer beschreibbar. Das Programmverzeichnis und die Vorlage bleiben schreibgeschützt. Druckprofil, Höhenprofile und Touchkalibrierung bleiben unverändert.

## 0.1.0

Erste lokale Version für Home Assistant OS auf `amd64`. Die Prüfung am realen Drucker steht aus.

- Manueller Start in der USB-Diagnose. Die App prüft den Portcode des Druckeradapters an `1-2` mit Revision `0264`, auch wenn sich die `ttyUSB`-Nummer ändert. Buchse `1-4` bleibt Zigbee vorbehalten.
- Getrennte Profile für den Verbindungstest und den Druckbetrieb mit dem vorhandenen Lerdge-X. Klipper vergleicht das MCU-Protokoll vor der Konfiguration.
- Mainsail und Moonraker über Home Assistant Ingress. Optional zeigt das Originaldisplay KlipperScreen an.
- Gespeicherte Druckerkonfiguration und G-Code-Dateien sind Teil der App-Sicherung.
