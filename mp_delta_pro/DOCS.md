# MP Delta Pro in Betrieb nehmen

Diese Anleitung gilt für den umgebauten Monoprice MP Delta Pro mit Lerdge-X V1.0.4 und bereits installierter Klipper-Firmware „TFT-Tempo“. **Nichts flashen.** Bewahre die funktionierende Pi-Speicherkarte und eine Sicherung der Pi-Konfiguration auf.

## 1. Mit der Diagnose beginnen

Falls die App noch fehlt, kopiere den Ordner `mp_delta_pro` vollständig in den Ordner für lokale Apps. Die Datei muss unter `/addons/mp_delta_pro/config.yaml` oder bei [neueren Freigaben](https://contributors.home-assistant.io/apps/first-app/) unter `/local_apps/mp_delta_pro/config.yaml` liegen. Öffne **Einstellungen → Apps → App installieren → ⋮ → Nach Updates suchen** und installiere **Lokale Apps → MP Delta Pro** auf dem HAOS-Rechner (`amd64`).

Stecke den USB-UART-Adapter ohne Verbindung zur Druckerplatine am Rechner ein. Starte die App manuell mit diesen Einstellungen und öffne die Weboberfläche in Home Assistant. Für den Zugriff über Ingress brauchst du keine Portfreigabe.

```yaml
mode: diagnose
usb_port: "off"
screen: false
```

| Betriebsart | Was die App macht |
| --- | --- |
| `diagnose` | Liest USB-Gerätedaten. Alle seriellen Anschlüsse bleiben geschlossen. |
| `test` | Klipper kommuniziert mit der Platine. Motoren, Heizungen, virtuelle SD-Karte und Display sind im Testprofil deaktiviert. |
| `druck` | Aktiviert das vollständige Druckprofil. Befehle in Mainsail und am Display können heizen und den Drucker bewegen. |

## 2. Den richtigen USB-Anschluss bestätigen

Beim Neustart können `ttyUSB0` und `ttyUSB1` ihre Rollen tauschen. Beide CH340-Adapter können auch dieselbe `by-id`-Adresse haben. Die App prüft deshalb den physischen USB-Pfad, die Chipkennung und die Revision.

| Gerät | USB-Buchse am HAOS-Rechner | Revision |
| --- | --- | --- |
| Druckeradapter | `1-2` | `0264` |
| Zigbee, angeschlossen lassen | `1-4` | `a233` |

1. Ziehe nur den Druckeradapter ab und wähle **Ansicht aktualisieren**. Nur der Eintrag für `1-2` darf verschwinden. Zigbee an `1-4` muss sichtbar bleiben.
2. Stecke den Adapter in dieselbe Buchse und aktualisiere erneut. Vergleiche den angezeigten **Portcode** mit `0000:00:15.0/1-2/1a86:7523/0264`. Nur diese Kombination ist freigegeben.
3. Übernimm den Portcode aus der Diagnose erst nach eindeutigem Vergleich in **Konfiguration → Bestätigter Druckeranschluss** (`usb_port`). Verwende keinen Gerätenamen und keinen `by-id`-Pfad. Speichere und stoppe die App.

Bei einer Abweichung bleib bei `diagnose` und `"off"`. Lass die Zigbee-Konfiguration unverändert. Wiederhole den Vergleich nach einem Wechsel von Adapter, Hub oder Buchse.

## 3. Vom Pi auf USB wechseln

**Nur ein Host darf mit dem UART verbunden sein.** Warte, bis der Druck beendet und der Drucker kalt ist. Fahre den Pi herunter, trenne Pi und Drucker von der Stromversorgung und ziehe den USB-Adapter am Rechner ab. Fotografiere die bisherige Belegung und trenne dann alle drei Pi-Leitungen von der Platine.

Verwende einen Adapter mit nachgewiesenem **3,3-V-Signalpegel** an TX und RX für 1.500.000 Baud. Eine mit „3V3“ beschriftete Versorgungsklemme allein belegt den Signalpegel nicht. Orientiere dich an der bisherigen [Pi-UART-Belegung](https://www.raspberrypi.com/documentation/computers/configuration.html#configure-uarts).

| Adapter | Bisherige Verbindung am Drucker |
| --- | --- |
| TX | RX-Eingang der Platine, bisher mit Pi-TX verbunden |
| RX | TX-Ausgang der Platine, bisher mit Pi-RX verbunden |
| GND | Gemeinsame Masse, bisher mit Pi-GND verbunden |

Lass VCC, 5 V und 3,3 V frei. Entferne vor dem Anschluss eine eventuell vorhandene Testschleife zwischen TX und RX. Bei unklarer Pinbelegung oder unbekanntem Pegel die Platine getrennt lassen.

## 4. Verbindung mit `test` prüfen

Stecke den Adapter wieder in die bestätigte Buchse, schalte den kalten Drucker ein und wähle **Betriebsart → test**. Lass `screen` ausgeschaltet. Speichere und starte die App. Öffne Mainsail und prüfe in der Konsole mit `STATUS`, ob Klipper `ready` meldet. Hinweise auf fehlende Druckfunktionen sind im Testprofil möglich.

- **Die Diagnose erscheint erneut.** Lies die Meldung über der Portliste. Prüfe Portcode und Zuordnung. `"off"` sperrt die Verbindung.
- **Keine Verbindung oder falsche Firmware.** Stoppe die App. Prüfe die Verkabelung nur stromlos. Bei `Unexpected MCU firmware` passt die Protokollbeschreibung der Platine nicht zur App. Bleib beim bisherigen Pi, bis der Versionsstand geklärt ist.

## 5. Druckprofil und Display prüfen

Erst nach erfolgreichem Test im kalten Leerlauf die App stoppen, `druck` wählen, speichern und starten. Das Profil enthält gerätespezifische Kalibrierwerte für eine 0,4-mm-Düse. Der Start löst keinen Druck aus.

1. Kontrolliere die Temperaturen von Bett und Düse. Bei kaltem Drucker sollten beide nahe der Raumtemperatur liegen und die Sollwerte bei 0 °C stehen. Bei unerwartetem Heizen sofort die Stromversorgung des Druckers trennen.
2. Prüfe vor der ersten Bewegung mit `QUERY_ENDSTOPS` die drei Endschalter. Folge den [Klipper-Prüfschritten](https://www.klipper3d.org/Config_checks.html). Überprüfe vor dem ersten beaufsichtigten Druck den Düsenabstand und das verwendete Höhenprofil.
3. Bei `screen: false` bleibt das einfache Klipper-Menü aktiv. Für KlipperScreen auf dem Originaldisplay aktiviere `screen` im kalten Leerlauf und starte die App neu. Prüfe die Touchposition zuerst durch Wechseln einer Menüseite.

Während eines Drucks weder die App noch den HAOS-Rechner neu starten oder aktualisieren. Fällt die Oberfläche aus, kann der Druck weiterlaufen. Prüfe den Drucker vor Ort.

## Automatisches Wiederverbinden

Aktiviere nach der Inbetriebnahme in der App **Beim Start ausführen**, wenn die App mit HAOS starten soll. Der CH340 muss dabei eingesteckt bleiben. Wenn nur der Drucker ausgeschaltet ist, versucht Klipper zuerst rund 90 Sekunden lang, die Platine zu erreichen. Anschließend wartet die App passiv auf ein gültiges Starttelegramm. Die Oberfläche kann in dieser Zeit „Unable to connect“ anzeigen. Das Einschalten des Druckers löst die erneute Anmeldung aus.

Vor dem normalen Ausschalten müssen die Heizungen aus, Bett und Düse unter 40 °C und die Motoren aus sein. Nach 30 Sekunden bestätigtem kalten Leerlauf zeigt `mp_kaltstart.cold_idle` die Freigabe zur bisherigen Wiederverbindung an.

Wurde die Versorgung früher unterbrochen, kann die App nach einem Abbruch, nach Druckende oder im Leerlauf auch während des Abkühlens wieder verbinden. Dazu müssen vor der Trennung beide Heizungen aus gewesen sein und die Platine muss frisch gestartet sein. Eine bereits konfigurierte Platine wird in diesem Fall abgewiesen. Die App prüft USB-Zuordnung, Firmware und Konfiguration. Sie lädt nur die Host-Verbindung neu. Sie setzt keine Firmware zurück und startet weder Druck noch Referenzfahrt. Die Referenzpositionen müssen neu bestimmt werden.

Bei einem aktiven oder pausierten Auftrag, Not-Aus, Sensorfehlern oder geänderter USB-Zuordnung bleibt eine manuelle Prüfung nötig. Ist die Platine beim Verbinden bereits gesperrt, wartet die App auf ein neues Startsignal. Kläre zuerst die Ursache. Bei neu eingestecktem USB-Adapter prüfe zuerst Buchse und Revision und starte erst dann die App im kalten Leerlauf neu. KlipperScreen wartet auf die Bereitschaft des TFT. Ein neu gestarteter Anzeigedienst fordert ein Vollbild an und meldet Touch erneut an.

Bei einer Differenz über 0,5 mm zwischen Stopp- und Schaltposition an einem Turm bricht G28 vor der weiteren Bewegung ab. Die Motoren können dabei freigegeben werden und der Kopf kann absinken. Keine Wiederholung ohne vorherige Prüfung der Mechanik und der Schalter.

## Druckdaten in Home Assistant

1. Richte in Home Assistant den Mosquitto-Broker und die MQTT-Integration mit aktivierter Geräteerkennung ein. Die App verwendet den internen MQTT-Dienst des Supervisors. Sie benötigt keinen Zugriff auf die Home-Assistant-API.
2. Aktiviere im Druckprofil `mqtt_status: true` und starte die App im kalten Leerlauf. Bei einer frischen Installation ist die Übertragung ausgeschaltet. Ohne MQTT läuft Klipper unabhängig weiter.
3. Unter **Einstellungen → Geräte & Dienste → MQTT** erscheint das Gerät **MP Delta Pro**. Du kannst die Sensoren über **Zum Dashboard hinzufügen** selbst anordnen.

Die App sendet alle fünf Sekunden Status, Dateiname ohne Verzeichnis, Fortschritt, geschätzte Restzeit, Druckzeit, Temperaturen samt Sollwerten, Schicht, Schichtanzahl, Z-Position und Filamentverbrauch. Zugriffsberechtigte MQTT-Clients können diese Werte unter `klipper_on_ha/mp_delta_pro/` lesen. Home Assistant kann sie im Verlauf speichern. Der MQTT-Client abonniert keine Befehle. Die Messdaten werden ohne Retain versendet. Gerätebeschreibung und Verbindungsstatus bleiben auf dem Broker gespeichert.

Die Restzeit schätzt die App nach einer Minute und mindestens zwei Prozent Fortschritt aus der bisherigen Druckzeit und dem gelesenen Dateianteil. Die Schichtanzeige übernimmt die Angaben von Klipper. Fehlen sie, ermittelt die App die Schicht aus der aktuellen Leseposition und den Markierungen der Druckdatei. Dadurch zählen auch separate Stützschichten. Die Anzeige kann der Düse um die bereits eingelesenen Bewegungen voraus sein. Die App erkennt LAYER_CHANGE, CHANGE_LAYER und nummerierte LAYER-Kommentare in lokalen Dateien bis 256 MiB mit höchstens 100.000 Schichten. Bei unbekannten Werten erscheint ein Strich. Ohne Referenzfahrt bleibt Z unbekannt. Die Sensoren ersetzen die Aufsicht am Drucker nicht.

## Sicherung und Rückkehr zum Pi

Erstelle vor Änderungen unter **Einstellungen → System → Backups** ein [Backup mit der App](https://contributors.home-assistant.io/apps/how-apps-work/#backups) und bewahre es zusammen mit einer Kopie des Installationsordners außerhalb des HAOS-Rechners auf.

Die App legt beim ersten Start in `druck` fehlende Dateien wie `printer.cfg`, `lerdge_tft.cfg` und `moonraker.conf` im eigenen `/config` an. Druckdateien liegen im Container unter `/data/printer_data/gcodes`. Vorhandene Konfigurationen bleiben bei Updates erhalten.

Für den Rückwechsel den Druck beenden und den Drucker abkühlen lassen. Stoppe die App, setze `mode` auf `diagnose` und `usb_port` auf `"off"`. Lass den Autostart aus. Schalte den Drucker aus, trenne die Stromversorgung und entferne den USB-Adapter vollständig. Schließe erst dann den stromlosen Pi nach dem Foto wieder an. Starte Drucker und Pi wie bisher und kontrolliere den Klipper-Status. Auf der Platine ist keine Änderung nötig.

## Lokale Korrekturen der ersten Schicht

Die optionale Datei `mp_first_layer.json` im Konfigurationsordner der App gehört zu genau einer Glasplatte und Messung. Ohne sie wird kein zusätzlicher Filter geladen. Die Datei enthält den Profilnamen, die Prüfsumme der gerundeten Messpunkte und getrennte Bereiche. Vier aufsteigende Grenzen pro Achse geben Anfang, volle Wirkung, Ende der vollen Wirkung und Auslauf in Millimetern an. Der Z-Wert je Bereich ist auf ±0,030 mm begrenzt. Positive Werte heben die Düse an. Korrekturen sind nur in Druckdateien mit dem vorgesehenen Profil aktiv. Neue Messwerte deaktivieren sie.

Bei PrusaSlicer verwendet die App die erste mit LAYER_CHANGE und Z markierte Schichthöhe. Bei Dateien ohne diese Markierung dient die erste ebene Förderbewegung im Höhenbereich von 0,15 bis 0,35 mm als Bezug. Für bereits korrigierte Dateien lässt sich ein Bereich anhand der ersten 1536 Bytes des Druckpfads ausnehmen. Den Status zeigt `mp_first_layer`. Für die Rückkehr zur reinen Messung die JSON-Datei bei kaltem, ruhendem Drucker aus dem Konfigurationsordner verschieben und die App neu starten. Die ursprüngliche Höhenkarte bleibt erhalten.
