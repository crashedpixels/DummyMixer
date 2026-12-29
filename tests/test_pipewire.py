"""The mixer against a real PipeWire, with pretend headphones and TV. Skipped where PipeWire isn't installed."""
import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "py_modules"))
import dummymixer as dm  # noqa: E402

NEEDED = ("pipewire", "wireplumber", "pipewire-pulse", "pactl", "pacat", "dbus-daemon")


def pactl(*args):
    return subprocess.run(["pactl", *args], capture_output=True, text=True, check=True).stdout


def listed(what):
    return json.loads(pactl("-f", "json", "list", what) or "[]")


@unittest.skipUnless(all(map(shutil.which, NEEDED)), "needs PipeWire")
class RealSound(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        cls.old = dict(os.environ)
        for key in ("PULSE_SERVER", "WAYLAND_DISPLAY", "DISPLAY"):
            os.environ.pop(key, None)
        os.environ.update(XDG_RUNTIME_DIR=cls.dir.name, HOME=cls.dir.name, XDG_STATE_HOME=cls.dir.name + "/state", XDG_CONFIG_HOME=cls.dir.name + "/config")
        quiet = Path(cls.dir.name, "config/wireplumber/bluetooth.lua.d")  # WirePlumber 0.4 stops without a login manager
        quiet.mkdir(parents=True)
        (quiet / "51-off.lua").write_text("bluez_monitor.enabled = false\nbluez_midi_monitor.enabled = false\n")
        cls.servers = []
        bus = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address=1"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        cls.servers.append(bus)
        os.environ["DBUS_SESSION_BUS_ADDRESS"] = bus.stdout.readline().strip()
        for name in ("pipewire", "wireplumber", "pipewire-pulse"):
            cls.servers.append(subprocess.Popen([name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
            time.sleep(1)
        if cls.servers[2].poll() is not None:
            cls.tearDownClass()
            raise unittest.SkipTest("WirePlumber doesn't run here")
        for name in ("speakers", "tv"):
            cls.add_sink(name)
        pactl("set-default-sink", "speakers")

    @classmethod
    def tearDownClass(cls):
        for server in reversed(cls.servers):
            server.terminate()
            server.wait()
        cls.servers[0].stdout.close()
        os.environ.clear()
        os.environ.update(cls.old)
        cls.dir.cleanup()

    @staticmethod
    def add_sink(name):
        return pactl("load-module", "module-null-sink", f"sink_name={name}", f"sink_properties=device.description={name}").strip()

    async def asyncSetUp(self):
        pactl("set-default-sink", "speakers")
        self.players, self.states = [], []

        async def show(state):
            self.states.append(state)

        self.file = Path(tempfile.mkdtemp(dir=self.dir.name)) / "settings.json"
        self.mixer = dm.Mixer(self.file, show, lambda *_: None)
        await self.mixer.start()

    async def asyncTearDown(self):
        for p in self.players:
            p.kill()
            p.wait()
        await self.mixer.stop()

    def play(self, name, env=None, *options):
        self.players.append(subprocess.Popen(["pacat", "--playback", "--raw", f"--client-name={name}", *options, "/dev/zero"],
                                             stderr=subprocess.DEVNULL, env={**os.environ, **(env or {})}))
        return self.players[-1]

    @staticmethod
    def stream(name):
        sinks = {s["index"]: s["name"] for s in listed("sinks")}
        for s in listed("sink-inputs"):
            if s["properties"].get("application.name") == name:
                return dm.percent(s["volume"]), s["mute"], sinks.get(s["sink"])
        return None

    async def until(self, name, wanted):
        for _ in range(60):
            if self.stream(name) == wanted:
                return
            await asyncio.sleep(0.1)
        self.assertEqual(self.stream(name), wanted)

    async def known(self, key):
        for _ in range(60):
            if key in self.mixer.settings["apps"]:
                return
            await asyncio.sleep(0.1)
        self.fail(f"{key} wasn't noticed")

    async def test_each_channel_has_its_own_volume(self):
        self.mixer.set_level("game", 70)
        self.mixer.set_level("chat", 90)
        self.mixer.set_muted("media", True)
        self.play("Portal", {"SteamGameId": "620"})
        self.play("Discord")
        self.play("Firefox")
        await self.until("Portal", (70, False, "speakers"))
        await self.until("Discord", (90, False, "speakers"))
        await self.until("Firefox", (100, True, "speakers"))
        self.mixer.set_level("game", 25)
        await self.until("Portal", (25, False, "speakers"))
        self.assertEqual(self.stream("Discord")[0], 90)
        await asyncio.sleep(0.3)
        self.assertEqual({c["id"]: c["apps"] for c in self.states[-1]["channels"]}, {"game": ["Portal"], "chat": ["Discord"], "media": ["Firefox"]})

    async def test_a_game_brings_its_own_volumes(self):
        self.play("Vesktop")
        self.mixer.set_level("chat", 80)
        await self.until("Vesktop", (80, False, "speakers"))
        self.mixer.set_game("10", "Copper Run")
        self.mixer.set_level("chat", 30)
        await self.until("Vesktop", (30, False, "speakers"))
        self.mixer.set_game(None)
        await self.until("Vesktop", (80, False, "speakers"))
        self.mixer.set_game("10", "Copper Run")
        await self.until("Vesktop", (30, False, "speakers"))

    async def test_chat_on_headphones_survives_a_reconnect(self):
        headphones = self.add_sink("headphones")
        pactl("set-default-sink", "speakers")
        self.mixer.set_channel_output("chat", "headphones")
        self.play("Discord")
        self.play("Portal", {"SteamGameId": "620"})
        await self.until("Discord", (100, False, "headphones"))
        pactl("unload-module", headphones)
        await self.until("Discord", (100, False, "speakers"))
        await asyncio.sleep(0.3)
        chat = next(c for c in self.states[-1]["channels"] if c["id"] == "chat")
        self.assertTrue(chat["away"])
        self.assertEqual(self.states[-1]["devices"]["headphones"], "headphones")
        headphones = self.add_sink("headphones")
        pactl("set-default-sink", "speakers")
        await self.until("Discord", (100, False, "headphones"))
        await self.until("Portal", (100, False, "speakers"))
        pactl("unload-module", headphones)

    async def test_docking_moves_what_has_no_output_of_its_own(self):
        self.mixer.set_channel_output("chat", "speakers")
        self.play("Portal", {"SteamGameId": "620"})
        self.play("Discord")
        await self.until("Portal", (100, False, "speakers"))
        pactl("set-default-sink", "tv")
        await self.until("Portal", (100, False, "tv"))
        await self.until("Discord", (100, False, "speakers"))
        self.mixer.set_channel_output("chat", "")
        await self.until("Discord", (100, False, "tv"))
        pactl("set-default-sink", "speakers")
        await self.until("Discord", (100, False, "speakers"))
        await self.until("Portal", (100, False, "speakers"))

    async def test_an_output_chosen_in_the_app_itself_is_kept(self):
        self.mixer.set_level("chat", 60)
        self.play("Discord", None, "--device=tv")
        await self.until("Discord", (60, False, "tv"))
        self.mixer.set_channel_output("chat", "speakers")
        await self.until("Discord", (60, False, "speakers"))
        self.mixer.set_channel_output("chat", "")
        await self.until("Discord", (60, False, "tv"))

    async def test_moving_an_app_and_letting_go(self):
        self.mixer.set_level("chat", 30)
        self.play("Mystery")
        await self.known("mystery")
        self.mixer.set_app_channel("mystery", "chat")
        await self.until("Mystery", (30, False, "speakers"))
        self.mixer.set_app_channel("mystery", "off")
        await self.until("Mystery", (100, False, "speakers"))
        self.mixer.set_app_channel("mystery", None)
        self.mixer.set_level("media", 55)
        await self.until("Mystery", (55, False, "speakers"))
        self.mixer.set_enabled(False)
        await self.until("Mystery", (100, False, "speakers"))

    async def test_choice_is_remembered_when_the_app_returns(self):
        self.mixer.set_level("chat", 30)
        self.play("Mystery")
        await self.known("mystery")
        self.mixer.set_app_channel("mystery", "chat")
        await self.until("Mystery", (30, False, "speakers"))
        self.players[-1].kill()
        await self.until("Mystery", None)
        self.play("Mystery")
        await self.until("Mystery", (30, False, "speakers"))

    async def test_removing_the_plugin_gives_volumes_back(self):
        self.mixer.set_level("media", 20)
        self.play("Firefox")
        await self.until("Firefox", (20, False, "speakers"))
        await self.mixer.stop()
        other = dm.Mixer(self.file, self.mixer.on_change, lambda *_: None)
        await other.sync()
        await other.release()
        self.assertEqual(self.stream("Firefox"), (100, False, "speakers"))

    async def test_it_rests_when_nothing_happens(self):
        self.play("Firefox")
        await self.until("Firefox", (100, False, "speakers"))
        await asyncio.sleep(1)
        syncs, real = [], self.mixer._sync

        async def counted():
            syncs.append(1)
            return await real()

        self.mixer._sync = counted
        await asyncio.sleep(2)
        self.assertLessEqual(len(syncs), 1)


if __name__ == "__main__":
    unittest.main()
