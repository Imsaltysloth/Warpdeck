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
