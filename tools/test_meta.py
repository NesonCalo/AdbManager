"""解析器冒烟测试：输出应用名与图标类型/大小，并把图标落盘用于肉眼检查。"""
import sys, time, pathlib, base64

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from core.apkmeta import read_meta

out = pathlib.Path(__file__).parent / "icons"
out.mkdir(exist_ok=True)

for p in sys.argv[1:]:
    name = pathlib.Path(p).stem
    t0 = time.time()
    m = read_meta(pathlib.Path(p).read_bytes(), "zh-CN")
    dt = (time.time() - t0) * 1000
    size = len(m.icon_payload) if m.icon_payload else 0
    print(f"{name[:38]:40} | label={m.label!r:20} | icon={m.icon_kind}:{size}B | {dt:.0f}ms")
    if m.icon_payload:
        ext = "png" if m.icon_kind == "png" else "svg"
        (out / f"{name}.{ext}").write_bytes(m.icon_payload)