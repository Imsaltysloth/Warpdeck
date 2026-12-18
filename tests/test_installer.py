"""Off-device tests: install then uninstall must leave the game folder byte-identical."""
import hashlib
import os
import struct
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "py_modules"))

from warpdeck_core import detect, installer  # noqa: E402
from warpdeck_core.installer import build_launch_options  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
TEMPLATE = open(os.path.join(ROOT, "defaults", "ReShade.ini.tmpl")).read()


def fake_pe(machine=0x8664, imports=("d3d11.dll", "kernel32.dll")) -> bytes:
    """Smallest PE that pe_info() can read: one section holding the import table."""
    pe_off, opt_size, sec_rva, sec_raw = 0x40, 240, 0x1000, 0x200
    names_off = 20 * (len(imports) + 1)
    sec = bytearray(names_off)
    name_bytes = bytearray()
    for i, n in enumerate(imports):
        struct.pack_into("<I", sec, i * 20 + 12, sec_rva + names_off + len(name_bytes))
        name_bytes += n.encode() + b"\0"
    sec += name_bytes
    hdr = bytearray(sec_raw)
    hdr[0:2] = b"MZ"
    struct.pack_into("<I", hdr, 0x3C, pe_off)
    hdr[pe_off:pe_off + 4] = b"PE\0\0"
    struct.pack_into("<HH", hdr, pe_off + 4, machine, 1)
    struct.pack_into("<H", hdr, pe_off + 20, opt_size)
    opt = pe_off + 24
    struct.pack_into("<H", hdr, opt, 0x20B)
    struct.pack_into("<II", hdr, opt + 112 + 8, sec_rva, len(sec))
    so = opt + opt_size
    struct.pack_into("<8sIIII", hdr, so, b".idata", len(sec), sec_rva, len(sec), sec_raw)
    return bytes(hdr) + bytes(sec)


def snapshot(d):
    out = {}
    for dp, _ds, fs in os.walk(d):
        for f in fs:
            p = os.path.join(dp, f)
            out[os.path.relpath(p, d)] = hashlib.sha256(open(p, "rb").read()).hexdigest()
        for sub in _ds:
            out[os.path.relpath(os.path.join(dp, sub), d) + "/"] = "dir"
    return out


@pytest.fixture
def env(tmp_path):
    steam = tmp_path / "Steam"
    sa = steam / "steamapps"
    game = sa / "common" / "Metro 2033 Redux"
    game.mkdir(parents=True)
    (game / "metro.exe").write_bytes(fake_pe())
    (game / "dxgi.dll").write_bytes(b"original dxgi")  # must be restored
    (game / "ReShade.log").write_bytes(b"pre-existing log")  # must survive
    (sa / "appmanifest_286690.acf").write_text(
        '"AppState"\n{\n\t"appid"\t\t"286690"\n\t"name"\t\t"Metro 2033 Redux"\n\t"installdir"\t\t"Metro 2033 Redux"\n}\n'
    )
    cache = tmp_path / "cache"
    rs = cache / "reshade" / "6.5.1"
    rs.mkdir(parents=True)
    (rs / "ReShade64.dll").write_bytes(b"reshade")
    # mirrors the real FrameWarp-2.4.0.zip layout
    xp = cache / "xpar" / "v2.4.0"
    xr = xp / "FrameWarp-2.4.0"
    (xr / "FrameWarp").mkdir(parents=True)
    (xr / "FrameWarp.addon64").write_bytes(b"addon")
    (xr / "FrameWarp" / "FrameWarpPresenter.exe").write_bytes(b"presenter")
    (xr / "XPAR.addonfx").write_bytes(b"fx")
    for junk in ("install.bat", "install.ps1", "uninstall.bat", "LICENSE", "README.md", "CHANGELOG.md", "THIRD_PARTY_NOTICES.md"):
        (xr / junk).write_bytes(b"x")
    import json
    db = json.load(open(os.path.join(ROOT, "defaults", "games.json")))
    return {
        "steam": str(steam), "game": str(game), "db": db, "mirror": str(tmp_path / "manifests"),
        "components": {
            "reshade": {"name": "reshade", "version": "6.5.1", "dir": str(rs)},
            "xpar": {"name": "xpar", "version": "v2.4.0", "dir": str(xp)},
        },
    }


