"""Rules that need no sound system."""
import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent / "py_modules"))
import dummymixer as dm  # noqa: E402


def props(name="", binary="", **more):
    return {"application.name": name, "application.process.binary": binary, **more}


class Identify(unittest.TestCase):
    def check(self, wanted_name, wanted_channel, *args, **more):
        app = dm.identify(props(*args, **more))
        self.assertEqual((app.name, app.channel), (wanted_name, wanted_channel))

    def test_known_apps(self):
        self.check("Discord", "chat", "WEBRTC VoiceEngine", "Discord")
        self.check("Vesktop", "chat", "Chromium", "vesktop.bin")
        self.check("Firefox", "media", "Firefox", "firefox-bin")
        self.check("Spotify", "media", "spotify", "spotify")

    def test_flatpak_id_names_the_app(self):
        self.check("Discord", "chat", "Chromium", "electron", **{"pipewire.access.portal.app_id": "com.discordapp.Discord"})

    def test_browser_started_from_steam_is_media(self):
        with mock.patch.object(dm, "is_game", return_value=True):
            self.check("Firefox", "media", "Firefox", "firefox", **{"application.process.id": "5"})

    def test_games(self):
        self.check("EldenRing", "game", "EldenRing.exe", "wine64-preloader")
        with mock.patch.object(dm, "is_game", return_value=True):
            self.check("hades", "game", "SDL Application", "hades.x86_64", **{"application.process.id": "5"})

    def test_wine_game_with_a_library_name(self):
        with mock.patch.object(dm, "proc_file", return_value=b"C:\\Games\\Portal\\portal2.exe\0-novid\0"):
            self.check("portal2", "game", "FMOD Ex App", "wine64-preloader", **{"application.process.id": "5"})

    def test_steam(self):
        self.check("Steam menus", "off", "Steam", "steam")
        self.check("Steam menus", "off", "Chromium", "steamwebhelper")
        self.check("Steam voice chat", "chat", "WEBRTC VoiceEngine", "steamwebhelper")

    def test_a_lost_move_is_repeated_but_not_forever(self):
        async def go():
            async def nobody(state):
                pass

            mixer = dm.Mixer(Path("/nonexistent/settings.json"), nobody)
            mixer.settings["channels"]["chat"]["output"] = "headphones"
            index = {"speakers": 1, "headphones": 2}
            stream = {"index": 7, "sink": 1, "properties": props("Discord")}
            with mock.patch.object(dm, "run", mock.AsyncMock(return_value="")) as run:
                def moves():
                    return sum("move-sink-input" in call.args for call in run.await_args_list)

                await mixer._apply(stream, "chat", index, "speakers")
                await mixer._apply(stream, "chat", index, "speakers")
                self.assertEqual(moves(), 2)
                for _ in range(20):
                    await mixer._apply(stream, "chat", index, "speakers")
                self.assertEqual(moves(), dm.MOVE_TRIES)
                await mixer._apply({**stream, "sink": 2}, "chat", index, "speakers")
                self.assertEqual(moves(), dm.MOVE_TRIES)

        asyncio.run(go())

    def test_speaker_tuning_is_left_alone(self):
        self.assertTrue(dm.is_plumbing(props("x", "pipewire", **{"node.link-group": "filter-chain-1"})))
        self.assertTrue(dm.is_plumbing({"node.name": "loopback"}))
        self.assertFalse(dm.is_plumbing(props("Firefox")))


class Settings(unittest.TestCase):
    def test_damaged_settings_still_work(self):
        for bad in (None, [], "x", {"channels": 3, "apps": [1], "devices": 0}, {"channels": {"game": {"level": "loud", "output": 4}}, "apps": {"a": 1}}):
            s = dm.clean_settings(bad)
            self.assertEqual(s["channels"]["game"], {"level": 100, "muted": False, "output": ""})
            self.assertEqual(s["apps"], {})
        self.assertEqual(dm.clean_settings({"channels": {"chat": {"level": 400}}})["channels"]["chat"]["level"], 100)

    def test_unplugged_hdmi_does_not_count(self):
        hdmi = {"active_port": "hdmi-0", "ports": [{"name": "hdmi-0", "availability": "not available"}]}
        self.assertFalse(dm.is_connected(hdmi))
        self.assertTrue(dm.is_connected({"active_port": None, "ports": []}))
        self.assertTrue(dm.is_connected({"active_port": "a", "ports": [{"name": "a", "availability": "availability unknown"}]}))


class Offline(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.file = Path(self.dir.name) / "s" / "settings.json"
        self.mixer = dm.Mixer(self.file, mock.AsyncMock(), lambda *_: None)

    async def test_settings_are_kept(self):
        self.mixer.set_level("chat", 40)
        self.mixer.settings["apps"]["foo"] = {"name": "Foo", "channel": None, "auto": "media"}
        self.mixer.set_app_channel("foo", "chat")
        self.mixer.save()
        again = dm.Mixer(self.file, mock.AsyncMock())
        self.assertEqual(again.settings["channels"]["chat"]["level"], 40)
        self.assertEqual(again.settings["apps"]["foo"]["channel"], "chat")

    async def test_old_apps_are_forgotten_but_choices_last_longest(self):
        apps = self.mixer.settings["apps"]
        apps["mine"] = {"name": "Mine", "channel": "chat", "auto": "media"}
        for i in range(100):
            apps[f"a{i}"] = {"name": "A", "channel": None, "auto": "media"}
        self.mixer._forget_old_apps(set())
        self.assertEqual(len(apps), dm.MAX_APPS)
        self.assertIn("mine", apps)

    async def test_bluetooth_setting(self):
        answers = {"Value: false": True, "bluetooth.autoswitch-to-headset-profile\n  Default: true\n  Value: false (Saved: false)": True, "Value: true": False}
        with mock.patch.object(dm.shutil, "which", return_value="/usr/bin/wpctl"):
            for text, wanted in answers.items():
                with mock.patch.object(dm, "run", mock.AsyncMock(return_value=text)):
                    await self.mixer.read_bluetooth()
                    self.assertIs(self.mixer.bluetooth, wanted, text)
            with mock.patch.object(dm, "run", mock.AsyncMock(side_effect=dm.SoundError("no"))):
                await self.mixer.read_bluetooth()
                self.assertIsNone(self.mixer.bluetooth)

    async def test_headset_mic_is_avoided_only_in_high_quality(self):
        inputs = {"bluez_input.1": "Headset", "alsa_input.1": "Built-in"}
        with mock.patch.object(dm, "run", mock.AsyncMock(return_value="")):
            self.mixer.bluetooth = False
            self.assertEqual(await self.mixer._choose_mic(inputs, "bluez_input.1"), "bluez_input.1")
            self.mixer.bluetooth = True
            self.assertEqual(await self.mixer._choose_mic(inputs, "bluez_input.1"), "alsa_input.1")
            self.mixer.set_mic("bluez_input.1")
            self.assertEqual(await self.mixer._choose_mic(inputs, "bluez_input.1"), "bluez_input.1")

    async def test_missing_pactl_is_explained(self):
        with mock.patch.object(dm.shutil, "which", return_value=None), self.assertRaisesRegex(dm.SoundError, "pactl"):
            await self.mixer.sync()


if __name__ == "__main__":
    unittest.main()
