#!/bin/bash
# Build the Lerdge UI without touching a host display, D-Bus or any tty.
set -euo pipefail
cd /build/screen
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends \
    ca-certificates curl util-linux xvfb xauth x11-xserver-utils xkb-data \
    fonts-dejavu-core adwaita-icon-theme librsvg2-common gir1.2-gtk-3.0 \
    python3-venv python3-gi python3-gi-cairo python3-cairo python3-xlib \
    python3-numpy python3-jinja2 python3-requests python3-websocket python3-psutil

# Precisely the KlipperScreen revision from the MP Delta Pro. The system GTK
# bindings need Debian's Python ABI. Do not mix them with /usr/local/python.
ks_rev=c198419fc4ee55380e9a2c1c6b5011d83feed531
ks_sha=2943bf66f466d677c67565ca74bf147e2ff6063a271415f095cf7d548988f3ec
archive=$(mktemp)
trap 'rm -f -- "$archive"' EXIT
curl -fsSL --retry 4 --connect-timeout 20 --max-time 180 \
    "https://codeload.github.com/KlipperScreen/KlipperScreen/tar.gz/$ks_rev" -o "$archive"
printf '%s  %s\n' "$ks_sha" "$archive" | sha256sum -c -
install -d /opt/KlipperScreen /opt/mp/screen
tar --no-same-owner -xzf "$archive" --strip-components=1 -C /opt/KlipperScreen
/usr/bin/python3 -m venv --without-pip --system-site-packages /opt/ks-env
py=/opt/ks-env/bin/python3
"$py" -B adapt.py /opt/KlipperScreen
install -m 0644 lerdge_mirror.py KlipperScreen-lerdge.conf settings.ini /opt/mp/screen/
install -m 0755 start-screen /opt/mp/start-screen

# Private X server with XTEST, no host devices. The smoke test suppresses
# Moonraker connections and never launches the live printer relay.
install -d -m 1777 /tmp/.X11-unix
OPENBLAS_NUM_THREADS=1 "$py" -B test_lerdge_mirror.py
cd /opt/mp
timeout -k 6s 45s setpriv --reuid=nobody --regid=nogroup --clear-groups \
    /opt/mp/start-screen --self-test
