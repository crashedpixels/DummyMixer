import { ButtonItem, DropdownItem, Field, SidebarNavigation, ToggleField } from "@decky/ui";
import { FC } from "react";
import { FaGamepad, FaSave, FaThList, FaVolumeUp } from "react-icons/fa";
import { App, Device, MixerState, exportSettings, forgetGame, importSettings, setAppChannel, setBluetooth, setChannelOutput, setPerGame, useMixer } from "./api";
import { SETUP } from "./Panel";

const NAMES = { game: "Game", chat: "Chat", media: "Media", off: "Not controlled" };

const AppRow: FC<{ app: App }> = ({ app }) => (
  <DropdownItem
    label={app.name}
    description={app.playing ? "Playing now" : undefined}
    rgOptions={[
      { data: "auto", label: app.auto ? `Automatic (${NAMES[app.channel]})` : "Automatic" },
      ...Object.entries(NAMES).map(([data, label]) => ({ data, label })),
    ]}
    selectedOption={app.auto ? "auto" : app.channel}
    onChange={(o) => void setAppChannel(app.key, o.data === "auto" ? null : o.data)}
  />
);

const Apps: FC = () => {
  const state = useMixer();
  if (!state?.ready) return null;
  return (
    <>
      <Field focusable description="Choose which slider controls each app. New apps are sorted for you, and your choices are remembered. Voice chat built into a game is part of the game's sound." />
      {state.apps.length ? state.apps.map((app) => <AppRow key={app.key} app={app} />) : <Field focusable label="No apps yet" description="Apps appear here once they play sound." />}
    </>
  );
};

/** A chosen device stays in the list while it's disconnected. */
function options(state: MixerState, devices: Device[], chosen: string, system: string) {
  const list = [{ data: "", label: system }, ...devices.map((d) => ({ data: d.id, label: d.name }))];
  if (chosen && !devices.some((d) => d.id === chosen)) list.push({ data: chosen, label: `${state.devices[chosen] ?? chosen} (not connected)` });
  return list;
}

const Outputs: FC = () => {
  const state = useMixer();
  if (!state?.ready) return null;
  return (
    <>
      {state.channels.map((c) => (
        <DropdownItem
          key={c.id}
          label={c.name}
          description={c.away ? "Not connected, so it plays on the system output for now." : undefined}
          rgOptions={options(state, state.outputs, c.output, "System output")}
          selectedOption={c.output}
          onChange={(o) => void setChannelOutput(c.id, o.data)}
        />
      ))}
      {state.mic && (
        <DropdownItem
          label="Microphone"
          description={state.mic.away ? "Not connected, so the system's microphone is used for now." : undefined}
          rgOptions={options(state, state.inputs, state.mic.input, "System microphone")}
          selectedOption={state.mic.input}
          onChange={(o) => void setChannelOutput("mic", o.data)}
        />
      )}
      <Field focusable description="If a device disconnects, its sound moves to the system output. It moves back when the device returns." />
      {state.bluetooth !== null && (
        <ToggleField
          label="Keep Bluetooth in high quality"
          description={state.bluetooth ? "Uses another microphone, not the headset's." : "The headset's microphone works, but its sound quality drops while an app listens."}
          checked={state.bluetooth}
          onChange={(on) => void setBluetooth(on)}
        />
      )}
    </>
  );
};

const Games: FC = () => {
  const state = useMixer();
  if (!state?.ready) return null;
  return (
    <>
      <ToggleField
        label="Remember volumes for each game"
        description="Change a volume while a game runs, and it's kept for that game only. Other games and the home screen use the usual volumes."
        checked={state.per_game}
        onChange={(on) => void setPerGame(on)}
      />
      {state.games.map((g) => (
        <ButtonItem key={g.id} label={g.name} onClick={() => void forgetGame(g.id)}>Forget</ButtonItem>
      ))}
    </>
  );
};

const Backup: FC = () => (
  <>
    <ButtonItem label="Save settings to a file" description="Goes to your Documents folder. It replaces one saved earlier the same day." onClick={() => void exportSettings()}>Save</ButtonItem>
    <ButtonItem label="Load settings from a file" description="Replaces your volumes, app choices and outputs." onClick={() => void importSettings()}>Load</ButtonItem>
  </>
);

export const Setup: FC = () => (
  <SidebarNavigation
    title="DummyMixer"
    showTitle
    pages={[
      { title: "Apps", icon: <FaThList />, content: <Apps />, route: `${SETUP}/apps` },
      { title: "Outputs", icon: <FaVolumeUp />, content: <Outputs />, route: `${SETUP}/outputs` },
      { title: "Games", icon: <FaGamepad />, content: <Games />, route: `${SETUP}/games` },
      { title: "Backup", icon: <FaSave />, content: <Backup />, route: `${SETUP}/backup` },
    ]}
  />
);
