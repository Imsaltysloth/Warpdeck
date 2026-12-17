"""Per-game settings, saved as JSON in the plugin's settings dir (survives reboot)."""
from __future__ import annotations

import copy
import json
import os

DEFAULT_PROFILE = {
    "enabled": False,
    "fg_mode": "none",            # advisory only: "fsr31" | "lsfg" | "none"
    "acknowledged_anticheat": False,
    "xpar": {
        "reprojection": True,
        "target_hz": 0,             # 0 = display refresh
        "auto_latency": "balanced", # balanced | newest | none | auto | 1 | 1/2 | 1/4 | off
        "auto_present_lead": True,
        "present_lead_ms": 2.0,
        "prevent_gpu_queueing": True,
        "use_game_hud_layer": True,
        "force_borderless": False,
        "show_all_settings": False,
        "diagnostics": False,
    },
    "reshade": {
        "overlay_key": 36,          # VK_HOME. [VERIFY] what DroidDeck can send
        "disabled_addons": [],
    },
    "extra_launch_flags": "",
}


def _deep_merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


class Profiles:
    def __init__(self, settings_dir: str):
        self.path = os.path.join(settings_dir, "profiles.json")
        os.makedirs(settings_dir, exist_ok=True)
        self._data = self._load()

    def _load(self) -> dict:
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def _save(self) -> None:
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self._data, f, indent=2)
        os.replace(tmp, self.path)

    def get(self, appid: int, known: dict | None = None) -> dict:
        base = copy.deepcopy(DEFAULT_PROFILE)
        if known:
            if known.get("disabled_addons"):
                base["reshade"]["disabled_addons"] = list(known["disabled_addons"])
            if known.get("fg"):
                base["fg_mode"] = known["fg"]
        return _deep_merge(base, self._data.get(str(appid), {}))

    def set(self, appid: int, profile: dict) -> dict:
        self._data[str(appid)] = _deep_merge(self._data.get(str(appid), {}), profile)
        self._save()
        return self.get(appid)

    def all(self) -> dict:
        return copy.deepcopy(self._data)
