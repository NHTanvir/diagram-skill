"""Orthogonal edge routing: A* on a 10 px raster. Nodes are walls; bends, crossings and shared lines cost extra."""

from __future__ import annotations

from dataclasses import dataclass
from heapq import heappop, heappush

from .layout import GRID, HEADER, Box, Layout, settle
from .measure import block_size
from .spec import Edge, Graph
from .styles import inset

STUB = 20  # every edge leaves its node straight for this long, and no line comes closer to a node
BEND, CROSS, SHARE, NEAR, FOREIGN, BORDER = 45, 25, 90, 12, 14, 30
FAST_FROM = 60  # number of edges
SPOTS = [0.5, *(0.5 + sign * n / 20 for n in range(1, 9) for sign in (-1, 1))]  # label positions to try
OUT = {"L": (-1, 0), "R": (1, 0), "T": (0, -1), "B": (0, 1)}
Point = tuple[float, float]


@dataclass
class Route:
    edge: Edge
    points: list[Point]  # from outline to outline, with every bend
    label: Point | None = None  # on the line
    lift: float = 0.0  # how far the label sits above the line, for self-loops


class _Raster:
    def __init__(self, graph: Graph, layout: Layout):
        boxes = [*layout.boxes.values(), *layout.groups.values()]
        pad = 100
        self.x0, self.y0 = min(b.x for b in boxes) - pad, min(b.y for b in boxes) - pad
        self.haste = 1
        self.w = int((max(b.x + b.w for b in boxes) + pad - self.x0) // GRID) + 1
        self.h = int((max(b.y + b.h for b in boxes) + pad - self.y0) // GRID) + 1
        count = self.w * self.h
        self.wall = bytearray(count)
        self.cost = ([0] * count, [0] * count)  # extra cost of moving into a point: horizontally, vertically
        self.inside = [0] * count  # bit set of the groups around a point
        for x in range(self.w):
            self.wall[x] = self.wall[count - 1 - x] = 1
        for y in range(self.h):
            self.wall[y * self.w] = self.wall[y * self.w + self.w - 1] = 1
        for box in layout.boxes.values():
            for p in self._points(
                box.x - STUB + GRID, box.y - STUB + GRID, box.w + 2 * GRID, box.h + 2 * GRID
            ):
                self.wall[p] = 1
        self.bits = {}
        for n, (name, box) in enumerate(layout.groups.items()):
            self.bits[name] = 1 << n
            for p in self._points(box.x, box.y, box.w, box.h):
                self.inside[p] |= 1 << n
            for p in self._points(box.x, box.y, box.w, HEADER):
                self.cost[0][p] += BORDER
                self.cost[1][p] += GRID
            for side in (self._points(box.x, box.y + box.h, box.w, 0), self._points(box.x, box.y, box.w, 0)):
                for p in side:
                    self.cost[0][p] += BORDER
            for side in (self._points(box.x, box.y, 0, box.h), self._points(box.x + box.w, box.y, 0, box.h)):
                for p in side:
                    self.cost[1][p] += BORDER

    def index(self, point: Point) -> int:
        return round((point[1] - self.y0) / GRID) * self.w + round((point[0] - self.x0) / GRID)

    def point(self, index: int) -> Point:
        return self.x0 + index % self.w * GRID, self.y0 + index // self.w * GRID

    def _points(self, x: float, y: float, w: float, h: float):
        for row in range(int(h // GRID) + 1):
            start = self.index((x, y + row * GRID))
            yield from range(start, start + int(w // GRID) + 1)

    def mark(self, path: list[int], sign: int) -> None:
        for a, b in zip(path, path[1:], strict=False):
            flat = abs(b - a) < self.w
            step, beside = (1, self.w) if flat else (self.w, 1)
            for p in range(min(a, b), max(a, b) + 1, step):
                self.cost[0 if flat else 1][p] += sign * SHARE
                self.cost[1 if flat else 0][p] += sign * CROSS
                for q in (p - beside, p + beside):
                    if 0 <= q < len(self.wall):
                        self.cost[0 if flat else 1][q] += sign * NEAR

    def search(
        self, start: int, flat_start: bool, goal: int, flat_goal: bool, own: int
    ) -> tuple[int, list[int]]:
        """Cheapest path between two points, as its corner points. Returns no points if there is no way."""
        width, wall, inside = self.w, self.wall, self.inside
        gx, gy = goal % width, goal // width
        moves = ((1, 0), (-1, 0), (width, 1), (-width, 1))
        first, last = start * 2 + (not flat_start), goal * 2 + (not flat_goal)
        cost, came = {first: 0}, {}
        heap = [(0, 0, first)]
        while heap:
            _, so_far, state = heappop(heap)
            if state == last:
                break
            if so_far > cost[state]:
                continue
            p, axis = state >> 1, state & 1
            for step, way in moves:
                q = p + step
                if wall[q] and q != goal:
                    continue
                total = so_far + GRID + self.cost[way][q] + (BEND if way != axis else 0)
                if inside[q] & ~own:
                    total += FOREIGN
                if q == goal and way != last & 1:
                    total += BEND
                    way = last & 1
                other = q * 2 + way
                if total < cost.get(other, 1 << 60):
                    cost[other], came[other] = total, state
                    left = self.haste * GRID * (abs(q % width - gx) + abs(q // width - gy))
                    heappush(heap, (total + left, total, other))
        else:
            return 1 << 60, []
        path, state = [goal], last
        while state in came:
            state = came[state]
            path.append(state >> 1)
        return cost[last], path[::-1]


def _port(box: Box, side: str, at: float) -> Point:
    if side in "LR":
        return (box.x if side == "L" else box.x + box.w), box.y + at
    return box.x + at, (box.y if side == "T" else box.y + box.h)


def _stub(point: Point, side: str) -> Point:
    return point[0] + OUT[side][0] * STUB, point[1] + OUT[side][1] * STUB


def _length(box: Box, side: str) -> float:
    return box.h if side in "LR" else box.w


def _corners(points: list[Point]) -> list[Point]:
    """Drop repeated points and points in the middle of a straight line."""
    result: list[Point] = []
    for point in points:
        if result and point == result[-1]:
            continue
        if len(result) > 1:
            (ax, ay), (bx, by) = result[-2:]
            if ax == bx == point[0] or ay == by == point[1]:
                result.pop()
        result.append(point)
    return result


def route(graph: Graph, layout: Layout) -> list[Route]:
    raster = _Raster(graph, layout)
    own = [
        sum({raster.bits[g] for n in (e.source, e.target) for g in graph.path(n)[1:-1]}) for e in graph.edges
    ]
    # The figure of a person is narrower than its label, so its side ports sit next to the arms.
    middle = {n: 20 if graph.nodes[n].shape == "person" else None for n in graph.nodes}

    def default(name: str, side: str) -> float:
        fixed = middle[name] if side in "LR" else None
        return fixed if fixed is not None else _length(layout.boxes[name], side) / 2

    def ends(edge: Edge, sides: str, at: tuple[float, float]) -> tuple[Point, Point]:
        return (
            _port(layout.boxes[edge.source], sides[0], at[0]),
            _port(layout.boxes[edge.target], sides[1], at[1]),
        )

    def find(i: int, sides: str, at: tuple[float, float]) -> tuple[int, list[int]]:
        one, two = ends(graph.edges[i], sides, at)
        start, goal = raster.index(_stub(one, sides[0])), raster.index(_stub(two, sides[1]))
        return raster.search(start, sides[0] in "LR", goal, sides[1] in "LR", own[i])

    chosen = []
    for i, edge in enumerate(graph.edges):
        options = _sides(layout.boxes[edge.source], layout.boxes[edge.target], edge, graph.direction)
        if len(options) > 1:
            middles = [(default(edge.source, s[0]), default(edge.target, s[1])) for s in options]
            costs = [
                find(i, s, at)[0] + 15 * n for n, (s, at) in enumerate(zip(options, middles, strict=True))
            ]
            options = [options[costs.index(min(costs))]]
        chosen.append(options[0])

    ports = _ports(graph, layout, chosen, default)
    paths: dict[int, list[int]] = {}
    order = sorted(
        range(len(graph.edges)), key=lambda i: (_span(*ends(graph.edges[i], chosen[i], ports[i])), i)
    )
    if len(order) > FAST_FROM:
        raster.haste = 3  # follow the direct way first: much faster, now and then one bend more
    for attempt in range(1 if len(order) > FAST_FROM else 2):  # the second round sees all other edges
        for i in order:
            if attempt:
                raster.mark(paths[i], -1)
            one, two = ends(graph.edges[i], chosen[i], ports[i])
            path = find(i, chosen[i], ports[i])[1]
            paths[i] = [raster.index(one), *path, raster.index(two)]
            raster.mark(paths[i], 1)

    routes = []
    for i, edge in enumerate(graph.edges):
        one, two = ends(edge, chosen[i], ports[i])
        points = _corners([one, *map(raster.point, paths[i][1:-1]), two])
        points[0] = _outline(graph, layout, edge.source, chosen[i][0], ports[i][0])
        points[-1] = _outline(graph, layout, edge.target, chosen[i][1], ports[i][1])
        routes.append(Route(edge, points))
    _place_labels(routes, layout)
    return routes


def _span(one: Point, two: Point) -> float:
    return abs(one[0] - two[0]) + abs(one[1] - two[1])


def _sides(a: Box, b: Box, edge: Edge, direction: str) -> list[str]:
    """Pairs of sides worth trying, best first."""
    if edge.source == edge.target:
        return ["TT"]
    if direction == "LR":
        if b.x >= a.x + a.w + 2 * STUB:
            return ["RL"]
        if a.x >= b.x + b.w + 2 * STUB:
            return ["LR", "BB", "TT"]
        return ["BT", "RR", "LL"] if b.y > a.y else ["TB", "RR", "LL"]
    if b.y >= a.y + a.h + 2 * STUB:
        return ["BT"]
    if a.y >= b.y + b.h + 2 * STUB:
        return ["TB", "RR", "LL"]
    return ["RL", "BB", "TT"] if b.x > a.x else ["LR", "BB", "TT"]


def _ports(graph: Graph, layout: Layout, chosen: list[str], default) -> list[tuple[float, float]]:
    """Spread the edges of each side, and move a port to where its edge becomes a straight line if possible."""
    groups: dict[tuple[str, str], list[tuple[int, int]]] = {}
    for i, edge in enumerate(graph.edges):
        groups.setdefault((edge.source, chosen[i][0]), []).append((i, 0))
        groups.setdefault((edge.target, chosen[i][1]), []).append((i, 1))
    at = [[0.0, 0.0] for _ in graph.edges]

    def far(i: int, end: int) -> Box:
        edge = graph.edges[i]
        return layout.boxes[edge.target if end == 0 else edge.source]

    for (name, side), users in groups.items():
        flat = side in "LR"

        def key(user, flat=flat):
            edge = graph.edges[user[0]]
            box = far(*user)
            loop = edge.source == edge.target
            return (loop, box.cy if flat else box.cx, user[0], user[1])

        users.sort(key=key)
        middle = default(name, side)
        gap = min(20.0, (_length(layout.boxes[name], side) - 20) / max(1, len(users) - 1))
        for n, (i, end) in enumerate(users):
            at[i][end] = middle + (n - (len(users) - 1) / 2) * gap

    for _ in range(3):
        for (name, side), users in groups.items():
            box, flat = layout.boxes[name], side in "LR"
            person = graph.nodes[name].shape == "person" and flat
            if person:
                continue
            length = _length(box, side)
            margin = length / 4 if graph.nodes[name].shape in ("diamond", "ellipse") else 10
            if graph.nodes[name].shape == "service" and not flat:
                margin = 30
            margin = min(margin, length / 2 - (len(users) - 1) * 5)
            wanted = []
            for i, end in users:
                other = far(i, end)
                spot = at[i][1 - end] + (other.y if flat else other.x) - (box.y if flat else box.x)
                same_line = chosen[i] in ("RL", "LR", "TB", "BT")
                wanted.append(spot if same_line and margin <= spot <= length - margin else at[i][end])
            gap = min(20.0, (length - 2 * margin) / max(1, len(users) - 1))
            spots = settle(wanted, [0.0] * len(users), gap)
            for n, ((i, end), spot) in enumerate(zip(users, spots, strict=True)):
                low, high = margin + n * gap, length - margin - (len(users) - 1 - n) * gap
                at[i][end] = round(min(max(spot, low), high) / GRID) * GRID
    return [(one, two) for one, two in at]


def _outline(graph: Graph, layout: Layout, name: str, side: str, at: float) -> Point:
    """Move a port from the box onto the visible outline of the shape."""
    box, cell, shape = layout.boxes[name], layout.cells[name], graph.nodes[name].shape
    if shape == "person":
        if side in "LR":
            return (cell.x if side == "L" else cell.x + cell.w), box.y + at
        return _port(box, side, at)
    x, y = _port(box, side, at)
    depth = inset(shape, side, at, box.w, box.h)
    return x - OUT[side][0] * depth, y - OUT[side][1] * depth


def _place_labels(routes: list[Route], layout: Layout) -> None:
    """Put each label on a straight part of its edge, away from nodes, other labels and other edges."""
    taken: list[Box] = []
    headers = [Box(b.x, b.y, b.w, HEADER) for b in layout.groups.values()]
    for mine in routes:
        if not mine.edge.label:
            continue
        w, h = block_size(mine.edge.label.split("\n"), 11)
        w, h = w + 6, h + 2
        if mine.edge.source == mine.edge.target:  # the loop is too small for a label, so it goes on top
            (ax, y), (bx, _) = mine.points[1:3]
            mine.label, mine.lift = ((ax + bx) / 2, y), h / 2 + 2
            taken.append(Box((ax + bx - w) / 2, y - mine.lift - h / 2, w, h))
            continue
        best = None
        total = sum(_span(a, b) for a, b in zip(mine.points, mine.points[1:], strict=False))
        done = 0.0
        for a, b in zip(mine.points, mine.points[1:], strict=False):
            length = _span(a, b)
            flat = a[1] == b[1]
            for part in SPOTS:
                x, y = a[0] + (b[0] - a[0]) * part, a[1] + (b[1] - a[1]) * part
                box = Box(x - w / 2, y - h / 2, w, h)
                cost = abs((done + length * part) / total - 0.5) * 10
                cost += 0 if flat else 4
                cost += 25 * (
                    (w if flat else h) / 2 + 12 > min(part, 1 - part) * length
                )  # keep off the bends
                cost += 200 * sum(meets(box, node, 4) for node in layout.boxes.values())
                cost += 200 * sum(meets(box, other, 2) for other in taken)
                cost += 40 * sum(meets(box, header, 0) for header in headers)
                cost += 30 * sum(_touches(other.points, box) for other in routes if other is not mine)
                if best is None or cost < best[0] - 1e-9:
                    best = (cost, (x, y), box)
            done += length
        mine.label = best[1]
        taken.append(best[2])


def meets(a: Box, b: Box, gap: float) -> bool:
    return a.x < b.x + b.w + gap and b.x < a.x + a.w + gap and a.y < b.y + b.h + gap and b.y < a.y + a.h + gap


def _touches(points: list[Point], box: Box) -> bool:
    for (ax, ay), (bx, by) in zip(points, points[1:], strict=False):
        if (
            min(ax, bx) < box.x + box.w
            and max(ax, bx) > box.x
            and min(ay, by) < box.y + box.h
            and max(ay, by) > box.y
        ):
            return True
    return False
