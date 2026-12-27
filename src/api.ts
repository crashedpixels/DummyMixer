import { addEventListener, callable, removeEventListener, toaster } from "@decky/api";
import { useEffect, useState } from "react";

export type ChannelId = "game" | "chat" | "media";
export interface Device { id: string; name: string }
export interface Channel { id: ChannelId; name: string; level: number; muted: boolean; output: string; apps: string[]; away: boolean }
export interface App { key: string; name: string; channel: ChannelId | "off"; auto: boolean; playing: boolean }
export interface Mic { level: number; muted: boolean; input: string; current: string; away: boolean }
export interface MixerState {
  ready: boolean;
  error: string | null;
  enabled: boolean;
  channels: Channel[];
  mic: Mic | null;
  apps: App[];
  outputs: Device[];
  inputs: Device[];
  /** Names of chosen devices, also while they're disconnected */
  devices: Record<string, string>;
  /** Where the system plays */
  output: string;
  /** true: headsets stay in high quality. null: this system can't choose */
  bluetooth: boolean | null;
}

/** Backend calls answer with an error to show, or null. */
function change<A extends unknown[]>(name: string) {
  const call = callable<A, string | null>(name);
  return async (...args: A) => {
    const error = await call(...args).catch((e: unknown) => String(e));
    if (error) toaster.toast({ title: "DummyMixer", body: error });
  };
}

export const setEnabled = change<[on: boolean]>("set_enabled");
export const setLevel = change<[channel: string, level: number]>("set_level");
export const setMuted = change<[channel: string, muted: boolean]>("set_muted");
export const setChannelOutput = change<[channel: string, output: string]>("set_channel_output");
export const setAppChannel = change<[key: string, channel: string | null]>("set_app_channel");
export const setOutput = change<[output: string]>("set_output");
export const setBluetooth = change<[highQuality: boolean]>("set_bluetooth");
const getState = callable<[], MixerState>("get_state");

export function useMixer(): MixerState | null {
  const [state, setState] = useState<MixerState | null>(null);
  useEffect(() => {
    let news = false;
    const listener = addEventListener<[MixerState]>("state", (s) => {
      news = true;
      setState(s);
    });
    getState().then((s) => { if (!news) setState(s); }).catch(() => {});
    return () => removeEventListener("state", listener);
  }, []);
  return state;
}
