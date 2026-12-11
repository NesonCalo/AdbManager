"""标签与图标的本地缓存。"""
from __future__ import annotations

import base64
import json
import os
import re
from pathlib import Path


def cache_root() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return Path(base) / "AdbManager" / "cache"


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", name)


class MetaCache:
    def __init__(self, root: Path | None = None):
        self.root = root or cache_root()
        self.root.mkdir(parents=True, exist_ok=True)
        self._mem: dict[str, dict] = {}

    def _device_dir(self, serial: str) -> Path:
        d = self.root / _safe(serial)
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _index_path(self, serial: str) -> Path:
        return self._device_dir(serial) / "meta.json"

    def load(self, serial: str) -> dict[str, dict]:
        if serial in self._mem:
            return self._mem[serial]
        path = self._index_path(serial)
        data = {}
        if path.is_file():
            try:
                data = json.loads(path.read_text("utf-8"))
            except Exception:
                data = {}
        self._mem[serial] = data
        return data

    def flush(self, serial: str) -> None:
        data = self._mem.get(serial)
        if data is None:
            return
        try:
            self._index_path(serial).write_text(
                json.dumps(data, ensure_ascii=False), "utf-8"
            )
        except Exception:
            pass

    def get(self, serial: str, package: str) -> dict | None:
        return self.load(serial).get(package)

    def put(self, serial: str, package: str, label: str, kind: str, payload: bytes | None) -> dict:
        entry = {"label": label, "icon": "", "kind": ""}
        if payload:
            ext = "png" if kind == "png" else "svg"
            path = self._device_dir(serial) / f"{_safe(package)}.{ext}"
            try:
                path.write_bytes(payload)
                entry["icon"] = path.name
                entry["kind"] = ext
            except Exception:
                pass
        self.load(serial)[package] = entry
        return entry

    def icon_uri(self, serial: str, entry: dict | None) -> str:
        if not entry or not entry.get("icon"):
            return ""
        path = self._device_dir(serial) / entry["icon"]
        try:
            raw = path.read_bytes()
        except Exception:
            return ""
        mime = "image/png" if entry.get("kind") == "png" else "image/svg+xml"
        return f"data:{mime};base64," + base64.b64encode(raw).decode("ascii")