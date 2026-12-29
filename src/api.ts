import { addEventListener, callable, openFilePicker, removeEventListener, toaster } from "@decky/api";
import { Router } from "@decky/ui";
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
  per_game: boolean;
  /** The game that's running. own: it has volumes of its own */
  game: { id: string; name: string; own: boolean } | null;
  /** Games with volumes of their own */
  games: Device[];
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
export const setPerGame = change<[on: boolean]>("set_per_game");
export const forgetGame = change<[id: string]>("forget_game");
const setGame = callable<[id: string | null, name: string], string | null>("set_game");
const getUserHome = callable<[], string>("get_user_home");
const saveFile = callable<[], { path?: string; error?: string }>("export_settings");
const loadFile = change<[path: string]>("import_settings");

export async function exportSettings() {
  const { path, error } = await saveFile();
  toaster.toast({ title: "DummyMixer", body: path ? `Saved as ${path}` : error });
}

export async function importSettings() {
  const picked = await openFilePicker(0, `${await getUserHome()}/Documents`, true, true, undefined, ["json"]).catch(() => null);  // 0: a file
  if (picked) await loadFile(picked.realpath);
}

/** Keeps telling the backend which game is running. Returns how to stop. */
export function followGame(): () => void {
  let told: string | null | undefined;
  const look = async () => {
    const app = Router.MainRunningApp;
    const id = app ? String(app.appid) : null;
    if (id === told) return;
    const before = told;
    told = id;
    if (await setGame(id, app?.display_name ?? "").catch(String)) told = before;  // it's still starting: again next time
  };
  void look();
  const timer = setInterval(() => void look(), 2000);
  return () => clearInterval(timer);
}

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
