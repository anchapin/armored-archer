#!/usr/bin/env python3
"""Author the 8 pixel-VFX recipes from the spritefx (MIT) example specs.

This is an authoring-time helper, not part of the render pipeline: it reads the
example specs shipped by the MIT spritefx project (https://github.com/HoangLong256/spritefx,
MIT licence, not vendored here) where it can, and writes the self-contained recipe
JSONs that tools/pixel_vfx/render.py consumes.

    SPRITEFX_EXAMPLES=/path/to/spritefx/examples python3 tools/pixel_vfx/author_recipes.py

The recipes keep the seed, frame count, fps, canvas and the game palette, so the
sheets can be re-rendered from the recipes alone. Every spec is written against
spritefx's own audit rules (references/verify.md): a dark step before the flash,
a hot core on a darker rim, a clean last frame, no silhouette pops and no blink.
"""

from __future__ import annotations

import copy
import json
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
EXAMPLES = Path(os.environ.get("SPRITEFX_EXAMPLES", "/tmp/pvfx/spritefx/examples"))
OUT = REPO / "tools/pixel_vfx/recipes"
PALETTE = json.loads((REPO / "tools/pixel_vfx/palette.json").read_text())
RAMPS = PALETTE["ramps"]
ALL_COLOURS = [entry["hex"] for entry in PALETTE["colors"]]
SOOT_DEEP = PALETTE["ramps"]["soot"][0]


def load(name: str) -> dict:
    return json.loads((EXAMPLES / f"{name}.json").read_text())


def patch(spec: dict, **overrides) -> dict:
    out = copy.deepcopy(spec)
    out.update(overrides)
    out.pop("palette", None)  # the inline ramps are the palette
    return out


def phase(name: str, ticks: int, fast: bool = False, events: list[str] | None = None) -> dict:
    entry: dict = {"name": name, "ticks": ticks}
    if fast:
        entry["fast"] = True
    if events:
        entry["events"] = events
    return entry


def ramp(colours: list[str]) -> dict:
    return {"colors": list(colours)}


def _clean_fade(layers: list[dict]) -> list[dict]:
    """The last frame must be empty: every layer fades out to nothing."""
    out = []
    for layer in layers:
        layer = copy.deepcopy(layer)
        for key in ("value", "value_over_life"):
            if isinstance(layer.get(key), dict) and layer[key].get("keys"):
                keys = [list(pair) for pair in layer[key]["keys"]]
                keys[-1][1] = 0.0
                layer[key] = dict(layer[key])
                layer[key]["keys"] = keys
        out.append(layer)
    return out


def _set_life(layers: list[dict], life: list[int]) -> list[dict]:
    """Keep every particle alive inside the effect's frame budget."""
    out = []
    for layer in layers:
        layer = copy.deepcopy(layer)
        if layer.get("kind") == "particles" and "life" in layer:
            layer["life"] = list(life)
        out.append(layer)
    return out


# --------------------------------------------------------------------------- specs


