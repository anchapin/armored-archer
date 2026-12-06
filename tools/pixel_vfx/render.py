#!/usr/bin/env python3
"""Render the pixel-VFX sheets, recipes and atlases.

The driver owns everything the game needs and nothing else: it runs an MIT
renderer (spritefx or pixelfx) outside the tree, locks the result to the game
palette, and writes

  assets/sprites/vfx/<effect>.png          the sprite sheet
  tools/pixel_vfx/atlases/<effect>.json     fps, loop flag, impact frame, pivot, frame rects
  docs/pixel-vfx-forge-phase1-assets/       contact sheets and game-scale stills

The renderers themselves are never vendored: point SPRITEFX_HOME / PIXELFX_HOME at
a checkout and the driver calls them from there.

    SPRITEFX_HOME=/tmp/pvfx/spritefx python3 tools/pixel_vfx/render.py
    SPRITEFX_HOME=/tmp/pvfx/spritefx python3 tools/pixel_vfx/render.py --verify
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image

REPO = Path(__file__).resolve().parents[2]
TOOL_DIR = Path(__file__).resolve().parent
RECIPE_DIR = TOOL_DIR / "recipes"
ATLAS_DIR = TOOL_DIR / "atlases"
SHEET_DIR = REPO / "assets/sprites/vfx"
EVIDENCE_DIR = REPO / "docs/pixel-vfx-forge-phase1-assets"
PALETTE_PATH = TOOL_DIR / "palette.json"

BACKDROP = (24, 24, 38, 255)
GROUND = (40, 40, 58, 255)


def log(message: str) -> None:
    print(message, flush=True)


def load_palette() -> dict:
    return json.loads(PALETTE_PATH.read_text())


def palette_hexes(palette: dict) -> list[str]:
    return [entry["hex"] for entry in palette["colors"]]


def hex_to_rgb(value: str) -> tuple[int, int, int]:
    return (int(value[1:3], 16), int(value[2:4], 16), int(value[3:5], 16))


def rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    return "#%02x%02x%02x" % rgb


def _nearest(allowed: list[tuple[int, int, int]], rgb: tuple[int, int, int]) -> tuple[int, int, int]:
    best = allowed[0]
    best_distance = None
    for candidate in allowed:
        distance = sum((a - b) ** 2 for a, b in zip(candidate, rgb))
        if best_distance is None or distance < best_distance:
            best = candidate
            best_distance = distance
    return best


def check_palette(image: Image.Image, allowed_hexes: list[str]) -> dict:
    """Report which colours of the sheet are outside the game palette."""
    allowed = {hex_to_rgb(value) for value in allowed_hexes}
    seen: dict[tuple[int, int, int], int] = {}
    pixels = image.convert("RGBA").load()
    for y in range(image.height):
        for x in range(image.width):
            r, g, b, a = pixels[x, y]
            if a == 0:
                continue
            key = (r, g, b)
            seen[key] = seen.get(key, 0) + 1
    outside = {key: count for key, count in seen.items() if key not in allowed}
    return {
        "colors_used": sorted(rgb_to_hex(key) for key in seen),
        "outside": {rgb_to_hex(key): count for key, count in sorted(outside.items())},
        "outside_pixels": sum(outside.values()),
    }


def quantize(image: Image.Image, allowed_hexes: list[str]) -> tuple[Image.Image, int]:
    """Snap every opaque pixel to the nearest palette colour."""
    allowed = [hex_to_rgb(value) for value in allowed_hexes]
    out = image.convert("RGBA")
    pixels = out.load()
    changed = 0
    for y in range(out.height):
        for x in range(out.width):
            r, g, b, a = pixels[x, y]
            if a == 0:
                continue
            snapped = _nearest(allowed, (r, g, b))
            if snapped != (r, g, b):
                changed += 1
                pixels[x, y] = (*snapped, a)
    return out, changed


def sheet_frames(sheet: Image.Image, frame_size: tuple[int, int]) -> list[Image.Image]:
    width, height = frame_size
    frames = []
    for index in range(sheet.width // width):
        box = (index * width, 0, (index + 1) * width, height)
        frames.append(sheet.crop(box))
    return frames


def fit_frame(frame: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Nearest-neighbour fit of one frame into the game's canvas size."""
    target_w, target_h = size
    src_w, src_h = frame.size
    scale = min(target_w / src_w, target_h / src_h)
    new_size = (max(1, round(src_w * scale)), max(1, round(src_h * scale)))
    scaled = frame.resize(new_size, Image.NEAREST)
    canvas = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
    canvas.paste(scaled, ((target_w - new_size[0]) // 2, (target_h - new_size[1]) // 2))
    return canvas


def build_sheet(frames: list[Image.Image]) -> Image.Image:
    width = frames[0].width
    height = frames[0].height
    sheet = Image.new("RGBA", (width * len(frames), height), (0, 0, 0, 0))
    for index, frame in enumerate(frames):
        sheet.paste(frame, (index * width, 0))
    return sheet


def contact_sheet(frames: list[Image.Image], zoom: int = 4) -> Image.Image:
    """Every frame side by side, scaled up, on the game backdrop."""
    width = frames[0].width * zoom
    height = frames[0].height * zoom
    pad = 2
    canvas = Image.new("RGBA", (len(frames) * (width + pad) + pad, height + 2 * pad), BACKDROP)
    for index, frame in enumerate(frames):
        big = frame.resize((width, height), Image.NEAREST)
        canvas.paste(big, (pad + index * (width + pad), pad), big)
    return canvas


def game_scale_still(frame: Image.Image, player: Image.Image | None) -> Image.Image:
    """The impact frame at 1:1 over the player sprite, as the game would draw it."""
    size = 64
    canvas = Image.new("RGBA", (size, size), BACKDROP)
    canvas.paste(GROUND, (0, size - 16, size, size))
    if player is not None:
        canvas.paste(player, ((size - player.width) // 2, size - 16 - player.height), player)
    x = (size - frame.width) // 2
    y = size - 16 - player.height // 2 if player is not None else (size - frame.height) // 2
    canvas.paste(frame, (x, y), frame)
    return canvas


# --------------------------------------------------------------------------- backends


def run_spritefx(spec: dict, workdir: Path) -> dict:
    home = os.environ.get("SPRITEFX_HOME")
    if not home:
        raise SystemExit("SPRITEFX_HOME is not set (point it at a spritefx checkout)")
    home_path = Path(home)
    spec_path = workdir / f"{spec['name']}.json"
    spec_path.write_text(json.dumps(spec, indent=2) + "\n")
    out_dir = workdir / "out"
    env = dict(os.environ)
    extra = os.environ.get("SPRITEFX_PYTHONPATH")
    pythonpath = str(home_path)
    if extra:
        pythonpath = f"{extra}:{pythonpath}"
    env["PYTHONPATH"] = pythonpath
    started = time.perf_counter()
    result = subprocess.run(
        [sys.executable, "-m", "fx", "build", str(spec_path), "--out", str(out_dir)],
        cwd=str(home_path),
        env=env,
        capture_output=True,
        text=True,
    )
    seconds = time.perf_counter() - started
    if result.returncode != 0:
        raise SystemExit(f"spritefx failed for {spec['name']}:\n{result.stdout}\n{result.stderr}")
    sheets = out_dir / spec["name"] / "sheets"
    sheet_png = sheets / f"{spec['name']}.png"
    sheet_json = sheets / f"{spec['name']}.json"
    if not sheet_png.exists():
        raise SystemExit(f"spritefx produced no sheet for {spec['name']}")
    meta = json.loads(sheet_json.read_text())
    meta["render_seconds"] = round(seconds, 3)
    meta["audit"] = result.stdout.strip().splitlines()
    meta["sheet_png"] = str(sheet_png)
    return meta


def run_pixelfx(effect_id: str, options: dict, seed: int, fps: int, workdir: Path) -> dict:
    home = os.environ.get("PIXELFX_HOME")
    if not home:
        raise SystemExit("PIXELFX_HOME is not set (point it at a pixelfx checkout)")
    out_dir = workdir / "records"
    started = time.perf_counter()
    result = subprocess.run(
        [
            "node",
            str(Path(home) / "tools/render.mjs"),
            effect_id,
            "--sheet",
            "--no-actor",
            "--seed",
            str(seed),
            "--fps",
            str(fps),
            "--opts",
            json.dumps(options),
            "--out",
            str(out_dir),
        ],
        cwd=str(home),
        capture_output=True,
        text=True,
    )
    seconds = time.perf_counter() - started
    if result.returncode != 0:
        raise SystemExit(f"pixelfx failed for {effect_id}:\n{result.stdout}\n{result.stderr}")
    name = effect_id.split("/")[-1]
    sheet_png = out_dir / effect_id / f"{name}.png"
    sheet_json = out_dir / effect_id / f"{name}.json"
    if not sheet_png.exists():
        raise SystemExit(f"pixelfx produced no sheet for {effect_id}")
    meta = json.loads(sheet_json.read_text())
    meta["render_seconds"] = round(seconds, 3)
    meta["sheet_png"] = str(sheet_png)
    return meta


# --------------------------------------------------------------------------- driver


def effect_names(only: str | None) -> list[str]:
    names = sorted(path.stem for path in RECIPE_DIR.glob("*.json"))
    if only:
        names = [name for name in names if name in only.split(",")]
    return names


def render_one(name: str, palette: dict, args) -> dict:
    recipe = json.loads((RECIPE_DIR / f"{name}.json").read_text())
    allowed = palette_hexes(palette)
    route = recipe.get("route", "spritefx")
    workdir = Path(tempfile.mkdtemp(prefix=f"pixelvfx-{name}-"))
    try:
        if route == "spritefx":
            meta = run_spritefx(recipe["spec"], workdir)
            sheet = Image.open(meta["sheet_png"]).convert("RGBA")
            frame_size = tuple(meta["frame_size"])
            frames = sheet_frames(sheet, frame_size)
            quantize_changed = 0
            audit_lines = meta.get("audit", [])
        elif route == "pixelfx":
            meta = run_pixelfx(
                recipe["pixelfx"]["effect"],
                recipe["pixelfx"].get("options", {}),
                recipe["seed"],
                recipe["fps"],
                workdir,
            )
            raw = Image.open(meta["sheet_png"]).convert("RGBA")
            frames_in = meta["frames"]
            raw_frames = []
            width = frames_in[0]["frame"]["w"]
            height = frames_in[0]["frame"]["h"]
            for entry in frames_in:
                box = entry["frame"]
                raw_frames.append(raw.crop((box["x"], box["y"], box["x"] + box["w"], box["y"] + box["h"])))
            wanted = recipe["frames"]
            peak = max(range(len(raw_frames)), key=lambda i: coverage(raw_frames[i]))
            start = max(0, min(len(raw_frames) - wanted, peak - wanted // 2))
            frames = [fit_frame(frame, tuple(recipe["canvas"])) for frame in raw_frames[start : start + wanted]]
            quantize_changed = 0
            audit_lines = []
        else:
            raise SystemExit(f"unknown route {route}")

        sheet = build_sheet(frames)
        palette_report = check_palette(sheet, allowed)
        if palette_report["outside_pixels"]:
            sheet, quantize_changed = quantize(sheet, allowed)
            palette_report = check_palette(sheet, allowed)
        frames = sheet_frames(sheet, (recipe["canvas"][0], recipe["canvas"][1]))

        SHEET_DIR.mkdir(parents=True, exist_ok=True)
        ATLAS_DIR.mkdir(parents=True, exist_ok=True)
        EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
        sheet_path = SHEET_DIR / f"{name}.png"
        sheet.save(sheet_path)

        frame_rects = [
            {"index": index, "x": index * recipe["canvas"][0], "y": 0,
             "w": recipe["canvas"][0], "h": recipe["canvas"][1]}
            for index in range(len(frames))
        ]
        atlas = {
            "name": name,
            "image": f"res://assets/sprites/vfx/{name}.png",
            "sheet": f"{name}.png",
            "frame_size": recipe["canvas"],
            "fps": recipe["fps"],
            "loop": recipe["loop"],
            "impact_frame": recipe["impact_frame"],
            "pivot": recipe["pivot"],
            "frames": frame_rects,
            "palette": allowed,
            "recipe": f"res://tools/pixel_vfx/recipes/{name}.json",
            "route": route,
            "seed": recipe["seed"],
            "render_seconds": meta.get("render_seconds"),
            "palette_lock": "pass" if not palette_report["outside_pixels"] else "fail",
            "quantized_pixels": quantize_changed,
            "colors_used": palette_report["colors_used"],
        }
        atlas_path = ATLAS_DIR / f"{name}.json"
        atlas_path.write_text(json.dumps(atlas, indent=2) + "\n")

        contact = contact_sheet(frames)
        contact.save(EVIDENCE_DIR / f"contact-{name}.png")

        player_path = REPO / "assets/sprites/player/idle_down_0.png"
        player = Image.open(player_path).convert("RGBA") if player_path.exists() else None
        impact = frames[min(recipe["impact_frame"], len(frames) - 1)]
        still = game_scale_still(impact, player)
        still.save(EVIDENCE_DIR / f"gamescale-{name}-f{recipe['impact_frame']:02d}.png")

        return {
            "name": name,
            "route": route,
            "frames": len(frames),
            "fps": recipe["fps"],
            "canvas": recipe["canvas"],
            "impact_frame": recipe["impact_frame"],
            "render_seconds": meta.get("render_seconds"),
            "palette_lock": atlas["palette_lock"],
            "colors_used": len(atlas["colors_used"]),
            "audit": audit_lines,
            "sheet": str(sheet_path.relative_to(REPO)),
        }
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def verify_determinism(name: str, palette: dict) -> dict:
    """Render twice and compare the sheet bytes."""
    digests = []
    for _ in range(2):
        recipe = json.loads((RECIPE_DIR / f"{name}.json").read_text())
        workdir = Path(tempfile.mkdtemp(prefix=f"pixelvfx-det-{name}-"))
        try:
            if recipe.get("route") == "spritefx":
                meta = run_spritefx(recipe["spec"], workdir)
                sheet = Image.open(meta["sheet_png"]).convert("RGBA")
                frame_size = tuple(meta["frame_size"])
                frames = sheet_frames(sheet, frame_size)
            else:
                meta = run_pixelfx(
                    recipe["pixelfx"]["effect"],
                    recipe["pixelfx"].get("options", {}),
                    recipe["seed"],
                    recipe["fps"],
                    workdir,
                )
                raw = Image.open(meta["sheet_png"]).convert("RGBA")
                frames_in = meta["frames"]
                raw_frames = []
                for entry in frames_in:
                    box = entry["frame"]
                    raw_frames.append(
                        raw.crop((box["x"], box["y"], box["x"] + box["w"], box["y"] + box["h"]))
                    )
                wanted = recipe["frames"]
                peak = max(range(len(raw_frames)), key=lambda i: coverage(raw_frames[i]))
                start = max(0, min(len(raw_frames) - wanted, peak - wanted // 2))
                frames = [fit_frame(frame, tuple(recipe["canvas"])) for frame in raw_frames[start : start + wanted]]
            sheet = build_sheet(frames)
            import hashlib

            digests.append(hashlib.sha256(sheet.tobytes()).hexdigest())
        finally:
            shutil.rmtree(workdir, ignore_errors=True)
    return {"name": name, "digests": digests, "identical": digests[0] == digests[1]}


def coverage(frame: Image.Image) -> int:
    alpha = frame.convert("RGBA").getchannel("A")
    return sum(1 for value in alpha.getdata() if value > 0)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", help="comma separated effect names")
    parser.add_argument("--verify", action="store_true", help="render twice and compare bytes")
    parser.add_argument("--json", help="write the render report to this path")
    args = parser.parse_args(argv)

    palette = load_palette()
    names = effect_names(args.only)
    report = []
    for name in names:
        entry = render_one(name, palette, args)
        log(
            f"{entry['name']:22s} {entry['frames']:3d}f @{entry['fps']:2d}fps "
            f"{entry['canvas'][0]}x{entry['canvas'][1]} "
            f"impact {entry['impact_frame']:2d} "
            f"{entry['render_seconds']:.3f}s palette={entry['palette_lock']}"
        )
        report.append(entry)
    if args.verify:
        for name in names:
            result = verify_determinism(name, palette)
            log(f"determinism {name:22s} {'IDENTICAL' if result['identical'] else 'DIFFERENT'} "
                f"{result['digests'][0][:16]}")
            report.append({"determinism": result})
    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
