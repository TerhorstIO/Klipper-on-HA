#!/bin/bash
# Build time only. Never open a serial device.
set -euo pipefail
cd /opt/mp/runtime
test -r /usr/share/zoneinfo/Europe/Berlin
patch --batch --forward --fuzz=0 -d /opt/klipper -p1 < patches/07-cold-reconnect.patch
patch --batch --forward --fuzz=0 -d /opt/mp -p1 < patches/08-mirror-reconnect.patch
patch --batch --forward --fuzz=0 -d /opt/klipper -p1 < patches/09-touch.patch
patch --batch --forward --fuzz=0 -d /opt/mp -p1 < patches/10-paint.patch
patch --batch --forward --fuzz=0 -d /opt/klipper -p1 < patches/11-reconnect.patch
patch --batch --forward --fuzz=0 -d /opt/klipper -p1 < patches/12-homing.patch
patch --batch --forward --fuzz=0 -d /opt/klipper -p1 < patches/13-first-layer.patch
export PYTHONPATH=/opt/klipper/klippy:/opt/mp/runtime
py=/opt/klippy-env/bin/python
"$py" -B -P /build/klipper/check_host.py
"$py" -B check_reconnect.py
"$py" -B check_homing.py
"$py" -B check_first_layer.py
/opt/moonraker-env/bin/python -B -c 'import paho.mqtt.client as m; assert m.CallbackAPIVersion.VERSION2'
/opt/moonraker-env/bin/python -B check_status.py
export PYTHONPATH=/opt/mp/screen OPENBLAS_NUM_THREADS=1
/opt/ks-env/bin/python3 -B -P /build/screen/test_lerdge_mirror.py
/opt/ks-env/bin/python3 -B check_mirror.py