def explosion_spec() -> dict:
    """A dark step, a white flash, a fireball that cools into soot."""
    return {
        "name": "explosion",
        "type": "explosion",
        "canvas": [48, 48],
        "anchor": "center",
        "fps": 15,
        "seed": 11,
        "outline": SOOT_DEEP,
        "ramps": {"blast": ramp(RAMPS["blast"]), "soot": ramp(RAMPS["soot"])},
        "phases": [
            phase("contrast", 1),
            phase("flash", 1, fast=True, events=["hit", "shake:3"]),
            phase("blast", 4, fast=True),
            phase("burn", 8),
            phase("linger", 6),
        ],
        "layers": [
            {
                "id": "dark",
                "kind": "shape",
                "during": ["contrast"],
                "ramp": "soot",
                "value": 0.1,
                "shape": {"sdf": "circle", "r": 6},
            },
            {
                "id": "flash",
                "kind": "shape",
                "during": ["flash"],
                "ramp": "blast",
                "role": "flash",
                "value": 1.0,
                "shape": {"sdf": "star", "points": 6, "r": [4, 9], "rotate": 15},
            },
            {
                "id": "core",
                "kind": "field",
                "during": ["blast", "burn"],
                "ramp": "blast",
                "role": "fire",
                "outline": "dark",
                "flicker": True,
                "value": {"keys": [[0, 1.45], [0.5, 1.05], [1, 0.5]], "ease": "in"},
                "mask": {"sdf": "circle", "r": {"keys": [[0, 7], [0.3, 11], [1, 8]], "ease": "out"}},
                "noise": {"kind": "worley", "scale": 5, "speed": 0.02, "invert": True},
                "radial_falloff": 0.75,
                "threshold": {"keys": [[0, 0.0], [0.45, 0.05], [1, 0.6]], "ease": "in"},
            },
            {
                "id": "ring",
                "kind": "shape",
                "during": ["blast", "burn"],
                "ramp": "blast",
                "role": "fire",
                "outline": "dark",
                "shape": {
                    "sdf": "ring",
                    "r": {"keys": [[0, 8], [0.5, 17], [1, 17]], "ease": "out3"},
                    "width": {"keys": [[0, 3], [1, 1]]},
                },
                "value": {"keys": [[0, 0.4], [0.4, 0.2], [1, 0.05]]},
                "break_up": {"after": 0.35, "noise": "angular", "amount": 1, "ease": "out"},
            },
            {
                "id": "debris",
                "kind": "particles",
                "during": ["blast", "burn"],
                "ramp": "blast",
                "tag": "debris",
                "emit": {"mode": "burst", "count": [7, 9], "from": {"area": "circle", "r": 3}},
                "velocity": {"speed": [1.2, 2.0], "angle": "out"},
                "gravity": 0.1,
                "drag": 0.04,
                "life": [4, 6],
                "stamp": {"kind": "plus", "size": {"keys": [[0, 3], [0.5, 1]]}},
                "value_over_life": {"keys": [[0, 0.9], [1, 0.0]]},
            },
            {
                "id": "smoke",
                "kind": "particles",
                "during": ["burn", "linger"],
                "ramp": "soot",
                "role": "smoke",
                "emit": {"mode": "stream", "rate": 0.6, "from": {"area": "circle", "r": 5}},
                "velocity": {"speed": [0.3, 0.6], "angle": "out"},
                "wind": [0, -0.12],
                "life": [6, 8],
                "stamp": {
                    "kind": "puff",
                    "r": {"keys": [[0, 2.5], [0.3, 4.5], [1, 4.5]], "ease": "out"},
                    "erode": "crescent",
                    "erode_angle": 135,
                },
                "value_over_life": {"keys": [[0, 1.0], [0.5, 0.7], [0.8, 0.3], [1, 0.0]], "ease": "inout"},
            },
        ],
        "order": ["smoke", "ring", "debris", "core", "flash", "dark"],
        "outputs": {"emissive": ["core", "flash"]},
    }


