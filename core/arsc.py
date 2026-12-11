"""Android 资源表（resources.arsc）解析器。

支持：全局字符串池、包类型/键字符串池、typeSpec/type 块，
按资源 ID 解析字符串与文件路径，并按语言/密度择优。
"""
from __future__ import annotations

import struct

RES_TABLE_TYPE = 0x0002
RES_STRING_POOL_TYPE = 0x0001
RES_TABLE_PACKAGE_TYPE = 0x0200
RES_TABLE_TYPE_TYPE = 0x0201
RES_TABLE_TYPE_SPEC_TYPE = 0x0202

TYPE_NULL = 0x00
TYPE_REFERENCE = 0x01
TYPE_STRING = 0x03

DENSITY_ANY = 0xFFFE
DENSITY_NONE = 0xFFFF
_TARGET_DENSITY = 480


class Config:
    __slots__ = ("size", "language", "country", "density")

    def __init__(self, data: bytes, off: int):
        self.size = struct.unpack_from("<I", data, off)[0]
        self.language = data[off + 8 : off + 10].rstrip(b"\x00").decode("ascii", "ignore")
        self.country = data[off + 10 : off + 12].rstrip(b"\x00").decode("ascii", "ignore")
        self.density = struct.unpack_from("<H", data, off + 14)[0] if self.size >= 16 else 0

    def density_rank(self) -> int:
        if self.density in (0,):
            return 160
        if self.density == DENSITY_ANY:
            return 640
        if self.density == DENSITY_NONE:
            return 0
        return self.density


class Value:
    __slots__ = ("data_type", "data", "type_name", "density", "language", "country")

    def __init__(self, data_type: int, data: int, type_name: str, cfg: Config):
        self.data_type = data_type
        self.data = data
        self.type_name = type_name
        self.density = cfg.density_rank() if cfg else 160
        self.language = (cfg.language if cfg else "")
        self.country = (cfg.country if cfg else "")


