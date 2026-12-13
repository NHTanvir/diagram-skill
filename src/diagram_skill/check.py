"""Find layout problems from coordinates alone: no screenshot, no draw.io, no model."""

from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass

from .layout import Box
from .measure import block_size, text_width, wrap
from .read import Cell, Page, Point, edge_route, label_spot
from .styles import contrast

RULES = {
    "overlap": "two shapes cover each other",
    "label-overflow": "the label is probably larger than its shape",
    "dangling-edge": "an edge is not attached to a shape at both ends",
    "edge-through-node": "an edge runs through a shape it does not connect",
    "edge-overlap": "two edges without a common end share a line",
    "label-collision": "an edge label covers a shape or another edge label",
    "low-contrast": "label and background have a contrast ratio below 4.5 (3 for large text)",
    "crossings": "more crossing edges than --max-crossings allows",
}
SLACK = 1.1  # text sizes are estimates, so 10% too much is still fine
MAX_CELLS = 5000


@dataclass
class Finding:
    rule: str
    page: str
    cells: list[str]
    message: str


def check_page(page: Page, max_crossings: int | None = None) -> tuple[dict, list[Finding]]:
    findings: list[Finding] = []

    def add(rule: str, message: str, *cells: Cell) -> None:
        findings.append(Finding(rule, page.name, [cell.id for cell in cells], message))

    cells = list(page.cells.values())
    nodes = [c for c in cells if c.kind == "vertex" and not _edge_label(page, c)]
    edges = [c for c in cells if c.kind == "edge"]
    if len(nodes) + len(edges) > MAX_CELLS:
        raise ValueError(f"page '{page.name}' has more than {MAX_CELLS} shapes and edges")
    above = {c.id: set(page.above(c)) for c in cells}
    boxes = {c.id: _bounds(c) for c in nodes}
    solid = [c for c in nodes if not _is_text(c) and min(boxes[c.id].w, boxes[c.id].h) > 0]

    by_left = sorted(solid, key=lambda c: boxes[c.id].x)
    for i, a in enumerate(by_left):
        one = boxes[a.id]
        for b in by_left[i + 1 :]:
            two = boxes[b.id]
            if two.x >= one.x + one.w - 1:
                break
            if a.id in above[b.id] or b.id in above[a.id] or not _cover(one, two, 1):
                continue
            low, high = sorted((a, b), key=lambda c: c.order)
            if _within(boxes[high.id], boxes[low.id]):
                continue  # a shape drawn on top of a larger one, like a hand-made group
            if _within(boxes[low.id], boxes[high.id]) and high.style.get("fillColor") == "none":
                continue
            add("overlap", f"'{low.name}' and '{high.name}' overlap", low, high)

    for node in nodes:
        if problem := _overflow(node):
            add("label-overflow", f"the label '{node.name}' {problem}", node)
        if problem := _contrast(page, node, boxes):
            add("low-contrast", f"the label '{node.name}' {problem}", node)

    routes: list[tuple[Cell, list[Point]]] = []
    for edge in edges:
        missing = []
        for side, key, loose in (("source", edge.source, edge.start), ("target", edge.target, edge.end)):
            if key and key not in page.cells:
                missing.append(f"its {side} '{key[:40]}' does not exist or is hidden")
            elif not key:
                missing.append(f"its {side} {'ends in empty space' if loose else 'is missing'}")
        if missing:
            add("dangling-edge", f"edge {_edge_name(page, edge)}: {' and '.join(missing)}", edge)
        if (route := edge_route(page, edge)) is not None:
            routes.append((edge, route))

    for edge, route in routes:
        ends = [page.cells[key] for key in (edge.source, edge.target) if key in page.cells]
        related = {c.id for c in ends} | {key for c in ends for key in above[c.id]}
        for node in solid:
            box = boxes[node.id]
            if node.id in related or node.children or above[node.id] & {c.id for c in ends}:
                continue
            if any(c.kind == "vertex" and c.id in boxes and _within(boxes[c.id], box) for c in ends):
                continue
            if any(_hits(a, b, box) for a, b in zip(route, route[1:], strict=False)):
                add(
                    "edge-through-node",
                    f"edge {_edge_name(page, edge)} runs through '{node.name}'",
                    edge,
                    node,
                )

    crossings = 0
    for i, (a, one) in enumerate(routes):
        for b, two in routes[i + 1 :]:
            if not _close(one, two):
                continue
            count, shared = _compare(one, two)
            crossings += count
            if shared > 10 and not {a.source, a.target} & {b.source, b.target} - {""}:
                names = f"{_edge_name(page, a)} and {_edge_name(page, b)}"
                add("edge-overlap", f"edges {names} run on the same line for {shared:.0f} px", a, b)
    if max_crossings is not None and crossings > max_crossings:
        add("crossings", f"{crossings} edge crossings, the limit is {max_crossings}")
    _labels(page, routes, solid, boxes, add)
    stats = {
        "name": page.name,
        "nodes": len(nodes),
        "edges": len(edges),
        "crossings": crossings,
        "edges_without_route": sum(1 for e in edges if not any(e is r for r, _ in routes)),
    }
    return stats, findings


