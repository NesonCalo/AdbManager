"""运行中进程采集：一次 shell 往返拿到进程表、内存水位与前台应用。"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# 一次调用里把三块信息拼在一起，省掉两次 adb 往返（每次约 100ms）
SNAPSHOT_CMD = (
    "ps -A -o PID,RSS,NAME; "
    "echo __SECTION__; "
    "cat /proc/meminfo; "
    "echo __SECTION__; "
    "dumpsys activity activities | grep -m 1 ResumedActivity"
)

_RESUMED_RE = re.compile(r"ActivityRecord\{\S+\s+u\d+\s+([A-Za-z0-9_.]+)/")


@dataclass
class ProcItem:
    package: str
    pids: list[int] = field(default_factory=list)
    rss_kb: int = 0

    @property
    def count(self) -> int:
        return len(self.pids)


def _parse_ps(text: str) -> list[tuple[int, int, str]]:
    rows: list[tuple[int, int, str]] = []
    for line in text.splitlines():
        parts = line.split(None, 2)
        if len(parts) < 3 or not parts[0].isdigit():
            continue
        try:
            pid = int(parts[0])
            rss = int(parts[1])
        except ValueError:
            continue
        name = parts[2].strip()
        if not name:
            continue
        rows.append((pid, rss, name))
    return rows


def _parse_meminfo(text: str) -> dict:
    values: dict[str, int] = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        key, _, rest = line.partition(":")
        num = rest.strip().split(" ")[0]
        if num.isdigit():
            values[key] = int(num)
    total = values.get("MemTotal", 0)
    avail = values.get("MemAvailable", values.get("MemFree", 0))
    return {"total_kb": total, "avail_kb": avail, "used_kb": max(total - avail, 0)}


def _parse_resumed(text: str) -> str:
    for line in text.splitlines():
        m = _RESUMED_RE.search(line)
        if m:
            return m.group(1)
    return ""


def snapshot(adb, serial: str, known: set[str] | None = None) -> dict:
    """采集一次进程快照。known 为已安装包名集合，用于过滤系统守护进程。"""
    res = adb.shell(serial, SNAPSHOT_CMD, timeout=25)
    out = res.out or ""
    chunks = out.split("__SECTION__")
    ps_text = chunks[0] if chunks else ""
    mem_text = chunks[1] if len(chunks) > 1 else ""
    act_text = chunks[2] if len(chunks) > 2 else ""

    merged: dict[str, ProcItem] = {}
    for pid, rss, name in _parse_ps(ps_text):
        if name.startswith("["):
            continue
        pkg = name.split(":", 1)[0]
        if "." not in pkg or pkg.endswith(".so"):
            continue
        if known is not None and pkg not in known:
            continue
        item = merged.get(pkg)
        if item is None:
            item = merged[pkg] = ProcItem(package=pkg)
        item.pids.append(pid)
        item.rss_kb += rss

    foreground = _parse_resumed(act_text)
    items = sorted(merged.values(), key=lambda i: i.rss_kb, reverse=True)
    return {
        "items": [
            {"package": i.package, "pids": i.pids, "count": i.count, "rss_kb": i.rss_kb}
            for i in items
        ],
        "mem": _parse_meminfo(mem_text),
        "foreground": foreground,
    }


def force_stop(adb, serial: str, package: str) -> tuple[bool, str]:
    res = adb.shell(serial, f"am force-stop {package}", timeout=25)
    text = (res.out or "").strip()
    err = (res.err or "").strip()
    if err and "Warning" not in err:
        return False, err
    return res.code == 0, text or "已发送结束指令"


_NUM = r"\s+(\d+)"


def detail(adb, serial: str, package: str) -> dict:
    """单包的详细内存构成（按需调用，约 0.5 秒）。"""
    res = adb.shell(serial, f"dumpsys meminfo {package}", timeout=25)
    text = res.out or ""
    info: dict = {"ok": bool(text), "pss_kb": 0, "rss_kb": 0, "java_kb": 0, "native_kb": 0, "activities": 0, "views": 0, "raw": text}

    m = re.search(r"TOTAL PSS:\s+(\d+)\s+TOTAL RSS:\s+(\d+)", text)
    if m:
        info["pss_kb"] = int(m.group(1))
        info["rss_kb"] = int(m.group(2))

    m = re.search(r"Dalvik Heap" + _NUM + _NUM, text)
    if m:
        info["java_kb"] = int(m.group(1))
    m = re.search(r"Native Heap" + _NUM + _NUM, text)
    if m:
        info["native_kb"] = int(m.group(1))
    m = re.search(r"Activities:" + _NUM, text)
    if m:
        info["activities"] = int(m.group(1))
    m = re.search(r"Views:" + _NUM, text)
    if m:
        info["views"] = int(m.group(1))
    return info