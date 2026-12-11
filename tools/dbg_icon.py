"""打印 adaptive-icon / vector 内部结构。"""
import sys, io, zipfile, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from core import axml
from core.apkmeta import _icon

apk, icon_resid_hex = sys.argv[1], sys.argv[2]
resid = int(icon_resid_hex, 16)
zf = zipfile.ZipFile(apk)
from core import arsc
table = arsc.ResourceTable(zf.read("resources.arsc"))

path = table.resolve_file(resid)
print("resolve_file:", path)
print("raster cand:", table.best_file_candidate(resid))
if path:
    node, pool = axml.parse_with_pool(zf.read(path.lstrip("/")))
    def dump(el, d=0):
        print("  " * d + f"<{el.name}>", {k: v for k, v in el.attrs.items() if len(k) < 24})
        for c in el.children:
            dump(c, d + 1)
    dump(node)
    for tag in ("background", "foreground", "monochrome"):
        el = node.find(tag)
        if el is None:
            continue
        v = el.attrs.get("drawable")
        print(f"{tag}: attr={v}")
        if v:
            r = table.resolve(v[1])
            print("   resolve ->", r, "string:", table.string(r[1])[:80] if r and r[0] == 3 else "")
            print("   raster ->", table.best_file_candidate(v[1]))
            print("   file   ->", table.resolve_file(v[1]))