"""应用列表扫描：包状态、类型、版本、体积。"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict

from .adb import Adb

_PKG_LINE = re.compile(r"^Package \[(.+?)\]")


@dataclass
class AppInfo:
    package: str
    label: str = ""
    kind: str = "user"  # system | user
    status: str = "enabled"  # enabled | disabled
    version: str = ""
    version_code: str = ""
    size_kb: int = 0
    code_path: str = ""
    installed_at: str = ""
    updated_at: str = ""
    flags: str = ""
    removed: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ScanResult:
    serial: str
    model: str = ""
    brand: str = ""
    android: str = ""
    sdk: str = ""
    apps: list[AppInfo] = field(default_factory=list)
    log: list[str] = field(default_factory=list)


def _set_of(adb: Adb, serial: str, flag: str) -> set[str]:
    """读取包集合。多用户设备必须显式指定 --user 0，否则 shell 会因无权访问其它用户而报错。"""
    for cmd in (f"pm list packages {flag} --user 0", f"pm list packages {flag}"):
        r = adb.shell(serial, cmd, timeout=120)
        pkgs = {
            line.strip()[8:]
            for line in r.out.splitlines()
            if line.strip().startswith("package:")
        }
        if pkgs:
            return pkgs
    return set()


def parse_dumpsys(text: str) -> dict[str, dict]:
    """解析 dumpsys package 中每个包的关键字段。"""
    result: dict[str, dict] = {}
    cur: dict | None = None
    for raw in text.splitlines():
        s = raw.strip()
        if s.startswith("Packages:") or s.startswith("Hidden system packages:"):
            cur = None
            continue
        m = _PKG_LINE.match(s)
        if m:
            cur = result.setdefault(m.group(1), {})
            continue
        if cur is None:
            continue
        if s.startswith("codePath="):
            cur.setdefault("code_path", s[9:].strip())
        elif s.startswith("versionName="):
            cur.setdefault("version_name", s[12:].strip())
        elif s.startswith("firstInstallTime="):
            cur.setdefault("first_install", s[17:].strip())
        elif s.startswith("lastUpdateTime="):
            cur.setdefault("last_update", s[16:].strip())
        elif s.startswith("pkgFlags=["):
            cur.setdefault("flags", s[10:].strip("[]"))
        elif s.startswith("User 0:"):
            if "installed=true" in s:
                cur.setdefault("installed", "true")
            mm = re.search(r"\benabled=(\d+)", s)
            if mm:
                cur.setdefault("enabled_state", mm.group(1))
    return {k: v for k, v in result.items() if v.get("code_path")}


def _sizes(adb: Adb, serial: str, paths: list[str]) -> dict[str, int]:
    """批量获取目录/文件体积（KB）。"""
    out: dict[str, int] = {}
    uniq = sorted({p for p in paths if p})
    step = 40
    for i in range(0, len(uniq), step):
        chunk = uniq[i : i + step]
        quoted = " ".join("'" + p.replace("'", "'\\''") + "'" for p in chunk)
        r = adb.shell(serial, f"du -sk {quoted} 2>/dev/null", timeout=120)
        for line in r.out.splitlines():
            parts = line.strip().split("\t") if "\t" in line else line.strip().split(None, 1)
            if len(parts) < 2:
                continue
            size, path = parts[0].strip(), parts[1].strip()
            if size.isdigit():
                out[path] = int(size)
    return out


def derive_label(package: str) -> str:
    seg = package.rstrip(".").split(".")[-1]
    seg = re.sub(r"[_\-.]+", " ", seg).strip()
    return seg[:1].upper() + seg[1:] if seg else package


def scan(adb: Adb, serial: str, log) -> ScanResult:
    res = ScanResult(serial=serial)

    props = adb.props(serial)
    res.model = props.get("ro.product.model") or ""
    res.brand = props.get("ro.product.brand") or ""
    res.android = props.get("ro.build.version.release") or ""
    res.sdk = props.get("ro.build.version.sdk") or ""
    log(f"设备：{res.brand} {res.model} · Android {res.android} (API {res.sdk})")

    enabled = _set_of(adb, serial, "-e")
    disabled = _set_of(adb, serial, "-d")
    system = _set_of(adb, serial, "-s")
    log(f"包状态：已启用 {len(enabled)} · 已停用 {len(disabled)} · 系统 {len(system)}")

    log("读取应用清单与版本信息…")
    dumpsys = adb.shell(serial, "dumpsys package", timeout=180)
    info = parse_dumpsys(dumpsys.out)
    log(f"解析到 {len(info)} 个已安装应用")

    all_pkgs = set(enabled) | set(disabled) | set(info)
    if not all_pkgs:
        raise RuntimeError("没有读取到任何应用，请确认设备已解锁并授权 USB 调试")

    log("统计应用体积…")
    sizes = _sizes(adb, serial, [v.get("code_path", "") for v in info.values()])

    for pkg in sorted(all_pkgs):
        meta = info.get(pkg, {})
        status = "disabled" if (pkg in disabled and pkg not in enabled) else "enabled"
        if pkg in disabled:
            status = "disabled"
        kind = "system" if pkg in system else "user"
        code_path = meta.get("code_path", "")
        res.apps.append(
            AppInfo(
                package=pkg,
                label="",
                kind=kind,
                status=status,
                version=meta.get("version_name", ""),
                size_kb=sizes.get(code_path, 0),
                code_path=code_path,
                installed_at=meta.get("first_install", ""),
                updated_at=meta.get("last_update", ""),
                flags=meta.get("flags", ""),
            )
        )

    log(f"扫描完成：{len(res.apps)} 个应用")
    return res


def set_enabled(adb: Adb, serial: str, package: str, enable: bool) -> tuple[bool, str]:
    """启停用应用（对系统应用使用 disable-user，可还原）。"""
    if enable:
        cmd = f"pm enable {package}"
    else:
        cmd = f"pm disable-user --user 0 {package}"
    r = adb.shell(serial, cmd, timeout=40)
    out = (r.out + r.err).strip()
    ok = r.code == 0 and "Error" not in out and "Exception" not in out
    return ok, f"$ {cmd}\n{out or '(无输出)'}"


def uninstall_for_user(adb: Adb, serial: str, package: str) -> tuple[bool, str]:
    """仅卸载当前用户（系统应用可用，不影响系统分区）。"""
    cmd = f"pm uninstall --user 0 {package}"
    r = adb.shell(serial, cmd, timeout=120)
    out = (r.out + r.err).strip()
    ok = "Success" in out
    return ok, f"$ {cmd}\n{out or '(无输出)'}"