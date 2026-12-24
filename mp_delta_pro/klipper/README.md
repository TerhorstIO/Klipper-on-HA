# MP Delta Pro · Klipper-Backend

Für den Lerdge-X V1.0.4 mit dem bereits aufgespielten TFT-Tempo-Build. Dieser Teil baut nur den Host. Er enthält keine flashbare Firmware. Die Installation benötigt weder den Pi noch die Speicherkarte des Druckers.

## Herkunft und Anpassungen

- [Klipper](https://github.com/Klipper3d/klipper/tree/e6c3e65fd583f2759f60dbec20a559e45d08fbd3) ist auf den bislang verwendeten Quellstand festgelegt. Die App prüft die SHA-256-Summe des Quellarchivs vor dem Entpacken. Lizenz siehe [COPYING](COPYING).
- Der erste Patch übernimmt den Hostteil von [Klipper Lerdge TFT](https://github.com/ArtemFesunenko/klipper-lerdge-tft/tree/d5ccf3eab17a09714763dfcab91258280a962025). Die Patches 02 bis 05 übernehmen die asynchrone Touch-Abfrage, optimierte Bildübertragung, Abfragezeiten und die Übertragungszeitberechnung der eigenen TFT-Tempo-Version. Die App verwendet fest 1.500.000 Baud.
- Patch 06 und mp_uart.py prüfen den seriellen Port und die bereits installierte MCU-Version. Die Anpassungen für HAOS vom 24.12.2026 unterliegen der GNU GPL v3 oder neuer. Das zusätzliche Klipper-Modul für einen zweiten Palette-2-Anschluss bleibt außerhalb der App.
- Bei jeder UART-Verbindung identifiziert Klipper die MCU. Vor der Konfiguration prüft `mp_uart.py` den SHA-256-Wert des vollständigen, kanonisch als JSON serialisierten Originalprotokolls einschließlich der Versionskennung. Die mitgelieferte `klipper.dict` enthält dieselben Befehle mit anonymisierter Versionskennung für Offline-Tests und die Erkennung des Starttelegramms. Die App akzeptiert dieses Muster niemals als Live-Firmware. Nach einem Firmwarewechsel müssen Host, Protokoll und Tests erneut zusammen überprüft werden.
- Im Druckprofil kann mp_kaltstart.py Klipper nach einem Verbindungsverlust im kalten Leerlauf erneut verbinden. Die Kaltstart-Automatik nimmt keine Drucke wieder auf. Sie schaltet keine Heizungen ein und bewegt keine Achsen.

## Profile

| Datei im Image | Einsatz |
|---|---|
| /opt/mp/profiles/test.cfg | Nur serieller Verbindungsaufbau. Motoren, Heizungen, Display und virtuelle SD-Karte fehlen absichtlich. In Mainsail sind Hinweise auf fehlende Druckfunktionen möglich. |
| /opt/mp/profiles/printer.cfg | Persönliches Monoprice-Profil für 0,4-mm-Messingdüse mit Delta-Geometrie, R125-Messfeld, Touch-Kalibrierung, Start- und Schutzmakros. Gegenüber der Pi-Sicherung ändern sich nur der serielle Anschluss und der G-Code-Ordner. |
| /opt/mp/profiles/lerdge_tft.cfg | Pinbelegung des originalen ST7796-Displays mit Touch. Die Datei gehört zum Druckprofil. |

Die Profilvorlagen und die Prüfdaten gehören gemeinsam zu diesem Drucker. Ein anderes Lerdge-X kann eine andere Firmware, Verdrahtung oder Kalibrierung haben.

## Build und Test

Im Debian-Build mit Python 3.11 für AMD64 den Befehl `bash /build/klipper/build.sh` verwenden. Das Skript prüft die zuvor gesicherten Hashes dreier TFT-Tempo-Dateien, installiert die einzeln festgelegten Python-Wheels mit Prüfsummen, kompiliert Klippers C-Helfer und führt die Hosttests aus. Danach prüft Klippy beide Profile im Dateimodus mit der gespeicherten Befehlsbeschreibung. Die Tests verwenden keine echte serielle Schnittstelle.

Für den Betrieb braucht Klippy die über PYTHONPATH erreichbare Datei mp_usb.py der App sowie den von ihr geprüften Anschluss /run/mp/printer-serial. Ein anderer Eintrag in der Druckerkonfiguration stoppt die Verbindung. Vor jedem Öffnen und vor der Identifikationsanfrage wird der Port geprüft. Zwei äußerlich identische USB-UART-Adapter lassen sich am selben USB-Steckplatz nicht allein anhand ihrer Hersteller- und Produktnummer voneinander unterscheiden. Nach einem Umstecken die Zuordnung vor der Freigabe erneut prüfen.