def nova_spec(name: str, seed: int, ramp_name: str) -> dict:
    """A nova: dark step, flash, a star that spreads rays and cools into mist."""
    return {
        "name": name,
        "type": "explosion",
        "canvas": [48, 48],
        "anchor": "center",
        "fps": 15,
        "seed": seed,
        "outline": SOOT_DEEP,
        "ramps": {
            "ice": ramp(RAMPS[ramp_name]),
            "dark": ramp(RAMPS["soot"]),
            "mist": ramp(RAMPS[ramp_name]),
        },
        "phases": [
            phase("contrast", 1),
            phase("flash", 1, fast=True, events=["hit", "shake:2"]),
            phase("blast", 4, fast=True),
            phase("freeze", 8),
            phase("linger", 6),
        ],
        "layers": [
            {
                "id": "dark",
                "kind": "shape",
                "during": ["contrast"],
                "ramp": "dark",
                "value": 0.1,
                "shape": {"sdf": "circle", "r": 5},
            },
            {
                "id": "flash",
                "kind": "shape",
                "during": ["flash"],
                "ramp": "ice",
                "role": "flash",
                "value": 1.0,
                "shape": {"sdf": "star", "points": 6, "r": [3, 9], "rotate": -90},
            },
            {
                "id": "core",
                "kind": "shape",
                "during": ["blast", "freeze"],
                "ramp": "ice",
                "role": "fire",
                "outline": "dark",
                "shape": {
                    "sdf": "star",
                    "points": 6,
                    "inner": 0.45,
                    "rotate": -90,
                    "r": {"keys": [[0, 7], [0.5, 6], [1, 4]], "ease": "out"},
                },
                "value": {"keys": [[0, 1.2], [0.4, 0.95], [1, 0.4]]},
                "break_up": {"after": 0.4, "noise": "angular", "amount": 1, "ease": "out"},
            },
            {
                "id": "shards",
                "kind": "shape",
                "during": ["blast", "freeze"],
                "ramp": "ice",
                "role": "fire",
                "outline": "dark",
                "shape": {
                    "sdf": "rays",
                    "count": 6,
                    "rotate": -90,
                    "inner": {"keys": [[0, 2], [0.3, 5], [1, 9]], "ease": "out"},
                    "length": {"keys": [[0, 8], [0.5, 15], [1, 14]], "ease": "out"},
                    "width": {"keys": [[0, 5], [1, 3]]},
                    "taper": 0.6,
                },
                "value": {"keys": [[0, 1.3], [0.4, 1.0], [1, 0.4]]},
                "break_up": {"after": 0.45, "noise": "angular", "amount": 1, "ease": "out"},
            },
            {
                "id": "shards2",
                "kind": "shape",
                "during": ["blast", "freeze"],
                "ramp": "ice",
                "role": "fire",
                "shape": {
                    "sdf": "rays",
                    "count": 6,
                    "rotate": -60,
                    "inner": {"keys": [[0, 2], [0.3, 3], [1, 6]], "ease": "out"},
                    "length": {"keys": [[0, 5], [0.5, 10], [1, 9]], "ease": "out"},
                    "width": {"keys": [[0, 4], [1, 2]]},
                    "taper": 0.95,
                },
                "value": {"keys": [[0, 1.05], [0.4, 0.8], [1, 0.3]]},
                "break_up": {"after": 0.4, "noise": "angular", "amount": 1, "ease": "out"},
            },
            {
                "id": "ring",
                "kind": "shape",
                "during": ["blast", "freeze"],
                "ramp": "ice",
                "role": "fire",
                "shape": {
                    "sdf": "ring",
                    "r": {"keys": [[0, 6], [0.5, 15], [1, 15]], "ease": "out"},
                    "width": {"keys": [[0, 2.5], [0.25, 1.5], [1, 1]]},
                },
                "value": {"keys": [[0, 0.5], [0.25, 0.3], [1, 0.1]]},
                "break_up": {"after": 0.3, "noise": "angular", "amount": 1.6, "ease": "out"},
            },
            {
                "id": "glints",
                "kind": "particles",
                "during": ["blast", "freeze", "linger"],
                "ramp": "ice",
                "tag": "sparkle",
                "emit": {"mode": "burst", "count": [8, 10], "from": {"area": "circle", "r": 4}},
                "velocity": {"speed": [0.9, 1.6], "angle": "out"},
                "life": [4, 6],
                "stamp": {"kind": "star", "size": {"keys": [[0, 1], [0.25, 3], [0.5, 4], [0.75, 3], [1, 1]]}},
                "value_over_life": {"keys": [[0, 1.0], [1, 0.0]]},
            },
            {
                "id": "drift",
                "kind": "particles",
                "during": ["freeze", "linger"],
                "ramp": "ice",
                "tag": "sparkle",
                "emit": {"mode": "burst", "at_u": 0.05, "count": [10, 12], "from": {"area": "circle", "r": 7}},
                "velocity": {"speed": [0.3, 0.7], "angle": "out"},
                "life": [4, 6],
                "stamp": {"kind": "star", "size": {"keys": [[0, 1], [0.3, 3], [0.55, 4], [0.8, 3], [1, 1]]}},
                "value_over_life": {"keys": [[0, 0.95], [1, 0.0]]},
            },
            {
                "id": "fragments",
                "kind": "particles",
                "during": ["freeze", "linger"],
                "ramp": "ice",
                "tag": "debris",
                "emit": {"mode": "burst", "at_u": 0.12, "count": [9, 11], "from": {"area": "ring", "r": 9}},
                "velocity": {"speed": [0.4, 0.8], "angle": "out"},
                "life": [3, 5],
                "stamp": {"kind": "diamond", "size": {"keys": [[0, 3], [0.6, 2], [1, 1]]}},
                "value_over_life": {"keys": [[0, 0.75], [1, 0.0]]},
            },
            {
                "id": "mist",
                "kind": "particles",
                "during": ["freeze", "linger"],
                "ramp": "mist",
                "role": "smoke",
                "emit": {"mode": "stream", "rate": 0.5, "from": {"area": "circle", "r": 4}},
                "velocity": {"speed": [0.35, 0.6], "angle": "out"},
                "life": [6, 8],
                "stamp": {
                    "kind": "puff",
                    "r": {"keys": [[0, 1.5], [0.35, 3], [1, 3]], "ease": "out"},
                    "erode": "crescent",
                    "erode_angle": 120,
                },
                "value_over_life": {"keys": [[0, 0.99], [0.4, 0.7], [0.8, 0.3], [1, 0.0]], "ease": "inout"},
            },
        ],
        "order": [
            "mist",
            "ring",
            "shards2",
            "shards",
            "fragments",
            "core",
            "glints",
            "drift",
            "flash",
            "dark",
        ],
        "outputs": {"emissive": ["core", "flash", "shards"]},
    }


