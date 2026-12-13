import pytest

from diagram_skill.spec import SpecError, parse

SPEC = """title: Checkout
direction: LR
# a comment
group "VPC" {
  web [Web app]
  group Data {
    db [Postgres] shape=db color=blue
  }
}
user [A -> B [x]]
web -> db: SQL: read
user --> web -> db
"""


def errors(text):
    with pytest.raises(SpecError) as caught:
        parse(text)
    return caught.value.errors


def test_parses_nodes_groups_edges():
    graph = parse(SPEC)
    assert (graph.title, graph.direction) == ("Checkout", "LR")
    assert [g.label for g in graph.groups.values()] == ["VPC", "Data"]
    assert graph.path("db") == [None, "g1", "g2", "db"]
    assert (graph.nodes["db"].shape, graph.nodes["db"].color) == ("db", "blue")
    assert graph.nodes["user"].label == "A -> B [x]"
    found = [(e.source, e.arrow, e.target, e.label) for e in graph.edges]
    assert found == [("web", "->", "db", "SQL: read"), ("user", "-->", "web", ""), ("web", "->", "db", "")]


def test_reports_every_error_with_its_line():
    found = errors("web [Web]\nweb -> \napi [Api] shape=persn\nweb -> wep\nweb [Again]\n}\ngroup X {\n")
    assert [line for line, _ in found] == [2, 3, 4, 5, 6, 7]
    assert "did you mean 'person'" in found[1][1]
    assert "did you mean 'web'" in found[2][1]
    assert "already declared on line 1" in found[3][1]


@pytest.mark.parametrize(
    "text, part",
    [
        ("", "no nodes"),
        ("a [x", "closing bracket"),
        ("direction: up\na", "LR"),
        ("a colour=red", "unknown option"),
        ("a color=url(x)", "unknown color"),
        ('group "Core" {\na\n}\nb\nb -> Core', "is a group"),
        ("\n".join(f"n{i}" for i in range(500)), "split it"),
        ("a " + "a=" * 5000, "longer than"),
    ],
)
def test_clear_errors(text, part):
    assert any(part in message for _, message in errors(text))
