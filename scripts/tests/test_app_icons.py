"""The app icons match the logo, and the maskable one survives being cut to a circle."""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app_icons import (
    ICONS,
    MASKABLE,
    build_icons,
    cut,
    find_disc,
    is_current,
    load_mask,
)


def test_icons_are_current() -> None:
    stale = [name for name, icon in build_icons().items() if not is_current(ICONS / name, icon)]
    assert stale == [], "run scripts/app_icons.py"


def test_maskable_icon_keeps_the_face_in_the_safe_circle() -> None:
    accent = load_mask("accent")
    x, y, radius = find_disc(accent)
    side = round(2 * MASKABLE[2] * radius)
    left, top = round(x + (MASKABLE[0] - MASKABLE[2]) * radius), round(y + (MASKABLE[1] - MASKABLE[2]) * radius)
    rows, columns = np.mgrid[0:side, 0:side]
    in_disc = (columns + left - x) ** 2 + (rows + top - y) ** 2 < (radius * 0.97) ** 2
    face = in_disc & (cut(accent, left, top, side) < 0.5) & (columns < side / 2) & (rows < side * 0.75)
    distance = np.hypot(columns[face] - side / 2, rows[face] - side / 2)
    assert distance.max() <= 0.4 * side