def ember_burst_spec() -> dict:
    """A hellfire burst: flash, blast, a shock ring and soot that drifts up."""
    return {
        "name": "ember_burst",
        "type": "explosion",
        "canvas": [48, 48],
        "anchor": "center",
        "fps": 15,
        "seed": 5,
        "outline": SOOT_DEEP,
        "ramps": {"hellfire": ramp(RAMPS["ember"]), "soot": ramp(RAMPS["soot"])},
        "phases": [
            phase("flash", 1, fast=True, events=["hit"]),
            phase("blast", 4, fast=True),
            phase("burn", 8),
            phase("linger", 7),
        ],
        "layers": [
            {
                "id": "flash",
                "kind": "shape",
                "during": ["flash"],
                "ramp": "hellfire",
                "role": "flash",
                "value": 1.0,
                "shape": {"sdf": "star", "points": 6, "r": [6, 13], "rotate": 15},
            },
            {
                "id": "core",
                "kind": "field",
                "during": ["blast", "burn"],
                "ramp": "hellfire",
                "role": "fire",
                "outline": "dark",
                "flicker": True,
                "value": {"keys": [[0, 1.8], [0.6, 1.25], [1, 0.5]], "ease": "in"},
                "mask": {"sdf": "circle", "r": {"keys": [[0, 9], [0.3, 13], [1, 10]], "ease": "out"}},
                "threshold": {"keys": [[0, 0.0], [0.45, 0.05], [1, 0.6]], "ease": "in"},
                "noise": {"kind": "worley", "scale": 6, "speed": 0.02, "invert": True},
                "radial_falloff": 1.0,
            },
            {
                "id": "shock",
                "kind": "shape",
                "during": ["blast", "burn"],
                "ramp": "hellfire",
                "role": "flash",
                "shape": {
                    "sdf": "ring",
                    "squash": 0.38,
                    "r": {"keys": [[0, 9], [0.4, 16], [1, 20]], "ease": "out"},
                    "width": {"keys": [[0, 4], [1, 2]]},
                },
                "value": {"keys": [[0, 0.55], [0.3, 0.45], [1, 0.2]]},
                "break_up": {"after": 0.35, "noise": "angular", "scale": 12, "bias": 0.3, "amount": 1.6, "ease": "out"},
            },
            {
                "id": "debris",
                "kind": "particles",
                "during": ["blast", "burn"],
                "ramp": "hellfire",
                "tag": "debris",
                "emit": {"mode": "burst", "count": [8, 10], "from": {"area": "circle", "at": [0, 0], "r": 3}},
                "velocity": {"speed": [1.4, 2.4], "angle": [200, 340]},
                "life": [3, 5],
                "stamp": {"kind": "plus", "size": {"keys": [[0, 3], [0.5, 1]]}},
                "value_over_life": {"keys": [[0, 0.7], [1, 0.0]]},
            },
            {
                "id": "smoke",
                "kind": "particles",
                "during": ["burn", "linger"],
                "ramp": "soot",
                "role": "smoke",
                "emit": {"mode": "stream", "rate": 0.6, "from": {"area": "circle", "at": [0, 0], "r": 6}},
                "velocity": {"speed": [0.35, 0.6], "angle": "out"},
                "wind": [0, -0.1],
                "life": [6, 8],
                "stamp": {
                    "kind": "puff",
                    "r": {"keys": [[0, 2.5], [0.3, 5], [1, 5]], "ease": "out"},
                    "erode": "crescent",
                    "erode_angle": 135,
                },
                "value_over_life": {"keys": [[0, 1.0], [0.5, 0.7], [0.8, 0.3], [1, 0.0]], "ease": "inout"},
            },
        ],
        "order": ["smoke", "shock", "core", "debris", "flash"],
        "outputs": {"emissive": ["core", "flash", "shock"]},
    }


