# Agent Brief: "WarpDeck" Decky Loader plugin for DroidDeck (AYN Odin 3)

> Copy this whole file into a coding agent as its starting brief.
> Statements marked **[VERIFY]** are assumptions. Check them on the device or in the source before building on them.

---

## 1. Goal

Build a **Decky Loader plugin** that runs inside **DroidDeck** on an **AYN Odin 3** and, for each game, installs, configures and removes:

1. **ReShade** with full add-on support
2. **XPAR / FrameWarp**, xPoiler's open-source asynchronous reprojection add-on (GPL-3.0), to cut perceived camera latency
3. The **Steam launch options** each game needs (DLL overrides, game-specific flags)
4. Optionally, game helpers such as **REFramework** for Resident Evil Requiem

The plugin works alongside, and does not replace:

- **DroidDeck's built-in FSR 4.1 upscaler on the Hexagon NPU** (DroidDeck handles this; the plugin leaves it alone)
- The game's own **FSR 3.1 frame generation**, or **Lossless Scaling (LSFG)**

Target setup per game: `FSR 4.1 (NPU, DroidDeck) → FSR 3.1 frame gen or LSFG → XPAR warp → display`

---

## 2. Platform facts

| Item | Value |
|---|---|
| Device | AYN Odin 3, Snapdragon 8 Elite, Adreno 830 GPU, Hexagon NPU |
| OS | Android; DroidDeck runs on top of it (no root) |
| Steam | Valve's ARM64 Steam client in Big Picture mode |
| Windows games | Valve's ARM64 Proton, with FEX translating x86 to ARM64 |
| Graphics stack | DXVK (DX9–11) and vkd3d-proton (DX12) on the Turnip Vulkan driver |
| Plugin loader | Decky Loader, included in DroidDeck settings by default |
| DroidDeck upscaler | Intercepts DLSS/XeSS/FSR calls and upscales with FSR 4 / XeSS 3 / SGSR 2 on the GPU or NPU; off by default, per game |

**[VERIFY]** before writing install logic:

- Where DroidDeck keeps the Steam library, `steamapps/common`, and `compatdata/<appid>/pfx`
- Whether Decky's Python backend can read and write those paths
- Decky's version and whether `@decky/api` / `@decky/ui` match upstream
- Whether `SteamClient.Apps.SetAppLaunchOptions` exists in DroidDeck's Steam client

---

## 3. Upstream projects to read first

| Project | Why |
|---|---|
| Decky plugin template: https://github.com/SteamDeckHomebrew/decky-plugin-template | Plugin layout, build, Python/TS bridge |
| Decky wiki: https://wiki.deckbrew.xyz | API docs |
| XPAR / FrameWarp: https://github.com/xPoiler/Reshade-Asynchronous-Reprojection | The add-on; read its README, release notes, per-game notes, `install.bat` |
| chasmlol Frame Warp: https://github.com/chasmlol/reflex2-framewarp-reshade | Reference for prediction gating and frame-gen warping (MIT). NVIDIA-only, so don't ship it |
| DroidDeck: https://github.com/Droid-Deck/DroidDeck | How its upscaler hooks games, to avoid conflicts |
| Vela (Decky plugin, FSR 4 on NPU, armadaOS): https://github.com/zrprod9-cmyk/vela | Prior art for a Snapdragon Decky plugin with per-game profiles |
| ReShade: https://reshade.me | Use the build "with full add-on support" |

---

## 4. Licensing and safety rules (must follow)

- **Never bundle** NVIDIA files (`nvngx_*.dll`), AMD FSR DLLs, Lossless Scaling files, or game files. The user supplies them, or the plugin downloads from the official source after showing a notice.
- XPAR is **GPL-3.0**. If the plugin bundles or redistributes XPAR binaries, license the plugin GPL-3.0 and include XPAR's licence and source link. Otherwise download it from XPAR's GitHub releases at install time.
- ReShade: download from reshade.me at install time; don't bundle it unless its licence allows.
- **Offline / single-player only.** Show a warning and block installs for known anti-cheat titles. Never enable anything for online or matchmaking modes.
- Every change the plugin makes must be **fully reversible**. Keep a manifest of written files and backups of anything replaced.

