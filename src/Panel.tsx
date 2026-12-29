import { ButtonItem, DialogButton, DropdownItem, Focusable, Navigation, PanelSection, PanelSectionRow, SliderField, ToggleField } from "@decky/ui";
import { ComponentType, FC, useEffect, useRef, useState } from "react";
import { FaCog, FaComments, FaGamepad, FaMicrophone, FaMicrophoneSlash, FaMusic, FaVolumeMute } from "react-icons/fa";
import { MixerState, forgetGame, setEnabled, setLevel, setMuted, setOutput, useMixer } from "./api";

export const SETUP = "/dummymixer";
const BAD = "#ec5f6c";
const ICONS: Record<string, ComponentType> = { game: FaGamepad, chat: FaComments, media: FaMusic, mic: FaMicrophone };

const ChannelIcon: FC<{ id: string; muted: boolean }> = ({ id, muted }) => {
  const Icon = ICONS[id];
  if (muted) return id === "mic" ? <FaMicrophoneSlash color={BAD} /> : <FaVolumeMute color={BAD} />;
  return <Icon />;
};

/** Follows your thumb, not the answers from the backend, which come in a little later. */
const Level: FC<{ id: string; label: string; about: string; level: number; muted: boolean }> = ({ id, label, about, level, muted }) => {
  const [shown, setShown] = useState(level);
  const moving = useRef<ReturnType<typeof setTimeout>>();
  const latest = useRef(level);
  latest.current = level;
  useEffect(() => { if (!moving.current) setShown(level); }, [level]);
  useEffect(() => () => clearTimeout(moving.current), []);
  return (
    <SliderField
      icon={<ChannelIcon id={id} muted={muted} />}
      label={muted ? `${label} (muted)` : label}
      description={about}
      value={shown}
      min={0}
      max={100}
      step={5}
      showValue
      onChange={(value) => {
        setShown(value);
        clearTimeout(moving.current);
        moving.current = setTimeout(() => { moving.current = undefined; setShown(latest.current); }, 1000);
        void setLevel(id, value);
      }}
    />
  );
};

/** A row of its own: left and right on a slider change its value, so a button beside it can't be reached. */
const Mutes: FC<{ items: { id: string; name: string; muted: boolean }[] }> = ({ items }) => (
  <Focusable flow-children="horizontal" style={{ display: "flex", gap: "4px", padding: "8px 0" }}>
    {items.map((c) => (
      <DialogButton
        key={c.id}
        aria-label={`${c.muted ? "Unmute" : "Mute"} ${c.name}`}
        onClick={() => void setMuted(c.id, !c.muted)}
        style={{ flex: 1, minWidth: 0, padding: "8px 2px", fontSize: "12px", display: "flex", flexDirection: "column", alignItems: "center", gap: "4px" }}
      >
        <ChannelIcon id={c.id} muted={c.muted} />
        {c.name}
      </DialogButton>
    ))}
  </Focusable>
);

const Controls: FC<{ state: MixerState }> = ({ state }) => {
  const mic = state.mic;
  const everything = [...state.channels, ...(mic ? [{ id: "mic", name: "Mic", muted: mic.muted }] : [])];
  return (
    <>
      <PanelSection title={state.per_game && state.game ? `Volume in ${state.game.name}` : "Volume"}>
        {state.channels.map((c) => (
          <PanelSectionRow key={c.id}>
            <Level id={c.id} label={c.name} about={c.apps.join(", ") || "Nothing playing"} level={c.level} muted={c.muted} />
          </PanelSectionRow>
        ))}
        {mic && (
          <PanelSectionRow>
            <Level id="mic" label="Mic" about={state.inputs.find((d) => d.id === mic.current)?.name ?? ""} level={mic.level} muted={mic.muted} />
          </PanelSectionRow>
        )}
      </PanelSection>
      <PanelSection title="Mute">
        <PanelSectionRow><Mutes items={everything} /></PanelSectionRow>
        {state.per_game && state.game?.own && (
          <PanelSectionRow>
            <ButtonItem layout="below" description="This game has its own Game, Chat and Media volume." onClick={() => void forgetGame(state.game!.id)}>Use the usual volumes</ButtonItem>
          </PanelSectionRow>
        )}
      </PanelSection>
      <PanelSection title="Output">
        <PanelSectionRow>
          <DropdownItem
            label="Playing on"
            layout="below"
            rgOptions={state.outputs.map((d) => ({ data: d.id, label: d.name }))}
            selectedOption={state.output}
            onChange={(o) => void setOutput(o.data)}
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem layout="below" icon={<FaCog />} onClick={() => { Navigation.Navigate(SETUP); Navigation.CloseSideMenus(); }}>Apps and outputs</ButtonItem>
        </PanelSectionRow>
      </PanelSection>
    </>
  );
};

export const Panel: FC = () => {
  const state = useMixer();
  if (!state?.ready) return <PanelSection><PanelSectionRow><div>{state?.error ?? "Starting…"}</div></PanelSectionRow></PanelSection>;
  return (
    <>
      {state.error && <PanelSection><PanelSectionRow><div style={{ color: BAD }}>{state.error}</div></PanelSectionRow></PanelSection>}
      {state.enabled && <Controls state={state} />}
      <PanelSection>
        <PanelSectionRow>
          <ToggleField label="Use DummyMixer" description={state.enabled ? undefined : "Every app plays at its own volume."} checked={state.enabled} onChange={(on) => void setEnabled(on)} />
        </PanelSectionRow>
      </PanelSection>
    </>
  );
};