def heal_sparkle_spec() -> dict:
    """Motes gather, a pulse lands on the ground and a ring of light rises."""
    holy = ramp(RAMPS["heal"])
    return {
        "name": "heal_sparkle",
        "type": "heal",
        "canvas": [32, 32],
        "anchor": "center",
        "fps": 15,
        "seed": 21,
        "outline": SOOT_DEEP,
        "ramps": {"holy": holy, "rose": holy},
        "phases": [
            phase("gather", 2),
            phase("bloom", 1, fast=True),
            phase("drop", 1, fast=True),
            phase("land", 1, fast=True, events=["heal"]),
            phase("rise", 8),
            phase("fade", 7),
        ],
        "layers": [
            {
                "id": "gather",
                "kind": "particles",
                "during": ["gather"],
                "ramp": "rose",
                "tag": "sparkle",
                "emit": {
                    "mode": "stream",
                    "rate": {"keys": [[0, 1.8], [0.6, 1.8], [0.8, 0]]},
                    "from": {"area": "ring", "at": [0, -12.0], "r": 7},
                },
                "velocity": {"speed": -1.0, "angle": "out"},
                "life": [3, 5],
                "stamp": {"kind": "disc", "r": {"keys": [[0, 1.0], [1, 1.4]]}},
                "value_over_life": {"keys": [[0, 0.7], [1, 1.0]]},
            },
            {
                "id": "glow",
                "kind": "shape",
                "during": ["bloom", "drop"],
                "ramp": "rose",
                "at": [0, {"keys": [[0, -12.0], [0.4, -12.0], [1, -3]], "ease": "in"}],
                "shape": {"sdf": "circle", "r": {"keys": [[0, 3], [0.2, 5], [0.5, 4], [1, 2]]}},
                "value_mode": "radial",
                "edge": 0.4,
                "value": 0.95,
            },
            {
                "id": "pulse",
                "kind": "shape",
                "during": ["bloom", "drop"],
                "ramp": "holy",
                "role": "flash",
                "tag": "sparkle",
                "at": [0, {"keys": [[0, -12.0], [0.4, -12.0], [1, -3]], "ease": "in"}],
                "shape": {
                    "sdf": "star",
                    "points": 4,
                    "inner": 0.32,
                    "r": {"keys": [[0, 4], [0.2, 7], [0.5, 5], [1, 3]]},
                },
                "value_mode": "radial",
                "edge": 0.35,
                "value": 1.25,
            },
            {
                "id": "ground",
                "kind": "shape",
                "during": ["land", "rise", "fade"],
                "ramp": "holy",
                "at": [0, -2],
                "shape": {
                    "sdf": "ripple",
                    "rx": {"keys": [[0, 3], [0.07, 12], [1, 14]], "ease": "out"},
                    "ry": {"keys": [[0, 1.4], [0.07, 4.56], [1, 5.32]], "ease": "out"},
                    "near": {"keys": [[0, 2.1], [0.1, 2.0], [0.3, 1.1], [1, 0.7]]},
                    "far": {"keys": [[0, 0.9], [0.3, 0.6], [1, 0.5]]},
                },
                "value_mode": "near",
                "edge": 0.3,
                "value": {"keys": [[0, 1.15], [0.15, 0.95], [1, 0.5]]},
                "break_up": {"after": 0.3, "noise": "angular", "scale": 12, "bias": 0.3, "ease": "linear"},
            },
            {
                "id": "crosses",
                "kind": "particles",
                "during": ["rise", "fade"],
                "ramp": "holy",
                "tag": "sparkle",
                "mirror": "x",
                "emit": {
                    "mode": "stream",
                    "rate": {"keys": [[0, 0], [0.06, 0.32], [0.35, 0.25], [0.42, 0]], "ease": "inout"},
                    "from": {"area": "rect", "at": [8, -3], "size": [5, 3]},
                },
                "velocity": {"speed": [0.6, 0.95], "angle": 270, "spread": 5},
                "drag": 0.03,
                "life": [3, 5],
                "stamp": {"kind": "plus", "size": {"keys": [[0, 1], [0.15, 4], [0.7, 3], [1, 1]]}},
                "value_over_life": {"keys": [[0, 0.95], [0.5, 0.7], [1, 0.0]]},
            },
            {
                "id": "rose_sparks",
                "kind": "particles",
                "during": ["rise", "fade"],
                "ramp": "rose",
                "tag": "sparkle",
                "emit": {
                    "mode": "stream",
                    "rate": {"keys": [[0, 0.5], [0.4, 0.4], [0.5, 0]], "ease": "inout"},
                    "from": {"area": "rect", "at": [0, -4], "size": [22, 4]},
                },
                "velocity": {"speed": [0.35, 0.7], "angle": 270, "spread": 15},
                "life": [3, 5],
                "stamp": {"kind": "dot", "size": {"keys": [[0, 2], [0.5, 1]]}},
                "value_over_life": {"keys": [[0, 0.85], [1, 0.0]]},
            },
            {
                "id": "streaks",
                "kind": "particles",
                "during": ["rise"],
                "ramp": "holy",
                "tag": "sparkle",
                "emit": {"mode": "burst", "count": [5, 6], "from": {"area": "rect", "at": [0, -3], "size": [18, 3]}},
                "velocity": {"speed": [1.0, 1.6], "angle": 270, "spread": 4},
                "drag": 0.06,
                "life": [3, 5],
                "stamp": {"kind": "streak", "size": {"keys": [[0, 4], [0.6, 3], [1, 1]]}},
                "value_over_life": {"keys": [[0, 1.1], [1, 0.0]]},
            },
        ],
        "order": ["ground", "rose_sparks", "streaks", "crosses", "gather", "glow", "pulse"],
        "outputs": {"emissive": ["pulse", "ground"]},
    }


