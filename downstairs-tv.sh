#!/bin/bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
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
sudo apt-get install -y mpv libmpv2 python3-venv python3-pil v4l-utils ir-keytable fonts-dejavu-core
app_dir="$HOME/.local/share/downstairs-tv"
config_dir="$HOME/.config/downstairs-tv"
autostart="$HOME/.config/labwc/autostart"
install -d -m 700 "$app_dir" "$config_dir"
python3 -m venv --system-site-packages "$app_dir/venv"
"$app_dir/venv/bin/pip" install 'jellyfin-mpv-shim==3.3.0'
# An existing player saves preferences on exit. Let it finish before migrating
# the navigation bindings, and bring it back once the updated unit is loaded.
if systemctl --user is-active --quiet downstairs-tv.service; then
    systemctl --user stop downstairs-tv.service
    trap 'systemctl --user start --no-block downstairs-tv.service' EXIT
fi
for name in conf.json mpv.conf; do
    if [[ ! -e "$config_dir/$name" ]]; then install -m 600 "$name" "$config_dir/$name"; fi
done
python3 - "$config_dir/conf.json" <<'PYCONFIG'
import json
import os
import sys
import tempfile
from pathlib import Path

profile = Path(sys.argv[1])
settings = json.loads(profile.read_text())
navigation = {"kb_nav_back": "esc", "kb_menu_esc": None,
              "fullscreen": True, "browser_fullscreen": True}
if any(key not in settings or settings[key] != value for key, value in navigation.items()):
    settings.update(navigation)
    with tempfile.NamedTemporaryFile("w", dir=profile.parent, delete=False) as output:
        json.dump(settings, output, indent=2)
        output.write("\n")
    os.replace(output.name, profile)
PYCONFIG
sudo install -D -m 755 remote-setup /usr/local/lib/downstairs-tv/remote-setup
sudo install -m 644 downstairs-tv-remote.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable downstairs-tv-remote.service
sudo systemctl restart --no-block downstairs-tv-remote.service
install -m 755 announce-cec "$app_dir/announce-cec"
install -D -m 644 downstairs-tv.service "$HOME/.config/systemd/user/downstairs-tv.service"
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
install -D -m 644 downstairs-tv-cec.service "$HOME/.config/systemd/user/downstairs-tv-cec.service"
systemctl --user daemon-reload
systemctl --user enable --now downstairs-tv-cec.service
echo 'Installation complete. Enable Desktop Auto Login, select 1920x1080 and HDMI audio, then reboot to pair Jellyfin.'
