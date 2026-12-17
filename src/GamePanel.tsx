import {
  ButtonItem,
  ConfirmModal,
  DropdownItem,
  Field,
  PanelSection,
  PanelSectionRow,
  SliderField,
  ToggleField,
  showModal,
} from "@decky/ui";
import { toaster } from "@decky/api";
import { useCallback, useEffect, useState } from "react";
import * as api from "./api";

const LATENCY_OPTIONS = [
  { data: "balanced", label: "Balanced (clean edges)" },
  { data: "newest", label: "Newest input (more artifacts)" },
  { data: "none", label: "No latency change" },
  { data: "auto", label: "Auto" },
  { data: "1", label: "1 frame" },
  { data: "1/2", label: "1/2 frame" },
  { data: "1/4", label: "1/4 frame" },
  { data: "off", label: "Off" },
];

const FG_OPTIONS = [
  { data: "fsr31", label: "Use in-game FSR 3.1 FG" },
  { data: "lsfg", label: "Use Lossless Scaling (LSFG)" },
  { data: "none", label: "None" },
];

const FG_HINT: Record<string, string> = {
  fsr31: "Turn on FSR 3.1 frame generation in the game's settings. XPAR warps after it.",
  lsfg: "Run LSFG as usual. Check the order: XPAR must warp after frame generation.",
  none: "No frame generation. Aim for a 50–60 fps base.",
};

function confirm(title: string, body: string, ok = "Continue"): Promise<boolean> {
  return new Promise((resolve) => {
    showModal(
      <ConfirmModal
        strTitle={title}
        strDescription={body}
        strOKButtonText={ok}
        onOK={() => resolve(true)}
        onCancel={() => resolve(false)}
      />,
    );
  });
}

const toast = (body: string, title = "WarpDeck") => toaster.toast({ title, body });

