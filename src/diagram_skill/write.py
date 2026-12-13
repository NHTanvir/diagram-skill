"""Write the .drawio file. Edges use no draw.io router: every bend is stored, so the app shows the checked route."""

from __future__ import annotations

import html
import xml.etree.ElementTree as ET

from .layout import FONT, HEADER, MARGIN, TITLE_FONT, Box, Layout
from .measure import block_size
from .route import Route
from .spec import Graph
from .styles import LINE, SHAPES, TEXT, colors


def number(value: float) -> str:
    return f"{value:.6f}".rstrip("0").rstrip(".") or "0"


def label_html(lines: list[str]) -> str:
    """draw.io reads labels as HTML, so the text is escaped once here and once more by the XML writer."""
    return "<br>".join(html.escape(line, quote=False) for line in lines)


def to_drawio(graph: Graph, layout: Layout, routes: list[Route]) -> str:
    file = ET.Element("mxfile", host="diagram-skill")
    page = ET.SubElement(file, "diagram", id="page-1", name=graph.title or "Page-1")
    model = ET.SubElement(
        page, "mxGraphModel", grid="1", gridSize="10", guides="1", connect="1", arrows="1", fold="1", page="0"
    )
    root = ET.SubElement(model, "root")
    ET.SubElement(root, "mxCell", id="0")
    ET.SubElement(root, "mxCell", id="1", parent="0")

    def vertex(name: str, value: str, style: str, box: Box, parent: str) -> None:
        cell = ET.SubElement(root, "mxCell", id=name, value=value, style=style, vertex="1", parent=parent)
        size = {"x": box.x, "y": box.y, "width": box.w, "height": box.h}
        ET.SubElement(cell, "mxGeometry", {k: number(v) for k, v in size.items()} | {"as": "geometry"})

    def relative(box: Box, parent: str | None) -> tuple[Box, str]:
        if parent is None:
            return box, "1"
        outer = layout.groups[parent]
        return Box(box.x - outer.x, box.y - outer.y, box.w, box.h), f"group-{parent}"

    if graph.title:
        width, height = block_size([graph.title], TITLE_FONT, bold=True)
        style = (
            f"text;html=1;align=left;verticalAlign=middle;fontSize={TITLE_FONT};fontStyle=1;fontColor={TEXT};"
        )
        vertex("title", label_html([graph.title]), style, Box(MARGIN, 30, round(width) + 20, 30), "1")
    for name, group in graph.groups.items():
        fill, line, _ = colors(group.color)
        box, parent = relative(layout.groups[name], group.parent)
        style = (
            f"swimlane;html=1;startSize={HEADER};collapsible=0;fontStyle=1;fontSize={FONT};fontColor={TEXT};"
            f"fillColor={fill};swimlaneFillColor=#FFFFFF;strokeColor={line};"
        )
        vertex(f"group-{name}", label_html([group.label]), style, box, parent)
    for name, node in graph.nodes.items():
        fill, line, text = colors(node.color)
        box, parent = relative(layout.cells[name], node.group)
        style = (
            f"{SHAPES[node.shape].style}fontSize={FONT};fillColor={fill};strokeColor={line};fontColor={text};"
        )
        if node.shape == "person":
            style = style.replace(f"fontColor={text}", f"fontColor={TEXT}")
        vertex(f"node-{name}", label_html(layout.lines[name]), style, box, parent)
    for n, route in enumerate(routes, 1):
        _edge(root, f"edge-{n}", route, layout)
    ET.indent(file)
    return ET.tostring(file, encoding="unicode") + "\n"


def _edge(root: ET.Element, name: str, route: Route, layout: Layout) -> None:
    edge, points = route.edge, route.points
    style = f"edgeStyle=none;rounded=1;html=1;strokeColor={LINE};fontSize={FONT - 1};fontColor={TEXT};labelBackgroundColor=#FFFFFF;"
    style += "endArrow=none;" if edge.arrow == "--" else "endArrow=block;endFill=1;"
    style += "startArrow=block;startFill=1;" if edge.arrow == "<->" else ""
    style += "dashed=1;" if edge.arrow == "-->" else ""
    for end, node, (x, y) in (("exit", edge.source, points[0]), ("entry", edge.target, points[-1])):
        box = layout.cells[node]
        style += (
            f"{end}X={number((x - box.x) / box.w)};{end}Y={number((y - box.y) / box.h)};{end}Dx=0;{end}Dy=0;"
        )
        style += f"{end}Perimeter=0;"
    ids = {"source": f"node-{edge.source}", "target": f"node-{edge.target}"}
    value = label_html(edge.label.split("\n"))
    cell = ET.SubElement(root, "mxCell", id=name, value=value, style=style, edge="1", parent="1", **ids)
    geometry = ET.SubElement(cell, "mxGeometry", relative="1")
    geometry.set("as", "geometry")
    if route.label:
        geometry.set("x", number(_along(points, route.label)))
        geometry.set("y", "0")
        if route.lift:
            ET.SubElement(geometry, "mxPoint", x="0", y=number(-route.lift)).set("as", "offset")
    if points[1:-1]:
        array = ET.SubElement(geometry, "Array")
        array.set("as", "points")
        for x, y in points[1:-1]:
            ET.SubElement(array, "mxPoint", x=number(x), y=number(y))


def _along(points, spot) -> float:
    """draw.io stores a label position as -1 (start) to 1 (end) of the edge length."""
    total = before = 0.0
    for (ax, ay), (bx, by) in zip(points, points[1:], strict=False):
        length = abs(ax - bx) + abs(ay - by)
        on = min(ax, bx) <= spot[0] <= max(ax, bx) and min(ay, by) <= spot[1] <= max(ay, by)
        if on and not before:
            before = total + abs(ax - spot[0]) + abs(ay - spot[1])
        total += length
    return 2 * before / total - 1