---

## 5. Architecture

```
warpdeck/
├── plugin.json            # Decky metadata
├── package.json           # frontend build (rollup, @decky/ui, @decky/api)
├── main.py                # Python backend: file ops, profiles, downloads
├── py_modules/            # backend helpers (optional)
│   ├── installer.py       # ReShade/XPAR install & uninstall per game
│   ├── profiles.py        # load/save per-game JSON
│   ├── detect.py          # find game dir, exe, API (DX11/DX12/Vulkan), compatdata
│   └── manifest.py        # track files written, backups, rollback
├── defaults/
│   ├── games.json         # known-game database (see §7)
│   └── ReShade.ini.tmpl   # template ReShade config
└── src/
    ├── index.tsx          # Quick Access panel
    ├── GamePanel.tsx      # per-game toggles & settings
    └── api.ts             # callable() wrappers to backend
```

### Backend (`main.py`) methods

| Method | Purpose |
|---|---|
| `list_installed_games()` | Steam appids, names, install paths |
| `detect_game(appid)` | Returns `{exe_path, arch, api, has_fsr31_fg, known_profile}` |
| `install(appid, options)` | Installs ReShade, XPAR and helpers, writes the manifest, returns the launch options to apply |
| `uninstall(appid)` | Rolls back from the manifest |
| `get_profile(appid)` / `set_profile(appid, profile)` | Per-game settings |
| `get_status(appid)` | Installed, versions, last error |
| `fetch_component(name, version)` | Downloads ReShade/XPAR releases, checks SHA-256 |
| `export_logs()` | Zips ReShade.log, XPAR logs and the plugin log for bug reports |

### Frontend (Quick Access panel)

- Game picker: current running game by default, plus a list
- **WarpDeck: On/Off** toggle per game
- XPAR settings mirroring its ReShade menu: reprojection on/off, target Hz, auto latency, present lead (ms), prevent GPU queueing, "use game's HUD layer"
- Frame generation hint: "Use in-game FSR 3.1 FG" / "Use LSFG" / "None" (advisory text only)
- Warnings: anti-cheat, unknown game, Vulkan without DLSS (unsupported by XPAR)
- Buttons: **Install**, **Uninstall**, **Export logs**

Apply launch options through `SteamClient.Apps.SetAppLaunchOptions(appid, str)` **[VERIFY]**. Fall back to showing the string with a "copy" button.

---

## 6. Install logic per game (DX11 / DX12)

