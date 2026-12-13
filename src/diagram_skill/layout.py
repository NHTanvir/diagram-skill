"""Layered layout. A group is laid out on its own first and then acts as one big node in its parent.

That keeps every group box free of nodes that are not its members. "Main" is the direction of the arrows
(x for LR, y for TB) and "cross" is the other axis. All positions are multiples of GRID.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .measure import block_size, wrap
from .spec import Graph, Node

GRID = 10
ROW_GAP, LAYER_GAP = 50, 80
PAD, HEADER, MARGIN = 30, 30, 40
FONT, TITLE_FONT = 12, 18
FIGURE = (40, 60)  # the stick figure of a person, without its label


@dataclass
class Box:
    x: float
    y: float
    w: float
    h: float

    @property
    def cx(self) -> float:
        return self.x + self.w / 2

    @property
    def cy(self) -> float:
        return self.y + self.h / 2


@dataclass
class Layout:
    boxes: dict[str, Box]  # space a node takes, with a label below it if there is one
    cells: dict[str, Box]  # the draw.io cell itself
    lines: dict[str, list[str]]  # wrapped labels
    groups: dict[str, Box]


@dataclass(eq=False)
class _Item:
    key: str
    main: float
    cross: float
    layer: int = 0
    pos: float = 0.0  # centre on the cross axis
    # Edges to the layer before and after: neighbour, port offset in this item, port offset in the neighbour.
    before: list[tuple[_Item, float, float]] = field(default_factory=list)
    after: list[tuple[_Item, float, float]] = field(default_factory=list)

    def wanted(self, backwards: bool, forwards: bool) -> float:
        """The position that makes the edges to one or both neighbour layers as straight as possible."""
        near = (self.before if backwards else []) + (self.after if forwards else [])
        return sum(o.pos + theirs - mine for o, mine, theirs in near) / len(near) if near else self.pos


def up(value: float, step: int = 2 * GRID) -> int:
    return math.ceil(value / step) * step


def node_size(node: Node, degree: int, direction: str) -> tuple[int, int, list[str]]:
    """Width, height and wrapped label. Nodes with many edges grow so that every edge gets its own port."""
    limit = 110 if node.shape in ("diamond", "ellipse") else 150
    lines = wrap(node.label, limit, FONT)
    width, height = block_size(lines, FONT)
    if node.shape == "person":
        return up(max(FIGURE[0], width)), up(FIGURE[1] + height + 4), lines
    if node.shape == "diamond":
        w, h = max(120, width * 2 + 10), max(80, height * 2 + 20)
    elif node.shape == "ellipse":
        w, h = max(100, width * 1.42 + 20), max(60, height * 1.42 + 16)
    elif node.shape == "service":
        w, h = max(120, width + 60), max(60, height + 24)
    elif node.shape in ("db", "document"):
        w, h = max(100, width + 28), max(80, height + 44)
    else:
        w, h = max(100, width + 28), max(60, height + 24)
    if degree > 3:
        w, h = (w, max(h, 20 * (degree + 1))) if direction == "LR" else (max(w, 20 * (degree + 1)), h)
    return up(w), up(h), lines


def settle(wanted: list[float], sizes: list[float], gap: float) -> list[float]:
    """Centres as close as possible to `wanted`, in the same order, at least `gap` apart (isotonic regression)."""
    shifts, total = [], 0.0
    for i, size in enumerate(sizes):
        if i:
            total += (sizes[i - 1] + size) / 2 + gap
        shifts.append(total)
    blocks: list[list[float]] = []
    for want, shift in zip(wanted, shifts, strict=True):
        blocks.append([want - shift, 1])
        while len(blocks) > 1 and blocks[-2][0] / blocks[-2][1] > blocks[-1][0] / blocks[-1][1]:
            value, count = blocks.pop()
            blocks[-1][0] += value
            blocks[-1][1] += count
    starts = [value / count for value, count in blocks for _ in range(int(count))]
    return [start + shift for start, shift in zip(starts, shifts, strict=True)]


def arrange(graph: Graph) -> Layout:
    lr = graph.direction == "LR"
    degree = {name: [0, 0] for name in graph.nodes}
    for edge in graph.edges:
        degree[edge.source][1] += 1
        degree[edge.target][0] += 1
    sizes, lines = {}, {}
    for name, node in graph.nodes.items():
        w, h, lines[name] = node_size(node, max(degree[name]), graph.direction)
        sizes[name] = (w, h)

    children: dict[str | None, list[str]] = {None: []} | {group: [] for group in graph.groups}
    members = [(g.line, g.id, g.parent) for g in graph.groups.values()]
    for _, name, parent in sorted(members + [(n.line, n.id, n.group) for n in graph.nodes.values()]):
        children[parent].append(name)
    links: dict[str | None, list[tuple]] = {parent: [] for parent in children}
    for edge in graph.edges:
        one, two = graph.path(edge.source), graph.path(edge.target)
        level = 0
        while level < min(len(one), len(two)) - 1 and one[level + 1] == two[level + 1]:
            level += 1
        if edge.source != edge.target:
            links[one[level]].append((one[level + 1], edge.source, two[level + 1], edge.target, edge.label))

    # Groups come after their parents in the spec, so going backwards handles the innermost first.
    inside: dict[str | None, dict[str, Box]] = {}
    for parent in [*reversed(graph.groups), None]:
        found = _container(children[parent], links[parent], sizes, inside, lr)
        width = max(box.x + box.w for box in found.values()) if found else 100
        height = max(box.y + box.h for box in found.values()) if found else 40
        if parent is not None:
            label = block_size([graph.groups[parent].label], FONT, bold=True)[0]
            extra = up(max(0, label + 30 - width - 2 * PAD))
            for box in found.values():
                box.x += PAD + extra / 2
                box.y += PAD + HEADER
            sizes[parent] = (width + 2 * PAD + extra, height + 2 * PAD + HEADER)
        inside[parent] = found

    boxes: dict[str, Box] = {}
    groups: dict[str, Box] = {}
    top = MARGIN + (40 if graph.title else 0)

    def place(parent: str | None, x: float, y: float) -> None:
        for name in children[parent]:
            box = inside[parent][name]
            target = groups if name in graph.groups and name in children else boxes
            target[name] = Box(x + box.x, y + box.y, box.w, box.h)
            if target is groups:
                place(name, x + box.x, y + box.y)

    place(None, MARGIN, top)
    cells = {}
    for name, box in boxes.items():
        person = graph.nodes[name].shape == "person"
        cells[name] = Box(box.cx - FIGURE[0] / 2, box.y, *FIGURE) if person else box
    return Layout(boxes, cells, lines, groups)


def _container(names, links, sizes, inside, lr) -> dict[str, Box]:
    """Positions of the direct children of one container, starting at 0, 0."""

    def centre(item: str, node: str) -> float:
        """Cross position of a node's centre, measured from the centre of the item that holds it."""
        offset, current = 0.0, item
        while current != node:
            holder = next(name for name in inside[current] if name == node or _holds(inside, name, node))
            box = inside[current][holder]
            size = sizes[current][1 if lr else 0]
            offset += (box.cy if lr else box.cx) - size / 2
            current = holder
        return offset

    items = {n: _Item(n, *(sizes[n] if lr else sizes[n][::-1])) for n in names}
    _set_layers(items, links)
    layers: list[list[_Item]] = [[] for _ in range(max((i.layer for i in items.values()), default=0) + 1)]
    for item in items.values():
        layers[item.layer].append(item)
    gaps = [float(LAYER_GAP)] * len(layers)
    crossing = [0] * len(layers)
    for one, source, two, target, label in links:
        a, b = (items[one], centre(one, source)), (items[two], centre(two, target))
        if a[0].layer > b[0].layer:
            a, b = b, a
        previous, offset = a
        for layer in range(a[0].layer + 1, b[0].layer):  # keep a lane free for a long edge
            lane = _Item("", 0, 2 * GRID, layer)
            layers[layer].append(lane)
            previous.after.append((lane, offset, 0.0))
            lane.before.append((previous, 0.0, offset))
            previous, offset = lane, 0.0
        previous.after.append((b[0], offset, b[1]))
        b[0].before.append((previous, b[1], offset))
        width, height = block_size(label.split("\n"), FONT - 1) if label else (0, 0)
        for layer in range(a[0].layer, b[0].layer):
            crossing[layer] += 1
        last = max(b[0].layer - 1, 0)
        gaps[last] = max(gaps[last], up((width if lr else height) + 50))
    gaps = [max(gap, min(220, 40 + 10 * count)) for gap, count in zip(gaps, crossing, strict=True)]

    _order(layers)
    for step in range(12):
        for layer in layers if step % 2 == 0 else reversed(layers):
            wanted = [item.wanted(step % 2 == 0 or step > 9, step % 2 == 1 or step > 9) for item in layer]
            for item, pos in zip(layer, settle(wanted, [i.cross for i in layer], ROW_GAP), strict=True):
                item.pos = pos

    for layer in layers:  # nothing pulls a node without edges, so move it next to its neighbour
        for row, way in ((layer, 1), (layer[::-1], -1)):
            for near, item in zip(row, row[1:], strict=False):
                if not item.before and not item.after:
                    item.pos = near.pos + way * ((near.cross + item.cross) / 2 + ROW_GAP)
            if row[0].before or row[0].after:
                break

    result, main = {}, 0.0
    low = min((i.pos - i.cross / 2 for layer in layers for i in layer if i.key), default=0)
    for layer, gap in zip(layers, gaps, strict=True):
        width = max((item.main for item in layer), default=0)
        for item in layer:
            if item.key:
                x = main + (width - item.main) // (2 * GRID) * GRID
                y = round((item.pos - low - item.cross / 2) / GRID) * GRID
                result[item.key] = (
                    Box(x, y, item.main, item.cross) if lr else Box(y, x, item.cross, item.main)
                )
        main += width + gap
    return result


