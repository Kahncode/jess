# /// script
# requires-python = ">=3.12"
# dependencies = ["pillow>=11", "numpy>=2"]
# ///
"""
Make the app icons from the logo's two masks and light mode's colors.

`uv run scripts/app_icons.py` writes `web/design/icons/`. `--check` writes nothing and exits 1 when an icon is missing
or no longer matches its source. The icon is the logo itself, cropped to the head, with the disc's color run to the edges.
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
DESIGN = ROOT / "web" / "design"
ICONS = DESIGN / "icons"
# A crop is a square: its center, then half its side, in radii of the logo's disc and from the disc's center.
HEAD = (-0.03, 0.03, 0.86)
# Android may cut a maskable icon to a circle 80% as wide, so this crop keeps the whole face inside it.
MASKABLE = (-0.04, 0.03, 1.09)
# The neck and shoulder below the disc, in the same units: paper, where everything else outside the disc is filled.
BODY = ((-0.13, 0.88), (-0.11, 1.18), (0.8, 1.18), (0.71, 1.08), (0.55, 0.885), (0.42, 0.85))
SIZES = {
    "icon-16.png": 16,
    "icon-32.png": 32,
    "icon-48.png": 48,
    "icon-180.png": 180,
    "icon-192.png": 192,
    "icon-512.png": 512,
}
# At this size and under, pencil lines are darkened so they don't fade when the drawing shrinks.
SMALL, SMALL_GAIN = 64, 1.35
# Another platform's resampling may move a pixel this far (of 255); a changed source moves it further.
TOLERANCE = 3


def load_mask(name: str) -> np.ndarray:
    return np.asarray(Image.open(DESIGN / "assets" / f"logo-{name}.webp").convert("RGBA"))[..., 3] / 255


def find_disc(accent: np.ndarray) -> tuple[float, float, float]:
    """The disc's center and radius: its left, right and top edges are always visible."""
    rows, columns = np.where(accent > 0.5)
    radius = (columns.max() - columns.min()) / 2
    return (columns.min() + columns.max()) / 2, rows.min() + radius, radius


def cut(mask: np.ndarray, left: int, top: int, side: int) -> np.ndarray:
    """A square of the mask; what lies outside it is empty."""
    padded = np.pad(mask, side)
    return padded[top + side : top + 2 * side, left + side : left + 2 * side]


def shrink(mask: np.ndarray, size: int) -> np.ndarray:
    image = Image.fromarray((mask * 255).round().astype(np.uint8))
    return np.asarray(image.resize((size, size), Image.Resampling.LANCZOS))[..., None] / 255


def render(size: int, crop: tuple[float, float, float], colors: dict[str, np.ndarray]) -> Image.Image:
    accent, line = load_mask("accent"), load_mask("line")
    x, y, radius = find_disc(accent)
    left, top = round(x + (crop[0] - crop[2]) * radius), round(y + (crop[1] - crop[2]) * radius)
    side = round(2 * crop[2] * radius)
    rows, columns = np.mgrid[0:side, 0:side]
    outside = (columns + left - x) ** 2 + (rows + top - y) ** 2 > (radius * 0.985) ** 2
    body = Image.new("1", (side, side))
    ImageDraw.Draw(body).polygon([(x + bx * radius - left, y + by * radius - top) for bx, by in BODY], fill=1)
    outside &= ~np.asarray(body)
    fill = shrink(np.where(outside, 1, cut(accent, left, top, side)), size)
    pencil = np.clip(shrink(cut(line, left, top, side), size) * (SMALL_GAIN if size <= SMALL else 1), 0, 1)
    pixels = (colors["paper-raised"] * (1 - fill) + colors["accent"] * fill) * (1 - pencil) + colors["ink"] * pencil
    return Image.fromarray(pixels.round().astype(np.uint8))


def build_icons() -> dict[str, Image.Image]:
    tokens = json.loads((DESIGN / "tokens.json").read_text(encoding="utf-8"))["color"]
    colors = {
        name: np.array(list(bytes.fromhex(tokens[name]["light"][1:])), float)
        for name in ("paper-raised", "accent", "ink")
    }
    icons = {name: render(size, HEAD, colors) for name, size in SIZES.items()}
    return {**icons, "icon-maskable-512.png": render(512, MASKABLE, colors)}


def is_current(path: Path, icon: Image.Image) -> bool:
    if not path.exists():
        return False
    stored = np.asarray(Image.open(path).convert("RGB"), dtype=int)
    return stored.shape == np.asarray(icon).shape and abs(stored - np.asarray(icon, dtype=int)).max() <= TOLERANCE


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="write nothing; exit 1 when an icon is out of date")
    args = parser.parse_args()
    stale = [(ICONS / name, icon) for name, icon in build_icons().items() if not is_current(ICONS / name, icon)]
    for path, icon in stale:
        if args.check:
            print(f"{path.relative_to(ROOT).as_posix()} is out of date: run scripts/app_icons.py", file=sys.stderr)
        else:
            path.parent.mkdir(exist_ok=True)
            icon.save(path, optimize=True)
    return 1 if args.check and stale else 0


if __name__ == "__main__":
    raise SystemExit(main())
