"""WarpDeck Decky backend. Thin async wrapper around py_modules/warpdeck_core."""
import asyncio
import glob
import json
import os
import time
import traceback
import zipfile

import decky  # provided by Decky Loader at runtime

from warpdeck_core import components as comp
from warpdeck_core import detect, installer
from warpdeck_core.manifest import Manifest
from warpdeck_core.profiles import Profiles

PLUGIN_DIR = decky.DECKY_PLUGIN_DIR
SETTINGS_DIR = decky.DECKY_PLUGIN_SETTINGS_DIR
RUNTIME_DIR = getattr(decky, "DECKY_PLUGIN_RUNTIME_DIR", SETTINGS_DIR)
LOG_DIR = decky.DECKY_PLUGIN_LOG_DIR
CACHE_DIR = os.path.join(RUNTIME_DIR, "cache")
MANIFEST_MIRROR = os.path.join(SETTINGS_DIR, "manifests")
SETTINGS_FILE = os.path.join(SETTINGS_DIR, "settings.json")
STATUS_FILE = os.path.join(SETTINGS_DIR, "status.json")
log = decky.logger


def _read_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)


class Plugin:
    # ------------------------------------------------------------ lifecycle
    async def _main(self):
        os.makedirs(CACHE_DIR, exist_ok=True)
        os.makedirs(MANIFEST_MIRROR, exist_ok=True)
        self.games_db = _read_json(os.path.join(PLUGIN_DIR, "defaults", "games.json"), {"games": {}})
        with open(os.path.join(PLUGIN_DIR, "defaults", "ReShade.ini.tmpl"), "r", encoding="utf-8") as f:
            self.ini_template = f.read()
        self.pinned = _read_json(os.path.join(PLUGIN_DIR, "defaults", "components.json"), {})
        self.profiles = Profiles(SETTINGS_DIR)
        self.settings = _read_json(SETTINGS_FILE, {"steam_roots": []})
        self.status = _read_json(STATUS_FILE, {})
        self._games = None
        roots = detect.find_steam_roots(self.settings.get("steam_roots", []))
        log.info(f"WarpDeck started. Steam roots: {roots or 'NONE FOUND'}")

    async def _unload(self):
        log.info("WarpDeck unloaded")

    async def _uninstall(self):
        # Decky calls this when the plugin itself is removed. Game files are
        # left alone on purpose: the user uninstalls per game from the panel.
        log.info("WarpDeck removed; per-game installs are untouched")

    # ------------------------------------------------------------ helpers
    def _set_status(self, appid, **kw):
        s = self.status.get(str(appid), {})
        s.update(kw, updated=time.time())
        self.status[str(appid)] = s
        _write_json(STATUS_FILE, self.status)

    def _scan(self, refresh=False):
        if self._games is None or refresh:
            roots = detect.find_steam_roots(self.settings.get("steam_roots", []))
            self._games = detect.list_installed_games(roots)
        return self._games

    def _game(self, appid):
        appid = int(appid)
        for g in self._scan():
            if g["appid"] == appid:
                return g
        for g in self._scan(refresh=True):
            if g["appid"] == appid:
                return g
        raise ValueError(f"App {appid} is not installed in any Steam library WarpDeck can see")

    async def _run(self, fn, *a):
        try:
            return {"ok": True, "result": await asyncio.to_thread(fn, *a)}
        except Exception as e:  # report to the UI instead of crashing the call
            log.error(traceback.format_exc())
            return {"ok": False, "error": str(e)}

    # ------------------------------------------------------------ settings
    async def get_settings(self):
        return {**self.settings, "detected_roots": detect.find_steam_roots(self.settings.get("steam_roots", []))}

    async def set_settings(self, settings: dict):
        self.settings.update(settings or {})
        _write_json(SETTINGS_FILE, self.settings)
        self._games = None
        return await self.get_settings()

    # ------------------------------------------------------------ games
    async def list_installed_games(self):
        def work():
            installed = {g["appid"] for g in self._scan(refresh=True)}
            out = []
            for g in self._games:
                m = Manifest.find(g["appid"], None, MANIFEST_MIRROR)
                out.append({"appid": g["appid"], "name": g["name"], "install_dir": g["install_dir"],
                            "warpdeck_installed": m is not None})
            return {"games": out, "count": len(installed)}
        return await self._run(work)

    async def detect_game(self, appid: int):
        return await self._run(lambda: detect.detect_game(self._game(appid), self.games_db))

    # ------------------------------------------------------------ profiles
    async def get_profile(self, appid: int):
        def work():
            det = detect.detect_game(self._game(appid), self.games_db)
            return self.profiles.get(int(appid), det.get("known_profile"))
        return await self._run(work)

    async def set_profile(self, appid: int, profile: dict):
        return await self._run(lambda: self.profiles.set(int(appid), profile or {}))

    # ------------------------------------------------------------ components
    async def get_notices(self):
        return comp.NOTICES

    async def component_status(self):
        return {n: comp.cached(CACHE_DIR, n) for n in ("reshade", "xpar", "reframework")}

    async def fetch_component(self, name: str, version: str = "latest", accept_notice: bool = False, asset: str = ""):
        if not accept_notice:
            return {"ok": False, "error": "notice_not_accepted", "notice": comp.NOTICES.get(name)}

        def work():
            if name == "reshade":
                return comp.fetch_reshade(CACHE_DIR, version, self.pinned.get("reshade"))
            if name == "xpar":
                return comp.fetch_xpar(CACHE_DIR, version)
            if name == "reframework":
                if not asset:
                    raise ValueError("REFramework needs an asset name (e.g. the game's zip)")
                return comp.fetch_reframework(CACHE_DIR, asset, version)
            raise ValueError(f"unknown component {name}")
        return await self._run(work)

    # ------------------------------------------------------------ install
    async def install(self, appid: int, current_launch_options: str = ""):
        def work():
            det = detect.detect_game(self._game(appid), self.games_db)
            prof = self.profiles.get(int(appid), det.get("known_profile"))
            comps = {n: comp.cached(CACHE_DIR, n) for n in ("reshade", "xpar", "reframework")}
            res = installer.install(det, prof, comps, self.ini_template, MANIFEST_MIRROR, current_launch_options)
            self.profiles.set(int(appid), {"enabled": True})
            self._set_status(appid, installed=True, components=res["components"], last_error=None)
            log.info(f"Installed into {det['exe_dir']}: {res['files']}")
            return res

        r = await self._run(work)
        if not r["ok"]:
            self._set_status(appid, last_error=r["error"])
        return r

    async def uninstall(self, appid: int):
        def work():
            target = None
            try:
                det = detect.detect_game(self._game(appid), self.games_db)
                target = det.get("exe_dir")
            except Exception:
                pass  # game folder gone; fall back to mirrored manifest
            res = installer.uninstall(int(appid), target, MANIFEST_MIRROR)
            self.profiles.set(int(appid), {"enabled": False})
            self._set_status(appid, installed=False, components={}, last_error=None)
            return res

        r = await self._run(work)
        if not r["ok"]:
            self._set_status(appid, last_error=r["error"])
        return r

    async def get_status(self, appid: int):
        def work():
            m = Manifest.find(int(appid), None, MANIFEST_MIRROR)
            s = self.status.get(str(appid), {})
            return {
                "installed": m is not None,
                "components": m.components if m else {},
                "launch_options_applied": m.launch_options_applied if m else None,
                "target_dir": m.target_dir if m else None,
                "last_error": s.get("last_error"),
            }
        return await self._run(work)

    # ------------------------------------------------------------ logs
    async def export_logs(self, appid: int = 0):
        def work():
            out_dir = os.path.join(decky.DECKY_USER_HOME, "warpdeck-logs")  # [VERIFY] user-visible on Android
            os.makedirs(out_dir, exist_ok=True)
            out = os.path.join(out_dir, f"warpdeck-{int(appid) or 'all'}-{int(time.time())}.zip")
            with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
                for p in glob.glob(os.path.join(LOG_DIR, "*")):
                    z.write(p, os.path.join("plugin", os.path.basename(p)))
                for p in (STATUS_FILE, os.path.join(SETTINGS_DIR, "profiles.json")):
                    if os.path.isfile(p):
                        z.write(p, os.path.join("plugin", os.path.basename(p)))
                ids = [int(appid)] if appid else [int(k) for k in self.status]
                for a in ids:
                    m = Manifest.find(a, None, MANIFEST_MIRROR)
                    if not m or not os.path.isdir(m.target_dir):
                        continue
                    for rel in ["ReShade.log", "ReShade.log1", "ReShade.ini", ".warpdeck_manifest.json"]:
                        p = os.path.join(m.target_dir, rel)
                        if os.path.isfile(p):
                            z.write(p, os.path.join(str(a), rel))
                    for p in glob.glob(os.path.join(m.target_dir, "FrameWarp", "logs", "**", "*"), recursive=True):
                        if os.path.isfile(p):
                            z.write(p, os.path.join(str(a), os.path.relpath(p, m.target_dir)))
            return out
        return await self._run(work)
