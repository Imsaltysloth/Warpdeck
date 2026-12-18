# WarpDeck

A [Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader) plugin for **DroidDeck** on the **AYN Odin 3**. For each game it installs, configures and fully removes:

- **ReShade** (the build with full add-on support)
- **XPAR / FrameWarp**, xPoiler's asynchronous reprojection add-on, to cut perceived camera latency
- The **Steam launch options** the game needs (`WINEDLLOVERRIDES`, game-specific flags)
- Helpers such as **REFramework** where a game needs them

It works alongside DroidDeck's FSR 4.1 NPU upscaler and the game's FSR 3.1 frame generation or LSFG, and doesn't replace them:

```
FSR 4.1 (NPU, DroidDeck) → FSR 3.1 FG or LSFG → XPAR warp → display
```

> **Status: v0.1, early.** On an Odin 3, ReShade 6.9.0 (add-on build) loads in Metro 2033 Redux under FEX / Proton / Turnip, add-on support works, the Home key opens the menu, and Generic Depth finds the depth buffer. XPAR itself, and the plugin's own install flow, are not confirmed yet. See [docs/M0-spike.md](docs/M0-spike.md) and the brief in [docs/BRIEF.md](docs/BRIEF.md).

## What it does per game (DX11 / DX12, 64-bit)

1. Finds the main `.exe`, reads its PE header for arch and graphics API, and looks for FSR 3.1 / DLSS / Streamline and anti-cheat
2. Backs up anything it would overwrite into `.warpdeck_backup/`
3. Copies `ReShade64.dll` in as `dxgi.dll`, plus the XPAR files (`XPAR.addonfx` goes into `reshade-shaders/Shaders/`)
4. Writes `ReShade.ini` (effects off, add-ons on, gamepad navigation, `[FrameWarp]` section)
5. Sets launch options, merged with whatever you already had, e.g. `WINEDLLOVERRIDES="dxgi=n,b" %command% -novid`
6. Records everything in `.warpdeck_manifest.json` (mirrored in the plugin settings), so uninstall puts the folder back exactly as it was and restores your old launch options

## Install

Not in the Decky store. In Decky: Settings → General → turn on **Developer mode**, then Settings → Developer → **Install plugin from URL**, and paste the `WarpDeck.zip` link from the [latest release](https://github.com/Imsaltysloth/warpdeck/releases/latest).

Then in the Quick Access panel: pick the game, tap **Download ReShade** and **Download XPAR** (each one asks you to accept a notice first), then **Install**.

## Supported games

The list is seeded from XPAR's tested-games list in [`defaults/games.json`](defaults/games.json). Start with tier 1: Metro 2033 Redux, Resident Evil 2, Dark Souls Remastered, Hi-Fi Rush.

Not supported yet: Vulkan games, DX9 games, 32-bit games.

## Safety

- **Offline / single-player only.** Installs are blocked when anti-cheat files are found. A few offline-capable titles (Elden Ring, Halo MCC) are allowed after you confirm you'll play offline. WarpDeck never disables anti-cheat.
- **No third-party binaries in this repo.** ReShade comes from reshade.me, XPAR from its GitHub releases and REFramework from praydog's releases, all downloaded on the device. GitHub-hosted downloads are checked against the release's SHA-256 digest. ReShade can be pinned in `defaults/components.json`; otherwise its hash is recorded on first download.
- NVIDIA, AMD and Lossless Scaling files are never bundled.

## Known issues and open questions

Items marked `[VERIFY]` in the code are assumptions. The main ones:

- DroidDeck's Steam library path (candidates in `py_modules/warpdeck_core/detect.py`; add your own with `set_settings({"steam_roots": [...]})`)
- `SteamClient.Apps.SetAppLaunchOptions` / `RegisterForAppDetails` in DroidDeck's Steam client. If they're missing, the panel shows the launch options with a **Copy** button
- XPAR's `[FrameWarp]` ini key names. Only `ShowAllSettings` is documented, so the other panel settings are saved per game but you set them in the ReShade menu until M3 confirms the keys
- The XPAR release zip layout, and whether the ReShade setup `.exe` opens as a zip
- XPAR's Windows-only assumptions (hardware GPU scheduling, Realtime presenter priority) under Wine
- Which key DroidDeck can send to open the ReShade overlay (default: Home)
- REFramework for RE Requiem: the asset name is unknown. Put `dinput8.dll` into the plugin cache under `user/reframework/`

## Development

```bash
pnpm install
pnpm run build           # frontend → dist/
python -m pytest tests   # backend (runs off-device)
```

Layout: `main.py` is a thin Decky wrapper; all the logic is in `py_modules/warpdeck_core/` (`detect`, `components`, `installer`, `manifest`, `profiles`), which has no Decky imports so it can be tested anywhere.

## Licences

WarpDeck is **GPL-3.0-or-later** (see `LICENSE`), which is compatible with XPAR's GPL-3.0.

- XPAR / FrameWarp: GPL-3.0, https://github.com/xPoiler/Reshade-Asynchronous-Reprojection
- ReShade: https://reshade.me (downloaded, not redistributed)
- REFramework: MIT, https://github.com/praydog/REFramework
- Decky plugin template: BSD-3-Clause
