"""Shapes and colors: the draw.io style strings, and where a connector touches each outline."""

from __future__ import annotations

import math
from dataclasses import dataclass

TEXT = "#111827"
LINE = "#4B5563"
COLORS = {  # name: (fill, outline)
    "white": ("#FFFFFF", "#374151"),
    "grey": ("#F3F4F6", "#6B7280"),
    "blue": ("#DBEAFE", "#2563EB"),
    "green": ("#DCFCE7", "#15803D"),
    "yellow": ("#FEF9C3", "#A16207"),
    "orange": ("#FFEDD5", "#C2410C"),
    "red": ("#FEE2E2", "#B91C1C"),
    "purple": ("#EDE9FE", "#6D28D9"),
}
CAP, WAVE, HEX_SIDE = 12, 0.2, 20  # cylinder cap height, document wave, hexagon point


@dataclass(frozen=True)
class Shape:
    style: str
    color: str
    about: str


SHAPES = {
    "box": Shape("rounded=0;whiteSpace=wrap;html=1;", "white", "rectangle, the default"),
    "rounded": Shape("rounded=1;whiteSpace=wrap;html=1;", "white", "rectangle with round corners"),
    "service": Shape(
        f"shape=hexagon;perimeter=hexagonPerimeter2;whiteSpace=wrap;html=1;fixedSize=1;size={HEX_SIDE};",
        "blue",
        "hexagon, for a running service",
    ),
    "db": Shape(
        f"shape=cylinder3;whiteSpace=wrap;html=1;boundedLbl=1;backgroundOutline=1;size={CAP};",
        "green",
        "cylinder, for a database or store",
    ),
    "person": Shape(
        "shape=umlActor;verticalLabelPosition=bottom;verticalAlign=top;html=1;outlineConnect=0;",
        "grey",
        "stick figure with the label below",
    ),
    "document": Shape(
        f"shape=document;whiteSpace=wrap;html=1;boundedLbl=1;size={WAVE};", "purple", "page with a wavy edge"
    ),
    "diamond": Shape("rhombus;whiteSpace=wrap;html=1;", "yellow", "decision"),
    "ellipse": Shape("ellipse;whiteSpace=wrap;html=1;", "white", "ellipse, for a start or an end"),
}


def luminance(color: str) -> float:
    parts = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    red, green, blue = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(one: str, two: str) -> float:
    """WCAG contrast ratio, from 1 to 21."""
    high, low = sorted((luminance(one), luminance(two)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def colors(name: str) -> tuple[str, str, str]:
    """Fill, outline and a readable text color for a color name or #RRGGBB."""
    if name in COLORS:
        return *COLORS[name], TEXT
    outline = "#" + "".join(f"{int(int(name[i : i + 2], 16) * 0.6):02X}" for i in (1, 3, 5))
    return name, outline, TEXT if contrast(name, TEXT) >= contrast(name, "#FFFFFF") else "#FFFFFF"


def inset(shape: str, side: str, at: float, w: float, h: float) -> float:
    """How far the outline lies inside the box at `at` pixels along a side (L, R, T or B)."""
    length = h if side in "LR" else w
    off = abs(2 * at / length - 1)  # 0 in the middle of the side, 1 at its corners
    depth = w if side in "LR" else h
    if shape == "ellipse":
        return depth / 2 * (1 - math.sqrt(max(0.0, 1 - off * off)))
    if shape == "diamond":
        return depth / 2 * off
    if shape == "service":
        return HEX_SIDE * off if side in "LR" else max(0.0, (HEX_SIDE - min(at, w - at)) / HEX_SIDE * h / 2)
    if shape == "db" and side in "TB":
        return CAP * (1 - math.sqrt(max(0.0, 1 - off * off)))
    if shape == "document" and side == "B":
        half = at / (w / 2) if at <= w / 2 else 2 - at / (w / 2)
        bulge = 1.8 * WAVE * h * half * (1 - half)
        return WAVE * h / 2 + (bulge if at > w / 2 else -bulge)
    return 0.0
