"""供前端调用的 API 层。"""
from __future__ import annotations

import csv
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

import webview

from core.adb import Adb, AdbError
from core.apkmeta import read_meta
from core.cache import MetaCache
from core.procs import detail as procs_detail
from core.procs import force_stop as procs_force_stop
from core.procs import snapshot as procs_snapshot
from core.scanner import derive_label, scan, set_enabled, uninstall_for_user

APP_NAME = "ADB 应用管理器"
APP_VERSION = "1.1.0"
AUTHOR = "NesonCalo"


class Api:
    def __init__(self):
        self.adb = Adb()
        self.cache = MetaCache()
        self.current_serial: str | None = None
        self.apps: list = []
        self._view: dict[str, dict] = {}
        self.device: dict = {}
        self._meta_thread: threading.Thread | None = None
        self._meta_stop = threading.Event()
        self._locale = "zh-CN"
        self._window = None

    # ---------------- 基础 ----------------
    def attach(self, window):
        self._window = window

    def _emit(self, fn: str, payload) -> None:
        if not self._window:
            return
        try:
            self._window.evaluate_js(f"window.__push && window.__push({fn!r}, {json.dumps(payload, ensure_ascii=False)})")
        except Exception:
            pass

    def app_info(self) -> dict:
        return {
            "name": APP_NAME,
            "version": APP_VERSION,
            "author": AUTHOR,
            "adb_path": self.adb.exe,
            "adb_version": self.adb.version,
            "cache": str(self.cache.root),
        }

    def set_locale(self, locale: str) -> dict:
        self._locale = locale or "zh-CN"
        return {"ok": True}

    # ---------------- 设备 ----------------
    def devices(self) -> dict:
        try:
            items = [
                {"serial": d.serial, "state": d.state, "model": d.model, "product": d.product, "online": d.online}
                for d in self.adb.devices()
            ]
            return {"ok": True, "devices": items}
        except AdbError as e:
            return {"ok": False, "error": str(e), "devices": []}

    def restart_adb(self) -> dict:
        try:
            self.adb.run(["kill-server"], timeout=20)
            self.adb.run(["start-server"], timeout=40)
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ---------------- 扫描 ----------------
    def scan(self, serial: str) -> dict:
        self.current_serial = serial
        logs: list[str] = []

        def log(msg: str) -> None:
            stamp = datetime.now().strftime("%H:%M:%S")
            line = f"[{stamp}] {msg}"
            logs.append(line)
            self._emit("log", line)

        try:
            res = scan(self.adb, serial, log)
        except Exception as e:
            return {"ok": False, "error": str(e), "log": logs}

        self.apps = res.apps
        self.device = {
            "serial": serial,
            "model": res.model,
            "brand": res.brand,
            "android": res.android,
            "sdk": res.sdk,
        }

        cached = self.cache.load(serial)
        out = []
        for a in res.apps:
            entry = cached.get(a.package)
            out.append(
                {
                    **a.to_dict(),
                    "label": (entry or {}).get("label") or "",
                    "display": (entry or {}).get("label") or derive_label(a.package),
                    "icon": self.cache.icon_uri(serial, entry) if entry else "",
                }
            )

        self._view = {d["package"]: d for d in out}
        stats = {
            "total": len(out),
            "system": sum(1 for a in out if a["kind"] == "system"),
            "user": sum(1 for a in out if a["kind"] == "user"),
            "disabled": sum(1 for a in out if a["status"] == "disabled"),
            "resolved": sum(1 for a in out if a["label"]),
        }
        return {"ok": True, "device": self.device, "apps": out, "stats": stats, "log": logs}

    # ---------------- 名称与图标 ----------------
    def start_meta(self, serial: str) -> dict:
        self.stop_meta()
        self._meta_stop.clear()
        cached = self.cache.load(serial)
        pending = [a.package for a in self.apps if not cached.get(a.package, {}).get("label")]
        # 资源覆盖包通常没有可读名称与图标，放到队尾
        pending.sort(key=lambda p: ("overlay" in p or "_rro" in p, p))
        total = len(pending)
        if not pending:
            return {"ok": True, "pending": 0}

        def resolve_one(pkg: str):
            entry = self.cache.get(serial, pkg)
            if entry and entry.get("label"):
                return pkg, entry
            try:
                paths = self.adb.package_apk_paths(serial, pkg)
                base = next((p for p in paths if p.endswith("base.apk")), paths[0] if paths else "")
                if not base:
                    return pkg, self.cache.put(serial, pkg, "", "", None)
                meta = read_meta(self.adb.pull_bytes(serial, base), self._locale)
                return pkg, self.cache.put(serial, pkg, meta.label, meta.icon_kind, meta.icon_payload)
            except Exception:
                return pkg, self.cache.put(serial, pkg, "", "", None)

        def worker():
            batch = []
            done = 0
            last = time.time()
            with ThreadPoolExecutor(max_workers=4) as pool:
                futures = [pool.submit(resolve_one, p) for p in pending]
                for fut in as_completed(futures):
                    if self._meta_stop.is_set():
                        break
                    try:
                        pkg, entry = fut.result()
                    except Exception:
                        continue
                    done += 1
                    if entry and entry.get("label"):
                        item = {
                            "package": pkg,
                            "label": entry["label"],
                            "display": entry["label"],
                            "icon": self.cache.icon_uri(serial, entry),
                        }
                        batch.append(item)
                        self._view.setdefault(pkg, {}).update(item)
                    if len(batch) >= 10 or (batch and time.time() - last > 0.8):
                        self._emit("meta", {"items": batch, "done": done, "total": total})
                        batch = []
                        last = time.time()
                    if done % 40 == 0:
                        self.cache.flush(serial)
            if batch:
                self._emit("meta", {"items": batch, "done": done, "total": total})
            self.cache.flush(serial)
            self._emit("meta_done", {"done": done, "total": total})

        self._meta_thread = threading.Thread(target=worker, daemon=True)
        self._meta_thread.start()
        return {"ok": True, "pending": total}

    def stop_meta(self) -> dict:
        self._meta_stop.set()
        return {"ok": True}

    # ---------------- 操作 ----------------
    def set_state(self, serial: str, package: str, enable: bool) -> dict:
        try:
            ok, log = set_enabled(self.adb, serial, package, enable)
            return {"ok": ok, "log": log}
        except Exception as e:
            return {"ok": False, "log": str(e)}

    def uninstall(self, serial: str, package: str) -> dict:
        try:
            ok, log = uninstall_for_user(self.adb, serial, package)
            return {"ok": ok, "log": log}
        except Exception as e:
            return {"ok": False, "log": str(e)}

    def export_csv(self, rows: list[dict]) -> dict:
        try:
            name = f"android-apps-{datetime.now().strftime('%Y%m%d-%H%M')}.csv"
            target = self._window.create_file_dialog(
                webview.SAVE_DIALOG, save_filename=name, file_types=("CSV 文件 (*.csv)",)
            )
            if not target:
                return {"ok": False, "cancelled": True}
            path = Path(target if isinstance(target, str) else target[0])
            with path.open("w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(["应用名", "包名", "类型", "状态", "版本", "体积(KB)", "安装时间", "最后更新"])
                for r in rows:
                    w.writerow(
                        [
                            r.get("display") or r.get("label") or "",
                            r.get("package", ""),
                            "系统" if r.get("kind") == "system" else "用户",
                            "已停用" if r.get("status") == "disabled" else "已启用",
                            r.get("version", ""),
                            r.get("size_kb", 0),
                            r.get("installed_at", ""),
                            r.get("updated_at", ""),
                        ]
                    )
            return {"ok": True, "path": str(path)}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ---------------- 运行中的进程 ----------------
    def procs(self, serial: str) -> dict:
        """任务管理器：一次 shell 往返拿进程表、内存水位与前台应用。"""
        try:
            known = {a.package for a in self.apps}
            snap = procs_snapshot(self.adb, serial, known)
        except Exception as e:
            return {"ok": False, "error": str(e), "items": [], "mem": {}}

        by_pkg = self._view
        items = []
        for it in snap["items"]:
            app = by_pkg.get(it["package"]) or {}
            items.append(
                {
                    **it,
                    "display": app.get("display") or derive_label(it["package"]),
                    "icon": app.get("icon", ""),
                    "kind": app.get("kind", "user"),
                    "status": app.get("status", "enabled"),
                    "foreground": it["package"] == snap["foreground"],
                }
            )

        mem = snap["mem"]
        fg = snap["foreground"]
        stats = {
            "processes": sum(i["count"] for i in items),
            "apps": len(items),
            "rss_kb": sum(i["rss_kb"] for i in items),
            "foreground": fg,
            "label": (by_pkg.get(fg) or {}).get("display") or fg,
            "at": datetime.now().strftime("%H:%M:%S"),
        }
        return {"ok": True, "items": items, "mem": mem, "stats": stats}

    def stop_proc(self, serial: str, package: str) -> dict:
        try:
            ok, text = procs_force_stop(self.adb, serial, package)
            return {"ok": ok, "text": text}
        except Exception as e:
            return {"ok": False, "text": str(e)}

    def proc_detail(self, serial: str, package: str) -> dict:
        try:
            return procs_detail(self.adb, serial, package)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def open_url(self, url: str) -> dict:
        try:
            import webbrowser

            webbrowser.open(url)
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def open_cache(self) -> dict:
        try:
            import os

            os.startfile(str(self.cache.root))  # noqa: S606
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}