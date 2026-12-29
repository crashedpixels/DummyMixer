"""Game, Chat and Media volume on top of PipeWire.

There are no virtual devices: each app's own stream gets its channel's volume and output. So nothing adds delay, and
if this stops, sound keeps playing. Everything goes through pactl, which SteamOS and most distributions include.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import time
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, NamedTuple, Optional

CHANNELS = {"game": "Game", "chat": "Chat", "media": "Media"}
OFF = "off"  # an app the user wants left alone
SYSTEM = ""  # a channel that plays wherever the system does
MAX_APPS = 60
MAX_GAMES = 200
MOVE_TRIES = 5  # then leave the stream where it is: something else wants it there
MOVE_CHECK_SECONDS = 0.5
BLUETOOTH_SETTING = "bluetooth.autoswitch-to-headset-profile"

# Matched against a stream's app name, program and Flatpak ID. First match wins. These come before the check for games,
# because a browser added to Steam as a non-Steam game looks like a game too.
KNOWN_APPS = [
    (r"vesktop|vencord", "chat", "Vesktop"),
    (r"legcord|armcord", "chat", "Legcord"),
    (r"webcord", "chat", "WebCord"),
    (r"discord", "chat", "Discord"),
    (r"team ?speak|ts3client", "chat", "TeamSpeak"),
    (r"mumble", "chat", "Mumble"),
    (r"telegram", "chat", "Telegram"),
    (r"signal-desktop|org\.signal", "chat", "Signal"),
    (r"element-desktop|im\.riot", "chat", "Element"),
    (r"spotify", "media", "Spotify"),
    (r"firefox", "media", "Firefox"),
    (r"librewolf", "media", "LibreWolf"),
    (r"google-?chrome|com\.google\.chrome|\bchrome\b", "media", "Chrome"),
    (r"\bbrave", "media", "Brave"),
    (r"microsoft-?edge|msedge", "media", "Edge"),
    (r"vivaldi", "media", "Vivaldi"),
    (r"\bvlc\b", "media", "VLC"),
    (r"\bmpv\b", "media", "mpv"),
    (r"\bkodi\b", "media", "Kodi"),
    (r"plex", "media", "Plex"),
    (r"jellyfin", "media", "Jellyfin"),
    (r"moonlight", "game", "Moonlight"),
    (r"chiaki", "game", "Chiaki"),
]
KNOWN_APPS = [(re.compile(pattern, re.I), channel, name) for pattern, channel, name in KNOWN_APPS]
STEAM = re.compile(r"(^|[\s/])steam(webhelper)?($|\s)", re.I)
# Names that audio libraries fill in, which don't say which app it is
UNHELPFUL = {"", "chromium", "webrtc voiceengine", "electron", "audio stream", "audiostream", "sdl application", "playback",
             "pacat", "pw-play", "paplay", "fmod ex app", "unknown", "wine", "wine64", "openal soft"}
WINE = re.compile(r"^wine(64)?(-preloader)?$", re.I)
GAME_MARKS = (b"SteamAppId=", b"SteamGameId=", b"UMU_ID=", b"GAMEID=")  # Steam and DummyLauncher set these for games


class SoundError(RuntimeError):
    pass


class App(NamedTuple):
    key: str
    name: str
    channel: str  # where it goes unless the user chose


def system_env() -> Dict[str, str]:
    """Decky brings its own libraries, which system programs mustn't load."""
    env = {k: v for k, v in os.environ.items() if k not in ("LD_LIBRARY_PATH", "LD_PRELOAD")}
    env["LC_ALL"] = "C.UTF-8"  # the output is read by code
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    return env


