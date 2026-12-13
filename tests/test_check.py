import base64
import zlib
from urllib.parse import quote

import pytest

from diagram_skill import read
from diagram_skill.check import check_page
from diagram_skill.read import DrawioError, edge_route, loads

BOX = "whiteSpace=wrap;html=1;"


def node(key, x, y, w=100, h=60, style=BOX, value="", parent="1"):
    return (
        f'<mxCell id="{key}" value="{value or key}" style="{style}" vertex="1" parent="{parent}">'
        f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>'
    )


def edge(key, source, target, style="", points=(), parent="1", value=""):
    way = "".join(f'<mxPoint x="{x}" y="{y}"/>' for x, y in points)
    way = f'<Array as="points">{way}</Array>' if way else ""
    ends = (f' source="{source}"' if source else "") + (f' target="{target}"' if target else "")
    return (
        f'<mxCell id="{key}" value="{value}" style="{style}" edge="1" parent="{parent}"{ends}>'
        f'<mxGeometry relative="1" as="geometry">{way}</mxGeometry></mxCell>'
    )


def model(*cells):
    return f'<mxGraphModel><root><mxCell id="0"/><mxCell id="1" parent="0"/>{"".join(cells)}</root></mxGraphModel>'


def packed(text):
    press = zlib.compressobj(9, zlib.DEFLATED, -15)
    data = base64.b64encode(press.compress(quote(text, safe="").encode()) + press.flush()).decode()
    return f'<mxfile><diagram name="Zipped">{data}</diagram></mxfile>'


def rules(*cells):
    return [f.rule for f in check_page(loads(model(*cells))[0])[1]]


def test_clean_page():
    assert rules(node("a", 0, 0), node("b", 200, 0), edge("e", "a", "b")) == []


def test_compressed_file_gives_the_same_cells():
    text = model(node("a", 0, 0, value="Zürich &amp;amp; co"), node("b", 200, 0), edge("e", "a", "b"))
    assert loads(packed(text))[0].cells == loads(text)[0].cells
    assert loads(text)[0].cells["a"].label == "Zürich & co"


def test_overlap_but_not_for_parents_or_a_shape_drawn_on_top():
    assert rules(node("a", 0, 0), node("b", 50, 30)) == ["overlap"]
    assert rules(node("big", 0, 0, 400, 300), node("a", 50, 50)) == []
    assert rules(node("a", 50, 50), node("big", 0, 0, 400, 300)) == ["overlap"]  # hides a
    assert rules(node("group", 0, 0, 80, 80), node("a", 10, 40, parent="group")) == []


def test_children_of_groups_have_absolute_positions():
    nested = (
        node("g", 500, 0, 300, 300),
        node("h", 100, 50, 150, 150, parent="g"),
        node("a", 10, 20, parent="h"),
    )
    page = loads(model(*nested))[0]
    assert (page.cells["a"].box.x, page.cells["a"].box.y) == (610, 70)
    assert rules(*nested, node("far", 10, 20)) == []
    assert "overlap" in rules(*nested, node("late", 570, 60))
    inner = loads(model(*nested, edge("e", "a", "g", points=[(5, 6)], parent="h")))[0]
    assert inner.cells["e"].points == [(605, 56)]


def test_dangling_edges():
    assert rules(node("a", 0, 0), edge("e", "a", ""), edge("f", "a", "gone")) == ["dangling-edge"] * 2


def test_edge_through_a_third_shape():
    row = node("a", 0, 0), node("x", 200, 0), node("b", 400, 0)
    assert rules(*row, edge("e", "a", "b")) == ["edge-through-node"]
    around = edge("e", "a", "b", points=[(50, 100), (450, 100)])
    assert rules(*row, around) == []


def test_edge_may_enter_the_group_of_its_end():
    cells = node("g", 200, 0, 300, 200), node("b", 100, 70, parent="g"), node("a", 0, 70)
    assert rules(*cells, edge("e", "a", "b")) == []


