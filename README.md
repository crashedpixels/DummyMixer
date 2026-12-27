# DummyMixer

Game, Chat and Media volume for SteamOS Gaming Mode. It's a [Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader) plugin, so you never have to open Desktop Mode to turn your friends up or your music down.

> Early version (0.1.0). It's tested against a real PipeWire with simulated devices, but not yet on a Steam Deck.

- **Separate volumes** for Game, Chat, Media and your microphone, with mute buttons.
- **Apps are sorted for you.** Games go to Game; Discord, Vesktop and TeamSpeak to Chat; browsers and Spotify to Media. Change any of them under **Apps and outputs**, and it's remembered.
- **Each on its own output**, such as the game on the TV and chat on your headphones.
- **Survives unplugging.** If a chosen device disconnects, its sound moves to the system output, and moves back when the device returns.
- **Keep Bluetooth in high quality** stops a headset from dropping to call quality when an app uses the microphone. Shown only if the system supports it (WirePlumber 0.5 or newer).

## Good to know
- **Voice chat built into a game** is part of the game's sound, so the Game slider controls it.
- **DeckyCord 2** plays calls through the Discord app, so calls use the Chat slider. Discord's own output device, which DeckyCord can set, is kept unless you choose an output for Chat here.
- **Steam's menu sounds** aren't changed. Steam voice chat should land in Chat, but that still needs checking on a Deck.
- **Turn off Use DummyMixer** and every app that's open goes back to full volume. Removing the plugin does the same.

## Install
1. In Decky's settings, turn on **Developer mode**.
2. Open **Developer > Install Plugin from ZIP File** and choose `DummyMixer-installable.zip`.

## How it works
There are no virtual devices. `py_modules/dummymixer.py` listens to PipeWire through `pactl` and gives each app's stream its channel's volume and output. Nothing sits between the app and your headphones, so there's no added delay, and sound keeps playing if the plugin stops.

| File | What it is |
|---|---|
| `py_modules/dummymixer.py` | The mixer: recognizes apps, sets volumes and outputs |
| `main.py` | What the Gaming Mode screens can call |
| `src/Panel.tsx` | The Quick Access Menu panel |
| `src/Setup.tsx` | The **Apps and outputs** page |

## Development
```bash
./package-zip.sh                           # builds the ZIP; needs Node 18+ and pnpm
python3 -m unittest discover -s tests -v   # the PipeWire tests are skipped if it isn't installed
```