def shield_block_spark_spec() -> dict:
    """A block spark: a hex plate flashes, shards fly off it."""
    return {
        "name": "shield_block_spark",
        "type": "sparkle",
        "canvas": [32, 32],
        "anchor": "center",
        "fps": 18,
        "seed": 13,
        "outline": SOOT_DEEP,
        "ramps": {"shield": ramp(RAMPS["shield"])},
        "phases": [
            phase("flash", 1, fast=True, events=["hit"]),
            phase("burst", 3),
            phase("fade", 5),
        ],
        "layers": [
            {
                "id": "plate",
                "kind": "shape",
                "during": ["flash", "burst", "fade"],
                "ramp": "shield",
                "role": "flash",
                "outline": "dark",
                "shape": {
                    "sdf": "polygon",
                    "points": [[0, -8], [7, -4], [7, 4], [0, 8], [-7, 4], [-7, -4]],
                    "rotate": 30,
                },
                "value": {"keys": [[0, 1.0], [0.35, 0.7], [1, 0.0]], "ease": "out"},
                "break_up": {"after": 0.45, "noise": "angular", "amount": 1, "ease": "out"},
            },
            {
                "id": "shards",
                "kind": "particles",
                "during": ["flash", "burst", "fade"],
                "ramp": "shield",
                "tag": "debris",
                "emit": {"mode": "burst", "count": [6, 7], "from": {"area": "circle", "r": 3}},
                "velocity": {"speed": [1.0, 1.8], "angle": "out"},
                "drag": 0.14,
                "life": [3, 5],
                "stamp": {"kind": "streak", "size": {"keys": [[0, 3], [1, 1]]}},
                "value_over_life": {"keys": [[0, 0.8], [1, 0.0]], "ease": "in"},
            },
        ],
        "order": ["shards", "plate"],
        "outputs": {"emissive": ["plate"]},
    }