export function GamePanel({ appid }: { appid: number }) {
  const [det, setDet] = useState<api.Detection | null>(null);
  const [profile, setProfileState] = useState<api.Profile | null>(null);
  const [status, setStatus] = useState<api.Status | null>(null);
  const [comps, setComps] = useState<Record<string, api.ComponentInfo | null>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [launchOpts, setLaunchOpts] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setError(null);
    const [d, p, s, c] = await Promise.all([
      api.detectGame(appid),
      api.getProfile(appid),
      api.getStatus(appid),
      api.componentStatus(),
    ]);
    if (d.ok) setDet(d.result); else setError(d.error);
    if (p.ok) setProfileState(p.result);
    if (s.ok) {
      setStatus(s.result);
      setLaunchOpts(s.result.launch_options_applied);
    }
    setComps(c);
  }, [appid]);

  useEffect(() => { void refresh(); }, [refresh]);

  const save = async (patch: Partial<api.Profile>) => {
    const r = await api.setProfile(appid, patch);
    if (r.ok) setProfileState(r.result);
  };
  const saveXpar = (patch: Partial<api.XparSettings>) =>
    profile && save({ xpar: { ...profile.xpar, ...patch } });

  const download = async (name: string) => {
    const notices = await api.getNotices();
    if (!(await confirm("Download " + name, notices[name] ?? "", "Download"))) return;
    setBusy(true);
    const r = await api.fetchComponent(name, "latest", true, "");
    setBusy(false);
    if (r.ok) toast(`${name} ${r.result.version} downloaded (${r.result.verified_by})`);
    else toast(r.error, "Download failed");
    await refresh();
  };

  const doInstall = async () => {
    if (!det) return;
    if (det.anticheat.length && det.known_profile?.offline_only && !profile?.acknowledged_anticheat) {
      const ok = await confirm(
        "Anti-cheat detected",
        "This game ships anti-cheat. Only use WarpDeck offline / single-player. " +
          "WarpDeck does not disable anti-cheat. Continue?",
        "Offline only",
      );
      if (!ok) return;
      await save({ acknowledged_anticheat: true });
    }
    setBusy(true);
    const current = await api.getLaunchOptions(appid);
    const r = await api.install(appid, current);
    setBusy(false);
    if (!r.ok) {
      setError(r.error);
      toast(r.error, "Install failed");
      return;
    }
    setLaunchOpts(r.result.launch_options);
    const applied = api.setLaunchOptions(appid, r.result.launch_options);
    toast(applied ? "Installed. Launch options set." : "Installed. Set the launch options shown below.");
    r.result.warnings.forEach((w) => toast(w, "Warning"));
    await refresh();
  };

  const doUninstall = async () => {
    setBusy(true);
    const r = await api.uninstall(appid);
    setBusy(false);
    if (!r.ok) {
      setError(r.error);
      toast(r.error, "Uninstall failed");
      return;
    }
    const restored = api.setLaunchOptions(appid, r.result.launch_options);
    setLaunchOpts(restored ? null : r.result.launch_options);
    toast(restored ? "Removed. Launch options restored." : "Removed. Restore your launch options by hand.");
    r.result.warnings.forEach((w) => toast(w, "Warning"));
    await refresh();
  };

  const doExport = async () => {
    const r = await api.exportLogs(appid);
    toast(r.ok ? `Saved to ${r.result}` : r.error, "Logs");
  };

  const copy = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      toast("Copied");
    } catch {
      toast("Couldn't copy; type it into Steam > Properties > Launch Options");
    }
  };

  if (!det) {
    return (
      <PanelSection title="Game">
        <PanelSectionRow><Field label={error ?? "Loading…"} /></PanelSectionRow>
      </PanelSection>
    );
  }

  const known = det.known_profile;
  const warnings: string[] = [];
  if (det.anticheat.length) warnings.push(`Anti-cheat: ${det.anticheat.slice(0, 2).join(", ")}${known?.offline_only ? " (offline only)" : " — install blocked"}`);
  if (!known) warnings.push("Unknown game: not on XPAR's tested list.");
  if (det.api === "vulkan") warnings.push(det.has_dlss ? "Vulkan: not supported in this version." : "Vulkan without DLSS: unsupported by XPAR.");
  if (det.api === "dx9") warnings.push("DirectX 9: not supported.");
  if (det.arch && det.arch !== "x64") warnings.push(`${det.arch} exe: XPAR needs 64-bit.`);
  if (!det.exe_path) warnings.push("Main .exe not found.");
  if (known?.needs?.includes("REFramework") && !comps.reframework) warnings.push("Needs REFramework: put dinput8.dll in the plugin cache under user/reframework/.");

  const installed = !!status?.installed;
  const ready = !!comps.reshade && !!comps.xpar;

  return (
    <>
      <PanelSection title={det.name}>
        <PanelSectionRow>
          <Field label="Detected" description={`${det.api.toUpperCase()} · ${det.arch ?? "?"}${det.has_fsr31_fg ? " · FSR 3.1" : ""}${det.has_dlss ? " · DLSS" : ""}${known?.tier ? ` · tier ${known.tier}` : ""}`} />
        </PanelSectionRow>
        {known?.notes && <PanelSectionRow><Field label="Notes" description={known.notes} /></PanelSectionRow>}
        {warnings.map((w) => (
          <PanelSectionRow key={w}><Field label="⚠" description={w} /></PanelSectionRow>
        ))}
        {error && <PanelSectionRow><Field label="Error" description={error} /></PanelSectionRow>}
        {status?.last_error && !error && <PanelSectionRow><Field label="Last error" description={status.last_error} /></PanelSectionRow>}
        <PanelSectionRow>
          <ToggleField
            label="WarpDeck"
            description={installed ? `ReShade ${status?.components.reshade} · XPAR ${status?.components.xpar}` : "Off"}
            checked={installed}
            disabled={busy || (!installed && !ready)}
            onChange={(v) => void (v ? doInstall() : doUninstall())}
          />
        </PanelSectionRow>
      </PanelSection>

      <PanelSection title="Components">
        <PanelSectionRow>
          <ButtonItem layout="below" disabled={busy} onClick={() => void download("reshade")}
            description={comps.reshade ? `Cached: ${comps.reshade.version}` : "Not downloaded"}>
            {comps.reshade ? "Update ReShade" : "Download ReShade"}
          </ButtonItem>
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem layout="below" disabled={busy} onClick={() => void download("xpar")}
            description={comps.xpar ? `Cached: ${comps.xpar.version}` : "Not downloaded"}>
            {comps.xpar ? "Update XPAR" : "Download XPAR"}
          </ButtonItem>
        </PanelSectionRow>
      </PanelSection>

      {profile && (
        <PanelSection title="XPAR">
          <PanelSectionRow>
            <Field label="Applied" description="Saved per game. Only settings XPAR's README documents are written to ReShade.ini so far; set the rest in the ReShade menu (Add-ons > XPAR)." />
          </PanelSectionRow>
          <PanelSectionRow>
            <ToggleField label="Reprojection" checked={profile.xpar.reprojection} onChange={(v) => void saveXpar({ reprojection: v })} />
          </PanelSectionRow>
          <PanelSectionRow>
            <SliderField label="Target Hz" description="0 = display refresh" value={profile.xpar.target_hz} min={0} max={144} step={1} showValue
              onChange={(v) => void saveXpar({ target_hz: v })} />
          </PanelSectionRow>
          <PanelSectionRow>
            <DropdownItem label="Auto latency" rgOptions={LATENCY_OPTIONS} selectedOption={profile.xpar.auto_latency}
              onChange={(o) => void saveXpar({ auto_latency: o.data as string })} />
          </PanelSectionRow>
          <PanelSectionRow>
            <ToggleField label="Automatic present lead" checked={profile.xpar.auto_present_lead} onChange={(v) => void saveXpar({ auto_present_lead: v })} />
          </PanelSectionRow>
          {!profile.xpar.auto_present_lead && (
            <PanelSectionRow>
              <SliderField label="Present lead (ms)" value={profile.xpar.present_lead_ms} min={0} max={8} step={0.25} showValue
                onChange={(v) => void saveXpar({ present_lead_ms: v })} />
            </PanelSectionRow>
          )}
          <PanelSectionRow>
            <ToggleField label="Prevent GPU queueing" checked={profile.xpar.prevent_gpu_queueing} onChange={(v) => void saveXpar({ prevent_gpu_queueing: v })} />
          </PanelSectionRow>
          <PanelSectionRow>
            <ToggleField label="Use game's HUD layer" checked={profile.xpar.use_game_hud_layer} onChange={(v) => void saveXpar({ use_game_hud_layer: v })} />
          </PanelSectionRow>
          <PanelSectionRow>
            <ToggleField label="Force borderless window" checked={profile.xpar.force_borderless} onChange={(v) => void saveXpar({ force_borderless: v })} />
          </PanelSectionRow>
          <PanelSectionRow>
            <ToggleField label="Show all XPAR settings" description="Writes ShowAllSettings=1 on next install" checked={profile.xpar.show_all_settings} onChange={(v) => void saveXpar({ show_all_settings: v })} />
          </PanelSectionRow>
        </PanelSection>
      )}

      {profile && (
        <PanelSection title="Frame generation">
          <PanelSectionRow>
            <DropdownItem label="Mode (advice only)" rgOptions={FG_OPTIONS} selectedOption={profile.fg_mode}
              onChange={(o) => void save({ fg_mode: o.data as api.Profile["fg_mode"] })} />
          </PanelSectionRow>
          <PanelSectionRow><Field description={FG_HINT[profile.fg_mode]} /></PanelSectionRow>
        </PanelSection>
      )}

      <PanelSection title="Actions">
        {launchOpts && (
          <PanelSectionRow>
            <ButtonItem layout="below" description={launchOpts} onClick={() => void copy(launchOpts)}>Copy launch options</ButtonItem>
          </PanelSectionRow>
        )}
        <PanelSectionRow>
          <ButtonItem layout="below" disabled={busy || !ready} onClick={() => void doInstall()}>
            {installed ? "Reinstall" : "Install"}
          </ButtonItem>
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem layout="below" disabled={busy || !installed} onClick={() => void doUninstall()}>Uninstall</ButtonItem>
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem layout="below" onClick={() => void doExport()}>Export logs</ButtonItem>
        </PanelSectionRow>
      </PanelSection>
    </>
  );
}
