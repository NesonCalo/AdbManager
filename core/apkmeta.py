"""从 APK 中提取应用显示名与图标（支持自适应图标与矢量图标）。"""
from __future__ import annotations

import base64
import io
import zipfile
from typing import NamedTuple

from . import axml, arsc, vectordrawable

_RASTER = (".png", ".webp", ".jpg", ".jpeg")


class ApkMeta(NamedTuple):
    package: str
    label: str
    icon_kind: str  # 'png' | 'svg' | ''
    icon_payload: bytes | None  # png 字节或 svg 源码
    icon_name: str
    version_name: str
    version_code: str


def read_meta(apk_bytes: bytes, locale: str = "zh-CN") -> ApkMeta:
    zf = zipfile.ZipFile(io.BytesIO(apk_bytes))
    names = set(zf.namelist())

    package = label = version_name = version_code = ""
    icon_kind, icon_payload, icon_name = "", None, ""

    if "AndroidManifest.xml" in names:
        root, pool = axml.parse_with_pool(zf.read("AndroidManifest.xml"))
    else:
        root, pool = None, None

    if root is None:
        return ApkMeta(package, label, "", None, "", "", "")

    package = (_attr_text(root.attrs.get("package"), pool) or "").strip()
    version_name = _attr_text(root.attrs.get("versionName"), pool) or ""
    vc = root.attrs.get("versionCode")
    version_code = str(vc[1]) if vc else ""

    app = root.find("application")
    if app is None:
        return ApkMeta(package, label, "", None, "", version_name, version_code)

    label_ref = axml.attr_ref(app, "label")
    label_lit_idx = axml.attr_raw_index(app, "label")
    icon_resid = axml.attr_ref(app, "icon") or axml.attr_ref(app, "roundIcon") or 0

    table = None
    if "resources.arsc" in names and (label_ref or icon_resid):
        try:
            table = arsc.ResourceTable(zf.read("resources.arsc"))
        except Exception:
            table = None

    if label_ref and table is not None:
        label = table.resolve_string(label_ref, locale) or ""
    if not label and label_lit_idx is not None and pool is not None:
        lit = pool.get(label_lit_idx)
        if lit and not lit.startswith("res/") and not lit.startswith("@"):
            label = lit

    if icon_resid and table is not None:
        got = _icon(zf, table, icon_resid, 0)
        if got:
            icon_kind, icon_payload, icon_name = got

    return ApkMeta(package, label, icon_kind, icon_payload, icon_name, version_name, version_code)


# ---------------------------------------------------------------- 图标
def _icon(zf, table, resid: int, depth: int):
    """解析资源为位图或 SVG；兼容无扩展名的资源文件名。"""
    if depth > 6:
        return None
    names = zf.namelist()
    name_set = set(names)

    raster_hit = None
    xml_paths: list[str] = []
    refs: list[int] = []

    for _dens, dtype, data in table.candidates(resid):
        if dtype == axml.TYPE_STRING:
            s = (table.string(data) or "").lstrip("/")
            if not s or s not in name_set:
                continue
            if s.lower().endswith(".xml"):
                xml_paths.append(s)
                continue
            try:
                head = zf.read(s)[:16]
            except Exception:
                continue
            if head.startswith(b"\x89PNG") or head.startswith(b"\xff\xd8") or head[:4] == b"RIFF":
                raster_hit = s
                break
        elif dtype == arsc.TYPE_REFERENCE and data not in refs:
            refs.append(data)

    if raster_hit:
        try:
            return ("png", zf.read(raster_hit), raster_hit)
        except Exception:
            return None

    for xml_path in xml_paths:
        got = _from_xml(zf, table, xml_path, depth)
        if got:
            return got

    for r in refs:
        got = _icon(zf, table, r, depth + 1)
        if got:
            return got
    return None


def _from_xml(zf, table, path: str, depth: int):
    try:
        raw = zf.read(path)
        node, _pool = axml.parse_with_pool(raw)
    except Exception:
        return None
    if node is None:
        return None

    if node.name == "adaptive-icon":
        bg_color, bg_svg = None, ""
        bg = node.find("background")
        if bg is not None:
            bg_color, bg_svg = _layer(zf, table, bg, 108, depth + 1)
        fg_svg = ""
        fg = node.find("foreground")
        if fg is not None:
            _c, fg_svg = _layer(zf, table, fg, 108, depth + 1)
        svg = vectordrawable.build_adaptive_svg(bg_svg, fg_svg, bg_color or "#ffffff")
        return ("svg", svg.encode("utf-8"), path)

    if node.name == "vector":
        svg = vectordrawable.render_vector(raw, table)
        if svg:
            return ("svg", svg.encode("utf-8"), path)
    return None


def _layer(zf, table, el, size: int, depth: int):
    """解析 adaptive-icon 的 layer：返回 (纯色背景, 内联 svg)。"""
    v = el.attrs.get("drawable")
    if not v:
        return None, ""
    resid = v[1] if v[0] == axml.TYPE_REFERENCE else 0

    if resid and table is not None:
        r = table.resolve(resid)
        if r and r[0] in (0x1C, 0x1D, 0x1E, 0x1F):
            color = _int_to_css(r[0], r[1])
            return color, ""
        got = _icon(zf, table, resid, depth + 1)
        if got:
            kind, payload, _name = got
            if kind == "png":
                b64 = base64.b64encode(payload).decode("ascii")
                return None, (
                    f'<image href="data:image/png;base64,{b64}" x="0" y="0" '
                    f'width="{size}" height="{size}" preserveAspectRatio="xMidYMid slice"/>'
                )
            svg = payload.decode("utf-8", "replace")
            svg = svg.replace('width="108"', f'width="{size}"', 1).replace(
                'height="108"', f'height="{size}"', 1
            )
            return None, svg
    return None, ""


def _int_to_css(dtype: int, data: int) -> str:
    if dtype == 0x1C:
        return "#%08x" % (data & 0xFFFFFFFF)
    if dtype == 0x1D:
        return "#ff%06x" % (data & 0xFFFFFF)
    if dtype == 0x1E:
        return "#%04x" % (data & 0xFFFF)
    return "#f%03x" % (data & 0xFFF)


def _attr_text(v, pool) -> str | None:
    if not v:
        return None
    if v[0] == axml.TYPE_STRING and pool is not None:
        return pool.get(v[1])
    return None