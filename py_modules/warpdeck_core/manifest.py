"""Track every file WarpDeck writes into a game folder, so it can all be undone.

Layout inside the game's exe folder:
    .warpdeck_manifest.json   what was written / backed up
    .warpdeck_backup/         originals that were replaced

A copy of the manifest is also kept in the plugin's settings dir so an
uninstall still works if the game folder was moved or the manifest deleted.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
from dataclasses import asdict, dataclass, field
from typing import Optional

MANIFEST_NAME = ".warpdeck_manifest.json"
BACKUP_DIR = ".warpdeck_backup"
SCHEMA = 1


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass
class Manifest:
    appid: int
    target_dir: str
    created: float = field(default_factory=time.time)
    schema: int = SCHEMA
    components: dict = field(default_factory=dict)   # name -> version
    written: list = field(default_factory=list)      # [{path, sha256}] (relative to target_dir)
    created_dirs: list = field(default_factory=list) # relative dirs we created (removed if empty)
    backups: list = field(default_factory=list)      # [{path, backup}] (relative)
    preexisting_runtime: list = field(default_factory=list)  # RUNTIME_FILES present before install
    launch_options_before: Optional[str] = None
    launch_options_applied: Optional[str] = None

    # ---- persistence -------------------------------------------------
    @property
    def path(self) -> str:
        return os.path.join(self.target_dir, MANIFEST_NAME)

    def save(self, mirror_dir: Optional[str] = None) -> None:
        data = json.dumps(asdict(self), indent=2)
        _atomic_write(self.path, data.encode())
        if mirror_dir:
            os.makedirs(mirror_dir, exist_ok=True)
            _atomic_write(os.path.join(mirror_dir, f"{self.appid}.json"), data.encode())

    @classmethod
    def load(cls, path: str) -> "Manifest":
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
        return cls(**d)

    @classmethod
    def find(cls, appid: int, target_dir: Optional[str], mirror_dir: Optional[str]) -> Optional["Manifest"]:
        if target_dir:
            p = os.path.join(target_dir, MANIFEST_NAME)
            if os.path.isfile(p):
                return cls.load(p)
        if mirror_dir:
            p = os.path.join(mirror_dir, f"{appid}.json")
            if os.path.isfile(p):
                return cls.load(p)
        return None


def _atomic_write(path: str, data: bytes) -> None:
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


class Transaction:
    """Write files into target_dir; on any exception, undo everything done so far."""

    def __init__(self, manifest: Manifest, mirror_dir: Optional[str] = None):
        self.m = manifest
        self.mirror_dir = mirror_dir
        self.root = manifest.target_dir

    def __enter__(self) -> "Transaction":
        for r in RUNTIME_FILES:
            if os.path.exists(os.path.join(self.root, r)) and r not in self.m.preexisting_runtime:
                self.m.preexisting_runtime.append(r)
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        if exc_type is not None:
            rollback(self.m, self.mirror_dir, strict=False)
            return False
        self.m.save(self.mirror_dir)
        return False

    def _rel(self, path: str) -> str:
        full = os.path.abspath(os.path.join(self.root, path))
        root = os.path.abspath(self.root)
        if os.path.commonpath([full, root]) != root:
            raise ValueError(f"refusing to write outside the game folder: {path}")
        return os.path.relpath(full, root)

    def _ensure_dir(self, rel_dir: str) -> None:
        parts = [] if rel_dir in ("", ".") else rel_dir.split(os.sep)
        cur = ""
        for p in parts:
            cur = os.path.join(cur, p) if cur else p
            full = os.path.join(self.root, cur)
            if not os.path.isdir(full):
                os.mkdir(full)
                self.m.created_dirs.append(cur)

    def _backup_if_exists(self, rel: str) -> None:
        full = os.path.join(self.root, rel)
        if not os.path.exists(full):
            return
        if any(b["path"] == rel for b in self.m.backups):
            return
        bak_rel = os.path.join(BACKUP_DIR, rel)
        bak_full = os.path.join(self.root, bak_rel)
        os.makedirs(os.path.dirname(bak_full), exist_ok=True)
        shutil.copy2(full, bak_full)
        self.m.backups.append({"path": rel, "backup": bak_rel})

    def write_bytes(self, path: str, data: bytes) -> str:
        rel = self._rel(path)
        self._ensure_dir(os.path.dirname(rel))
        self._backup_if_exists(rel)
        _atomic_write(os.path.join(self.root, rel), data)
        self._record(rel)
        return rel

    def copy_file(self, src: str, path: str) -> str:
        rel = self._rel(path)
        self._ensure_dir(os.path.dirname(rel))
        self._backup_if_exists(rel)
        shutil.copyfile(src, os.path.join(self.root, rel))
        self._record(rel)
        return rel

    def _record(self, rel: str) -> None:
        digest = sha256_file(os.path.join(self.root, rel))
        self.m.written = [w for w in self.m.written if w["path"] != rel]
        self.m.written.append({"path": rel, "sha256": digest})


def rollback(m: Manifest, mirror_dir: Optional[str] = None, strict: bool = False) -> list:
    """Undo a manifest. Returns a list of warnings (files the user changed, etc.)."""
    root = m.target_dir
    warnings = []
    backed_up = {b["path"] for b in m.backups}

    for w in reversed(m.written):
        full = os.path.join(root, w["path"])
        if not os.path.exists(full):
            continue
        if w["path"] not in backed_up and sha256_file(full) != w["sha256"]:
            # Modified since install (e.g. ReShade/XPAR saved settings into ReShade.ini).
            # It's still our file, so remove it, but tell the user.
            warnings.append(f"{w['path']} was changed after install; removed anyway")
        os.remove(full)

    for b in m.backups:
        src = os.path.join(root, b["backup"])
        dst = os.path.join(root, b["path"])
        if os.path.exists(src):
            os.makedirs(os.path.dirname(dst) or root, exist_ok=True)
            shutil.move(src, dst)
        elif strict:
            raise FileNotFoundError(src)
        else:
            warnings.append(f"backup missing for {b['path']}")

    # Files ReShade/XPAR create at runtime that never existed before install.
    for runtime in RUNTIME_FILES:
        if runtime in m.preexisting_runtime or runtime in backed_up:
            continue
        full = os.path.join(root, runtime)
        if os.path.isfile(full):
            os.remove(full)
        elif os.path.isdir(full):
            shutil.rmtree(full, ignore_errors=True)

    _remove_empty(os.path.join(root, BACKUP_DIR))
    for d in sorted(m.created_dirs, key=lambda p: p.count(os.sep), reverse=True):
        full = os.path.join(root, d)
        if os.path.isdir(full) and not os.listdir(full):
            os.rmdir(full)

    for p in (m.path, os.path.join(mirror_dir, f"{m.appid}.json") if mirror_dir else None):
        if p and os.path.exists(p):
            os.remove(p)
    return warnings


# Created by ReShade / XPAR while the game runs. Removed on uninstall only if
# they weren't there before install.
RUNTIME_FILES = [
    "ReShade.log",
    "ReShade.log1",
    "ReShadePreset.ini",
    "FrameWarp/logs",
]


def _remove_empty(path: str) -> None:
    if not os.path.isdir(path):
        return
    for dirpath, _dirs, _files in os.walk(path, topdown=False):
        if not os.listdir(dirpath):
            os.rmdir(dirpath)
