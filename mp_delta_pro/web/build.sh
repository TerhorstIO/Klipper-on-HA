#!/bin/bash
# Build the web stack without a running Supervisor, USB access or a system bus.
set -euo pipefail
cd /build/web
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends \
    ca-certificates curl iproute2 libsodium23 nginx python3 python3-venv \
    tar unzip wireless-tools
rm -rf /var/lib/apt/lists/*

moon=37f11fc3ac60741b4a0a01d73301402a10b91c5e
main=v2.20.0
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
fetch() {
    curl --proto '=https' --proto-redir '=https' -fLsS --retry 4 \
        --connect-timeout 20 --max-time 240 -o "$work/$1" "$2"
    printf '%s  %s\n' "$3" "$work/$1" | sha256sum --check -
}
fetch moon.tar.gz "https://codeload.github.com/Arksine/moonraker/tar.gz/$moon" \
    17ce6c7f44c9e83c17318f0ff6bece94006c5686f51dd8283dea1ba6db26cee8
fetch mainsail.zip "https://github.com/mainsail-crew/mainsail/releases/download/$main/mainsail.zip" \
    d221290d60ccc4dc7e9de95588c853d9488f5c4534d688e628c4ee41ee1247db

install -d /opt/moonraker /opt/mp /opt/mp/mainsail
tar --no-same-owner --strip-components=1 -C /opt/moonraker -xzf "$work/moon.tar.gz"
printf 'git-%s\n' "$moon" > /opt/moonraker/moonraker/.version
/usr/bin/python3 -m venv /opt/moonraker-env
mpy=/opt/moonraker-env/bin/python
"$mpy" -m pip --disable-pip-version-check install --no-cache-dir --require-hashes \
    --only-binary=:all: --retries 5 --timeout 45 -r moonraker.lock
"$mpy" -m pip check
(cd /opt/moonraker && "$mpy" -m moonraker --help >/dev/null)

unzip -q "$work/mainsail.zip" -d /opt/mp/mainsail
/usr/bin/python3 ingress.py /opt/mp/mainsail
chmod -R a+rX /opt/mp/mainsail
install -m 0644 nginx.conf moonraker.conf /opt/mp/
sed '/^\[file_manager\]$/a enable_config_write_access: False\ncheck_klipper_config_path: False' \
    moonraker.conf > /opt/mp/moonraker-test.conf
install -m 0755 start-web start-moonraker /opt/mp/
/usr/sbin/nginx -t -e stderr -c /opt/mp/nginx.conf
rm -f /tmp/mp-nginx.pid
for part in client proxy fastcgi uwsgi scgi; do
    install -d -m 0700 -o 1000 -g 1000 "/tmp/mp-$part"
done
