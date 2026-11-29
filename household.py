#!/usr/bin/env python3
"""HDMI0 standby handling and user-facing diagnostics for Downstairs TV."""
import asyncio
import json
import os
from pathlib import Path
import re
import socket
import struct
import subprocess
import sys
import time
from urllib.parse import urlsplit
from urllib.request import urlopen

PROFILE = Path.home() / ".config/downstairs-tv"
RUNTIME = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
LAST_KEY = RUNTIME / "downstairs-tv-last-key.json"
CEC = ["cec-ctl", "--skip-info", "--adapter", "vc4-hdmi-0"]
EVENT = struct.Struct("@llHHi")
KEYS = {1: "Back", 28: "OK", 103: "Up", 105: "Left", 106: "Right", 108: "Down",
        183: "Play/Pause", 184: "Play", 185: "Pause"}


def remote_event():
    for name in Path("/sys/class/rc").glob("rc*/input*/name"):
        if name.read_text().strip() == "vc4-hdmi-0":
            event = next(name.parent.glob("event*"), None)
            if event:
                return Path("/dev/input") / event.name
    raise FileNotFoundError("HDMI0 remote input unavailable")


def command(*args):
    """Send one command to the profile's private mpv socket."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(1.5)
        sock.connect(str(PROFILE / "player.sock"))
        sock.sendall((json.dumps({"command": args, "request_id": 1}) + "\n").encode())
        with sock.makefile("rb") as replies:
            for line in replies:
                reply = json.loads(line)
                if reply.get("request_id") == 1:
                    if reply["error"] != "success":
                        raise ValueError(reply["error"])
                    return reply.get("data")
    raise ConnectionError("player disconnected")


def playback():
    return not command("get_property", "idle-active") and command("get_property", "time-pos") is not None


def cec(*args):
    result = subprocess.run([*CEC, *args], capture_output=True, text=True, timeout=4,
                            env=os.environ | {"LC_ALL": "C"})
    return result.stdout


def power_state():
    try:
        report = cec("--to", "0", "--give-device-power-status")
    except (OSError, subprocess.TimeoutExpired):
        return None
    match = re.search(r"pwr-state: ([\w-]+)", report)
    return match.group(1) if match else None


class Power:
    """Keep the same stream paused; waking the screen never starts the film."""
    def __init__(self):
        self.paused_item = None

    def apply(self, state):
        if state not in {"on", "standby", "to-standby"}:
            return
        if state == "on" and self.paused_item is None:
            return
        try:
            if not playback():
                self.paused_item = None
                return
            # Compare only in memory. Stream URLs can contain credentials.
            item = command("get_property", "path")
            paused = command("get_property", "pause")
            if state != "on":
                if not paused:
                    command("set_property", "pause", True)
                if self.paused_item != item:
                    print("TV standby: playback held at current position", flush=True)
                self.paused_item = item
            else:
                if self.paused_item == item and paused:
                    command("script-message", "mpvtk-hud-summon", "direction")
                    command("show-text", "Resume · press OK", 3500)
                    print("TV awake: resume offered", flush=True)
                self.paused_item = None
        except (OSError, ValueError):
            pass  # mpv can be reopening its window; the next power poll retries.


def record_key(label):
    temp = LAST_KEY.with_suffix(".tmp")
    temp.write_text(json.dumps({"key": label, "time": time.time()}))
    temp.replace(LAST_KEY)


async def watch_input():
    loop = asyncio.get_running_loop()
    while True:
        try:
            with remote_event().open("rb", buffering=0) as dev:
                os.set_blocking(dev.fileno(), False)
                ready = asyncio.Event()
                loop.add_reader(dev, ready.set)
                try:
                    while True:
                        await ready.wait()
                        ready.clear()
                        data = dev.read(EVENT.size * 32)
                        if not data:
                            break
                        for _, _, typ, code, value in EVENT.iter_unpack(data):
                            if typ == 1 and value == 1:
                                record_key(KEYS.get(code, "other remote key"))
                finally:
                    loop.remove_reader(dev)
        except OSError:
            pass
        await asyncio.sleep(2)


async def watch_cec(power):
    proc = await asyncio.create_subprocess_exec("stdbuf", "-oL", *CEC, "-W",
        stdout=asyncio.subprocess.PIPE, env=os.environ | {"LC_ALL": "C"})
    opcode = None
    try:
        async for raw in proc.stdout:
            line = raw.decode(errors="replace").strip()
            if line.startswith("Received from "):
                match = re.match(r"Received from TV to (?:all|Playback Device \d+) \(0 to \d+\): (\w+)", line)
                opcode = match.group(1) if match else None
                if opcode == "STANDBY":
                    power.apply("standby")
            elif opcode == "REPORT_POWER_STATUS" and line.startswith("pwr-state: "):
                power.apply(line.split()[1])
            elif opcode == "PLAY" and line.startswith("play-mode: "):
                mode = line.split()[1]
                if mode in ("still", "fwd"):
                    record_key("CEC Pause" if mode == "still" else "CEC Play")
                    try:
                        if playback():
                            command("keypress", "F15" if mode == "still" else "F14")
                    except (OSError, ValueError):
                        pass
    finally:
        if proc.returncode is None:
            try:
                proc.terminate()
            except ProcessLookupError:
                pass
        await proc.wait()
    raise RuntimeError("CEC listener stopped")


async def poll_tv(power):
    while True:
        power.apply(await asyncio.to_thread(power_state))
        await asyncio.sleep(6)


async def monitor():
    power = Power()
    await asyncio.gather(watch_cec(power), watch_input(), poll_tv(power))


def server_reachable():
    users = json.loads((PROFILE / "users.json").read_text())
    user = next(u for u in users["users"] if u["id"] == users["active"])
    creds = user["credentials"]
    server = next((s for s in creds if s.get("uuid") == user.get("last_server")), None)
    address = (server or creds[0])["address"].rstrip("/")
    if urlsplit(address).scheme not in {"http", "https"}:
        return False
    with urlopen(address + "/System/Info/Public", timeout=4) as response:
        info = json.load(response)
    return bool(info.get("Id") and info.get("Version"))


def doctor():
    failures = []
    def check(label, fn, good):
        try:
            ok = fn()
        except (OSError, ValueError, KeyError, IndexError, StopIteration, subprocess.TimeoutExpired):
            ok = False
        print(f"{label}: {good if ok else 'CHECK'}")
        if not ok:
            failures.append(label)

    check("Jellyfin server", server_reachable, "reachable")
    check("Player fullscreen", lambda: command("get_property", "fullscreen"), "yes")
    check("HDMI0 CEC address", lambda: bool(re.fullmatch(r"(?!f\.f\.f\.f)[0-9a-f](?:\.[0-9a-f]){3}", cec("-x").strip())), "assigned")
    state = power_state()
    check("TV power via CEC", lambda: state, state)
    check("HDMI0 remote input", lambda: os.access(remote_event(), os.R_OK), "readable")
    for unit in ("downstairs-tv-cec", "downstairs-tv-household"):
        check(unit, lambda: subprocess.run(["systemctl", "--user", "is-active", "--quiet", unit]).returncode == 0, "running")
    try:
        last = json.loads(LAST_KEY.read_text())
        print(f"Last remote input: {last['key']} ({max(0, int(time.time()-last['time']))}s ago)")
    except (OSError, ValueError, KeyError):
        print("Last remote input: no press observed this boot; press an arrow and run again")
    return int(bool(failures))


if __name__ == "__main__":
    if sys.argv[1:] == ["monitor"]:
        asyncio.run(monitor())
    elif sys.argv[1:] in ([], ["doctor"]):
        sys.exit(doctor())
    else:
        sys.exit("Usage: downstairs-tv-doctor [doctor]")
