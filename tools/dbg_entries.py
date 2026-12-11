"""探针：定位 type 块条目区起始的真实字节。"""
import sys, io, zipfile, struct, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

path, ttype = sys.argv[1], int(sys.argv[2], 16)
data = zipfile.ZipFile(io.BytesIO(pathlib.Path(path).read_bytes())).read("resources.arsc")
typ, hsize, total = struct.unpack_from("<HHI", data, 0)
pos = hsize
shown = 0
while pos + 8 <= total and shown < 2:
    ctype, chsize, csize = struct.unpack_from("<HHI", data, pos)
    if ctype == 0x0200:
        p = pos + chsize
        while p + 8 <= pos + csize:
            t, hs, cs = struct.unpack_from("<HHI", data, p)
            if t == 0x0201 and data[p + 8] == ttype and shown < 2:
                flags = data[p + 9]
                ec = struct.unpack_from("<I", data, p + 12)[0]
                es = struct.unpack_from("<I", data, p + 16)[0]
                print(f"chunk@0x{p:x} flags={flags} hsize={hs} ec={ec} es=0x{es:x} size={cs}")
                for probe in (0, 8, 16, 24):
                    print(f"  at es+{probe:3}: {data[p+es+probe:p+es+probe+12].hex(' ')}")
                print(f"  at p+es-16 : {data[p+es-16:p+es].hex(' ')}")
                shown += 1
            p += cs
    pos += csize