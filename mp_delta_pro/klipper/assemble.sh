#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Build the host from the pinned upstream tree. No MCU builds or flashing.
set -euo pipefail
export LC_ALL=C
source_dir=$(cd "$(dirname "$0")" && pwd)
archive="$1"
dest="$2"
digest=331026d8f7019a7b213b2926cb8b50689c1b243bae6adeb793c723fd565dceb1
printf '%s  %s\n' "$digest" "$archive" | sha256sum --check
mkdir -p "$dest"
# This single-MCU app does not expose Palette 2's second serial connection.
tar -xzf "$archive" --no-same-owner --strip-components=1 -C "$dest" \
    --exclude='*/klippy/extras/palette2.py' --wildcards \
    '*/klippy' '*/COPYING' '*/scripts/klippy-requirements.txt'
cd "$dest"
for change in "$source_dir"/patches/0[1-5]-*.patch; do
    patch --batch --forward --fuzz=0 -p1 < "$change"
done
# Before the HAOS changes, the files must match the installed Pi's TFT-Tempo build.
sha256sum --check <<'HASHES'
865d6fede0b0d1afc0d11dd9b4544ec9fc2ec45930a509a63dfc6ceae8d89ad5  klippy/extras/display/lerdge_tft.py
7be56f06ce4535a147a3730d564f7084b4de96289320283109325020f57390eb  scripts/lerdge_mirror.py
f8bab752b3aec28e968810f9fbb03818ffcb6315b4956d10b84077ee0478f4d0  klippy/serialhdl.py
HASHES
patch --batch --forward --fuzz=0 -p1 < "$source_dir/patches/06-haos-port.patch"
install -m 0644 "$source_dir/mp_kaltstart.py" klippy/extras/mp_kaltstart.py
install -m 0644 "$source_dir/mp_uart.py" klippy/mp_uart.py
install -m 0644 "$source_dir/klipper.dict" klippy/mp_klipper.dict
sha256sum --check <<'HASHES'
692fa754a5d5ad5fcad766a770ebc55721ed20ddc3f3c8444306042a6a34bf38  klippy/mp_klipper.dict
HASHES
printf '%s\n' 'v0.14.0-7-ge6c3e65-mp-lerdge-haos' > klippy/.version
