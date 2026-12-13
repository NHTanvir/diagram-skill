"""Draw a page as SVG, for a quick look without draw.io. Unknown shapes become plain boxes."""

from __future__ import annotations

import re
from html import escape

from .check import _edge_label
from .layout import Box
from .measure import text_width, wrap
from .read import Cell, Page, edge_route, label_spot
from .write import number as n


def _color(cell: Cell, key: str, default: str) -> str:
    """Only plain hex colors get into the SVG. The file is untrusted."""
    value = cell.style.get(key, default)
    return value if value == "none" or re.fullmatch(r"#(?:[0-9A-Fa-f]{3}){1,2}", value) else default


def _float(cell: Cell, key: str, default: float) -> float:
    try:
        return min(200.0, max(0.0, float(cell.style.get(key) or default)))
    except ValueError:
        return default


def _text(
    lines: list[str], x: float, y: float, size: float, color: str, bold: bool, anchor: str = "middle"
) -> str:
    """Lines centred around y."""
    weight = ' font-weight="bold"' if bold else ""
    top = y - (len(lines) - 1) * size * 0.6 + size * 0.35
    spans = "".join(
        f'<tspan x="{n(x)}" y="{n(top + i * size * 1.2)}">{escape(t)}</tspan>' for i, t in enumerate(lines)
    )
    return f'<text font-size="{n(size)}" fill="{color}" text-anchor="{anchor}"{weight}>{spans}</text>'


def _outline(cell: Cell, box: Box) -> str:
    x, y, w, h = box.x, box.y, box.w, box.h
    style, shape = cell.style, cell.style.get("shape", "")
    paint = f'fill="{_color(cell, "fillColor", "#FFFFFF")}" stroke="{_color(cell, "strokeColor", "#000000")}"'
    lid = ""  # lines drawn on top of the filled outline
    if "swimlane" in style:
        head = min(h, _float(cell, "startSize", 23))
        body = paint.replace(
            f'fill="{_color(cell, "fillColor", "#FFFFFF")}"',
            f'fill="{_color(cell, "swimlaneFillColor", "none")}"',
        )
        return (
            f'<rect x="{n(x)}" y="{n(y)}" width="{n(w)}" height="{n(h)}" {body}/>'
            f'<rect x="{n(x)}" y="{n(y)}" width="{n(w)}" height="{n(head)}" {paint}/>'
        )
    if "ellipse" in style or shape == "ellipse":
        return f'<ellipse cx="{n(box.cx)}" cy="{n(box.cy)}" rx="{n(w / 2)}" ry="{n(h / 2)}" {paint}/>'
    if "rhombus" in style or shape == "rhombus":
        path = f"M{n(box.cx)} {n(y)}L{n(x + w)} {n(box.cy)}L{n(box.cx)} {n(y + h)}L{n(x)} {n(box.cy)}Z"
    elif shape == "hexagon":
        s = min(w / 2, _float(cell, "size", 20) if style.get("fixedSize") == "1" else w / 4)
        path = (
            f"M{n(x + s)} {n(y)}H{n(x + w - s)}L{n(x + w)} {n(box.cy)}L{n(x + w - s)} {n(y + h)}"
            f"H{n(x + s)}L{n(x)} {n(box.cy)}Z"
        )
    elif shape.startswith("cylinder"):
        s = min(h / 4, _float(cell, "size", 15))
        arc = f"A{n(w / 2)} {n(s)} 0 0"
        path = f"M{n(x)} {n(y + s)}{arc} 1 {n(x + w)} {n(y + s)}V{n(y + h - s)}{arc} 1 {n(x)} {n(y + h - s)}Z"
        lid = f"M{n(x)} {n(y + s)}{arc} 0 {n(x + w)} {n(y + s)}"
    elif shape == "umlActor":
        r, arms, hips = min(w, h) / 5, y + h / 3, y + h * 2 / 3
        path = (
            f"M{n(box.cx - r)} {n(y + r)}a{n(r)} {n(r)} 0 1 0 {n(2 * r)} 0a{n(r)} {n(r)} 0 1 0 {n(-2 * r)} 0"
        )
        lid = (
            f"M{n(box.cx)} {n(y + 2 * r)}V{n(hips)}M{n(x)} {n(arms)}H{n(x + w)}"
            f"M{n(x)} {n(y + h)}L{n(box.cx)} {n(hips)}L{n(x + w)} {n(y + h)}"
        )
    elif shape == "document":
        d = h * min(1.0, _float(cell, "size", 0.3))
        path = (
            f"M{n(x)} {n(y)}H{n(x + w)}V{n(y + h - d / 2)}Q{n(x + w * 0.75)} {n(y + h - 1.4 * d)} {n(box.cx)} "
            f"{n(y + h - d / 2)}Q{n(x + w / 4)} {n(y + h + 0.4 * d)} {n(x)} {n(y + h - d / 2)}Z"
        )
    else:
        radius = min(w, h) * 0.15 if style.get("rounded") == "1" else 0
        return f'<rect x="{n(x)}" y="{n(y)}" width="{n(w)}" height="{n(h)}" rx="{n(radius)}" {paint}/>'
    inner = f'<path d="{lid}" fill="none" stroke="{_color(cell, "strokeColor", "#000000")}"/>' if lid else ""
    return f'<path d="{path}" {paint}/>{inner}'


