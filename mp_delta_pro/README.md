# Klipper on HA

Diese lokale App übernimmt die Aufgabe des bisherigen Raspberry Pi. Klipper steuert den Monoprice MP Delta Pro, Moonraker verbindet ihn mit Mainsail. Die Bedienoberfläche öffnest du in Home Assistant. Auf dem Originaldisplay steht optional KlipperScreen zur Verfügung.

**Für diesen umgebauten Drucker vorgesehen.** Du brauchst HAOS auf dem bisherigen x86-64-Rechner (`amd64`), das Lerdge-X V1.0.4 mit der bereits installierten Klipper-Firmware „TFT-Tempo“ und den CH340-Adapter mit Revision `0264`. Der Adapter muss mit 3,3-V-Signalpegel und 1.500.000 Baud arbeiten. Die App flasht keine Firmware.

## Installation

1. Sichere Home Assistant und die funktionierende Pi-Konfiguration. Bewahre die Pi-Speicherkarte für den Rückwechsel auf.
2. Kopiere den vollständigen Ordner `mp_delta_pro` über Samba oder Terminal in den Ordner für lokale Apps. Prüfe, dass `/addons/mp_delta_pro/config.yaml` direkt neben dem `Dockerfile` liegt. Bei neueren Freigaben heißt der Pfad [`/local_apps/mp_delta_pro/config.yaml`](https://contributors.home-assistant.io/apps/first-app/). Eine Kopie genügt.
3. Öffne **Einstellungen → Apps → App installieren**. Wähle im Menü **⋮ → Nach Updates suchen**. Installiere unter **Lokale Apps** die App **MP Delta Pro**. Der erste Build lädt Pakete und Quellcode aus dem Internet.
4. Stecke den Druckeradapter zunächst **ohne Verbindung zur Druckerplatine** in die bisherige USB-Buchse `1-2` am HAOS-Rechner. Lass Zigbee an `1-4` angeschlossen. Die `ttyUSB`-Nummern können beim Neustart wechseln. Starte die App manuell mit den Vorgaben `diagnose`, `"off"` und `screen: false`. Öffne die Weboberfläche.

Folge vor dem Umstecken der [Anleitung zur Inbetriebnahme und Rückkehr zum Pi](DOCS.md). Pi und USB-Adapter dürfen niemals gleichzeitig am Drucker-UART hängen.

## Technische Details

Der App-Name lautet **Klipper on HA**. Der bestehende interne Name `mp_delta_pro` erhält die Zuordnung der lokalen Daten. Diese Version unterstützt den beschriebenen MP Delta Pro. Die USB-Prüfung, die Steuerplatine und das Profil sind modellspezifisch.

Mit `mqtt_status: true` veröffentlicht die App 13 Sensoren für das Gerät **MP Delta Pro** über den von Home Assistant bereitgestellten MQTT-Broker. Weitere Hinweise zu Installation und Datenschutz stehen in der [Anleitung](DOCS.md).

Die Basisversionen unter `klipper/` und `screen/` bleiben für reproduzierbare Builds erhalten. [check_build.sh](runtime/check_build.sh) wendet zuletzt die Änderungen für das [Wiederverbinden von Klipper](runtime/patches/07-cold-reconnect.patch) und die [Displayübertragung](runtime/patches/08-mirror-reconnect.patch) an und prüft beide im Image ohne Gerätezugriff.

[Klipper und Druckprofile](klipper/README.md) · [Mainsail und Moonraker](web/README.md) · [Originaldisplay](screen/README.md) · [Änderungen](CHANGELOG.md)
