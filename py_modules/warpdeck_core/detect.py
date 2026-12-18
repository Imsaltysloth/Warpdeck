"""Find Steam libraries, installed games, the main exe, its arch and graphics API."""
from __future__ import annotations

import os
import re
import struct
from typing import Iterable, Optional

# Where DroidDeck keeps Steam. Every one that exists is scanned (plus any in
# settings "steam_roots"). Confirmed on an Odin 3: SD-card library at
# /mnt/droiddeck-sd/steamapps. The rest are guesses.
DEFAULT_STEAM_ROOT_CANDIDATES = [
    "/mnt/droiddeck-sd",
    "~/.local/share/Steam",
    "~/.steam/steam",
    "~/Steam",
    "/data/data/com.droiddeck/files/home/.local/share/Steam",
    "/sdcard/DroidDeck/Steam",
    "/storage/emulated/0/DroidDeck/Steam",
]

EXE_SKIP = re.compile(
    r"(unins|uninstall|setup|redist|vcredist|dxsetup|crash|reporter|launcher|"
    r"easyanticheat|beservice|battleye|start_protected_game|ue4prereq|"
    r"dotnet|directx|cefsharp|helper|updater|benchmark)",
    re.I,
)
FG_FSR31_FILES = {
    "amd_fidelityfx_dx12.dll",
    "amd_fidelityfx_framegeneration_dx12.dll",
    "amd_fidelityfx_upscaler_dx12.dll",
    "amd_fidelityfx_loader_dx12.dll",
}
DLSS_FILES = {"nvngx_dlss.dll", "nvngx_dlssg.dll"}
STREAMLINE_FILES = {"sl.interposer.dll"}


# ---------------------------------------------------------------- VDF ------
_TOKEN = re.compile(r'"((?:\\.|[^"\\])*)"|(\{)|(\})')


def parse_vdf(text: str) -> dict:
    """Minimal Valve KeyValues parser (enough for libraryfolders.vdf / appmanifest)."""
    stack = [{}]
    key = None
    for m in _TOKEN.finditer(text):
        s, ob, cb = m.groups()
        if ob:
            new = {}
            stack[-1][key] = new
            stack.append(new)
            key = None
        elif cb:
            stack.pop()
            if not stack:
                break
        else:
            s = s.replace('\\\\', '\\').replace('\\"', '"')
            if key is None:
                key = s
            else:
                stack[-1][key] = s
                key = None
    return stack[0]


def _read(path: str) -> str:
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return f.read()


def find_steam_roots(extra: Iterable[str] = ()) -> list:
    roots = []
    for c in list(extra) + DEFAULT_STEAM_ROOT_CANDIDATES:
        p = os.path.realpath(os.path.expanduser(c))
        if os.path.isdir(os.path.join(p, "steamapps")) and p not in roots:
            roots.append(p)
    return roots


def library_folders(steam_root: str) -> list:
    folders = [steam_root]
    vdf = os.path.join(steam_root, "steamapps", "libraryfolders.vdf")
    if os.path.isfile(vdf):
        data = parse_vdf(_read(vdf)).get("libraryfolders", {})
        for v in data.values():
            path = v.get("path") if isinstance(v, dict) else v
            if path and os.path.isdir(os.path.join(path, "steamapps")):
                rp = os.path.realpath(path)
                if rp not in folders:
                    folders.append(rp)
    return folders


def list_installed_games(steam_roots: Iterable[str]) -> list:
    games, seen = [], set()
    for root in steam_roots:
        for lib in library_folders(root):
            sa = os.path.join(lib, "steamapps")
            for fn in sorted(os.listdir(sa)):
                m = re.fullmatch(r"appmanifest_(\d+)\.acf", fn)
                if not m:
                    continue
                st = parse_vdf(_read(os.path.join(sa, fn))).get("AppState", {})
                appid = int(st.get("appid", m.group(1)))
                if appid in seen:
                    continue
                install = os.path.join(sa, "common", st.get("installdir", ""))
                if not os.path.isdir(install):
                    continue
                seen.add(appid)
                games.append({
                    "appid": appid,
                    "name": st.get("name", str(appid)),
                    "install_dir": install,
                    "library": lib,
                    "compatdata": os.path.join(sa, "compatdata", str(appid), "pfx"),
                })
    return sorted(games, key=lambda g: g["name"].lower())