async def run(*command: str) -> str:
    try:
        proc = await asyncio.create_subprocess_exec(
            *command, env=system_env(), stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    except OSError as exc:
        raise SoundError(f"{command[0]} can't be started: {exc}") from exc
    try:
        out, err = await asyncio.wait_for(proc.communicate(), 5)
    except asyncio.TimeoutError as exc:
        proc.kill()
        await proc.wait()
        raise SoundError("The sound system isn't answering.") from exc
    if proc.returncode:
        raise SoundError(err.decode(errors="replace").strip()[:200] or f"{command[0]} failed")
    return out.decode(errors="replace")


# ---------------------------------------------------------------- which app is it

def proc_file(pid: Any, name: str) -> bytes:
    try:
        return Path(f"/proc/{int(pid)}/{name}").read_bytes()
    except (OSError, TypeError, ValueError):
        return b""


def is_game(pid: Any) -> bool:
    return any(v.startswith(GAME_MARKS) and v.partition(b"=")[2] not in (b"", b"0") for v in proc_file(pid, "environ").split(b"\0"))


def windows_program(pid: Any) -> str:
    """The .exe that Wine runs."""
    for arg in proc_file(pid, "cmdline").decode(errors="replace").split("\0"):
        if arg.lower().endswith(".exe"):
            return re.split(r"[\\/]", arg)[-1]
    return ""


def identify(props: Dict[str, Any]) -> App:
    name = str(props.get("application.name") or "").strip()
    binary = str(props.get("application.process.binary") or "").rsplit("/", 1)[-1]
    flatpak = str(props.get("pipewire.access.portal.app_id") or props.get("application.id") or "")
    # Inside a Flatpak the process ID is the sandbox's own, and means some other process out here
    pid = None if props.get("pipewire.access.portal.app_id") else props.get("application.process.id")
    about = " ".join((name, binary, flatpak))

    for pattern, channel, known in KNOWN_APPS:
        if pattern.search(about):
            return App(known.lower(), known, channel)
    if STEAM.search(name) or STEAM.search(binary):
        voice = re.search(r"voice|webrtc", name + " " + str(props.get("media.name") or ""), re.I)
        return App("steam voice", "Steam voice chat", "chat") if voice else App("steam", "Steam menus", OFF)

    if name.lower() in UNHELPFUL or name.startswith("ALSA plug-in"):
        name = ("" if WINE.match(binary) or binary.lower() in UNHELPFUL else binary) or windows_program(pid) or binary or name or "Unknown app"
    name = re.sub(r"\.(exe|x86_64|x86|bin)$", "", name, flags=re.I)
    if str(props.get("media.role") or "").lower() in ("phone", "communication"):
        channel = "chat"
    elif WINE.match(binary) or is_game(pid):
        channel = "game"
    else:
        channel = "media"
    return App(name.lower(), name, channel)


def is_plumbing(props: Dict[str, Any]) -> bool:
    """Streams that carry sound between devices, like the Steam Deck's speaker tuning. Changing them breaks the device."""
    return "node.link-group" in props or str(props.get("node.virtual")).lower() == "true" or not (
        props.get("application.name") or props.get("application.process.binary"))


def is_connected(device: Dict[str, Any]) -> bool:
    port = next((p for p in device.get("ports") or [] if p.get("name") == device.get("active_port")), None)
    return not port or port.get("availability") != "not available"


def percent(volume: Any) -> int:
    levels = [int(str(c.get("value_percent", "0")).strip(" %") or 0) for c in (volume or {}).values()]
    return max(levels, default=100)


def is_headset_mic(name: str) -> bool:
    return name.startswith("bluez_")


# ---------------------------------------------------------------- settings

def clean_volume(old: Any) -> Dict[str, Any]:
    old = old if isinstance(old, dict) else {}
    level = old.get("level")
    return {"level": max(0, min(100, level)) if isinstance(level, int) and not isinstance(level, bool) else 100, "muted": old.get("muted") is True}


def clean_settings(data: Any) -> Dict[str, Any]:
    """Whatever is in the file, give back settings that work."""
    data = data if isinstance(data, dict) else {}
    saved, apps = data.get("channels"), data.get("apps")
    channels = {}
    for key in CHANNELS:
        old = saved.get(key) if isinstance(saved, dict) else None
        old = old if isinstance(old, dict) else {}
        channels[key] = {**clean_volume(old), "output": old["output"] if isinstance(old.get("output"), str) else SYSTEM}
    known = {}
    for key, app in (apps.items() if isinstance(apps, dict) else ()):
        if isinstance(app, dict) and isinstance(app.get("name"), str):
            known[key] = {"name": app["name"], "channel": app["channel"] if app.get("channel") in (*CHANNELS, OFF) else None,
                          "auto": app["auto"] if app.get("auto") in (*CHANNELS, OFF) else "media"}
    games = {}
    for key, game in (data["games"].items() if isinstance(data.get("games"), dict) else ()):
        if isinstance(game, dict) and isinstance(game.get("name"), str) and isinstance(game.get("channels"), dict):
            games[key] = {"name": game["name"], "channels": {c: clean_volume(game["channels"].get(c)) for c in CHANNELS}}
    names = data.get("devices")
    return {
        "enabled": data.get("enabled") is not False,
        "channels": channels,
        "apps": known,
        "per_game": data.get("per_game") is not False,
        "games": games,  # the volumes of games that got their own, last changed at the end
        "mic": data["mic"] if isinstance(data.get("mic"), str) else SYSTEM,
        "devices": {k: v for k, v in names.items() if isinstance(v, str)} if isinstance(names, dict) else {},
    }


# ---------------------------------------------------------------- the mixer

class Mixer:
    def __init__(self, settings_file: Path, on_change: Callable[[Dict[str, Any]], Awaitable[None]], log=print) -> None:
        self.file, self.on_change, self.log = settings_file, on_change, log
        try:
            self.settings = clean_settings(json.loads(settings_file.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            self.settings = clean_settings(None)
        self.saved = json.dumps(self.settings)
        self.applied: Dict[int, Dict[str, Any]] = {}  # what each stream was last given
        self.state: Dict[str, Any] = {"ready": False, "error": None}
        self.wake = asyncio.Event()
        self.lock = asyncio.Lock()
        self.bluetooth: Optional[bool] = None  # True: kept in high quality. None: this system has no such setting
        self.tasks: List[asyncio.Task] = []
        self.game: Optional[Dict[str, str]] = None  # the one running, as Steam sees it

    # -- life

    async def start(self) -> None:
        await self.read_bluetooth()
        self.wake.set()
        self.tasks = [asyncio.create_task(self._work()), asyncio.create_task(self._listen())]

    async def stop(self) -> None:
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        self.tasks = []
        self.save()

    async def _work(self) -> None:
        while True:
            await self.wake.wait()
            await asyncio.sleep(0.05)  # changes come in bursts
            self.wake.clear()
            try:
                await self.sync()
            except SoundError as exc:
                await self._show({**self.state, "error": str(exc)})
                await asyncio.sleep(2)
                self.wake.set()
            except Exception as exc:  # one odd stream mustn't end the mixer
                self.log(f"Sync failed: {exc!r}")
                await asyncio.sleep(2)
            self.save()

    async def _listen(self) -> None:
        """Wait for the sound system to report apps and devices that come and go."""
        while True:
            proc = None
            try:
                proc = await asyncio.create_subprocess_exec("pactl", "subscribe", env=system_env(), stdin=asyncio.subprocess.DEVNULL,
                                                            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
                self.wake.set()  # catch up on what happened before it listened
                async for line in proc.stdout:
                    if b" on client " not in line:
                        self.wake.set()
            except OSError as exc:
                self.log(f"Can't listen for changes: {exc}")
            finally:
                if proc and proc.returncode is None:
                    proc.kill()
                    await proc.wait()
            self.applied.clear()  # the sound system restarted, and its stream numbers start over
            await asyncio.sleep(2)

    def save(self) -> None:
        text = json.dumps(self.settings)
        if text == self.saved:
            return
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            temp = self.file.with_suffix(".tmp")
            temp.write_text(json.dumps(self.settings, indent=1), encoding="utf-8")
            temp.replace(self.file)
            self.saved = text
        except OSError as exc:
            self.log(f"Settings weren't saved: {exc}")

    async def _show(self, state: Dict[str, Any]) -> None:
        if state != self.state:
            self.state = state
            await self.on_change(state)

    # -- the work

    async def sync(self) -> None:
        async with self.lock:
            await self._show(await self._sync())

    async def _read(self, what: str) -> List[Dict[str, Any]]:
        try:
            found = json.loads(await run("pactl", "-f", "json", "list", what) or "[]")
        except ValueError as exc:
            raise SoundError("The sound system gave an answer this can't read.") from exc
        return found if isinstance(found, list) else []

    async def _try(self, *command: str) -> bool:
        """A stream or device can go away at any moment, which is fine."""
        try:
            await run("pactl", *command)
            return True
        except SoundError as exc:
            self.log(f"pactl {' '.join(command)}: {exc}")
            return False

    async def _sync(self) -> Dict[str, Any]:
        if not shutil.which("pactl"):
            raise SoundError("pactl is missing. Install your system's PulseAudio tools (libpulse).")
        try:
            info = json.loads(await run("pactl", "-f", "json", "info"))
        except ValueError as exc:
            raise SoundError("The sound system gave an answer this can't read.") from exc
        sinks = [s for s in await self._read("sinks") if is_connected(s)]
        sources = [s for s in await self._read("sources") if not s["name"].endswith(".monitor") and is_connected(s)]
        streams = await self._read("sink-inputs")
        outputs = {s["name"]: s.get("description") or s["name"] for s in sinks}
        inputs = {s["name"]: s.get("description") or s["name"] for s in sources}
        index = {s["name"]: s["index"] for s in sinks}
        system_out, system_in = info.get("default_sink_name") or "", info.get("default_source_name") or ""

        if self.settings["enabled"]:
            system_in = await self._choose_mic(inputs, system_in)

        playing: Dict[str, set] = {key: set() for key in CHANNELS}
        now, seen = set(), {}
        for stream in streams:
            props = stream.get("properties") or {}
            if is_plumbing(props):
                continue
            app = identify(props)
            now.add(app.key)
            seen[stream["index"]] = app
            known = self.settings["apps"].pop(app.key, None) or {"channel": None}
            self.settings["apps"][app.key] = {"name": app.name, "channel": known["channel"], "auto": app.channel}  # newest last
            channel = known["channel"] or app.channel
            if channel in CHANNELS:
                playing[channel].add(app.name)
            await self._apply(stream, channel if self.settings["enabled"] else OFF, index, system_out)
        self.applied = {k: v for k, v in self.applied.items() if k in seen}
        self._forget_old_apps(now)

        # Remember the names of chosen devices, to show them while they're away
        used = {c["output"] for c in self.settings["channels"].values()} | {self.settings["mic"]}
        names = {**self.settings["devices"], **outputs, **inputs}
        self.settings["devices"] = {k: names[k] for k in sorted(used) if k and k in names}

        mic = next((s for s in sources if s["name"] == system_in), None)
        own = bool(self.game) and self.game["id"] in self.settings["games"]
        return {
            "ready": True, "error": None, "enabled": self.settings["enabled"], "per_game": self.settings["per_game"],
            "game": {**self.game, "own": own} if self.game else None,
            "games": [{"id": k, "name": g["name"]} for k, g in self.settings["games"].items()],
            "channels": [{"id": key, "name": CHANNELS[key], **c, **self.volume(key), "apps": sorted(playing[key]), "away": bool(c["output"]) and c["output"] not in outputs}
                         for key, c in self.settings["channels"].items()],
            "mic": {"level": percent(mic.get("volume")), "muted": bool(mic.get("mute")), "input": self.settings["mic"], "current": system_in,
                    "away": bool(self.settings["mic"]) and self.settings["mic"] not in inputs} if mic else None,
            "apps": [{"key": k, "name": a["name"], "channel": a["channel"] or a["auto"], "auto": a["channel"] is None, "playing": k in now}
                     for k, a in sorted(self.settings["apps"].items(), key=lambda item: (item[0] not in now, item[0]))],
            "outputs": [{"id": k, "name": v} for k, v in outputs.items()], "inputs": [{"id": k, "name": v} for k, v in inputs.items()],
            "devices": dict(self.settings["devices"]), "output": system_out, "bluetooth": self.bluetooth,
        }

    async def _apply(self, stream: Dict[str, Any], channel: str, index: Dict[str, int], system_out: str) -> None:
        number = stream["index"]
        old = self.applied.get(number)
        if channel not in CHANNELS:
            if old and old["channel"] in CHANNELS:  # let go of it
                await self._set(number, 100, False)
                target = self._own_output(stream, index, system_out)
                if target in index:
                    await self._try("move-sink-input", str(number), target)
            self.applied[number] = {"channel": channel}
            return
        c = self.settings["channels"][channel]
        volume = self.volume(channel)
        given = (volume["level"], volume["muted"])
        if not old or old.get("given") != given:
            await self._set(number, *given)
        # A chosen output that's away: play where the system does, and go back when it returns
        target = c["output"] if c["output"] in index else self._own_output(stream, index, system_out)
        same = old and old.get("target") == target and old.get("sink") == stream.get("sink")
        tries = old.get("tries", 0) if same else 0
        if target in index and stream.get("sink") != index[target] and tries < MOVE_TRIES:
            await self._try("move-sink-input", str(number), target)
            tries += 1
            asyncio.get_running_loop().call_later(MOVE_CHECK_SECONDS, self.wake.set)  # a busy sound system can lose it
        self.applied[number] = {"channel": channel, "given": given, "target": target, "sink": stream.get("sink"), "tries": tries}

    @staticmethod
    def _own_output(stream: Dict[str, Any], index: Dict[str, int], system_out: str) -> str:
        """Where it plays if nobody chose here. Discord, for one, has its own setting, which DeckyCord can change too."""
        own = (stream.get("properties") or {}).get("target.object")
        return own if own in index else system_out

    async def _set(self, number: int, level: int, muted: bool) -> None:
        await self._try("set-sink-input-volume", str(number), f"{level}%")
        await self._try("set-sink-input-mute", str(number), str(int(muted)))

    async def _choose_mic(self, inputs: Dict[str, str], current: str) -> str:
        wanted = self.settings["mic"]
        if wanted not in inputs:
            wanted = ""
            if self.bluetooth and is_headset_mic(current):  # the headset's microphone is what costs the quality
                wanted = next((name for name in inputs if not is_headset_mic(name)), "")
        if wanted and wanted != current and await self._try("set-default-source", wanted):
            return wanted
        return current

    def _forget_old_apps(self, now: set) -> None:
        apps = self.settings["apps"]
        for key in [k for k, a in apps.items() if k not in now and a["channel"] is None] + [k for k in apps if k not in now]:
            if len(apps) <= MAX_APPS:
                return
            apps.pop(key, None)

    # -- what the user can change

    def _changed(self) -> None:
        self.wake.set()

    def set_enabled(self, on: bool) -> None:
        self.settings["enabled"] = bool(on)
        self._changed()

    def volume(self, channel: str) -> Dict[str, Any]:
        """The level and mute in use: the running game's, once it has its own."""
        game = self.settings["games"].get(self.game["id"]) if self.game and self.settings["per_game"] else None
        usual = self.settings["channels"][channel]
        return game["channels"][channel] if game else {"level": usual["level"], "muted": usual["muted"]}

    def _change_volume(self, channel: str, **change: Any) -> None:
        if self.game and self.settings["per_game"]:  # the first change in a game gives it volumes of its own
            games = self.settings["games"]
            own = {key: {**self.volume(key)} for key in CHANNELS}
            own[channel].update(change)
            games.pop(self.game["id"], None)
            games[self.game["id"]] = {"name": self.game["name"], "channels": own}
            while len(games) > MAX_GAMES:
                games.pop(next(iter(games)))
        else:
            self.settings["channels"][channel].update(change)
        self._changed()

    def set_level(self, channel: str, level: int) -> None:
        self._change_volume(channel, level=max(0, min(100, int(level))))

    def set_muted(self, channel: str, muted: bool) -> None:
        self._change_volume(channel, muted=bool(muted))

    def set_game(self, game_id: Optional[str], name: str = "") -> None:
        self.game = {"id": str(game_id), "name": str(name) or "This game"} if game_id else None
        self._changed()

    def set_per_game(self, on: bool) -> None:
        self.settings["per_game"] = bool(on)
        self._changed()

    def forget_game(self, game_id: str) -> None:
        """Back to the usual volumes."""
        self.settings["games"].pop(str(game_id), None)
        self._changed()

    def export(self, folder: Path) -> str:
        path = folder / f"DummyMixer-settings-{time.strftime('%Y-%m-%d')}.json"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"app": "DummyMixer", "settings": self.settings}, indent=1), encoding="utf-8")
        except OSError as exc:
            raise SoundError(f"The file couldn't be saved: {exc.strerror}") from exc
        return str(path)

    def restore(self, path: str) -> None:
        try:
            with open(path, encoding="utf-8") as f:
                data = json.loads(f.read(5_000_000))
        except (OSError, ValueError) as exc:
            raise SoundError("That file couldn't be read.") from exc
        if not isinstance(data, dict) or data.get("app") != "DummyMixer" or not isinstance(data.get("settings"), dict):
            raise SoundError("That isn't a DummyMixer settings file.")
        self.settings = clean_settings(data["settings"])
        self._changed()

    def set_channel_output(self, channel: str, output: str) -> None:
        self.settings["channels"][channel]["output"] = str(output)
        self._changed()

    def set_app_channel(self, key: str, channel: Optional[str]) -> None:
        if channel is not None and channel not in (*CHANNELS, OFF):
            raise ValueError(channel)
        if key in self.settings["apps"]:
            self.settings["apps"][key]["channel"] = channel
            self._changed()

    async def set_output(self, output: str) -> None:
        await run("pactl", "set-default-sink", output)
        self._changed()

    def set_mic(self, source: str) -> None:
        self.settings["mic"] = str(source)
        self._changed()

    async def set_mic_level(self, level: int) -> None:
        await run("pactl", "set-source-volume", "@DEFAULT_SOURCE@", f"{max(0, min(100, int(level)))}%")
        self._changed()

    async def set_mic_muted(self, muted: bool) -> None:
        await run("pactl", "set-source-mute", "@DEFAULT_SOURCE@", str(int(bool(muted))))
        self._changed()

    async def read_bluetooth(self) -> None:
        """WirePlumber 0.5 and newer can be told not to put a headset in its low-quality call mode."""
        self.bluetooth = None
        if shutil.which("wpctl"):
            try:
                found = re.search(r"\b(true|false)\b", re.sub(r"(?i)default[^\n]*", "", await run("wpctl", "settings", BLUETOOTH_SETTING)))
                self.bluetooth = found.group(1) == "false" if found else None
            except SoundError:
                pass  # an older one

    async def set_bluetooth(self, high_quality: bool) -> None:
        await run("wpctl", "settings", "--save", BLUETOOTH_SETTING, "false" if high_quality else "true")
        await self.read_bluetooth()
        self._changed()

    async def release(self) -> None:
        """Give every app its own volume back, for when the plugin is removed."""
        async with self.lock:
            self.settings["enabled"] = False
            await self._sync()