def _holds(inside, name: str, node: str) -> bool:
    return name in inside and (node in inside[name] or any(_holds(inside, n, node) for n in inside[name]))


def _set_layers(items: dict[str, _Item], links) -> None:
    """Longest path from the start nodes. Edges that close a cycle are read backwards, so this always ends."""
    after: dict[str, list[str]] = {name: [] for name in items}
    for one, _, two, *_ in links:
        after[one].append(two)
    state: dict[str, int] = {}
    forward: list[tuple[str, str]] = []
    finished: list[str] = []
    for root in items:  # in spec order, so the node of a cycle that is declared first also comes first
        if root in state:
            continue
        state[root] = 1
        stack = [(root, iter(after[root]))]
        while stack:
            name, rest = stack[-1]
            for other in rest:
                if state.get(other) == 1:
                    forward.append((other, name))
                    continue
                forward.append((name, other))
                if other not in state:
                    state[other] = 1
                    stack.append((other, iter(after[other])))
                    break
            else:
                state[name] = 2
                finished.append(name)
                stack.pop()
    following: dict[str, list[str]] = {name: [] for name in items}
    for one, two in forward:
        following[one].append(two)
    has_before = {two for _, two in forward}
    for name in reversed(finished):
        for other in following[name]:
            items[other].layer = max(items[other].layer, items[name].layer + 1)
    for name in items:  # a start node moves next to the first node it points to
        if name not in has_before and following[name]:
            items[name].layer = min(items[other].layer for other in following[name]) - 1
    loose = [name for name in items if name not in has_before and not following[name]]
    used = max((i.layer for i in items.values()), default=0) + 1
    columns = max(
        used if len(loose) < len(items) else 1, 1 if len(loose) <= 4 else round(math.sqrt(len(loose)))
    )
    for i, name in enumerate(loose):
        items[name].layer = i % columns


def _order(layers: list[list[_Item]]) -> None:
    """Barycenter sweeps. Keeps the order with the fewest crossings that it saw."""

    def stack() -> None:
        for layer in layers:
            pos = 0.0
            for item in layer:
                item.pos = pos + item.cross / 2
                pos += item.cross + ROW_GAP
            for item in layer:
                item.pos -= pos / 2

    def crossings() -> int:
        total = 0
        for layer in layers:
            ends = sorted((i.pos + mine, o.pos + theirs) for i in layer for o, mine, theirs in i.after)
            total += sum(b[1] < a[1] for n, a in enumerate(ends) for b in ends[n + 1 :] if a[0] < b[0])
        return total

    stack()
    best, order = crossings(), [list(layer) for layer in layers]
    for step in range(8):
        for layer in layers[1:] if step % 2 == 0 else layers[-2::-1]:
            layer.sort(key=lambda item: item.wanted(step % 2 == 0, step % 2 == 1))
            stack()
        found = crossings()
        if found < best:
            best, order = found, [list(layer) for layer in layers]
    for layer, items in zip(layers, order, strict=True):
        layer[:] = items
    stack()
