"""调试单个 APK 的 application 属性与图标候选。"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from core import axml, arsc

for p in sys.argv[1:]:
    data = pathlib.Path(p).read_bytes()
    import zipfile, io
    zf = zipfile.ZipFile(io.BytesIO(data))
    root, pool = axml.parse_with_pool(zf.read("AndroidManifest.xml"))
    app = root.find("application")
    print("=" * 70)
    print(pathlib.Path(p).name)
    print(" app attrs:", {k: v for k, v in app.attrs.items() if k in ("label", "icon", "roundIcon", "theme")})
    table = arsc.ResourceTable(zf.read("resources.arsc"))
    for key in ("label", "icon", "roundIcon"):
        v = app.attrs.get(key)
        if not v:
            continue
        rid = v[1]
        cands = table._entries.get(rid) or []
        print(f"  {key} resid=0x{rid:08x} candidates={len(cands)}")
        for c in cands[:12]:
            s = table.string(c.data) if c.data_type == arsc.TYPE_STRING else ""
            print(f"     type={c.type_name:10} dt={c.data_type} dens={c.density:4} lang={c.language!r:4} -> {s[-60:]!r}")
        if cands and cands[0].data_type == arsc.TYPE_REFERENCE:
            for c in cands[:4]:
                print(f"     ref 0x{c.data:08x} -> entries={len(table._entries.get(c.data) or [])}")