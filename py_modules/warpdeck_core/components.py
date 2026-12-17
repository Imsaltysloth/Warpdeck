"""Download ReShade / XPAR / REFramework from their official sources into a local cache.

Nothing third-party ships with WarpDeck. The frontend shows a notice and passes
accept_notice=True before anything is downloaded.

Cache layout:  <cache>/<component>/<version>/...   plus  <cache>/<component>/<version>/.ok.json
User override: <cache>/user/<component>/  (files the user put there are used as-is)
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import ssl
import urllib.request
import zipfile
from typing import Optional

UA = "WarpDeck/0.1 (+https://github.com/Imsaltysloth/warpdeck)"
XPAR_REPO = "xPoiler/Reshade-Asynchronous-Reprojection"
REFRAMEWORK_REPO = "praydog/REFramework-nightly"  # [VERIFY] asset names per game
RESHADE_HOME = "https://reshade.me"

NOTICES = {
    "reshade": "ReShade (reshade.me) will be downloaded from reshade.me. The add-on build is "
               "for single-player/offline games only; using it online can get you banned.",
    "xpar": "XPAR / FrameWarp by xPoiler (GPL-3.0) will be downloaded from its GitHub releases. "
            "Source: https://github.com/" + XPAR_REPO,
    "reframework": "REFramework by praydog (MIT) will be downloaded from its GitHub releases.",
}


class ComponentError(RuntimeError):
    pass


def _ctx() -> ssl.SSLContext:
    try:
        import certifi  # type: ignore
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()  # [VERIFY] Android CA store visible to Decky's Python


def _get(url: str, accept: str = "*/*") -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
    with urllib.request.urlopen(req, context=_ctx(), timeout=60) as r:
        return r.read()


def _sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _safe_extract(zf: zipfile.ZipFile, dest: str, only: Optional[set] = None) -> list:
    out = []
    dest_abs = os.path.abspath(dest)
    for info in zf.infolist():
        if info.is_dir():
            continue
        name = info.filename.replace("\\", "/")
        if only is not None and os.path.basename(name).lower() not in only:
            continue
        target = os.path.abspath(os.path.join(dest, name))
        if os.path.commonpath([target, dest_abs]) != dest_abs:
            raise ComponentError(f"unsafe path in archive: {info.filename}")
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with zf.open(info) as src, open(target, "wb") as dst:
            shutil.copyfileobj(src, dst)
        out.append(os.path.relpath(target, dest))
    return out


def _gh_release(repo: str, version: str) -> dict:
    path = "latest" if version in ("", "latest", None) else f"tags/{version}"
    return json.loads(_get(f"https://api.github.com/repos/{repo}/releases/{path}", "application/vnd.github+json"))


def _gh_asset(rel: dict, pattern: str) -> dict:
    rx = re.compile(pattern, re.I)
    for a in rel.get("assets", []):
        if rx.fullmatch(a["name"]):
            return a
    raise ComponentError(f"no asset matching {pattern} in {rel.get('tag_name')}")


def _download_verified(url: str, expected_sha256: Optional[str]) -> tuple:
    data = _get(url)
    got = _sha256(data)
    if expected_sha256 and got.lower() != expected_sha256.lower():
        raise ComponentError(f"SHA-256 mismatch for {url}: expected {expected_sha256}, got {got}")
    return data, got


def _mark_ok(d: str, meta: dict) -> None:
    with open(os.path.join(d, ".ok.json"), "w") as f:
        json.dump(meta, f, indent=2)


def cached(cache: str, name: str) -> Optional[dict]:
    """Newest cached version of a component, or a user override."""
    user = os.path.join(cache, "user", name)
    if os.path.isdir(user) and os.listdir(user):
        return {"name": name, "version": "user", "dir": user, "sha256": None, "source": "user"}
    base = os.path.join(cache, name)
    if not os.path.isdir(base):
        return None
    best = None
    for v in os.listdir(base):
        meta_p = os.path.join(base, v, ".ok.json")
        if os.path.isfile(meta_p):
            meta = json.load(open(meta_p))
            if best is None or meta.get("fetched", 0) > best.get("fetched", 0):
                best = {**meta, "dir": os.path.join(base, v)}
    return best


# ---------------------------------------------------------------- XPAR -----
def fetch_xpar(cache: str, version: str = "latest") -> dict:
    rel = _gh_release(XPAR_REPO, version)
    tag = rel["tag_name"]
    asset = _gh_asset(rel, r"FrameWarp-.*\.zip")
    digest = (asset.get("digest") or "").removeprefix("sha256:") or None
    data, sha = _download_verified(asset["browser_download_url"], digest)
    dest = os.path.join(cache, "xpar", tag)
    shutil.rmtree(dest, ignore_errors=True)
    os.makedirs(dest)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        files = _safe_extract(zf, dest)
    meta = {"name": "xpar", "version": tag, "sha256": sha, "verified_by": "github-digest" if digest else "tofu",
            "source": asset["browser_download_url"], "files": files, "fetched": _now()}
    _mark_ok(dest, meta)
    return {**meta, "dir": dest}


# ---------------------------------------------------------------- ReShade --
def latest_reshade_version() -> str:
    html = _get(RESHADE_HOME).decode("utf-8", "replace")
    m = re.search(r"ReShade_Setup_([\d.]+)_Addon\.exe", html)
    if not m:
        raise ComponentError("could not find the add-on build link on reshade.me")
    return m.group(1)


def fetch_reshade(cache: str, version: str = "latest", pinned: Optional[dict] = None) -> dict:
    ver = latest_reshade_version() if version in ("", "latest", None) else version
    url = f"{RESHADE_HOME}/downloads/ReShade_Setup_{ver}_Addon.exe"
    expected = (pinned or {}).get(ver)
    data, sha = _download_verified(url, expected)
    dest = os.path.join(cache, "reshade", ver)
    shutil.rmtree(dest, ignore_errors=True)
    os.makedirs(dest)
    # The setup .exe carries a zip archive; zipfile can read it despite the prefix.
    # [VERIFY] on the current ReShade release.
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            files = _safe_extract(zf, dest, only={"reshade64.dll"})
    except zipfile.BadZipFile as e:
        raise ComponentError(f"could not open ReShade setup as an archive: {e}") from e
    if not any(f.lower().endswith("reshade64.dll") for f in files):
        raise ComponentError("ReShade64.dll not found in setup archive")
    meta = {"name": "reshade", "version": ver, "sha256": sha, "verified_by": "pinned" if expected else "tofu",
            "source": url, "files": files, "fetched": _now()}
    _mark_ok(dest, meta)
    return {**meta, "dir": dest}


# ---------------------------------------------------------------- REFramework
def fetch_reframework(cache: str, asset_name: str, version: str = "latest") -> dict:
    rel = _gh_release(REFRAMEWORK_REPO, version)
    tag = rel["tag_name"]
    asset = _gh_asset(rel, re.escape(asset_name))
    digest = (asset.get("digest") or "").removeprefix("sha256:") or None
    data, sha = _download_verified(asset["browser_download_url"], digest)
    dest = os.path.join(cache, "reframework", f"{tag}-{asset_name}")
    shutil.rmtree(dest, ignore_errors=True)
    os.makedirs(dest)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        files = _safe_extract(zf, dest, only={"dinput8.dll"})
    if not files:
        raise ComponentError("dinput8.dll not found in REFramework archive")
    meta = {"name": "reframework", "version": tag, "asset": asset_name, "sha256": sha,
            "verified_by": "github-digest" if digest else "tofu", "source": asset["browser_download_url"],
            "files": files, "fetched": _now()}
    _mark_ok(dest, meta)
    return {**meta, "dir": dest}


def find_file(component_dir: str, basename: str) -> Optional[str]:
    for dp, _d, files in os.walk(component_dir):
        for f in files:
            if f.lower() == basename.lower():
                return os.path.join(dp, f)
    return None


def _now() -> float:
    import time
    return time.time()