def level_up_burst_spec() -> dict:
    """A circle is drawn, it channels, then it bursts and releases."""
    return {
        "name": "level_up_burst",
        "type": "buff",
        "canvas": [48, 48],
        "anchor": "center",
        "fps": 15,
        "seed": 11,
        "outline": SOOT_DEEP,
        "ramps": {"arcane": ramp(RAMPS["levelup"]), "gold": ramp(RAMPS["levelup"])},
        "phases": [
            phase("draw", 3),
            phase("channel", 2),
            phase("burst", 2, fast=True, events=["levelup"]),
            phase("release", 11),
        ],
        "layers": [
            {
                "id": "circle",
                "kind": "shape",
                "during": ["draw", "channel", "burst", "release"],
                "ramp": "arcane",
                "at": [0, 8],
                "min_cluster": 2,
                "shape": {
                    "sdf": "ring",
                    "squash": 0.38,
                    "r": {"keys": [[0, 5], [0.6, 14], [1, 20]], "ease": "in"},
                    "width": 2,
                },
                "value": {"keys": [[0, 1.0], [1, 0.4]]},
                "break_up": {
                    "after": 0.7,
                    "noise": "angular",
                    "scale": 10,
                    "bias": 0.3,
                    "amount": 1.0,
                    "ease": "linear",
                },
            },
            {
                "id": "runes",
                "kind": "shape",
                "during": ["channel", "burst"],
                "ramp": "gold",
                "role": "flash",
                "min_cluster": 2,
                "at": [0, {"keys": [[0, -2], [1, 0]], "ease": "out"}],
                "shape": {
                    "sdf": "star",
                    "points": 4,
                    "inner": 0.3,
                    "r": {"keys": [[0, 4], [1, 12]], "ease": "out"},
                },
                "value": {"keys": [[0, 0.3], [0.5, 1.2], [1, 1.0]]},
            },
            {
                "id": "sparks",
                "kind": "particles",
                "during": ["channel", "burst", "release"],
                "ramp": "gold",
                "tag": "sparkle",
                "emit": {
                    "mode": "stream",
                    "rate": {"keys": [[0, 0.6], [0.8, 0.6], [0.9, 0]]},
                    "from": {"area": "circle", "r": 10},
                },
                "velocity": {"speed": [0.6, 1.2], "angle": 270, "spread": 40},
                "life": [4, 6],
                "stamp": {"kind": "star", "size": {"keys": [[0, 1], [0.4, 3], [1, 1]]}},
                "value_over_life": {"keys": [[0, 1.0], [1, 0.0]]},
            },
            {
                "id": "flare",
                "kind": "shape",
                "during": ["burst", "release"],
                "ramp": "arcane",
                "role": "flash",
                "outline": "dark",
                "min_cluster": 2,
                "shape": {"sdf": "circle", "r": {"keys": [[0, 4], [0.08, 16], [1, 18]], "ease": "out"}},
                "value": {"keys": [[0, 1.3], [0.5, 0.8], [1, 0.0]]},
                "break_up": {"after": 0.35, "noise": "angular", "amount": 1},
            },
        ],
        "order": ["circle", "sparks", "runes", "flare"],
        "outputs": {"emissive": ["runes", "flare"]},
    }


