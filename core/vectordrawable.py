"""把 Android VectorDrawable（二进制 XML）转换为 SVG。"""
from __future__ import annotations

import base64

from . import axml

TYPE_INT_COLOR_ARGB8 = 0x1C
TYPE_INT_COLOR_RGB8 = 0x1D
TYPE_INT_COLOR_ARGB4 = 0x1E
TYPE_INT_COLOR_RGB4 = 0x1F
TYPE_REFERENCE = 0x01


def _num(v, default: float = 0.0) -> float:
    if v is None:
        return default
    try:
        return float(v[1])
    except Exception:
        return default


def _color(el: axml.Element, name: str, table, pool) -> str | None:
    v = el.attrs.get(name)
    if not v:
        return None
    dtype, data = v[0], v[1]
    if dtype == TYPE_REFERENCE and table is not None:
        r = table.resolve(data)
        if r is None:
            return None
        dtype, data = r[0], r[1]
        if dtype == TYPE_REFERENCE:
            r2 = table.resolve(data)
            if r2 is None:
                return None
            dtype, data = r2[0], r2[1]
    if dtype == TYPE_INT_COLOR_ARGB8:
        return "#%08x" % (data & 0xFFFFFFFF)
    if dtype == TYPE_INT_COLOR_RGB8:
        return "#ff%06x" % (data & 0xFFFFFF)
    if dtype == TYPE_INT_COLOR_ARGB4:
        return "#%04x" % (data & 0xFFFF)
    if dtype == TYPE_INT_COLOR_RGB4:
        return "#f%03x" % (data & 0xFFF)
    return None


def _string(el: axml.Element, name: str, pool) -> str | None:
    v = el.attrs.get(name)
    if not v:
        return None
    if v[0] == axml.TYPE_STRING and pool is not None:
        return pool.get(v[1])
    return None


def render_vector(data: bytes, table=None, pool_hint=None) -> str | None:
    """返回 <svg> 源码；失败返回 None。"""
    root, pool = axml.parse_with_pool(data)
    if root is None or root.name != "vector":
        return None
    vw = _num(root.attrs.get("viewportWidth"), 24) or 24
    vh = _num(root.attrs.get("viewportHeight"), 24) or 24
    body = _render_children(root, table, pool)
    if not body.strip():
        return None
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {vw:g} {vh:g}" '
        f'width="{vw:g}" height="{vh:g}">{body}</svg>'
    )


def _render_children(el: axml.Element, table, pool) -> str:
    out = []
    for c in el.children:
        if c.name == "path":
            out.append(_render_path(c, table, pool))
        elif c.name == "group":
            inner = _render_children(c, table, pool)
            if not inner:
                continue
            tx = _num(c.attrs.get("translateX"))
            ty = _num(c.attrs.get("translateY"))
            sx = _num(c.attrs.get("scaleX"), 1.0) or 1.0
            sy = _num(c.attrs.get("scaleY"), 1.0) or 1.0
            rot = _num(c.attrs.get("rotation"))
            px = _num(c.attrs.get("pivotX"))
            py = _num(c.attrs.get("pivotY"))
            tf = []
            if tx or ty:
                tf.append(f"translate({tx:g},{ty:g})")
            if rot:
                tf.append(f"rotate({rot:g},{px:g},{py:g})")
            if sx != 1 or sy != 1:
                tf.append(f"scale({sx:g},{sy:g})")
            attr = f' transform="{" ".join(tf)}"' if tf else ""
            out.append(f"<g{attr}>{inner}</g>")
        elif c.name == "clip-path":
            continue
    return "".join(out)


def _render_path(el: axml.Element, table, pool) -> str:
    d = _string(el, "pathData", pool)
    if not d:
        return ""
    fill = _color(el, "fillColor", table, pool)
    stroke = _color(el, "strokeColor", table, pool)
    sw = _num(el.attrs.get("strokeWidth"))
    alpha = _num(el.attrs.get("fillAlpha"), 1.0)
    if alpha == 0:
        alpha = 1.0
    if fill is None and stroke is None:
        fill = "#ff000000"
    attrs = [f'd="{d}"']
    attrs.append(f'fill="{fill}"' if fill else 'fill="none"')
    if fill and alpha < 1:
        attrs.append(f'fill-opacity="{alpha:g}"')
    if stroke:
        attrs.append(f'stroke="{stroke}" stroke-width="{sw or 1:g}"')
    return "<path " + " ".join(attrs) + "/>"


def svg_to_data_uri(svg: str) -> str:
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")


def build_adaptive_svg(bg_svg: str, fg_svg: str, bg_color: str | None) -> str:
    """拼合自适应图标：按启动器规则裁切 108dp 画布中心的 72dp 安全区。"""
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="18 18 72 72" '
        'width="108" height="108">'
    ]
    if bg_color:
        parts.append(f'<rect x="0" y="0" width="108" height="108" fill="{bg_color}"/>')
    if bg_svg:
        parts.append(bg_svg)
    if fg_svg:
        parts.append(fg_svg)
    parts.append("</svg>")
    return "".join(parts)