"""调试 type 块编码（flags/entryCount/偏移与原始字节）。"""
import sys, io, zipfile, struct, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

path = sys.argv[1]
target_type = int(sys.argv[2], 16)
target_idx = int(sys.argv[3], 16)

data = zipfile.ZipFile(io.BytesIO(pathlib.Path(path).read_bytes())).read("resources.arsc")
typ, hsize, total = struct.unpack_from("<HHI", data, 0)
pos = hsize
while pos + 8 <= total:
    ctype, chsize, csize = struct.unpack_from("<HHI", data, pos)
    if ctype == 0x0200:  # package
        pkg_hsize = chsize
        p = pos + pkg_hsize
        while p + 8 <= pos + csize:
            t, hs, cs = struct.unpack_from("<HHI", data, p)
            if t == 0x0201:
                tid = data[p + 8]
                flags = data[p + 9]
                ec = struct.unpack_from("<I", data, p + 12)[0]
                es = struct.unpack_from("<I", data, p + 16)[0]
                if tid == target_type:
                    print(f"type chunk @0x{p:x} id={tid} flags=0x{flags:x} hsize={hs} entryCount={ec} entriesStart=0x{es:x} size={cs}")
                    offs = p + hs
                    print("  first offs:", [hex(struct.unpack_from('<I', data, offs + 4*i)[0]) for i in range(min(6, ec))])
                    if target_idx < ec:
                        if flags & 1:
                            v = struct.unpack_from("<I", data, offs + 4 * target_idx)[0]
                            print(f"  sparse raw=0x{v:08x} idx={v & 0xFFFF} off4={(v >> 16) & 0xFFFF}")
                        elif flags & 2:
                            v = struct.unpack_from("<H", data, offs + 2 * target_idx)[0]
                            print(f"  offset16 raw=0x{v:x} -> {v*4}")
                            ep = p + es + v * 4
                            print("  entry bytes:", data[ep:ep + 16].hex(" "))
                            print("  bytes@*2:", data[p + es + v * 2:p + es + v * 2 + 16].hex(" "))
                        else:
                            v = struct.unpack_from("<I", data, offs + 4 * target_idx)[0]
                            print(f"  offset32 raw=0x{v:x}")
                            ep = p + es + v
                            print("  entry bytes:", data[ep:ep + 16].hex(" "))
            p += cs
    pos += csize