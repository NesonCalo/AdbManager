"""在 type 块内搜索典型条目头，定位真实条目区起点。"""
import sys, io, zipfile, struct, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

path, ttype = sys.argv[1], int(sys.argv[2], 16)
data = zipfile.ZipFile(io.BytesIO(pathlib.Path(path).read_bytes())).read("resources.arsc")
typ, hsize, total = struct.unpack_from("<HHI", data, 0)
pos = hsize
while pos + 8 <= total:
    ctype, chsize, csize = struct.unpack_from("<HHI", data, pos)
    if ctype == 0x0200:
        p = pos + chsize
        while p + 8 <= pos + csize:
            t, hs, cs = struct.unpack_from("<HHI", data, p)
            if t == 0x0201 and data[p + 8] == ttype:
                es = struct.unpack_from("<I", data, p + 16)[0]
                body = data[p + es:p + cs]
                hits = [i for i in range(0, min(len(body) - 8, 400), 2) if body[i:i + 4] == b"\x08\x00\x00\x00"]
                print(f"chunk@0x{p:x} es=0x{es:x} bodylen={len(body)} 条目头命中前5: {hits[:5]}")
                if hits:
                    i = hits[0]
                    print("  样本:", body[i:i + 16].hex(" "))
                    print("  结构: size=%d flags=%d key=0x%x value(size=%d,type=0x%x,data=0x%x)" % (
                        struct.unpack_from("<H", body, i)[0],
                        struct.unpack_from("<H", body, i + 2)[0],
                        struct.unpack_from("<I", body, i + 4)[0],
                        struct.unpack_from("<H", body, i + 8)[0],
                        body[i + 11],
                        struct.unpack_from("<I", body, i + 12)[0]))
                print("  前16字节:", body[:16].hex(" "))
                sys.exit()
            p += cs
    pos += csize