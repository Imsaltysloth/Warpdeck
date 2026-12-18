# M0 spike checklist (manual, on the Odin 3, no plugin)

Everything else depends on this. Stop and report if ReShade or XPAR won't load under FEX/Proton/Turnip.

## Metro 2033 Redux (appid 286690)

1. Find the game folder (record the full path): `steamapps/common/Metro 2033 Redux/`
2. Get `ReShade_Setup_<ver>_Addon.exe` from reshade.me, open it as a zip, take `ReShade64.dll`.
3. Copy it next to `metro.exe` as `dxgi.dll`.
4. Steam > Metro > Properties > Launch Options: `WINEDLLOVERRIDES="dxgi=n,b" %command%`
5. Launch. Confirm the ReShade banner appears and `ReShade.log` is written next to the exe.
6. Download `FrameWarp-<ver>.zip` from XPAR's releases. Copy `FrameWarp.addon64` and the presenter
   files next to the exe, `XPAR.addonfx` into `reshade-shaders/Shaders/`.
7. Relaunch. In ReShade: Add-ons > XPAR. Tick "Force a borderless window", restart.
8. Confirm XPAR sees depth and warps (Show original A/B toggle).

## Record

| Item | Value |
|---|---|
| Steam root path | |
| `compatdata/286690/pfx` path | |
| Can Decky's Python read/write the game folder? | |
| Key that opens the ReShade overlay from the gamepad | |
| Frame time without / with XPAR | |
| Decky version, `@decky/ui` / `@decky/api` match upstream? | |
| `SteamClient.Apps.SetAppLaunchOptions` present? | |
| `SteamClient.Apps.RegisterForAppDetails` returns `strLaunchOptions`? | |
| Does the ReShade setup .exe open as a zip? | |
| XPAR zip layout (top-level files / folders) | |
| `[FrameWarp]` key names XPAR saves to ReShade.ini | |
| Errors from XPAR re: GPU scheduling / Realtime priority under Wine | |

## Results so far (Odin 3, 2026-12-18)

| Item | Result |
|---|---|
| Steam library | `/mnt/droiddeck-sd/steamapps/` (SD card). Terminal runs as root in `/data/data/com.droiddeck.launcher/files/linuxfs` |
| ReShade setup .exe opens as a zip | Yes (`unzip` warns about 156160 extra bytes, then extracts) |
| ReShade 6.9.0 add-on build as `dxgi.dll` + `WINEDLLOVERRIDES="dxgi=n,b" %command%` | Loads. Banner shows; "No keyboard or mouse input available" clears once the game window is up |
| Menu key | Home works |
| Add-on support | Active (Generic Depth, Effect Runtime Sync listed) |
| Depth | Generic Depth picks a 1277x718 D24S8 buffer |
| Performance | ~75 fps in-game, CPU 59 °C / GPU 52 °C (86 °C CPU during logo/shader compile) |
| XPAR zip layout (2.4.0) | `FrameWarp-2.4.0/` → `FrameWarp.addon64`, `FrameWarp/FrameWarpPresenter.exe`, `XPAR.addonfx`, scripts/docs |
| XPAR loads / presenter starts under Wine | Not tested yet |
