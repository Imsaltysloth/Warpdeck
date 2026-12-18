"""Install / uninstall ReShade + XPAR (+ helpers) into one game, reversibly."""
from __future__ import annotations

import os
import re
import shlex
from string import Template
from typing import Optional

from .manifest import Manifest, Transaction, rollback
from . import components as comp

SUPPORTED_APIS = {"dx11", "dx12"}
XPAR_SKIP = re.compile(r"(\.bat|\.ps1|\.cmd|\.md|^readme.*|^changelog.*|^license(\..*)?|^third_party_notices.*)$", re.I)

# XPAR keeps its per-game settings in ReShade.ini under [FrameWarp].
# Only keys confirmed in XPAR's README are written. The rest are [VERIFY]
# (M3): read them from a ReShade.ini that XPAR itself saved, then fill in.
XPAR_INI_KEYS = {
    "show_all_settings": "ShowAllSettings",
    # "reprojection":         None,
    # "auto_latency":         None,
    # "auto_present_lead":    None,
    # "present_lead_ms":      None,
    # "prevent_gpu_queueing": None,
    # "use_game_hud_layer":   None,
    # "force_borderless":     None,
}


class InstallError(RuntimeError):
    pass


# ------------------------------------------------------------ preflight ----
def preflight(det: dict, profile: dict) -> list:
    """Return blocking errors (empty list = OK to install)."""
    errs = []
    known = det.get("known_profile") or {}
    if not det.get("exe_path"):
        errs.append("Couldn't find the game's main .exe.")
    elif det.get("arch") != "x64":
        errs.append(f"Game exe is {det.get('arch') or 'unknown'}; XPAR needs a 64-bit (x64) game.")
    api = det.get("api")
    if api == "vulkan":
        errs.append("Vulkan games aren't supported yet: ReShade installs as a Vulkan layer there, "
                    "which may not load under Proton.")
    elif api == "dx9":
        errs.append("DirectX 9 games aren't supported (would need a wrapper such as dgVoodoo2).")
    elif api not in SUPPORTED_APIS:
        errs.append(f"Unsupported or unknown graphics API: {api}.")
    if det.get("anticheat"):
        if not known.get("offline_only"):
            errs.append("Anti-cheat found (" + ", ".join(det["anticheat"][:3]) + "). Install blocked.")
        elif not profile.get("acknowledged_anticheat"):
            errs.append("This game has anti-cheat. Confirm you'll only play offline/single-player to continue.")
    return errs


# ------------------------------------------------------------ launch opts --
_WDO = re.compile(r'WINEDLLOVERRIDES=("([^"]*)"|\'([^\']*)\'|(\S*))')


def build_launch_options(existing: str, overrides: list, flags: str = "") -> str:
    existing = (existing or "").strip()
    if "%command%" in existing:
        pre, post = existing.split("%command%", 1)
    else:
        pre, post = "", existing

    entries = []
    m = _WDO.search(pre)
    if m:
        val = next(g for g in m.groups()[1:] if g is not None)
        entries = [e for e in val.split(";") if e]
        pre = (pre[:m.start()] + pre[m.end():])
    names = {e.split("=")[0] for e in entries}
    for o in overrides:
        n = o.split("=")[0]
        if n in names:
            entries = [e for e in entries if e.split("=")[0] != n]
        entries.append(o)
    pre_parts = [p for p in [f'WINEDLLOVERRIDES="{";".join(entries)}"' if entries else "", pre.strip()] if p]

    post_tokens = shlex.split(post) if post.strip() else []
    for f in shlex.split(flags or ""):
        if f not in post_tokens:
            post_tokens.append(f)
    post_s = " ".join(shlex.quote(t) for t in post_tokens)
    return " ".join(p for p in [" ".join(pre_parts), "%command%", post_s] if p)


# ------------------------------------------------------------ ini ----------
def render_reshade_ini(template: str, profile: dict) -> str:
    rs = profile.get("reshade", {})
    xp = profile.get("xpar", {})
    lines = ["[FrameWarp]"]
    for k, ini_key in XPAR_INI_KEYS.items():
        if ini_key and k in xp:
            v = xp[k]
            lines.append(f"{ini_key}={int(v) if isinstance(v, bool) else v}")
    return Template(template).safe_substitute(
        disabled_addons=",".join(rs.get("disabled_addons", [])),
        overlay_key=int(rs.get("overlay_key", 36)),
        xpar_section="\n".join(lines) + "\n",
    )