def as_dict(finding: Finding) -> dict:
    return asdict(finding)


def _edge_label(page: Page, cell: Cell) -> bool:
    parent = page.cells.get(cell.parent)
    return "edgeLabel" in cell.style or (parent is not None and parent.kind == "edge")


def _is_text(cell: Cell) -> bool:
    style = cell.style
    return "text" in style or (style.get("fillColor") == "none" and style.get("strokeColor") == "none")


def _edge_name(page: Page, edge: Cell) -> str:
    ends = [page.cells[key].name if key in page.cells else "?" for key in (edge.source, edge.target)]
    return f"'{edge.name if edge.label else ends[0] + ' -> ' + ends[1]}'"


def _number(cell: Cell, key: str, default: float) -> float:
    try:
        value = float(cell.style.get(key) or default)
    except ValueError:
        return default
    return value if math.isfinite(value) else default


def _bounds(cell: Cell) -> Box:
    angle = math.radians(_number(cell, "rotation", 0))
    box = cell.box
    if not angle:
        return box
    cos, sin = abs(math.cos(angle)), abs(math.sin(angle))
    w, h = box.w * cos + box.h * sin, box.w * sin + box.h * cos
    return Box(box.cx - w / 2, box.cy - h / 2, w, h)


def _cover(a: Box, b: Box, slack: float) -> bool:
    return (
        min(a.x + a.w, b.x + b.w) - max(a.x, b.x) > slack
        and min(a.y + a.h, b.y + b.h) - max(a.y, b.y) > slack
    )


def _within(a: Box, b: Box) -> bool:
    return a.x >= b.x - 1 and a.y >= b.y - 1 and a.x + a.w <= b.x + b.w + 1 and a.y + a.h <= b.y + b.h + 1


def _label_inside(cell: Cell) -> bool:
    style = cell.style
    return (
        style.get("verticalLabelPosition", "middle") == "middle"
        and style.get("labelPosition", "center") == "center"
    )


def _overflow(cell: Cell) -> str:
    style, box = cell.style, cell.box
    shape = style.get("shape", "")
    if not cell.label or not cell.measurable or not _label_inside(cell) or box.w <= 0 or box.h <= 0:
        return ""
    if (
        style.get("overflow")
        or "image" in style
        or shape in ("image", "label")
        or shape.startswith("mxgraph.")
    ):
        return ""
    if "text" in style and style.get("whiteSpace") != "wrap":
        return ""  # free text has no outline to leave
    size, bold = _number(cell, "fontSize", 12), _number(cell, "fontStyle", 0) % 2 == 1
    width, height = box.w, box.h
    if "swimlane" in style:
        height = _number(cell, "startSize", 23)
        if style.get("horizontal") == "0":
            width, height = box.h, height
    elif style.get("horizontal") == "0":
        width, height = height, width
    lines = (
        wrap(cell.label, width, size, bold) if style.get("whiteSpace") == "wrap" else cell.label.split("\n")
    )
    w, h = block_size(lines, size, bold)
    if "rhombus" in style or shape == "rhombus":
        fits = w / width + h / height <= SLACK
    elif "ellipse" in style or shape == "ellipse":
        fits = (w / width) ** 2 + (h / height) ** 2 <= SLACK
    else:
        fits = w <= width * SLACK and h <= height * SLACK + 2
    return "" if fits else f"needs about {w:.0f} x {h:.0f} px, the shape has {width:.0f} x {height:.0f}"


def _color(value: str | None, default: str) -> str | None:
    """#RRGGBB for a style color, or None if it can't be known from the file."""
    if value in (None, "", "default"):
        return default
    if match := re.match(r"light-dark\(\s*(#[0-9A-Fa-f]{6})\s*,", value):
        value = match[1]
    if re.fullmatch(r"#[0-9A-Fa-f]{3}", value):
        value = "#" + "".join(c * 2 for c in value[1:])
    return value if re.fullmatch(r"#[0-9A-Fa-f]{6}", value) else None


