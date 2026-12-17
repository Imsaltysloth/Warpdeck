import { callable } from "@decky/api";

export type Result<T> = { ok: true; result: T } | { ok: false; error: string; notice?: string };

export interface GameEntry {
  appid: number;
  name: string;
  install_dir: string;
  warpdeck_installed: boolean;
}

export interface Detection {
  appid: number;
  name: string;
  exe_path: string | null;
  exe_dir: string | null;
  arch: string | null;
  api: string;
  has_fsr31_fg: boolean;
  has_dlss: boolean;
  has_streamline: boolean;
  anticheat: string[];
  known_key: string | null;
  known_profile: {
    name?: string;
    tier?: number;
    notes?: string;
    offline_only?: boolean;
    needs?: string[];
    launch_flags?: string;
    fg?: string;
  } | null;
}

export interface XparSettings {
  reprojection: boolean;
  target_hz: number;
  auto_latency: string;
  auto_present_lead: boolean;
  present_lead_ms: number;
  prevent_gpu_queueing: boolean;
  use_game_hud_layer: boolean;
  force_borderless: boolean;
  show_all_settings: boolean;
  diagnostics: boolean;
}

export interface Profile {
  enabled: boolean;
  fg_mode: "fsr31" | "lsfg" | "none";
  acknowledged_anticheat: boolean;
  xpar: XparSettings;
  reshade: { overlay_key: number; disabled_addons: string[] };
  extra_launch_flags: string;
}

export interface Status {
  installed: boolean;
  components: Record<string, string>;
  launch_options_applied: string | null;
  target_dir: string | null;
  last_error: string | null;
}

export interface InstallResult {
  launch_options: string;
  components: Record<string, string>;
  files: string[];
  backups: string[];
  warnings: string[];
}

export interface ComponentInfo {
  name: string;
  version: string;
  sha256: string | null;
  verified_by?: string;
  dir: string;
}

export const listInstalledGames = callable<[], Result<{ games: GameEntry[]; count: number }>>("list_installed_games");
export const detectGame = callable<[appid: number], Result<Detection>>("detect_game");
export const getProfile = callable<[appid: number], Result<Profile>>("get_profile");
export const setProfile = callable<[appid: number, profile: Partial<Profile>], Result<Profile>>("set_profile");
export const getStatus = callable<[appid: number], Result<Status>>("get_status");
export const install = callable<[appid: number, currentLaunchOptions: string], Result<InstallResult>>("install");
export const uninstall = callable<[appid: number], Result<{ launch_options: string; warnings: string[] }>>("uninstall");
export const getNotices = callable<[], Record<string, string>>("get_notices");
export const componentStatus = callable<[], Record<string, ComponentInfo | null>>("component_status");
export const fetchComponent = callable<
  [name: string, version: string, acceptNotice: boolean, asset: string],
  Result<ComponentInfo>
>("fetch_component");
export const exportLogs = callable<[appid: number], Result<string>>("export_logs");

// ---------------------------------------------------------------- Steam ----
// [VERIFY] These SteamClient calls exist in DroidDeck's ARM64 Steam client.
declare const SteamClient: any;

export function steamLaunchApiAvailable(): boolean {
  try {
    return typeof SteamClient?.Apps?.SetAppLaunchOptions === "function";
  } catch {
    return false;
  }
}

export function getLaunchOptions(appid: number, timeoutMs = 1500): Promise<string> {
  return new Promise((resolve) => {
    let done = false;
    let reg: { unregister?: () => void } | undefined;
    const finish = (v: string) => {
      if (done) return;
      done = true;
      try { reg?.unregister?.(); } catch { /* ignore */ }
      resolve(v);
    };
    try {
      reg = SteamClient.Apps.RegisterForAppDetails(appid, (d: { strLaunchOptions?: string }) =>
        finish(d?.strLaunchOptions ?? ""),
      );
    } catch {
      finish("");
    }
    setTimeout(() => finish(""), timeoutMs);
  });
}

export function setLaunchOptions(appid: number, options: string): boolean {
  if (!steamLaunchApiAvailable()) return false;
  try {
    SteamClient.Apps.SetAppLaunchOptions(appid, options);
    return true;
  } catch {
    return false;
  }
}