# ------------------------------------------------------------ install ------
def _xpar_files(xpar_dir: str) -> list:
    """(src, rel_dest) pairs.

    Confirmed with FrameWarp-2.4.0.zip: one versioned "FrameWarp-x.y.z/" folder
    (stripped) holding FrameWarp.addon64, FrameWarp/FrameWarpPresenter.exe and
    XPAR.addonfx (goes to reshade-shaders/Shaders/).
    """
    entries = [e for e in os.listdir(xpar_dir) if not e.startswith(".")]
    root = xpar_dir
    if (len(entries) == 1 and os.path.isdir(os.path.join(xpar_dir, entries[0]))
            and re.match(r"framewarp-\d", entries[0], re.I)):
        root = os.path.join(xpar_dir, entries[0])
    pairs = []
    for dp, _d, files in os.walk(root):
        for f in files:
            if f.startswith(".") or XPAR_SKIP.search(f):
                continue
            src = os.path.join(dp, f)
            rel = os.path.relpath(src, root)
            if f.lower().endswith(".addonfx") or f.lower() == "xpar.fx":
                rel = os.path.join("reshade-shaders", "Shaders", f)
            pairs.append((src, rel))
    if not any(r.lower().endswith(".addon64") for _s, r in pairs):
        raise InstallError("No .addon64 file found in the XPAR download.")
    return pairs


def install(
    det: dict,
    profile: dict,
    components: dict,
    ini_template: str,
    mirror_dir: str,
    current_launch_options: str = "",
) -> dict:
    errs = preflight(det, profile)
    if errs:
        raise InstallError(" ".join(errs))
    known = det.get("known_profile") or {}
    target = det["exe_dir"]
    appid = det["appid"]

    warnings = []
    prev = Manifest.find(appid, target, mirror_dir)
    if prev:
        current_launch_options = prev.launch_options_before or ""
        warnings += rollback(prev, mirror_dir)

    reshade = components.get("reshade")
    xpar = components.get("xpar")
    if not reshade or not xpar:
        raise InstallError("ReShade and XPAR must be downloaded first.")
    reshade_dll = comp.find_file(reshade["dir"], "ReShade64.dll")
    if not reshade_dll:
        raise InstallError("ReShade64.dll missing from the ReShade download.")

    overrides = ["dxgi=n,b"]
    needs = set(known.get("needs", []))
    m = Manifest(appid=appid, target_dir=target, launch_options_before=current_launch_options)
    with Transaction(m, mirror_dir) as tx:
        tx.copy_file(reshade_dll, "dxgi.dll")
        m.components["reshade"] = reshade["version"]
        for src, rel in _xpar_files(xpar["dir"]):
            tx.copy_file(src, rel)
        m.components["xpar"] = xpar["version"]
        if "REFramework" in needs:
            rf = components.get("reframework")
            dll = comp.find_file(rf["dir"], "dinput8.dll") if rf else None
            if not dll:
                raise InstallError("This game needs REFramework; download it first.")
            tx.copy_file(dll, "dinput8.dll")
            m.components["reframework"] = rf["version"]
            overrides.append("dinput8=n,b")
        tx.write_bytes("ReShade.ini", render_reshade_ini(ini_template, profile).encode())
        flags = " ".join(x for x in [known.get("launch_flags", ""), profile.get("extra_launch_flags", "")] if x)
        m.launch_options_applied = build_launch_options(current_launch_options, overrides, flags)

    return {
        "launch_options": m.launch_options_applied,
        "components": m.components,
        "files": [w["path"] for w in m.written],
        "backups": [b["path"] for b in m.backups],
        "warnings": warnings,
    }


def uninstall(appid: int, target_dir: Optional[str], mirror_dir: str) -> dict:
    m = Manifest.find(appid, target_dir, mirror_dir)
    if not m:
        raise InstallError("WarpDeck isn't installed for this game (no manifest found).")
    before = m.launch_options_before
    warnings = rollback(m, mirror_dir)
    return {"launch_options": before or "", "warnings": warnings}