def test_detect(env):
    games = detect.list_installed_games([env["steam"]])
    assert games[0]["appid"] == 286690
    det = detect.detect_game(games[0], env["db"])
    assert det["arch"] == "x64" and det["api"] == "dx11"
    assert det["known_key"] == "metro_2033_redux"


def test_install_uninstall_roundtrip(env):
    before = snapshot(env["game"])
    det = detect.detect_game(detect.list_installed_games([env["steam"]])[0], env["db"])
    prof = {"xpar": {"show_all_settings": True}, "reshade": {"overlay_key": 36, "disabled_addons": []}}
    res = installer.install(det, prof, env["components"], TEMPLATE, env["mirror"], "-novid")
    assert res["launch_options"] == 'WINEDLLOVERRIDES="dxgi=n,b" %command% -novid'
    g = env["game"]
    assert open(os.path.join(g, "dxgi.dll"), "rb").read() == b"reshade"
    assert os.path.isfile(os.path.join(g, "FrameWarp.addon64"))
    assert os.path.isfile(os.path.join(g, "FrameWarp", "FrameWarpPresenter.exe"))
    assert os.path.isfile(os.path.join(g, "reshade-shaders", "Shaders", "XPAR.addonfx"))
    for junk in ("install.bat", "LICENSE", "README.md", "FrameWarp-2.4.0"):
        assert not os.path.exists(os.path.join(g, junk))
    assert "ShowAllSettings=1" in open(os.path.join(g, "ReShade.ini")).read()

    # simulate runtime output
    os.makedirs(os.path.join(g, "FrameWarp", "logs"))
    open(os.path.join(g, "FrameWarp", "logs", "run.log"), "w").write("x")
    open(os.path.join(g, "ReShade.ini"), "a").write("\n[APP]\nx=1\n")

    out = installer.uninstall(286690, g, env["mirror"])
    assert out["launch_options"] == "-novid"
    assert snapshot(g) == before


def test_anticheat_blocked(env):
    os.makedirs(os.path.join(env["game"], "EasyAntiCheat"))
    det = detect.detect_game(detect.list_installed_games([env["steam"]])[0], env["db"])
    with pytest.raises(installer.InstallError, match="Anti-cheat"):
        installer.install(det, {}, env["components"], TEMPLATE, env["mirror"])


def test_refuses_x86(env):
    open(os.path.join(env["game"], "metro.exe"), "wb").write(fake_pe(machine=0x14C))
    det = detect.detect_game(detect.list_installed_games([env["steam"]])[0], env["db"])
    assert any("64-bit" in e for e in installer.preflight(det, {}))


@pytest.mark.parametrize("existing,overrides,flags,expected", [
    ("", ["dxgi=n,b"], "", 'WINEDLLOVERRIDES="dxgi=n,b" %command%'),
    ('WINEDLLOVERRIDES="d3d11=n,b" %command% -dx11', ["dxgi=n,b", "dinput8=n,b"], "",
     'WINEDLLOVERRIDES="d3d11=n,b;dxgi=n,b;dinput8=n,b" %command% -dx11'),
    ("PROTON_LOG=1 %command%", ["dxgi=n,b"], "-slforcetagging -slviewextension",
     'WINEDLLOVERRIDES="dxgi=n,b" PROTON_LOG=1 %command% -slforcetagging -slviewextension'),
    ('WINEDLLOVERRIDES="dxgi=b" %command%', ["dxgi=n,b"], "", 'WINEDLLOVERRIDES="dxgi=n,b" %command%'),
])
def test_launch_options(existing, overrides, flags, expected):
    assert build_launch_options(existing, overrides, flags) == expected
