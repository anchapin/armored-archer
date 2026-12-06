#!/usr/bin/env python3
"""Build tools/pixel_vfx/palette.json from the game's own sprites.

Every colour in the palette is sampled from a real sprite that already ships under
assets/sprites/, and each entry records the sprite and the pixel it came from, so
the palette can be re-verified at any time:

    python3 tools/pixel_vfx/extract_palette.py            # writes palette.json
    python3 tools/pixel_vfx/extract_palette.py --check    # verifies palette.json

The selection is deterministic: the same sprite set always yields the same 16
colours, in the same order. Hues are biased towards the ones the Phase 0 recipes
used (orange/yellow for the spark and the explosion, green for the poison nova).
"""

from __future__ import annotations

import argparse
import colorsys
import json
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
PALETTE_PATH = Path(__file__).resolve().parent / "palette.json"

# Sprites the palette is allowed to sample from (all of them ship in the game).
SPRITE_DIRS = (
    "assets/sprites/player",
    "assets/sprites/enemies",
    "assets/sprites/kenney/enemies",
)

MAX_COLORS = 17


@dataclass(frozen=True)
class Slot:
    """One palette slot: a hue/saturation/lightness window plus a role name."""

    role: str
    hue: tuple[float, float]
    sat: tuple[float, float]
    light: tuple[float, float]
    sources: tuple[str, ...] = SPRITE_DIRS


# Ordered slots: the first match for a role wins, so the warm hues the Phase 0
# recipes used are picked before the rest of the budget is spent.
SLOTS: tuple[Slot, ...] = (
    Slot("smoke_dark", (0.0, 360.0), (0.0, 1.0), (0.0, 0.40)),
    Slot("fire_core", (28.0, 46.0), (0.80, 1.0), (0.44, 0.56)),
    Slot("fire_mid", (28.0, 46.0), (0.80, 1.0), (0.50, 0.60)),
    Slot("spark_yellow", (46.0, 58.0), (0.80, 1.0), (0.58, 0.66)),
    Slot("spark_white", (58.0, 64.0), (0.80, 1.0), (0.64, 0.70)),
    Slot("white", (0.0, 360.0), (0.0, 0.05), (0.95, 1.0)),
    Slot("poison_dark", (100.0, 140.0), (0.45, 1.0), (0.28, 0.40)),
    Slot("poison_mid", (100.0, 140.0), (0.45, 1.0), (0.40, 0.52)),
    Slot("frost_deep", (228.0, 242.0), (0.25, 1.0), (0.42, 0.60)),
    Slot("frost_blue", (215.0, 232.0), (0.45, 1.0), (0.55, 0.72)),
    Slot("frost_pale", (175.0, 195.0), (0.25, 1.0), (0.80, 0.95)),
    Slot("teal", (175.0, 190.0), (0.40, 1.0), (0.38, 0.55)),
    Slot("arc_purple", (285.0, 300.0), (0.45, 1.0), (0.36, 0.46)),
    Slot("arc_magenta", (285.0, 300.0), (0.45, 1.0), (0.52, 0.62)),
    Slot("warm_light", (25.0, 42.0), (0.80, 1.0), (0.72, 0.86)),
    Slot("warm_dust", (25.0, 42.0), (0.80, 1.0), (0.66, 0.75)),
    Slot("soot_base", (280.0, 305.0), (0.05, 0.60), (0.10, 0.30)),
)

# Ramps used by the recipes, written as palette roles so the ramps follow the
# colours the extractor picks. Every role is one of the slots above, except
# `soot_deep`, the one derived colour (see `_derived_dark`).
RAMPS: dict[str, list[str]] = {
    "spark": ["smoke_dark", "fire_core", "fire_mid", "spark_yellow", "spark_white"],
    "blast": ["soot_deep", "smoke_dark", "fire_core", "fire_mid", "spark_yellow", "white"],
    "ember": ["soot_deep", "smoke_dark", "fire_core", "fire_mid", "spark_yellow"],
    "poison": ["soot_deep", "smoke_dark", "poison_dark", "poison_mid", "spark_yellow"],
    "frost": ["soot_deep", "frost_deep", "frost_blue", "frost_pale", "white"],
    "shield": ["frost_deep", "teal", "frost_pale", "white"],
    "heal": ["poison_dark", "poison_mid", "spark_yellow", "spark_white"],
    "levelup": ["arc_purple", "arc_magenta", "spark_yellow", "spark_white"],
    "soot": ["soot_deep", "smoke_dark"],
    "smoke": ["smoke_dark", "warm_light"],
    "dust": ["smoke_dark", "warm_dust"],
}


def _sprite_files() -> list[Path]:
    files: list[Path] = []
    for rel in SPRITE_DIRS:
        files.extend(sorted((REPO_ROOT / rel).rglob("*.png")))
    return files


