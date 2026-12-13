"""Parse the text spec into a graph. Every error names its line, and all errors are reported at once."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import get_close_matches

from .styles import COLORS, SHAPES

MAX_NODES, MAX_EDGES, MAX_LINE = 100, 200, 2000
ID = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.]*(?:-[A-Za-z0-9_.]+)*")
ARROW = re.compile(r"\s*(<->|-->|->|--)\s*")
HEX = re.compile(r"#[0-9A-Fa-f]{6}")


class SpecError(ValueError):
    def __init__(self, errors: list[tuple[int, str]]):
        self.errors = sorted(errors)
        super().__init__("; ".join(f"line {line}: {text}" for line, text in self.errors))


@dataclass
class Node:
    id: str
    label: str
    shape: str
    color: str
    group: str | None
    line: int


@dataclass
class Group:
    id: str
    label: str
    color: str
    parent: str | None
    line: int


@dataclass
class Edge:
    source: str
    target: str
    label: str
    arrow: str
    line: int


@dataclass
class Graph:
    title: str = ""
    direction: str = "LR"
    nodes: dict[str, Node] = field(default_factory=dict)
    groups: dict[str, Group] = field(default_factory=dict)
    edges: list[Edge] = field(default_factory=list)

    def path(self, node: str) -> list[str | None]:
        """Containers from the page (None) down to the node, then the node itself."""
        groups, group = [], self.nodes[node].group
        while group is not None:
            groups.append(group)
            group = self.groups[group].parent
        return [None, *reversed(groups), node]


def parse(text: str) -> Graph:
    graph, errors = Graph(), []
    open_groups: list[str] = []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            if len(line) > MAX_LINE:
                raise ValueError(f"the line is longer than {MAX_LINE} characters")
            _line(graph, open_groups, line, number)
        except ValueError as error:
            errors.append((number, str(error)))
    for group in open_groups:
        errors.append((graph.groups[group].line, "this group is never closed, add a line with }"))
    labels = {group.label for group in graph.groups.values()}
    for edge in graph.edges:
        for name in dict.fromkeys((edge.source, edge.target)):
            if name in graph.nodes:
                continue
            if name in labels:
                errors.append((edge.line, f"'{name}' is a group, connect to a node inside it"))
            else:
                errors.append((edge.line, f"unknown node '{name}'{_hint(name, graph.nodes)}"))
    if not graph.nodes and not errors:
        errors.append((1, "the spec has no nodes, add one like: web [Web app]"))
    if len(graph.nodes) > MAX_NODES or len(graph.edges) > MAX_EDGES:
        errors.append((1, f"at most {MAX_NODES} nodes and {MAX_EDGES} edges fit in one diagram, split it"))
    if errors:
        raise SpecError(errors)
    return graph


def _line(graph: Graph, open_groups: list[str], line: str, number: int) -> None:
    if match := re.match(r"(title|direction)\s*:\s*", line):
        value = line[match.end() :]
        if match[1] == "title":
            graph.title = value
        elif value.upper() in ("LR", "TB"):
            graph.direction = value.upper()
        else:
            raise ValueError(f"direction is LR (left to right) or TB (top to bottom), not '{value}'")
        return
    if line == "}":
        if not open_groups:
            raise ValueError("there is no open group to close")
        open_groups.pop()
        return
    if re.match(r"group\s", line):
        _group(graph, open_groups, line, number)
        return
    match = ID.match(line)
    if not match:
        raise ValueError("expected a node like: web [Web app], or an edge like: web -> api")
    name, rest = match[0], line[match.end() :].lstrip()
    if ARROW.match(rest):
        _edges(graph, line, number)
    elif not rest or rest[0] == "[" or re.match(r"\w+=", rest):
        _node(graph, open_groups, name, rest, number)
    else:
        raise ValueError(f"'{rest[:30]}' is not a label, an option or an arrow. Write: {name} [Label]")


def _group(graph: Graph, open_groups: list[str], line: str, number: int) -> None:
    if not line.endswith("{"):
        raise ValueError('a group line ends with {, like: group "VPC" {')
    body = line[5:-1].strip()
    if body.startswith('"'):
        label, quote, rest = body[1:].partition('"')
        if not quote:
            raise ValueError("the group name has no closing quote")
    else:
        words = body.split()
        label, rest = " ".join(w for w in words if "=" not in w), " ".join(w for w in words if "=" in w)
    if not label.strip():
        raise ValueError('a group needs a name, like: group "VPC" {')
    options = _options(rest, {"color": ""})
    group = f"g{len(graph.groups) + 1}"
    parent = open_groups[-1] if open_groups else None
    graph.groups[group] = Group(group, label.strip(), options["color"] or "grey", parent, number)
    open_groups.append(group)


def _node(graph: Graph, open_groups: list[str], name: str, rest: str, number: int) -> None:
    label = name
    if rest.startswith("["):
        end = rest.rfind("]")
        if end < 0:
            raise ValueError(f"the label has no closing bracket, like: {name} [Label]")
        label, rest = rest[1:end].strip().replace("\\n", "\n") or name, rest[end + 1 :]
    if name in graph.nodes:
        raise ValueError(f"'{name}' is already declared on line {graph.nodes[name].line}")
    options = _options(rest, {"shape": "box", "color": ""})
    color = options["color"] or SHAPES[options["shape"]].color
    group = open_groups[-1] if open_groups else None
    graph.nodes[name] = Node(name, label, options["shape"], color, group, number)


def _edges(graph: Graph, line: str, number: int) -> None:
    chain, _, label = line.partition(":")
    parts = ARROW.split(chain.strip())
    for name in parts[::2]:
        if not name:
            raise ValueError("an edge needs a node on both sides, like: web -> api")
        if not ID.fullmatch(name):
            raise ValueError(
                f"'{name[:40]}' is not a node name. A label goes after a colon: web -> api: HTTPS"
            )
    for i in range(1, len(parts), 2):
        text = label.strip().replace("\\n", "\n")
        graph.edges.append(Edge(parts[i - 1], parts[i + 1], text, parts[i], number))


def _options(text: str, known: dict[str, str]) -> dict[str, str]:
    result = dict(known)
    for word in text.split():
        key, equals, value = word.partition("=")
        if not equals or key not in known:
            raise ValueError(f"unknown option '{word[:40]}', use {' or '.join(k + '=' for k in known)}")
        if key == "shape" and value not in SHAPES:
            raise ValueError(
                f"unknown shape '{value[:40]}'{_hint(value, SHAPES) or '.'} Shapes: {', '.join(SHAPES)}"
            )
        if key == "color" and value not in COLORS and not HEX.fullmatch(value):
            raise ValueError(f"unknown color '{value[:40]}'. Use #RRGGBB or: {', '.join(COLORS)}")
        result[key] = value
    return result


def _hint(name: str, known) -> str:
    close = get_close_matches(name, list(known), 1)
    return f", did you mean '{close[0]}'?" if close else ""
