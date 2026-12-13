"""Read .drawio files, plain or compressed, into pages with absolute positions. Files are untrusted input."""

from __future__ import annotations

import base64
import binascii
import math
import re
import xml.etree.ElementTree as ET
import zlib
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

from .layout import Box

MAX_LABEL = 20_000  # longer labels are cut and not measured
MAX_BYTES = 20_000_000  # for the file, and for all inflated pages together
Point = tuple[float, float]


class DrawioError(ValueError):
    pass


@dataclass
class Cell:
    id: str
    parent: str
    kind: str  # vertex, edge or other (layers)
    label: str
    style: dict[str, str]
    order: int
    box: Box | None = None
    source: str = ""
    target: str = ""
    start: Point | None = None  # loose ends of an edge
    end: Point | None = None
    points: list[Point] = field(default_factory=list)
    at: Point = (0.0, 0.0)  # label position on an edge
    offset: Point = (0.0, 0.0)
    measurable: bool = True  # false if the label has markup whose size we can't estimate
    children: int = 0

    @property
    def name(self) -> str:
        return short(self.label) or self.id


@dataclass
class Page:
    name: str
    cells: dict[str, Cell]

    def above(self, cell: Cell) -> list[str]:
        result = []
        while cell.parent in self.cells and cell.parent not in result:
            result.append(cell.parent)
            cell = self.cells[cell.parent]
        return result


def short(text: str, size: int = 40) -> str:
    """One printable line for messages. Labels come from files we don't trust."""
    text = "".join(c if c.isprintable() else " " for c in " ".join(text.split()))
    return text if len(text) <= size else text[: size - 3] + "..."