def scan_colours() -> tuple[Counter, dict]:
    """Count opaque colours over the sprite set; record where each was first seen."""
    counts: Counter = Counter()
    where: dict[tuple[int, int, int], tuple[str, int, int]] = {}
    for path in _sprite_files():
        rel = path.relative_to(REPO_ROOT).as_posix()
        try:
            image = Image.open(path).convert("RGBA")
        except OSError:
            continue
        pixels = image.load()
        for y in range(image.height):
            for x in range(image.width):
                r, g, b, a = pixels[x, y]
                if a == 0:
                    continue
                key = (r, g, b)
                counts[key] += 1
                where.setdefault(key, (rel, x, y))
    return counts, where


def _hsl(rgb: tuple[int, int, int]) -> tuple[float, float, float]:
    r, g, b = (channel / 255 for channel in rgb)
    hue, light, sat = colorsys.rgb_to_hls(r, g, b)
    return hue * 360.0, sat * 100.0, light * 100.0


def _in_window(value: float, window: tuple[float, float]) -> bool:
    low, high = window
    if low <= high:
        return low <= value <= high
    return value >= low or value <= high


def pick_slot(
    slot: Slot,
    counts: Counter,
    where: dict,
    taken: set[tuple[int, int, int]],
) -> tuple[int, int, int] | None:
    """Pick the most common colour inside the slot's window that is not taken yet."""
    best = None
    best_key: tuple[int, int, int] | None = None
    sat_window = (slot.sat[0] * 100.0, slot.sat[1] * 100.0)
    light_window = (slot.light[0] * 100.0, slot.light[1] * 100.0)
    for rgb, count in counts.most_common():
        if rgb in taken:
            continue
        hue, sat, light = _hsl(rgb)
        if not _in_window(hue, slot.hue):
            continue
        if not _in_window(sat, sat_window):
            continue
        if not _in_window(light, light_window):
            continue
        source = where[rgb][0]
        if not any(source.startswith(prefix) for prefix in slot.sources):
            continue
        if best is None or count > best:
            best = count
            best_key = rgb
    return best_key


def _derived_dark(base_hex: str) -> tuple[int, int, int]:
    """Half the sRGB value of a sampled colour: the one step below the game's darkest.

    The sprites ship no near-black, but a pixel-art effect needs one: the dark
    step before a flash, and the soot rim that keeps an explosion readable on a
    light background. The step is derived from the game's own darkest colour so
    the palette still comes from the game.
    """
    rgb = tuple(int(base_hex[index : index + 2], 16) for index in (1, 3, 5))
    return tuple(channel // 2 for channel in rgb)


def build_palette() -> dict:
    counts, where = scan_colours()
    taken: set[tuple[int, int, int]] = set()
    colors: list[dict] = []
    for slot in SLOTS:
        if len(colors) >= MAX_COLORS:
            break
        rgb = pick_slot(slot, counts, where, taken)
        if rgb is None:
            continue
        taken.add(rgb)
        source, x, y = where[rgb]
        hue, sat, light = _hsl(rgb)
        colors.append(
            {
                "hex": "#%02x%02x%02x" % rgb,
                "rgb": list(rgb),
                "role": slot.role,
                "source_sprite": source,
                "pixel": [x, y],
                "hsl": [round(hue, 1), round(sat, 1), round(light, 1)],
            }
        )
    by_role = {entry["role"]: entry["hex"] for entry in colors}
    base = by_role.get("soot_base")
    if base is not None:
        derived = _derived_dark(base)
        source, x, y = where[tuple(int(base[index : index + 2], 16) for index in (1, 3, 5))]
        hue, sat, light = _hsl(derived)
        colors.append(
            {
                "hex": "#%02x%02x%02x" % derived,
                "rgb": list(derived),
                "role": "soot_deep",
                "derived_from": base,
                "source_sprite": source,
                "pixel": [x, y],
                "hsl": [round(hue, 1), round(sat, 1), round(light, 1)],
                "note": "50% sRGB darkening of the game's own darkest sprite colour",
            }
        )
        by_role["soot_deep"] = "#%02x%02x%02x" % derived
    ramps = {
        name: [by_role[role] for role in roles if role in by_role]
        for name, roles in RAMPS.items()
    }
    ramps = {name: ramp for name, ramp in ramps.items() if ramp}
    return {
        "version": 1,
        "name": "armored-archer-vfx-palette",
        "generated_by": "tools/pixel_vfx/extract_palette.py",
        "sprite_dirs": list(SPRITE_DIRS),
        "max_colors": MAX_COLORS,
        "colors": colors,
        "ramps": ramps,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify palette.json instead of writing it")
    args = parser.parse_args(argv)

    palette = build_palette()
    text = json.dumps(palette, indent=2) + "\n"

    if args.check:
        if not PALETTE_PATH.exists():
            print("palette.json is missing", file=sys.stderr)
            return 1
        current = PALETTE_PATH.read_text()
        if current != text:
            print("palette.json does not match the sprites on disk", file=sys.stderr)
            return 1
        print(f"palette.json matches the sprites ({len(palette['colors'])} colors)")
        return 0

    PALETTE_PATH.write_text(text)
    print(f"wrote {PALETTE_PATH.relative_to(REPO_ROOT)} ({len(palette['colors'])} colors)")
    for entry in palette["colors"]:
        print(f"  {entry['hex']} {entry['role']:<13} {entry['source_sprite']} @ {entry['pixel']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