# ---------------------------------------------------------------- PE -------
def pe_info(path: str) -> Optional[dict]:
    """Return {'arch': 'x64'|'x86'|'arm64'|..., 'imports': [lowercase dll names]}."""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return None
    if data[:2] != b"MZ" or len(data) < 0x40:
        return None
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe:pe + 4] != b"PE\0\0":
        return None
    machine, nsec = struct.unpack_from("<HH", data, pe + 4)
    opt_size = struct.unpack_from("<H", data, pe + 20)[0]
    opt = pe + 24
    magic = struct.unpack_from("<H", data, opt)[0]
    arch = {0x8664: "x64", 0x14C: "x86", 0xAA64: "arm64"}.get(machine, hex(machine))
    dd = opt + (112 if magic == 0x20B else 96)
    imp_rva = struct.unpack_from("<I", data, dd + 8)[0]  # data directory #1
    secs = []
    so = opt + opt_size
    for i in range(nsec):
        _n, vsize, va, rsize, rptr = struct.unpack_from("<8sIIII", data, so + i * 40)
        secs.append((va, max(vsize, rsize), rptr))

    def off(rva: int) -> Optional[int]:
        for va, sz, rp in secs:
            if va <= rva < va + sz:
                return rva - va + rp
        return None

    imports = []
    o = off(imp_rva) if imp_rva else None
    while o is not None and o + 20 <= len(data):
        name_rva = struct.unpack_from("<I", data, o + 12)[0]
        if name_rva == 0:
            break
        no = off(name_rva)
        if no is None:
            break
        end = data.find(b"\0", no)
        imports.append(data[no:end].decode("ascii", "replace").lower())
        o += 20
    return {"arch": arch, "imports": imports}


def find_main_exe(install_dir: str, hint: Optional[str] = None) -> Optional[str]:
    candidates = []
    for dirpath, dirs, files in os.walk(install_dir):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d.lower() not in ("_commonredist", "redist", "easyanticheat", "battleye")]
        for fn in files:
            if not fn.lower().endswith(".exe"):
                continue
            full = os.path.join(dirpath, fn)
            if hint and fn.lower() == hint.lower():
                return full
            if EXE_SKIP.search(fn):
                continue
            candidates.append(full)
    if not candidates:
        return None
    # Unreal: the real binary is <Project>-Win64-Shipping.exe
    shipping = [c for c in candidates if c.lower().endswith("-win64-shipping.exe")]
    pool = shipping or candidates
    return max(pool, key=lambda p: os.path.getsize(p))


def detect_api(imports: list, exe_dir: str) -> str:
    imp = set(imports)
    if "d3d12.dll" in imp:
        return "dx12"
    if "vulkan-1.dll" in imp:
        return "vulkan"
    if "d3d11.dll" in imp:
        # DX12 games sometimes load d3d12 dynamically; look for its usual neighbours.
        files = {f.lower() for f in os.listdir(exe_dir)}
        if "d3d12core.dll" in files or os.path.isdir(os.path.join(exe_dir, "d3d12")):
            return "dx12"
        return "dx11"
    if "d3d9.dll" in imp:
        return "dx9"
    if "dxgi.dll" in imp:
        return "dx11"  # [VERIFY] dxgi-only import: most often DX11 or DX12 via LoadLibrary
    if "opengl32.dll" in imp:
        return "opengl"
    return "unknown"


def scan_features(install_dir: str) -> dict:
    found = set()
    for _dp, _d, files in os.walk(install_dir):
        for fn in files:
            found.add(fn.lower())
    return {
        "has_fsr31_fg": bool(found & FG_FSR31_FILES),
        "has_dlss": bool(found & DLSS_FILES),
        "has_streamline": bool(found & STREAMLINE_FILES),
    }


def detect_anticheat(install_dir: str, markers: Iterable[str]) -> list:
    markers_l = [m.lower() for m in markers]
    hits = set()
    for dirpath, dirs, files in os.walk(install_dir):
        for name in dirs + files:
            n = name.lower()
            for m in markers_l:
                if m == n or (len(m) > 6 and m in n):
                    hits.add(name)
    return sorted(hits)


def match_known(appid: int, exe_path: Optional[str], games_db: dict) -> Optional[tuple]:
    for key, g in games_db.get("games", {}).items():
        if g.get("appid") == appid:
            return key, g
    if exe_path:
        exe = os.path.basename(exe_path).lower()
        for key, g in games_db.get("games", {}).items():
            if g.get("exe_hint") and g["exe_hint"].lower() == exe:
                return key, g
    return None


def detect_game(game: dict, games_db: dict) -> dict:
    known = match_known(game["appid"], None, games_db)
    hint = known[1].get("exe_hint") if known else None
    exe = find_main_exe(game["install_dir"], hint)
    info = pe_info(exe) if exe else None
    if known is None and exe:
        known = match_known(game["appid"], exe, games_db)
    exe_dir = os.path.dirname(exe) if exe else None
    api = detect_api(info["imports"], exe_dir) if info else "unknown"
    if known and known[1].get("api") and api in ("unknown", "dx11"):
        api = known[1]["api"] if api == "unknown" or known[1]["api"] == "dx12" else api
    return {
        "appid": game["appid"],
        "name": game["name"],
        "exe_path": exe,
        "exe_dir": exe_dir,
        "arch": info["arch"] if info else None,
        "api": api,
        **scan_features(game["install_dir"]),
        "anticheat": detect_anticheat(game["install_dir"], games_db.get("anticheat_markers", [])),
        "known_key": known[0] if known else None,
        "known_profile": known[1] if known else None,
        "compatdata": game.get("compatdata"),
    }
