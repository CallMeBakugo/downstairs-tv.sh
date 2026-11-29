# Downstairs TV

Turn a Raspberry Pi into a Jellyfin player that the household can operate with the TV remote. Select the Pi's HDMI input, pick a movie or episode, and press OK. Back retraces your steps and keeps the player fullscreen when you reach Home.

This is a work in progress built around [Jellyfin MPV Shim](https://github.com/jellyfin/jellyfin-mpv-shim). The installer configures the player, maps the remote buttons, and starts the HDMI-CEC services that let the TV find the Pi again after a reboot.

## Hardware and setup

The installer targets Pi 4 Model B and Pi 5 running **64-bit Raspberry Pi OS with Desktop (Trixie)** and its default labwc Wayland session. Fullscreen Back behavior and remote navigation after reboot have been tested on a Pi 5 with a Samsung TV. HDMI-CEC behavior varies by TV.

1. Flash Raspberry Pi OS to a spare microSD card. Connect Ethernet and run HDMI from **HDMI0**, the micro-HDMI port nearest the Pi's USB-C power connector, to a TV input. A soundbar can stay connected to the TV.
2. Enable HDMI-CEC on the TV (Samsung calls it *Anynet+*). On the Pi, enable desktop auto-login, disable screen blanking, select HDMI audio, and choose 1920 × 1080 at 60 Hz if the TV supports it. These display settings are set on the Pi during setup.
3. Clone the repository and run the installer **as the desktop user**. It uses sudo for the OS packages and system-level remote setup. Installation needs internet access.

   ```sh
   git clone https://github.com/CallMeBakugo/downstairs-tv.sh.git
   cd downstairs-tv.sh
   bash downstairs-tv.sh
   ```

   You can also download the source ZIP from GitHub, extract it, and run the same script from the extracted folder.

4. Reboot the Pi. At the Jellyfin sign-in screen, enter your server address and sign in with a viewing account. A keyboard is useful for this first login. After that, use the remote's arrows, OK, and Back. Volume stays on the TV or soundbar.

The default audio output is stereo PCM. The player targets SDR and requests hardware decoding when available. For the first playback check, try a familiar episode, enable subtitles, then stop and resume it. If you watch HDR movies on an SDR TV, try one of those too.

## Using the TV remote

- Use the arrows and OK to browse Movies, Shows and Continue Watching. A thick gold outline with a dark edge marks the selection.
- During playback, OK or an arrow brings up the controls with Play/Pause selected. Right moves to the subtitle picker when the title has subtitle tracks. OK opens it. Select a language or Off. When Jellyfin offers Skip Intro/Credits, OK can also accept that prompt.
- Back closes a picker, then the controls. From the unobstructed video it returns to the library. At Home, Back keeps Jellyfin fullscreen.
- The Pi accepts dedicated Play, Pause and Play/Pause commands over HDMI-CEC. On the Samsung S90F used for testing, the Pi received arrows and OK. The combined Play/Pause button produced no command at the Pi. On this setup, press OK to show the controls and OK again to pause or play.
- TV standby pauses the current stream and lets Jellyfin report its position. On wake, the playback controls stay visible while paused. Press OK on Play to continue. Jellyfin applies its own resume thresholds for a title near the beginning or end. The Pi listens for TV standby and also polls power status to catch missed messages.

## Troubleshooting

Run `./downstairs-tv.sh doctor` from the checkout, or `~/.local/bin/downstairs-tv-doctor` from anywhere on the Pi. It checks the active profile’s Jellyfin server, fullscreen, the TV's CEC response, both user services and the HDMI remote input. Press an arrow and repeat the check to see the last input Linux received. The report omits account details and media URLs.

Run these commands on the Pi as the desktop user, locally or over SSH.

| Task | Command |
| --- | --- |
| Show the desktop for maintenance | `systemctl --user stop downstairs-tv` |
| Return to fullscreen Jellyfin | `systemctl --user start downstairs-tv` |
| Read player and startup-handshake logs | `journalctl --user -b -u downstairs-tv` |
| Check the HDMI-CEC responder | `systemctl --user status downstairs-tv-cec` |
| Check the remote key mapping service | `systemctl status downstairs-tv-remote` |
| Find the TV and soundbar on the CEC bus | `cec-ctl --adapter vc4-hdmi-0 --show-topology` |

If a keyboard's arrows and Enter work but the remote does not, check HDMI0, the selected TV input, and the TV's HDMI-CEC setting. To test reboot recovery, leave the TV on the Pi's input, reboot the Pi, then open a library using only the remote.

## Updating

Run `git pull --ff-only` in the checkout, then `bash downstairs-tv.sh`. The installer preserves sign-in and reapplies the fullscreen and Back preferences. The player profile is stored in `~/.config/downstairs-tv/`.

## How startup works

- `remote-setup` registers HDMI0 as a playback device and maps CEC navigation to Linux key events.
- `downstairs-tv-cec.service` runs the CEC responder for the desktop user.
- The labwc session starts `downstairs-tv.service`. It launches Jellyfin MPV Shim and runs `announce-cec` to announce playback and menu control to an awake TV.
- `downstairs-tv-household.service` monitors TV power and the HDMI0 remote. It talks to mpv over a private Unix socket in the player's profile. The last remote input is kept under the user's runtime directory.
- `install-household` applies the version-specific `player-3.3.0.patch` to the dedicated virtual environment. The patch adapts the upstream player's focus ring, playback controls and Back handling. Review it against the new source before updating the pinned dependency. [Jellyfin MPV Shim source and license](https://github.com/jellyfin/jellyfin-mpv-shim/tree/v3.3.0).