def _node(cell: Cell) -> str:
    box, style = cell.box, cell.style
    size, bold = _float(cell, "fontSize", 12), style.get("fontStyle") in ("1", "3", "5", "7")
    color = _color(cell, "fontColor", "#000000")
    out = "" if "text" in style else _outline(cell, box)
    if not cell.label:
        return out
    lines = (
        wrap(cell.label, box.w, size, bold) if style.get("whiteSpace") == "wrap" else cell.label.split("\n")
    )
    x, y, anchor = box.cx, box.cy, "middle"
    if "swimlane" in style:
        y = box.y + min(box.h, _float(cell, "startSize", 23)) / 2
    elif style.get("verticalLabelPosition") == "bottom":
        y = box.y + box.h + 4 + len(lines) * size * 0.6
    elif style.get("shape", "").startswith("cylinder"):
        y += min(box.h / 4, _float(cell, "size", 15)) / 2
    elif style.get("shape") == "document":
        y -= box.h * min(1.0, _float(cell, "size", 0.3)) / 4
    if style.get("align") == "left":
        x, anchor = box.x + 2, "start"
    return out + _text(lines, x, y, size, color, bold, anchor)


def to_svg(page: Page) -> str:
    cells = list(page.cells.values())
    nodes = [c for c in cells if c.kind == "vertex" and not _edge_label(page, c)]
    edges = [(c, edge_route(page, c)) for c in cells if c.kind == "edge"]
    areas = [c.box for c in nodes]
    areas += [Box(*point, 0, 0) for _, route in edges for point in route or []]
    if not areas:
        areas = [Box(0, 0, 100, 40)]
    left, top = min(b.x for b in areas) - 20, min(b.y for b in areas) - 20
    width, height = max(b.x + b.w for b in areas) + 20 - left, max(b.y + b.h for b in areas) + 36 - top
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{n(left)} {n(top)} {n(width)} {n(height)}" '
        f'width="{n(width)}" height="{n(height)}" font-family="Helvetica, Arial, sans-serif">',
        f"<title>{escape(page.name)}</title>",
        '<defs><marker id="arrow" markerWidth="9" markerHeight="8" refX="8.5" refY="4" orient="auto-start-reverse">'
        '<path d="M0 0L9 4L0 8Z" fill="context-stroke"/></marker></defs>',
        f'<rect x="{n(left)}" y="{n(top)}" width="{n(width)}" height="{n(height)}" fill="#FFFFFF"/>',
    ]
    out += [_node(c) for c in nodes if "swimlane" in c.style or c.children]
    labels = []
    for edge, route in edges:
        if route is None:
            continue
        line = " ".join(f"{n(x)},{n(y)}" for x, y in route)
        ends = 'marker-end="url(#arrow)"' if edge.style.get("endArrow") != "none" else ""
        ends += ' marker-start="url(#arrow)"' if edge.style.get("startArrow", "none") != "none" else ""
        ends += ' stroke-dasharray="5 4"' if edge.style.get("dashed") == "1" else ""
        stroke = _color(edge, "strokeColor", "#000000")
        out.append(
            f'<polyline points="{line}" fill="none" stroke="{stroke}" stroke-linejoin="round" {ends}/>'
        )
        if edge.label:
            size, lines = _float(edge, "fontSize", 11), edge.label.split("\n")
            x, y = label_spot(route, edge)
            w, h = max(text_width(t, size) for t in lines) + 6, len(lines) * size * 1.2 + 2
            labels.append(
                f'<rect x="{n(x - w / 2)}" y="{n(y - h / 2)}" width="{n(w)}" height="{n(h)}" fill="#FFFFFF"/>'
                + _text(lines, x, y, size, _color(edge, "fontColor", "#000000"), False)
            )
    out += [_node(c) for c in nodes if not ("swimlane" in c.style or c.children)]
    return "\n".join([*out, *labels, "</svg>"]) + "\n"
