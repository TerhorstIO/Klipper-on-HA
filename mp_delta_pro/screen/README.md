# Originaldisplay des MP Delta Pro

Bei `mode: druck` und `screen: true` startet der App-Prozess
`/opt/mp/start-screen` unter der App-Benutzerkennung. Der lokale Xvfb
stellt 480 × 320 Pixel auf Display `:99` bereit. Er verwendet ein privates
Xauthority-Cookie und öffnet keinen TCP-Port. KlipperScreen verbindet sich
mit Moonraker auf `127.0.0.1:7125`. Der Spiegelungsprozess verwendet den
lokalen Klippy-Socket. Nur Klipper spricht mit dem USB-Adapter.

Beim ersten Start entsteht `/config/KlipperScreen-lerdge.conf`. Das
PLA-Profil mit 205 °C und 60 °C ist eine manuell wählbare Voreinstellung.
Der Start der Anzeige löst keine Druckerbewegung und kein Heizen aus.
Bedieneingaben am Touchscreen können echte Druckerbefehle auslösen.
Der Bildschirm dient der Druckerbedienung. Host-Verwaltung, Kamera,
Netzwerkkonfiguration und Updates sind aus seinen Menüs entfernt.

Der Wrapper beendet bei SIGTERM oder einem Prozessausfall seine eigenen
Unterprozesse. Bei fehlendem KlipperScreen-Fenster stoppt die Spiegelung,
damit der TFT-Treiber auf sein einfaches Menü zurückfallen kann.
Das Bildschirmprotokoll liegt in `/data/printer_data/logs/KlipperScreen-lerdge.log`.

## Quellen und Tests

- [KlipperScreen c198419](https://github.com/KlipperScreen/KlipperScreen/tree/c198419fc4ee55380e9a2c1c6b5011d83feed531) wird mit geprüfter Archivsumme beim Bau geladen. Der angepasste Quellcode mit Lizenz liegt im Image unter `/opt/KlipperScreen`. Die Änderungen für den Container stecken in `adapt.py`.
- `lerdge_mirror.py` und seine Tests entsprechen dem lokalen TFT-Tempo-Stand des MP Delta Pro. Die Spiegelung basiert auf [klipper-lerdge-tft](https://github.com/ArtemFesunenko/klipper-lerdge-tft) und steht unter GPLv3, siehe [Lizenz](../klipper/COPYING).
- `build.sh` führt die sieben Spiegelungstests aus und prüft unter einer unprivilegierten Benutzerkennung das GTK-Fenster, XTEST und das RGB565-Bild. Im Test sind die Moonraker-Verbindung und die Weitergabe an den Drucker ausgeschaltet. Auf dem echten Drucker müssen Bild und Touchfunktion separat geprüft werden.
