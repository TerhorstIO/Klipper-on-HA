#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Run as "bash /build/klipper/build.sh" in a clean Debian bookworm build stage.
set -euo pipefail
cd "$(dirname "$0")"
commit=e6c3e65fd583f2759f60dbec20a559e45d08fbd3
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
curl -fsSL --retry 4 --connect-timeout 20 --max-time 300 \
    "https://codeload.github.com/Klipper3d/klipper/tar.gz/$commit" \
    -o "$work/klipper.tar.gz"
bash assemble.sh "$work/klipper.tar.gz" /opt/klipper
mkdir -p /opt/mp/profiles
install -m 0644 profiles/*.cfg /opt/mp/profiles/
python3 -m venv /opt/klippy-env
python=/opt/klippy-env/bin/python
"$python" -m pip --disable-pip-version-check install --no-cache-dir \
    --require-hashes --only-binary=:all: -r requirements.txt
"$python" -m pip check
export PYTHONPATH=/opt/klipper/klippy
export PYTHONDONTWRITEBYTECODE=1
# Compile the native helper here, never in the unprivileged runtime.
"$python" -c 'import chelper; chelper.get_ffi()'
# Ignore this staging directory: the dictionary lives next to the installed mp_uart.
"$python" -P check_host.py
# Debug input, output and MCU dictionary keep the test fully offline.
printf 'STATUS\n' > "$work/commands.gcode"
for profile in test printer; do
    echo "Klippy offline configuration check: $profile"
    timeout 60s "$python" /opt/klipper/klippy/klippy.py \
        "/opt/mp/profiles/$profile.cfg" -i "$work/commands.gcode" \
        -o "$work/$profile.serial" -d /opt/klipper/klippy/mp_klipper.dict
    test -s "$work/$profile.serial"
done
