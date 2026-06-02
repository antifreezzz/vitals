"""Генерация трёх SVG-иконок-точек (green/yellow/red) в ~/.config/vitals/icons."""
from __future__ import annotations

import os

from .config import ICON_DIR

COLORS = {"green": "#2ecc40", "yellow": "#ffb700", "red": "#ff2d2d"}


def ensure_icons() -> dict:
    os.makedirs(ICON_DIR, exist_ok=True)
    paths = {}
    for state, color in COLORS.items():
        path = os.path.join(ICON_DIR, f"vitals-{state}.svg")
        if not os.path.exists(path):
            svg = (
                "<svg xmlns='http://www.w3.org/2000/svg' width='22' height='22'>"
                f"<circle cx='11' cy='11' r='9' fill='{color}' "
                "stroke='#00000033' stroke-width='1'/></svg>"
            )
            with open(path, "w") as f:
                f.write(svg)
        paths[state] = path
    return paths
