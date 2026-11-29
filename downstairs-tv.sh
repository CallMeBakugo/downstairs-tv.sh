#!/bin/bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
if [[ ${1:-} == doctor ]]; then exec python3 household.py doctor; fi
if [[ $EUID -eq 0 ]]; then
    echo 'Run as the Raspberry Pi desktop user. The installer uses sudo where required.' >&2
    exit 1
fi
if ! grep -aq 'Raspberry Pi [45] Model B' /proc/device-tree/model 2>/dev/null || [[ $(uname -m) != aarch64 ]]; then
    echo 'This installer targets 64-bit Raspberry Pi OS Desktop on a Pi 4B or 5.' >&2
    exit 1
fi
if ! command -v labwc >/dev/null; then
    echo 'Install Raspberry Pi OS with Desktop and select the default labwc Wayland session.' >&2
    exit 1
fi
sudo apt-get update
sudo apt-get install -y patch mpv libmpv2 python3-venv python3-pil v4l-utils ir-keytable fonts-dejavu-core
app_dir="$HOME/.local/share/downstairs-tv"
config_dir="$HOME/.config/downstairs-tv"
autostart="$HOME/.config/labwc/autostart"
install -d -m 700 "$app_dir" "$config_dir"
python3 -m venv --system-site-packages "$app_dir/venv"
"$app_dir/venv/bin/pip" install 'jellyfin-mpv-shim==3.3.0'
sudo install -D -m 755 remote-setup /usr/local/lib/downstairs-tv/remote-setup
sudo install -m 644 downstairs-tv-remote.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable downstairs-tv-remote.service
sudo systemctl restart downstairs-tv-remote.service
bash install-household
install -d "$(dirname "$autostart")"
# A new per-user labwc startup file shadows the vendor startup sequence.
# Preserve the vendor actions when adding the first user file.
if [[ ! -e "$autostart" ]]; then
    printf '%s\n' '#!/bin/sh' '[ ! -r /etc/xdg/labwc/autostart ] || . /etc/xdg/labwc/autostart' > "$autostart"
fi
if ! grep -qF '# Downstairs Jellyfin player' "$autostart"; then
    cat >> "$autostart" <<'AUTOSTART'

# Downstairs Jellyfin player
systemctl --user import-environment WAYLAND_DISPLAY XDG_RUNTIME_DIR
if [ -n "${DISPLAY:-}" ]; then systemctl --user import-environment DISPLAY; fi
systemctl --user start --no-block downstairs-tv.service
AUTOSTART
fi
chmod u+x "$autostart"
echo 'Installation complete. Enable Desktop Auto Login, select 1920x1080 and HDMI audio, then reboot to pair Jellyfin.'
