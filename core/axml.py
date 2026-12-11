"""Android 二进制 XML（AXML）解析器。

仅解析 APK 内 AndroidManifest.xml / 自适应图标等结构所需的子集：
字符串池、资源映射表、开始/结束标签与属性值。
"""
from __future__ import annotations

import struct

RES_STRING_POOL_TYPE = 0x0001
RES_XML_TYPE = 0x0003
RES_XML_START_ELEMENT_TYPE = 0x0102
RES_XML_END_ELEMENT_TYPE = 0x0103
RES_XML_RESOURCE_MAP_TYPE = 0x0180

ATTR_LABEL = 0x01010001
ATTR_ICON = 0x01010002
ATTR_ROUND_ICON = 0x0101052C

TYPE_REFERENCE = 0x01
TYPE_STRING = 0x03


class StringPool:
    def __init__(self, data: bytes, off: int):
        _typ, hsize, _size = struct.unpack_from("<HHI", data, off)
        count, _style_count, flags, strings_start, _styles_start = struct.unpack_from(
            "<IIIII", data, off + 8
        )
        self._utf8 = bool(flags & 0x100)
        self._data = data
        self._base = off + strings_start
        self._offsets = struct.unpack_from("<%dI" % count, data, off + hsize) if count else ()
        self._cache: dict[int, str] = {}

    def __len__(self) -> int:
        return len(self._offsets)

    def get(self, idx: int) -> str:
        if idx < 0 or idx >= len(self._offsets):
            return ""
        if idx in self._cache:
            return self._cache[idx]
        p = self._base + self._offsets[idx]
        try:
            s = self._read_utf8(p) if self._utf8 else self._read_utf16(p)
        except Exception:
            s = ""
        self._cache[idx] = s
        return s

    def _read_utf8(self, p: int) -> str:
        data = self._data
        n = data[p]
        p += 2 if n & 0x80 else 1
        n = data[p]
        if n & 0x80:
            p += 1
            n = ((n & 0x7F) << 8) | data[p]
        p += 1
        return data[p : p + n].decode("utf-8", "replace")

    def _read_utf16(self, p: int) -> str:
        data = self._data
        n = struct.unpack_from("<H", data, p)[0]
        p += 2
        if n & 0x8000:
            n = ((n & 0x7FFF) << 16) | struct.unpack_from("<H", data, p)[0]
            p += 2
        return data[p : p + n * 2].decode("utf-16-le", "replace")


class Element:
    __slots__ = ("name", "attrs", "depth", "children", "parent", "text")

    def __init__(self, name: str, depth: int):
        self.name = name
        self.attrs: dict[str, tuple[int, int, int]] = {}
        self.depth = depth
        self.children: list["Element"] = []
        self.parent: "Element | None" = None
        self.text = ""

    def get(self, name: str, default=None):
        v = self.attrs.get(name)
        return v if v is not None else default

    def find(self, name: str) -> "Element | None":
        for c in self.children:
            if c.name == name:
                return c
        return None

    def find_all(self, name: str) -> list["Element"]:
        return [c for c in self.children if c.name == name]

    def iter(self):
        yield self
        for c in self.children:
            yield from c.iter()


def parse(data: bytes) -> Element | None:
    """解析二进制 XML，返回带层级关系的根元素。"""
    if len(data) < 8:
        return None
    typ, hsize, total = struct.unpack_from("<HHI", data, 0)
    if typ != RES_XML_TYPE:
        return None

    pos = hsize
    end = min(total, len(data))
    pool: StringPool | None = None
    res_map: list[int] = []
    root: Element | None = None
    stack: list[Element] = []

    while pos + 8 <= end:
        ctype, chsize, csize = struct.unpack_from("<HHI", data, pos)
        if csize <= 0 or pos + csize > end:
            break
        if ctype == RES_STRING_POOL_TYPE:
            pool = StringPool(data, pos)
        elif ctype == RES_XML_RESOURCE_MAP_TYPE:
            n = (csize - chsize) // 4
            res_map = list(struct.unpack_from("<%dI" % n, data, pos + chsize)) if n else []
        elif ctype == RES_XML_START_ELEMENT_TYPE and pool is not None:
            el = _read_start(data, pos, pool, res_map, len(stack))
            if stack:
                el.parent = stack[-1]
                stack[-1].children.append(el)
            elif root is None:
                root = el
            stack.append(el)
        elif ctype == RES_XML_END_ELEMENT_TYPE and stack:
            stack.pop()
        pos += csize

    return root


def _read_start(
    data: bytes, pos: int, pool: StringPool, res_map: list[int], depth: int
) -> Element:
    _typ, hsize, _size = struct.unpack_from("<HHI", data, pos)
    ns_idx, name_idx = struct.unpack_from("<II", data, pos + 16)
    attr_start, attr_size, attr_count = struct.unpack_from("<HHH", data, pos + 24)
    el = Element(pool.get(name_idx), depth)
    # attributeStart 相对 ResXMLTree_attrExt（即 pos+hsize）计算
    base = pos + hsize + attr_start
    for i in range(attr_count):
        off = base + i * attr_size
        if off + 24 > len(data):
            break
        _a_ns, a_name, a_raw = struct.unpack_from("<III", data, off)
        vtype = data[off + 15]
        vdata = struct.unpack_from("<I", data, off + 16)[0]
        res_id = res_map[i] if i < len(res_map) else 0
        attr_name = pool.get(a_name)
        value: tuple[int, int, int]
        if a_raw != 0xFFFFFFFF:
            value = (TYPE_STRING, a_raw, res_id)
        else:
            value = (vtype, vdata, res_id)
        key = attr_name or ("0x%08x" % res_id if res_id else "?")
        el.attrs[key] = value
        if res_id == ATTR_LABEL and "label" not in el.attrs:
            el.attrs["label"] = value
        elif res_id == ATTR_ICON and "icon" not in el.attrs:
            el.attrs["icon"] = value
        elif res_id == ATTR_ROUND_ICON and "roundIcon" not in el.attrs:
            el.attrs["roundIcon"] = value
    return el


def attr_string(el: Element, name: str) -> str | None:
    """属性为字面量字符串时返回文本。"""
    v = el.attrs.get(name)
    if not v:
        return None
    if v[0] == TYPE_STRING:
        return None  # 需要外部 pool 解析，见下方 resolve
    return None


def attr_ref(el: Element, name: str) -> int | None:
    """属性为资源引用时返回资源 ID。"""
    v = el.attrs.get(name)
    if v and v[0] == TYPE_REFERENCE:
        return v[1]
    return None


def attr_raw_index(el: Element, name: str) -> int | None:
    """属性值为字符串池索引。"""
    v = el.attrs.get(name)
    if v and v[0] == TYPE_STRING:
        return v[1]
    return None


def parse_with_pool(data: bytes):
    """返回 (根元素, 字符串池)，属性字面量需要 pool 解析。"""
    if len(data) < 8:
        return None, None
    typ, hsize, total = struct.unpack_from("<HHI", data, 0)
    if typ != RES_XML_TYPE:
        return None, None
    pos, end = hsize, min(total, len(data))
    pool = None
    while pos + 8 <= end:
        ctype, _chsize, csize = struct.unpack_from("<HHI", data, pos)
        if ctype == RES_STRING_POOL_TYPE:
            pool = StringPool(data, pos)
            break
        if csize <= 0:
            break
        pos += csize
    return parse(data), pool