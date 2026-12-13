import random
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from diagram_skill.check import check_page
from diagram_skill.cli import build
from diagram_skill.layout import HEADER, arrange
from diagram_skill.measure import text_width, wrap
from diagram_skill.read import edge_route, loads
from diagram_skill.route import route
from diagram_skill.spec import parse
from diagram_skill.svg import to_svg

EXAMPLES = sorted((Path(__file__).parent.parent / "examples").glob("*.txt"))
NESTED = """direction: LR
a
group One {
  b
  group Two {
    c
    d shape=db
  }
}
a -> c -> d: text
d -> a
b -> d
"""


def test_arrows_point_along_the_direction():
    for direction, axis in (("LR", "x"), ("TB", "y")):
        boxes = arrange(parse(f"direction: {direction}\na -> b -> d\na -> c -> d\na\nb\nc\nd")).boxes
        for one, two in ("ab", "bd", "ac", "cd"):
            assert getattr(boxes[one], axis) < getattr(boxes[two], axis)


def test_groups_hold_their_members_and_nothing_else():
    graph = parse(NESTED)
    layout = arrange(graph)

    def inside(box, group):
        g = layout.groups[group]
        return (
            g.x < box.x and g.y + HEADER < box.y and box.x + box.w < g.x + g.w and box.y + box.h < g.y + g.h
        )

    assert inside(layout.groups["g2"], "g1")
    for name, box in layout.boxes.items():
        for group in layout.groups:
            assert inside(box, group) == (group in graph.path(name)), (name, group)


def test_cycles_and_self_loops_end():
    spec = "a -> b -> c -> a\na -> a: again\nb <-> a\na\nb\nc"
    graph = parse(spec)
    boxes = arrange(graph).boxes
    assert boxes["a"].x < boxes["b"].x < boxes["c"].x
    assert check_page(loads(build(spec))[0])[1] == []


def test_node_without_edges_stays_close():
    boxes = arrange(parse("a -> b\na -> c\na -> d\na -> e\nlonely\na\nb\nc\nd\ne")).boxes
    assert min(abs(boxes["lonely"].cy - box.cy) for name, box in boxes.items() if name != "lonely") <= 150


def test_every_segment_is_straight_and_starts_on_the_outline():
    graph = parse(NESTED)
    layout = arrange(graph)
    for found in route(graph, layout):
        for (ax, ay), (bx, by) in zip(found.points, found.points[1:], strict=False):
            assert abs(ax - bx) < 1e-6 or abs(ay - by) < 1e-6
        box = layout.boxes[found.edge.source]
        x, y = found.points[0]
        assert box.x <= x <= box.x + box.w and box.y <= y <= box.y + box.h


def test_every_edge_has_its_own_port_away_from_the_corners():
    graph = parse("a -> b\na -> c\na -> d\nb -> e\nc -> e\nd -> e\ne -> a\na\nb\nc\nd\ne")
    layout = arrange(graph)
    ports = {name: [] for name in graph.nodes}
    for found in route(graph, layout):
        ports[found.edge.source].append(found.points[0])
        ports[found.edge.target].append(found.points[-1])
    for name, points in ports.items():
        box = layout.boxes[name]
        assert len(set(points)) == len(points)
        for x, y in points:
            assert box.x + 10 <= x <= box.x + box.w - 10 or box.y + 10 <= y <= box.y + box.h - 10


def test_written_file_has_root_cells_parents_and_waypoints():
    root = ET.fromstring(build(NESTED)).find(".//root")
    cells = {cell.get("id"): cell for cell in root}
    assert {"0", "1"} <= set(cells)
    assert all(cell.get("parent") in cells for key, cell in cells.items() if key != "0")
    assert cells["node-c"].get("parent") == "group-g2" and cells["group-g2"].get("parent") == "group-g1"
    assert root.findall(".//Array[@as='points']/mxPoint")


def test_the_file_shows_the_route_that_was_computed():
    graph = parse(NESTED)
    layout = arrange(graph)
    page = loads(build(NESTED))[0]
    for n, expected in enumerate(route(graph, layout), 1):
        found = edge_route(page, page.cells[f"edge-{n}"])
        for one, two in zip(found, expected.points, strict=True):
            assert one == pytest.approx(two, abs=0.02)


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda path: path.stem)
def test_examples_are_clean_and_up_to_date(path):
    result = build(path.read_text("utf-8"))
    assert check_page(loads(result)[0])[1] == []
    assert path.with_suffix(".drawio").read_text("utf-8") == result
    assert path.with_suffix(".svg").read_text("utf-8") == to_svg(loads(result)[0])


def test_random_graphs_have_no_shape_or_route_problems():
    for seed in range(25):
        r = random.Random(seed)
        names = [f"n{i}" for i in range(r.randint(2, 10))]
        shapes = ["box", "db", "person", "diamond", "ellipse", "service", "document"]
        lines = [f"direction: {r.choice(['LR', 'TB'])}", "group G {"]
        lines += [f"{name} [Some {name} label] shape={r.choice(shapes)}" for name in names]
        lines.insert(3, "}")
        lines += [f"{r.choice(names)} -> {r.choice(names)}" for _ in names]
        assert check_page(loads(build("\n".join(lines)))[0])[1] == [], seed


def test_labels_are_text_not_markup():
    page = build("title: <b>T\na [<img src=x onerror=alert(1)>]\nb\na -> b: <script>x</script>")
    assert "&amp;lt;img" in page and "<img" not in page
    loaded = loads(page)[0]
    assert loaded.cells["node-a"].label.split() == ["<img", "src=x", "onerror=alert(1)>"]
    svg = to_svg(loaded)
    assert "<script" not in svg and "<img" not in svg
    ET.fromstring(svg)


def test_text_is_wrapped_and_measured():
    assert text_width("iii") < text_width("WWW")
    assert wrap("one two three", text_width("one two")) == ["one two", "three"]
    assert wrap("unbreakable", 5) == ["unbreakable"]