class ResourceTable:
    """轻量资源表：resolve() 返回最优命中的原始值。"""

    def __init__(self, data: bytes):
        self.data = data
        self._global_pool = None
        self._entries: dict[int, list[Value]] = {}
        self._parse()

    # ---------- 解析 ----------
    def _parse(self) -> None:
        data = self.data
        if len(data) < 12:
            return
        typ, hsize, total = struct.unpack_from("<HHI", data, 0)
        if typ != RES_TABLE_TYPE:
            return
        pos, end = hsize, min(total, len(data))

        while pos + 8 <= end:
            ctype, chsize, csize = struct.unpack_from("<HHI", data, pos)
            if csize <= 0 or pos + csize > end:
                break
            if ctype == RES_STRING_POOL_TYPE and self._global_pool is None:
                from .axml import StringPool

                self._global_pool = StringPool(data, pos)
            elif ctype == RES_TABLE_PACKAGE_TYPE:
                self._parse_package(pos, csize)
            pos += csize

    def _parse_package(self, start: int, size: int) -> None:
        data = self.data
        _t, hsize, _s = struct.unpack_from("<HHI", data, start)
        pkg_id = struct.unpack_from("<I", data, start + 8)[0]
        type_strings_off, _last_type, key_strings_off, _last_key = struct.unpack_from(
            "<IIII", data, start + 268
        )
        from .axml import StringPool

        type_pool = StringPool(data, start + type_strings_off) if type_strings_off else None
        key_pool = StringPool(data, start + key_strings_off) if key_strings_off else None

        pos, end = start + hsize, start + size
        while pos + 8 <= end:
            ctype, chsize, csize = struct.unpack_from("<HHI", data, pos)
            if csize <= 0 or pos + csize > end:
                break
            if ctype == RES_TABLE_TYPE_TYPE:
                self._parse_type(pos, pkg_id, type_pool, key_pool)
            pos += csize

    def _parse_type(self, start: int, pkg_id: int, type_pool, key_pool) -> None:
        data = self.data
        _t, hsize, _s = struct.unpack_from("<HHI", data, start)
        type_id = data[start + 8]
        flags = data[start + 9]
        entry_count = struct.unpack_from("<I", data, start + 12)[0]
        entries_start = struct.unpack_from("<I", data, start + 16)[0]
        cfg = Config(data, start + 20)
        type_name = type_pool.get(type_id - 1) if type_pool else str(type_id)

        offs_pos = start + hsize
        if entry_count == 0 or offs_pos > start + _s:
            return

        # aapt2 编码：FLAG_SPARSE(0x01) 稀疏表、FLAG_OFFSET16(0x02) 16 位偏移
        pairs: list[tuple[int, int]] = []
        if flags & 0x01:
            n = min(entry_count, (start + _s - offs_pos) // 4)
            for v in struct.unpack_from("<%dI" % n, data, offs_pos):
                idx, off4 = v & 0xFFFF, (v >> 16) & 0xFFFF
                pairs.append((idx, off4 * 4))
        elif flags & 0x02:
            n = min(entry_count, (start + _s - offs_pos) // 2)
            for idx, v in enumerate(struct.unpack_from("<%dH" % n, data, offs_pos)):
                if v != 0xFFFF:
                    pairs.append((idx, v * 4))
        else:
            if offs_pos + 4 * entry_count > start + _s:
                return
            offsets = struct.unpack_from("<%dI" % entry_count, data, offs_pos)
            pairs = [(i, o) for i, o in enumerate(offsets) if o != 0xFFFFFFFF]

        for idx, eoff in pairs:
            ep = start + entries_start + eoff
            if ep + 8 > len(data):
                continue
            resid = (pkg_id << 24) | (type_id << 16) | idx

            size_or_key, flags_or_type = struct.unpack_from("<HH", data, ep)
            if size_or_key in (8, 16) and not (flags_or_type & 0x0001):
                # 标准条目：{size, flags, key} + Res_value
                if flags_or_type & 0x0001:
                    continue
                vp = ep + size_or_key
                _vsize, _res0, dtype, vdata = struct.unpack_from("<HBBI", data, vp)
            elif flags_or_type & 0x0008:
                # Android 14 紧凑条目：{key, flags|类型, data}
                dtype = (flags_or_type >> 8) & 0xFF
                vdata = struct.unpack_from("<I", data, ep + 4)[0]
            else:
                continue
            self._entries.setdefault(resid, []).append(Value(dtype, vdata, type_name, cfg))

    # ---------- 解析值 ----------
    def string(self, index: int) -> str:
        if self._global_pool is None:
            return ""
        return self._global_pool.get(index)

    def resolve(self, resid: int, lang: str = "") -> tuple[int, int, str] | None:
        """返回 (类型, 数据, 类型名)，按语言与密度择优。"""
        cands = self._entries.get(resid)
        if not cands:
            return None
        best = max(cands, key=lambda v: _score(v, lang))
        return (best.data_type, best.data, best.type_name)

    def resolve_string(self, resid: int, lang: str = "") -> str | None:
        for _ in range(4):
            r = self.resolve(resid, lang)
            if r is None:
                return None
            dtype, vdata, _tname = r
            if dtype == TYPE_STRING:
                s = self.string(vdata)
                return s or None
            if dtype == TYPE_REFERENCE:
                resid = vdata
                continue
            return None
        return None

    def resolve_file(self, resid: int, lang: str = "") -> str | None:
        """解析为 APK 内文件路径（.png/.webp/.xml）。"""
        for _ in range(6):
            r = self.resolve(resid, lang)
            if r is None:
                return None
            dtype, vdata, tname = r
            if dtype == TYPE_STRING:
                s = self.string(vdata)
                if not s:
                    return None
                low = s.lower()
                if low.endswith((".png", ".webp", ".jpg", ".jpeg", ".xml", ".9.png")):
                    return s
                # 高密度目录优先：类型名已带 drawable/mipmap
                return s
            if dtype == TYPE_REFERENCE:
                resid = vdata
                continue
            return None
        return None

    def best_file_candidate(self, resid: int) -> str | None:
        """在所有候选中挑密度最高的文件路径（用于图标）。"""
        cands = self._entries.get(resid) or []
        paths: list[tuple[int, str]] = []
        for v in cands:
            if v.data_type == TYPE_STRING:
                s = self.string(v.data)
                if s and s.lower().endswith((".png", ".webp", ".jpg", ".jpeg")):
                    paths.append((v.density, s))
        if not paths:
            return None
        paths.sort(key=lambda x: (x[0], len(x[1])), reverse=True)
        return paths[0][1]

    def candidates(self, resid: int) -> list[tuple[int, int, int]]:
        """返回 [(密度, 类型, 数据)]，按密度从高到低。"""
        out = [(v.density, v.data_type, v.data) for v in (self._entries.get(resid) or [])]
        out.sort(key=lambda x: x[0], reverse=True)
        return out


def _score(v: Value, lang: str) -> tuple[int, int]:
    lang_score = 0
    want_lang, _, want_region = lang.replace("_", "-").partition("-")
    if want_lang and v.language == want_lang:
        if want_region:
            lang_score = 4 if v.country == want_region else 3
        else:
            lang_score = 4 if not v.country else 3
    elif v.language == "":
        lang_score = 2
    elif v.language == "en":
        lang_score = 1
    dev = abs(v.density - _TARGET_DENSITY)
    density_score = 1000 - min(dev, 999)
    return (lang_score, density_score)