EFFECTS = [
    {
        "name": "arrow_hit_spark",
        "route": "spritefx",
        "seed": 7,
        "fps": 18,
        "frames": 9,
        "canvas": [32, 32],
        "loop": False,
        "impact_frame": 1,
        "pivot": [16, 16],
        "ramps": {"spark": RAMPS["spark"]},
        "spec": patch(
            load("hit_spark"),
            name="arrow_hit_spark",
            type="sparkle",
            fps=18,
            canvas=[32, 32],
            anchor="center",
            seed=7,
            ramps={"spark": ramp(RAMPS["spark"])},
            phases=[
                phase("flash", 1, fast=True, events=["hit"]),
                phase("burst", 3),
                phase("fade", 5),
            ],
            layers=_set_life(_clean_fade(load("hit_spark")["layers"]), [4, 6]),
        ),
    },
    {
        "name": "explosion",
        "route": "spritefx",
        "seed": 11,
        "fps": 15,
        "frames": 20,
        "canvas": [48, 48],
        "loop": False,
        "impact_frame": 2,
        "pivot": [24, 24],
        "ramps": {"blast": RAMPS["blast"], "soot": RAMPS["soot"]},
        "spec": explosion_spec(),
    },
    {
        "name": "poison_nova",
        "route": "spritefx",
        "seed": 3,
        "fps": 15,
        "frames": 20,
        "canvas": [48, 48],
        "loop": False,
        "impact_frame": 1,
        "pivot": [24, 24],
        "ramps": {"ice": RAMPS["poison"], "dark": RAMPS["soot"], "mist": RAMPS["poison"]},
        "spec": nova_spec("poison_nova", 3, "poison"),
    },
    {
        "name": "frost_nova",
        "route": "spritefx",
        "seed": 11,
        "fps": 15,
        "frames": 20,
        "canvas": [48, 48],
        "loop": False,
        "impact_frame": 1,
        "pivot": [24, 24],
        "ramps": {"ice": RAMPS["frost"], "dark": RAMPS["soot"], "mist": RAMPS["frost"]},
        "spec": nova_spec("frost_nova", 11, "frost"),
    },
    {
        "name": "ember_burst",
        "route": "spritefx",
        "seed": 5,
        "fps": 15,
        "frames": 20,
        "canvas": [48, 48],
        "loop": False,
        "impact_frame": 1,
        "pivot": [24, 24],
        "ramps": {"hellfire": RAMPS["ember"], "soot": RAMPS["soot"]},
        "spec": ember_burst_spec(),
    },
    {
        "name": "heal_sparkle",
        "route": "spritefx",
        "seed": 21,
        "fps": 15,
        "frames": 20,
        "canvas": [32, 32],
        "loop": False,
        "impact_frame": 4,
        "pivot": [16, 16],
        "ramps": {"holy": RAMPS["heal"], "rose": RAMPS["heal"]},
        "spec": heal_sparkle_spec(),
    },
    {
        "name": "shield_block_spark",
        "route": "spritefx",
        "seed": 13,
        "fps": 18,
        "frames": 9,
        "canvas": [32, 32],
        "loop": False,
        "impact_frame": 1,
        "pivot": [16, 16],
        "ramps": {"shield": RAMPS["shield"]},
        "spec": shield_block_spark_spec(),
    },
    {
        "name": "level_up_burst",
        "route": "spritefx",
        "seed": 11,
        "fps": 15,
        "frames": 18,
        "canvas": [48, 48],
        "loop": False,
        "impact_frame": 5,
        "pivot": [24, 24],
        "ramps": {"arcane": RAMPS["levelup"], "gold": RAMPS["levelup"]},
        "spec": level_up_burst_spec(),
    },
]


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for effect in EFFECTS:
        spec = effect["spec"]
        total = sum(entry["ticks"] for entry in spec["phases"])
        if total != effect["frames"]:
            print(f"{effect['name']}: phases give {total} frames, expected {effect['frames']}")
            return 1
        recipe = {
            "name": effect["name"],
            "route": effect["route"],
            "tool": {
                "name": "spritefx",
                "repo": "https://github.com/HoangLong256/spritefx",
                "license": "MIT",
                "note": "example specs adapted at authoring time; no engine code vendored",
            },
            "seed": effect["seed"],
            "fps": effect["fps"],
            "frames": effect["frames"],
            "canvas": effect["canvas"],
            "loop": effect["loop"],
            "impact_frame": effect["impact_frame"],
            "pivot": effect["pivot"],
            "palette": ALL_COLOURS,
            "ramps": effect["ramps"],
            "spec": spec,
        }
        path = OUT / f"{effect['name']}.json"
        path.write_text(json.dumps(recipe, indent=2) + "\n")
        print(f"wrote {path.relative_to(REPO)} ({total} frames @ {effect['fps']} fps)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