def test_unknown_routes_are_counted_not_guessed():
    auto = edge("e", "a", "b", style="edgeStyle=orthogonalEdgeStyle;")
    page = loads(model(node("a", 0, 0), node("x", 200, 0), node("b", 400, 300), auto))[0]
    stats, found = check_page(page)
    assert (stats["edges_without_route"], found) == (1, [])
    straight = loads(model(node("a", 0, 0), node("b", 400, 0), auto))[0]
    assert edge_route(straight, straight.cells["e"]) == [(100, 30), (400, 30)]


def test_label_overflow():
    long = "a label with sixty characters that will never fit in one box"
    assert rules(node("a", 0, 0, 80, 30, value=long)) == ["label-overflow"]
    assert rules(node("a", 0, 0, 180, 60, value=long)) == []
    assert rules(node("a", 0, 0, 30, 30, "shape=umlActor;verticalLabelPosition=bottom;html=1;", long)) == []


def test_low_contrast():
    assert rules(node("a", 0, 0, style=BOX + "fillColor=#CCCCCC;fontColor=#AAAAAA;")) == ["low-contrast"]
    assert rules(node("a", 0, 0, style=BOX + "fillColor=#111827;fontColor=#FFFFFF;")) == []
    dark = node("dark", 0, 0, 300, 300, BOX + "fillColor=#111111;fontColor=#FFFFFF;")
    assert rules(dark, node("a", 50, 50, style="text;html=1;")) == ["low-contrast"]


def test_crossings_are_counted_and_limited():
    page = loads(
        model(
            *(node(k, x, y) for k, x, y in (("a", 0, 0), ("b", 400, 300), ("c", 0, 300), ("d", 400, 0))),
            edge("e", "a", "b"),
            edge("f", "c", "d"),
        )
    )[0]
    assert check_page(page)[0]["crossings"] == 1 and check_page(page)[1] == []
    assert [f.rule for f in check_page(page, 0)[1]] == ["crossings"]


def test_edges_on_one_line():
    cells = [node(k, x, y) for k, x, y in (("a", 0, 0), ("b", 400, 0), ("c", 0, 200), ("d", 400, 200))]
    one = edge("e", "a", "b", points=[(50, 120), (450, 120)])
    two = edge("f", "c", "d", points=[(50, 120), (450, 120)])
    assert rules(*cells, one, two) == ["edge-overlap"]


def test_hidden_cells_are_ignored():
    hidden = node("b", 50, 30).replace("<mxCell ", '<mxCell visible="0" ', 1)
    assert rules(node("a", 0, 0), hidden) == []


@pytest.mark.parametrize("wrapper", [str, packed], ids=["plain", "compressed"])
def test_doctype_is_refused(wrapper):
    bomb = '<!DOCTYPE x [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;">]>' + model(node("a", 0, 0))
    with pytest.raises(DrawioError, match="DOCTYPE"):
        loads(wrapper(bomb))


def test_inflated_size_is_capped_over_all_pages(monkeypatch):
    monkeypatch.setattr(read, "MAX_BYTES", 5000)
    one = packed(model(node("a", 0, 0, value="x" * 3000)))
    assert loads(one)
    with pytest.raises(DrawioError, match="inflates to more than"):
        loads(packed(model(node("a", 0, 0, value="x" * 9000))))
    page = one.removeprefix("<mxfile>").removesuffix("</mxfile>")
    with pytest.raises(DrawioError, match="page 2 inflates"):
        loads(f"<mxfile>{page}{page}</mxfile>")


@pytest.mark.parametrize(
    "text, part",
    [
        ("<svg/>", "expected <mxfile>"),
        ("<mxfile/>", "no <diagram>"),
        ("not xml", "not valid XML"),
        ("<mxfile><diagram>%%%</diagram></mxfile>", "neither XML nor"),
        (model(node("a", "nan", 0)), "bad number"),
        (model(node("a", 0, 0), node("a", 9, 9)), "two cells have the id"),
    ],
)
def test_broken_files_have_clear_errors(text, part):
    with pytest.raises(DrawioError, match=part):
        loads(text)


def test_parent_cycle_ends():
    assert len(loads(model(node("a", 0, 0, parent="b"), node("b", 300, 0, parent="a")))[0].cells) == 4
