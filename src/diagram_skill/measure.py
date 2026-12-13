"""Estimate text size with the standard Helvetica widths. No font file is read, so results are the same everywhere."""

from __future__ import annotations

import unicodedata

LINE_HEIGHT = 1.2
# Advance widths of the printable ASCII characters, in 1/1000 of the font size.
_ASCII = (
    "278 278 355 556 556 889 667 191 333 333 389 584 278 333 278 278 556 556 556 556 556 556 556 556 556 556 "
    "278 278 584 584 584 556 1015 667 667 722 722 667 611 778 722 278 500 667 556 833 722 778 667 778 722 667 "
    "611 722 667 944 667 667 611 278 278 278 469 556 333 556 556 500 556 556 278 556 556 222 222 500 222 833 "
    "556 556 556 556 333 500 278 556 500 722 500 500 500 334 260 334 584"
)
WIDTHS = {chr(32 + i): int(width) for i, width in enumerate(_ASCII.split())}


def _char(char: str) -> int:
    if char in WIDTHS:
        return WIDTHS[char]
    if unicodedata.combining(char):
        return 0
    return 1000 if unicodedata.east_asian_width(char) in "WF" else 600


def text_width(text: str, size: float = 12, bold: bool = False) -> float:
    return sum(map(_char, text)) * size / 1000 * (1.07 if bold else 1)


def wrap(text: str, width: float, size: float = 12, bold: bool = False) -> list[str]:
    """Break at spaces like a browser does. A single long word stays whole and sticks out."""
    lines = []
    for part in text.split("\n"):
        line = ""
        for word in part.split():
            longer = f"{line} {word}" if line else word
            if line and text_width(longer, size, bold) > width:
                lines.append(line)
                line = word
            else:
                line = longer
        lines.append(line)
    return lines


def block_size(lines: list[str], size: float = 12, bold: bool = False) -> tuple[float, float]:
    return max((text_width(line, size, bold) for line in lines), default=0), len(lines) * size * LINE_HEIGHT