class _Text(HTMLParser):
    BREAKS = {"br", "div", "p", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "hr"}
    PLAIN = {"br", "div", "p", "b", "i", "u", "em", "strong", "span"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.plain = True

    def handle_starttag(self, tag, attrs):
        if tag not in self.PLAIN or any(name in ("style", "color", "size") for name, _ in attrs):
            self.plain = False
        if tag in self.BREAKS and (tag == "br" or (self.parts and self.parts[-1] != "\n")):
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(data)


def plain_label(value: str, style: dict[str, str]) -> tuple[str, bool]:
    """Text of a label, and whether its size and color follow from the cell style alone."""
    if len(value) > MAX_LABEL:
        return value[:MAX_LABEL], False
    if style.get("html") != "1":
        return value.strip(), True
    parser = _Text()
    parser.feed(value)
    parser.close()
    return "".join(parser.parts).replace("\xa0", " ").strip(), parser.plain


def parse_style(text: str) -> dict[str, str]:
    result = {}
    for part in text.split(";"):
        key, equals, value = part.strip().partition("=")
        if key:
            result[key] = value if equals else ""
    return result


def _xml(text: str, where: str) -> ET.Element:
    if re.search(r"<!(DOCTYPE|ENTITY)", text, re.I):
        raise DrawioError(
            f"{where} has a DOCTYPE, which draw.io never writes. Refused, it can hide an entity bomb"
        )
    try:
        return ET.fromstring(text)
    except (ET.ParseError, ValueError) as error:
        raise DrawioError(f"{where} is not valid XML: {error}") from None


def _inflate(text: str, where: str, limit: int) -> str:
    try:
        packed = base64.b64decode("".join(text.split()), validate=True)
        stream = zlib.decompressobj(-15)
        data = stream.decompress(packed, limit + 1)
    except (binascii.Error, ValueError, zlib.error):
        raise DrawioError(f"{where} is neither XML nor a compressed diagram") from None
    if len(data) > limit:
        raise DrawioError(f"{where} inflates to more than {MAX_BYTES // 1_000_000} MB, refused")
    if not stream.eof:
        raise DrawioError(f"{where} is cut off: its compressed data has no end")
    try:
        return unquote(data.decode("utf-8"), errors="strict")
    except UnicodeDecodeError:
        raise DrawioError(f"{where} has compressed data that is not UTF-8 text") from None


def load(path: str | Path) -> list[Page]:
    try:
        with open(path, "rb") as file:
            data = file.read(MAX_BYTES + 1)
    except OSError as error:
        raise DrawioError(f"can't read the file: {error.strerror}") from None
    if len(data) > MAX_BYTES:
        raise DrawioError(f"the file is larger than {MAX_BYTES // 1_000_000} MB")
    try:
        text = data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
    except UnicodeDecodeError:
        raise DrawioError("the file is not text, export it as .drawio XML") from None
    return loads(text)


def loads(text: str) -> list[Page]:
    root = _xml(text, "the file")
    if root.tag == "mxGraphModel":
        return [_page("Page-1", root)]
    if root.tag != "mxfile":
        raise DrawioError(f"expected <mxfile> or <mxGraphModel>, found <{short(root.tag)}>")
    pages, left = [], MAX_BYTES
    for n, diagram in enumerate(root.iter("diagram"), 1):
        name = diagram.get("name") or f"Page-{n}"
        where = f"page {n}"
        model = diagram.find("mxGraphModel")
        if model is None and (packed := (diagram.text or "").strip()):
            inflated = _inflate(packed, where, left)
            left -= len(inflated)
            model = _xml(inflated, where)
        if model is None:
            pages.append(Page(name, {}))
        elif model.tag != "mxGraphModel":
            raise DrawioError(f"{where} has no <mxGraphModel>")
        else:
            pages.append(_page(name, model))
    if not pages:
        raise DrawioError("the file has no <diagram>")
    return pages


def _number(element: ET.Element | None, key: str, cell: str, default: float = 0.0) -> float:
    text = element.get(key) if element is not None else None
    if not text:
        return default
    try:
        value = float(text)
    except ValueError:
        value = math.nan
    if not math.isfinite(value) or abs(value) > 1e9:
        raise DrawioError(f"cell '{short(cell)}' has a bad number: {key}=\"{short(text)}\"")
    return value


def _point(element: ET.Element | None, cell: str) -> Point | None:
    return None if element is None else (_number(element, "x", cell), _number(element, "y", cell))


def _page(name: str, model: ET.Element) -> Page:
    cells: dict[str, Cell] = {}
    shapes: dict[str, ET.Element | None] = {}
    hidden: set[str] = set()
    folded: set[str] = set()
    root = model.find("root")
    for order, outer in enumerate(root if root is not None else []):
        raw = (
            outer if outer.tag == "mxCell" else outer.find("mxCell")
        )  # <object> and <UserObject> wrap a cell
        if raw is None:
            continue
        key = outer.get("id") or raw.get("id") or f"cell {order + 1}"
        if key in cells:
            raise DrawioError(f"two cells have the id '{short(key)}'")
        style = parse_style(raw.get("style") or "")
        label, measurable = plain_label(raw.get("value") or outer.get("label") or "", style)
        kind = "vertex" if raw.get("vertex") == "1" else "edge" if raw.get("edge") == "1" else "other"
        cells[key] = Cell(key, raw.get("parent") or "", kind, label, style, order, measurable=measurable)
        cells[key].source, cells[key].target = raw.get("source") or "", raw.get("target") or ""
        shapes[key] = raw.find("mxGeometry")
        if raw.get("visible") == "0":
            hidden.add(key)
        if raw.get("collapsed") == "1":
            folded.add(key)
    page = Page(name, cells)
    above = {key: page.above(cell) for key, cell in cells.items()}

    # Positions are relative to the parent cell, so parents come first.
    for key in sorted(cells, key=lambda k: len(above[k])):
        cell, shape = cells[key], shapes[key]
        parent = cells.get(cell.parent)
        base = parent.box if parent and parent.box else Box(0, 0, 0, 0)
        if cell.kind == "edge":
            _edge(cell, shape, base)
        elif cell.kind == "vertex":
            x, y, w, h = (_number(shape, k, key) for k in ("x", "y", "width", "height"))
            if shape is not None and shape.get("relative") == "1":
                offset = _point(shape.find("mxPoint[@as='offset']"), key) or (0.0, 0.0)
                cell.at, cell.offset = (x, y), offset
                x, y = x * base.w + offset[0], y * base.h + offset[1]
            cell.box = Box(base.x + x, base.y + y, w, h)
            if parent and parent.kind == "vertex":
                parent.children += 1
    gone = {k for k in cells if k in hidden or any(a in hidden or a in folded for a in above[k])}
    return Page(name, {key: cell for key, cell in cells.items() if key not in gone})


def _edge(cell: Cell, shape: ET.Element | None, base: Box) -> None:
    if shape is None:
        return

    def move(point: Point | None) -> Point | None:
        return None if point is None else (point[0] + base.x, point[1] + base.y)

    cell.start = move(_point(shape.find("mxPoint[@as='sourcePoint']"), cell.id))
    cell.end = move(_point(shape.find("mxPoint[@as='targetPoint']"), cell.id))
    cell.points = [move(_point(p, cell.id)) for p in shape.findall("Array[@as='points']/mxPoint")]
    if shape.get("relative") == "1":
        cell.at = (_number(shape, "x", cell.id), _number(shape, "y", cell.id))
        cell.offset = _point(shape.find("mxPoint[@as='offset']"), cell.id) or (0.0, 0.0)


def edge_route(page: Page, edge: Cell) -> list[Point] | None:
    """The line as drawn, or None if draw.io picks the route itself when it opens the file."""
    ends = []
    for key, loose in ((edge.source, edge.start), (edge.target, edge.end)):
        other = page.cells.get(key)
        if other is not None and other.kind == "vertex" and other.box:
            ends.append(other.box)
        elif loose is not None:
            ends.append(Box(*loose, 0, 0))
        else:
            return None
    router = edge.style.get("edgeStyle", "none") or "none"
    if edge.style.get("curved") == "1" and (edge.points or router != "none"):
        return None
    straight = router == "none"
    fixed = [_fixed(ends[0], edge.style, "exit"), _fixed(ends[1], edge.style, "entry")]
    centre = [p or (b.cx, b.cy) for p, b in zip(fixed, ends, strict=True)]
    line = [centre[0], *edge.points, centre[1]]
    first = fixed[0] or _float(ends[0], line[1], straight)
    last = fixed[1] or _float(ends[1], first if len(line) == 2 else line[-2], straight)
    if not edge.points and not fixed[0] and fixed[1]:
        first = _float(ends[0], last, straight)
    line = [first, *edge.points, last]
    if not straight and any(
        abs(a[0] - b[0]) > 1 and abs(a[1] - b[1]) > 1 for a, b in zip(line, line[1:], strict=False)
    ):
        return None
    return line


def _fixed(box: Box, style: dict[str, str], end: str) -> Point | None:
    try:
        x, y = float(style[end + "X"]), float(style[end + "Y"])
        dx, dy = float(style.get(end + "Dx") or 0), float(style.get(end + "Dy") or 0)
    except (KeyError, ValueError):
        return None
    point = box.x + x * box.w + dx, box.y + y * box.h + dy
    return point if all(math.isfinite(v) for v in point) else None


def _float(box: Box, to: Point, straight: bool) -> Point:
    """Where a line to `to` leaves a box: towards the centre, or at a right angle for orthogonal routers."""
    if not straight:
        if box.y <= to[1] <= box.y + box.h:
            return (box.x if to[0] < box.cx else box.x + box.w), to[1]
        if box.x <= to[0] <= box.x + box.w:
            return to[0], (box.y if to[1] < box.cy else box.y + box.h)
    dx, dy = to[0] - box.cx, to[1] - box.cy
    scale = max(abs(dx) / (box.w / 2) if box.w else 0, abs(dy) / (box.h / 2) if box.h else 0)
    return (box.cx + dx / scale, box.cy + dy / scale) if scale > 1 else (box.cx, box.cy)


def label_spot(route: list[Point], edge: Cell) -> Point:
    """Middle of an edge label. draw.io counts from -1 (start) to 1 (end) along the line."""
    lengths = [math.dist(a, b) for a, b in zip(route, route[1:], strict=False)]
    left = (max(-1.0, min(1.0, edge.at[0])) / 2 + 0.5) * sum(lengths)
    for (a, b), length in zip(zip(route, route[1:], strict=False), lengths, strict=True):
        if left <= length and length:
            part = left / length
            nx, ny = (b[1] - a[1]) / length, (b[0] - a[0]) / length
            return (
                a[0] + (b[0] - a[0]) * part + nx * edge.at[1] + edge.offset[0],
                a[1] + (b[1] - a[1]) * part - ny * edge.at[1] + edge.offset[1],
            )
        left -= length
    return route[-1]
