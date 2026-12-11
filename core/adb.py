"""adb 进程封装：设备发现、shell 命令、APK 拉取。"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

_WINGET_HINT = (
    Path(os.environ.get("LOCALAPPDATA", ""))
    / "Microsoft/WinGet/Packages/Google.PlatformTools_Microsoft.Winget.Source_8wekyb3d8bbwe/platform-tools/adb.exe"
)


@dataclass
class Result:
    code: int
    out: str
    err: str

    @property
    def ok(self) -> bool:
        return self.code == 0


@dataclass
class Device:
    serial: str
    state: str
    model: str
    product: str
    transport: str

    @property
    def online(self) -> bool:
        return self.state == "device"


class AdbError(RuntimeError):
    pass


class Adb:
    """adb 可执行文件定位与命令执行。"""

    def __init__(self, exe: str | None = None):
        self._exe = exe or self._locate()

    # ---------------- 定位 ----------------
    @staticmethod
    def _locate() -> str:
        candidates: list[Path] = []

        env = os.environ.get("ADB_PATH")
        if env:
            candidates.append(Path(env))

        if getattr(sys, "frozen", False):
            base = Path(sys.executable).parent
            packed = getattr(sys, "_MEIPASS", None)
            if packed:
                candidates += [Path(packed) / "platform-tools" / "adb.exe"]
        else:
            base = Path(__file__).resolve().parent.parent
        candidates += [base / "platform-tools" / "adb.exe", base / "adb.exe", base.parent / "platform-tools" / "adb.exe"]

        found = shutil.which("adb")
        if found:
            candidates.append(Path(found))

        candidates.append(_WINGET_HINT)

        for c in candidates:
            if c and c.is_file():
                return str(c)
        raise AdbError("未找到 adb.exe，请把 platform-tools 放到程序目录下，或设置 ADB_PATH 环境变量")

    @property
    def exe(self) -> str:
        return self._exe

    @property
    def version(self) -> str:
        try:
            r = self.run(["version"], timeout=10)
            for line in r.out.splitlines():
                if "Android Debug Bridge" in line:
                    return line.strip()
        except Exception:
            pass
        return "未知版本"

    # ---------------- 执行 ----------------
    def run(self, args: list[str], timeout: float = 60, serial: str | None = None) -> Result:
        cmd = [self._exe]
        if serial:
            cmd += ["-s", serial]
        cmd += args
        try:
            p = subprocess.run(
                cmd,
                capture_output=True,
                timeout=timeout,
                creationflags=CREATE_NO_WINDOW,
            )
        except subprocess.TimeoutExpired:
            return Result(124, "", "命令超时")
        except FileNotFoundError as e:
            raise AdbError(f"adb 无法执行: {e}") from e
        out = p.stdout.decode("utf-8", "replace")
        err = p.stderr.decode("utf-8", "replace")
        return Result(p.returncode, out, err)

    def shell(self, serial: str, command: str, timeout: float = 60) -> Result:
        return self.run(["shell", command], timeout=timeout, serial=serial)

    # ---------------- 设备 ----------------
    def devices(self) -> list[Device]:
        r = self.run(["devices", "-l"], timeout=15)
        out: list[Device] = []
        for line in r.out.splitlines():
            line = line.strip()
            if not line or line.startswith("List of devices") or line.startswith("*"):
                continue
            parts = line.split()
            if len(parts) < 2:
                continue
            serial, state = parts[0], parts[1]
            extra = {}
            for tok in parts[2:]:
                if ":" in tok:
                    k, v = tok.split(":", 1)
                    extra[k] = v
            out.append(
                Device(
                    serial=serial,
                    state=state,
                    model=extra.get("model", extra.get("device", "未知设备")),
                    product=extra.get("product", ""),
                    transport=extra.get("transport_id", ""),
                )
            )
        return out

    def props(self, serial: str) -> dict[str, str]:
        keys = [
            "ro.product.model",
            "ro.product.brand",
            "ro.build.version.release",
            "ro.build.version.sdk",
            "ro.product.manufacturer",
            "ro.serialno",
        ]
        cmd = ";".join(f"getprop {k}" for k in keys)
        r = self.shell(serial, cmd, timeout=20)
        vals = [v.strip() for v in r.out.splitlines()]
        while len(vals) < len(keys):
            vals.append("")
        return {k: v for k, v in zip(keys, vals)}

    # ---------------- 拉取 ----------------
    def pull_bytes(self, serial: str, remote: str, timeout: float = 180) -> bytes:
        """通过 exec-out 读取远端文件内容。"""
        cmd = [self._exe, "-s", serial, "exec-out", "cat", remote]
        fd, tmp = tempfile.mkstemp(suffix=".bin")
        os.close(fd)
        try:
            with open(tmp, "wb") as f:
                p = subprocess.run(cmd, stdout=f, stderr=subprocess.PIPE, timeout=timeout, creationflags=CREATE_NO_WINDOW)
            if p.returncode != 0:
                raise AdbError(p.stderr.decode("utf-8", "replace").strip() or "读取 APK 失败")
            return Path(tmp).read_bytes()
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass

    def package_apk_paths(self, serial: str, package: str) -> list[str]:
        r = self.shell(serial, f"pm path {package}", timeout=20)
        paths = []
        for line in r.out.splitlines():
            line = line.strip()
            if line.startswith("package:"):
                paths.append(line[8:].strip())
        return paths