1. Find the folder containing the game's main `.exe` (64-bit only; XPAR needs 64-bit).
2. Back up any existing `dxgi.dll`, `ReShade.ini`, `ReShade64.dll` or `*.addon64` into `.warpdeck_backup/`.
3. Copy the ReShade add-on build as **`dxgi.dll`** next to the exe.
4. Copy `FrameWarp.addon64` (and any companion files XPAR's `install.bat` copies) next to the exe.
5. Write `ReShade.ini` from the template:
   - add-on support enabled
   - effects off by default (keep the GPU budget for XPAR)
   - menu key reachable on the Odin 3 (gamepad-friendly; **[VERIFY]** which key DroidDeck can send)
6. Build launch options, e.g.:
   `WINEDLLOVERRIDES="dxgi=n,b" %command%`
   then add game-specific flags from `games.json` (Expedition 33: `-slforcetagging -slviewextension`).
   If REFramework is needed, also add `dinput8=n,b`.
7. Record every written file in `manifest.json`.

**Not in MVP:** Vulkan games (XPAR needs DLSS there, and ReShade for Vulkan installs as a layer), DX9 games (would need a wrapper like dgVoodoo2).

---

## 7. Known-game database (`defaults/games.json`)

Seed from XPAR's tested-games list (v2.0.0). Fill in Steam appids **[VERIFY]**.

```json
{
  "metro_2033_redux":  { "api": "dx11", "notes": "Tick 'Force a borderless window' in XPAR, restart game", "tier": 1 },
  "resident_evil_2":   { "api": "dx11", "notes": "Works from picture; borderless", "tier": 1 },
  "re_requiem":        { "api": "dx12", "needs": ["REFramework"], "fg": "fsr31", "notes": "DRM crashes ReShade without REFramework", "tier": 2 },
  "expedition_33":     { "api": "dx12", "launch_flags": "-slforcetagging -slviewextension", "notes": "Streamline tagging; may fail on non-NVIDIA", "tier": 3 },
  "cyberpunk_2077":    { "api": "dx12", "fg": "fsr31", "tier": 2 },
  "dark_souls_remastered": { "api": "dx11", "tier": 1 },
  "hi_fi_rush":        { "api": "dx12", "tier": 1 },
  "re4_remake":        { "api": "dx12", "notes": "Built-in FSR 2", "tier": 2 },
  "elden_ring":        { "api": "dx12", "offline_only": true, "notes": "Launch without Easy Anti-Cheat; never online", "tier": 2 },
  "rdr2":              { "api": "dx12", "notes": "Disable ReShade Generic Depth add-on (menu crash)", "tier": 3 },
  "skyrim_se":         { "api": "dx11", "notes": "With Community Shaders FG, ReShade must be ReShade64.dll loaded by CS (pre-FG)", "tier": 2 },
  "halo_mcc":          { "api": "dx11", "offline_only": true, "notes": "Untested; EAC-off launch only", "tier": 4 }
}
```

Tier 1 = test first, 4 = experimental.

---

## 8. Build order (milestones)

**M0. Spike, no plugin (manual on device)**

- In **Metro 2033 Redux**: copy ReShade as `dxgi.dll`, set `WINEDLLOVERRIDES="dxgi=n,b" %command%`, confirm the ReShade overlay appears and `ReShade.log` is written.
- Add `FrameWarp.addon64`. Confirm it loads, sees depth, and warps.
- Write down: paths, Decky behaviour, menu key, frame-time cost.
- **Stop and report if ReShade or XPAR won't load under FEX/Proton/Turnip.** Everything else depends on this.

**M1. Plugin skeleton**

- Decky template builds and loads in DroidDeck; panel shows the running game's name and appid.

**M2. Install/uninstall for DX11**

- Backend install/uninstall with manifest and rollback; launch options applied.
- Test in Metro 2033 Redux and RE2.

**M3. Profiles and XPAR settings UI**

- Per-game JSON, settings written where XPAR reads them **[VERIFY]: ReShade.ini section or XPAR's own config**.

**M4. DX12 plus helpers**

- RE Requiem with REFramework; check FSR 3.1 FG + XPAR together.
- Then turn on DroidDeck's FSR 4.1 NPU upscaler and record whether all three coexist.

**M5. Polish**

- Anti-cheat block list, log export, component version checks and updates, README.

---

## 9. Known risks (flag findings early)

1. **Hook conflicts:** DroidDeck's upscaler intercepts DLSS/FSR calls, XPAR reads FSR/DLSS data, and FSR 3.1 FG controls present. The warp must run **after** frame generation. Test each pair before all three.
2. **Windows-only assumptions in XPAR:** hardware GPU scheduling, "Realtime" presenter GPU priority. These may behave differently or fail under Wine. Log and report.
3. **GPU budget:** XPAR runs on every display refresh. Keep ReShade effects off. Aim for a 50–60 fps base before FG.
4. **Game updates:** XPAR's Expedition 33 support switches off when the game's code changes. Show XPAR's status in the panel.
5. **Thermals:** the NPU and GPU share power. Offer a "base fps cap" hint.

---

## 10. Acceptance criteria for v0.1

- Installs into and fully uninstalls from Metro 2033 Redux and RE2, leaving no files behind
- XPAR loads and warps in at least one game on the Odin 3
- Per-game on/off survives reboot
- Clear error text when a step fails (missing exe, unsupported API, anti-cheat title)
- No third-party proprietary files bundled
- README covers install, supported games, known issues and licences

---

## 11. Report back after each milestone

- What worked and what didn't, with log excerpts
- Frame-time numbers with and without XPAR (DroidDeck/Steam overlay)
- Any **[VERIFY]** item now confirmed or disproved
- Proposed changes to this brief
