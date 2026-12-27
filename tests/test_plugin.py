"""main.py the way Decky runs it, with Decky and the sound system replaced."""
import asyncio
import importlib
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))


class PluginTest(unittest.IsolatedAsyncioTestCase):
    async def test_life(self):
        with tempfile.TemporaryDirectory() as folder:
            decky = types.SimpleNamespace(DECKY_PLUGIN_SETTINGS_DIR=folder, logger=mock.Mock(), emit=mock.AsyncMock())
            with mock.patch.dict(sys.modules, {"decky": decky}):
                sys.modules.pop("main", None)
                main = importlib.import_module("main")
            plugin = main.Plugin()
            self.assertFalse((await plugin.get_state())["ready"])
            self.assertIn("starting", await plugin.set_level("game", 5))
            dm = sys.modules["dummymixer"]
            with mock.patch.object(dm.shutil, "which", return_value=None):
                await plugin._main()
                self.assertIsNone(await plugin.set_level("game", 5))
                await asyncio.sleep(0.2)
                self.assertIn("pactl", (await plugin.get_state())["error"])
                decky.emit.assert_awaited()
                with mock.patch.object(dm, "run", mock.AsyncMock(side_effect=dm.SoundError("No such device"))):
                    self.assertEqual(await plugin.set_output("gone"), "No such device")
                await plugin._unload()
                await plugin._uninstall()
            self.assertIn('"level": 5', Path(folder, "settings.json").read_text())


if __name__ == "__main__":
    unittest.main()