def _contrast(page: Page, cell: Cell, boxes: dict[str, Box]) -> str:
    style = cell.style
    if (
        not cell.label
        or not cell.measurable
        or "image" in style
        or style.get("shape", "").startswith("mxgraph.")
    ):
        return ""
    if any(_number(cell, key, 100) < 100 for key in ("opacity", "textOpacity", "fillOpacity")):
        return ""
    back = style.get("labelBackgroundColor")
    if back in (None, "", "none"):
        back, key = "none" if "text" in style else None, cell
        if _label_inside(cell):
            back = style.get("fillColor", back)
            if style.get("gradientColor", "none") not in ("none", ""):
                return ""
        else:
            back = "none"
        if back == "none":  # look through to the shape behind
            behind = [
                c for c in page.cells.values() if c.id in boxes and c.order < key.order and not _is_text(c)
                and c.style.get("fillColor") != "none" and _cover(boxes[c.id], boxes[key.id], 0)
            ]  # fmt: skip
            if behind:
                top = max(behind, key=lambda c: c.order)
                swimlane = "swimlane" in top.style
                back = (
                    top.style.get("swimlaneFillColor", "default") if swimlane else top.style.get("fillColor")
                )
                if back == "none" or top.style.get("gradientColor", "none") != "none":
                    return ""
            else:
                back = None
    text, fill = _color(style.get("fontColor"), "#000000"), _color(back, "#FFFFFF")
    if not text or not fill:
        return ""
    size, bold = _number(cell, "fontSize", 12), _number(cell, "fontStyle", 0) % 2 == 1
    needed = 3.0 if size >= 24 or (bold and size >= 18.66) else 4.5
    ratio = contrast(text, fill)
    return f"has a contrast of {ratio:.1f} ({text} on {fill}), it needs {needed}" if ratio < needed else ""


def _hits(a: Point, b: Point, box: Box, inset: float = 2) -> bool:
    """Does a segment enter a box? (Liang-Barsky clipping, so slanted lines work too)"""
    x0, x1, y0, y1 = box.x + inset, box.x + box.w - inset, box.y + inset, box.y + box.h - inset
    if x0 >= x1 or y0 >= y1:
        return False
    low, high, dx, dy = 0.0, 1.0, b[0] - a[0], b[1] - a[1]
    for step, room in ((-dx, a[0] - x0), (dx, x1 - a[0]), (-dy, a[1] - y0), (dy, y1 - a[1])):
        if step == 0:
            if room <= 0:
                return False
        elif step < 0:
            low = max(low, room / step)
        else:
            high = min(high, room / step)
    return low < high


def _close(one: list[Point], two: list[Point]) -> bool:
    return all(
        min(p[axis] for p in one) <= max(p[axis] for p in two) + 1
        and min(p[axis] for p in two) <= max(p[axis] for p in one) + 1
        for axis in (0, 1)
    )


def _compare(one: list[Point], two: list[Point]) -> tuple[int, float]:
    """Number of crossings, and the length that both lines share."""
    crossings, shared = 0, 0.0
    for a, b in zip(one, one[1:], strict=False):
        for c, d in zip(two, two[1:], strict=False):
            turns = _turn(a, b, c) * _turn(a, b, d), _turn(c, d, a) * _turn(c, d, b)
            if turns[0] < 0 and turns[1] < 0:
                crossings += 1
                continue
            for flat in (0, 1):  # both segments vertical (0) or horizontal (1), on one line
                if abs(a[flat] - b[flat]) < 1 and abs(c[flat] - d[flat]) < 1 and abs(a[flat] - c[flat]) < 2:
                    way = 1 - flat
                    ends = (
                        min(max(a[way], b[way]), max(c[way], d[way])),
                        max(min(a[way], b[way]), min(c[way], d[way])),
                    )
                    shared += max(0.0, ends[0] - ends[1])
    return crossings, shared


def _turn(a: Point, b: Point, c: Point) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _labels(page: Page, routes, solid: list[Cell], boxes: dict[str, Box], add) -> None:
    placed: list[tuple[Cell, Box]] = []
    for edge, route in routes:
        if not edge.label or not edge.measurable:
            continue
        size = _number(edge, "fontSize", 11)
        lines = edge.label.split("\n")
        w, h = max(text_width(line, size) for line in lines), len(lines) * size * 1.2
        x, y = label_spot(route, edge)
        box = Box(x - w / 2, y - h / 2, w, h)
        for node in solid:
            if not node.children and _cover(box, boxes[node.id], 4):
                add("label-collision", f"the edge label '{edge.name}' covers '{node.name}'", edge, node)
        for other, spot in placed:
            if _cover(box, spot, 2):
                add(
                    "label-collision",
                    f"the edge labels '{other.name}' and '{edge.name}' overlap",
                    other,
                    edge,
                )
        placed.append((edge, box))
