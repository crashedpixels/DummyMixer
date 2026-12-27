import os
import sys
from pathlib import Path

import decky

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "py_modules"))
from dummymixer import Mixer, SoundError  # noqa: E402


class Plugin:
    mixer = None

    async def _main(self):
        async def show(state):
            await decky.emit("state", state)

        self.mixer = Mixer(Path(decky.DECKY_PLUGIN_SETTINGS_DIR) / "settings.json", show, decky.logger.info)
        await self.mixer.start()

    async def _unload(self):
        if self.mixer:
            await self.mixer.stop()

    async def _uninstall(self):
        # Decky unloads the plugin first, which keeps the volumes: that also happens at every shutdown
        async def nobody(state):
            pass

        mixer = Mixer(Path(decky.DECKY_PLUGIN_SETTINGS_DIR) / "settings.json", nobody, decky.logger.info)
        try:
            await mixer.sync()
            await mixer.release()
        except SoundError as exc:
            decky.logger.warning(f"Volumes weren't reset: {exc}")

    async def _change(self, change):
        """Answers with an error to show, or None."""
        if not self.mixer:
            return "DummyMixer is still starting."
        try:
            result = change(self.mixer)
            if result is not None:
                await result
        except SoundError as exc:
            return str(exc)
        return None

    async def get_state(self):
        return self.mixer.state if self.mixer else {"ready": False, "error": None}

    async def set_enabled(self, on):
        return await self._change(lambda m: m.set_enabled(on))

    async def set_level(self, channel, level):
        return await self._change(lambda m: m.set_mic_level(level) if channel == "mic" else m.set_level(channel, level))

    async def set_muted(self, channel, muted):
        return await self._change(lambda m: m.set_mic_muted(muted) if channel == "mic" else m.set_muted(channel, muted))

    async def set_channel_output(self, channel, output):
        return await self._change(lambda m: m.set_mic(output) if channel == "mic" else m.set_channel_output(channel, output))

    async def set_app_channel(self, key, channel):
        return await self._change(lambda m: m.set_app_channel(key, channel))

    async def set_output(self, output):
        return await self._change(lambda m: m.set_output(output))

    async def set_bluetooth(self, high_quality):
        return await self._change(lambda m: m.set_bluetooth(high_quality))
