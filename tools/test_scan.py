"""数据层联调：扫描设备并解析前 N 个应用的名称/图标。"""
import sys, time, pathlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from core.adb import Adb, AdbError
from core.scanner import scan, set_enabled, uninstall_for_user
from core.cache import MetaCache
from core.apkmeta import read_meta

N = int(sys.argv[2]) if len(sys.argv) > 2 else 5
serial = sys.argv[1] if len(sys.argv) > 1 else None

adb = Adb()
print("adb:", adb.exe, "|", adb.version)
devs = adb.devices()
for d in devs:
    print("  设备:", d.serial, d.state, d.model)
if not serial:
    serial = next((d.serial for d in devs if d.online), None)
if not serial:
    print("无在线设备")
    sys.exit(1)

t0 = time.time()
res = scan(adb, serial, lambda m: print("  ·", m))
print(f"扫描耗时 {time.time()-t0:.1f}s  应用 {len(res.apps)}")
sys_c = sum(1 for a in res.apps if a.kind == "system")
dis = sum(1 for a in res.apps if a.status == "disabled")
print(f"  系统 {sys_c} · 用户 {len(res.apps)-sys_c} · 已停用 {dis}")

cache = MetaCache()
t0 = time.time()
ok = 0
for a in res.apps[:N]:
    entry = cache.get(serial, a.package)
    if entry:
        print(f"  缓存 {a.package}: {entry['label']!r}")
        ok += 1
        continue
    paths = adb.package_apk_paths(serial, a.package)
    base = next((p for p in paths if p.endswith("base.apk")), paths[0] if paths else "")
    if not base:
        print("  无 APK:", a.package)
        continue
    try:
        data = adb.pull_bytes(serial, base)
        m = read_meta(data, "zh-CN")
        cache.put(serial, a.package, m.label or a.package, m.icon_kind, m.icon_payload)
        ok += 1
        print(f"  {a.package:45} {m.label!r:18} {m.icon_kind}:{len(m.icon_payload or b'')}B")
    except Exception as e:
        print("  失败", a.package, e)
print(f"解析 {ok} 个，用时 {time.time()-t0:.1f}s")
cache.flush(serial)