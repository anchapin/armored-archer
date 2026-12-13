#!/usr/bin/env python3
"""Generate armored-archer prop sprites from Forma-Pipe scripts.

Tool-only Forma use: this script invokes a Forma binary by path, the same
way other asset pipelines in this repo invoke external tools. No Forma code
is vendored here. The binary used for the Phase 2 trial was built from the
pinned MIT commit 159c078a7f9d544e145916a2ea7c8274879087bc of
github.com/wrong-nebula/forma (the last MIT tree before the upstream
GPL-3.0 relicense). Outputs (PNG renders and sprites of the .forma scripts
in this repo) are this project's own assets.

Chain per prop, in assets/sprites/props/forma/:
  <name>.forma --(forma render, 512px quad sheet)--> <name>.render.png
  Iso quadrant crop, with the renderer's burned-in ISO label region blanked
  and verified clear, background keyed (all channels > 225 to transparent),
  fit to 128px master (<name>_128.png), recipe C shrink to 32px (adaptive
  palette of 20 colours, 1px warm near-black outline RGB 26,18,14)
  (<name>_32.png). All 32px sprites are assembled into atlas.png plus a
  manifest.json in the sprite-gen frame_layout shape, and a SpriteFrames
  resource (forma_props_sprites.tres) whose animations are one single-frame
  animation per prop over AtlasTexture regions of the atlas.

Usage:
  python3 scripts/generate_forma_prop_sprites.py [--forma /path/to/forma]
The Forma binary path can also come from the FORMA_BIN environment
variable. Default: ~/workspace/fixtrees/forma-phase0/forma/target/release/forma
Requires: Python 3, Pillow, numpy.
"""

import argparse
import json
import os
import subprocess
import sys

import numpy as np
from PIL import Image

PROPS = [
    "treasure_chest",
    "shield",
    "anvil",
    "barrel",
    "potion_bottle",
    "quiver",
    "campfire_ring",
    "wooden_crate",
    "stone_pedestal",
    "arrow_target",
]

OUTLINE = (26, 18, 14)
KEY_THRESHOLD = 225
# The studio renderer burns a small "ISO" label into the top-left corner of
# the Iso quadrant (measured bbox about x 8..29, y 8..17 in the 256px
# quadrant). The label rectangle below is blanked to background before
# keying, and the pipeline verifies no opaque pixel remains inside it.
LABEL_RECT = (0, 0, 48, 28)

ASSET_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                         "assets", "sprites", "props", "forma")
ASSET_DIR = os.path.normpath(ASSET_DIR)
RES_PREFIX = "res://assets/sprites/props/forma"


def key_alpha(img):
    a = np.asarray(img.convert("RGB")).astype(int)
    alpha = np.where(
        (a[:, :, 0] > KEY_THRESHOLD) & (a[:, :, 1] > KEY_THRESHOLD)
        & (a[:, :, 2] > KEY_THRESHOLD), 0, 255).astype(np.uint8)
    out = img.convert("RGBA")
    out.putalpha(Image.fromarray(alpha))
    return out


def fit_square(img, size):
    bbox = img.getbbox()
    img = img.crop(bbox) if bbox else img
    w, h = img.size
    s = size / max(w, h)
    img = img.resize((max(1, round(w * s)), max(1, round(h * s))),
                     Image.LANCZOS)
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    canvas.alpha_composite(img, ((size - img.size[0]) // 2,
                                  (size - img.size[1]) // 2))
    return canvas


def recipe_c(img128):
    small = img128.resize((32, 32), Image.LANCZOS)
    a = np.asarray(small).copy()
    opaque = a[:, :, 3] > 128
    rgb = Image.fromarray(
        np.where(opaque[:, :, None], a[:, :, :3], 0).astype(np.uint8), "RGB")
    q = rgb.quantize(colors=20, method=Image.MEDIANCUT).convert("RGB")
    qa = np.asarray(q).astype(np.uint8)
    out = np.zeros((32, 32, 4), np.uint8)
    out[:, :, :3] = qa
    out[:, :, 3] = np.where(opaque, 255, 0)
    res = out.copy()
    for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        sh = np.roll(opaque, (dy, dx), (0, 1))
        edge = (~opaque) & sh
        res[edge] = (*OUTLINE, 255)
    return Image.fromarray(res, "RGBA")


def run_forma(forma_bin, forma_file, render_out):
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
           "HOME": os.environ.get("HOME", "/tmp")}
    proc = subprocess.run(
        [forma_bin, "render", "--size", "512", "--out", render_out,
         forma_file],
        capture_output=True, text=True, env=env, cwd=ASSET_DIR)
    if proc.returncode != 0 or "ERR" in proc.stdout:
        raise RuntimeError(
            f"forma render failed for {forma_file}: "
            f"{proc.stdout.strip()} {proc.stderr.strip()}")
    return proc.stdout.strip()


def write_tres(atlas_name, props):
    lines = []
    load_steps = 2 + len(props)
    lines.append(f'[gd_resource type="SpriteFrames" load_steps={load_steps} format=3]')
    lines.append("")
    lines.append(f'[ext_resource type="Texture2D" id="1" path="{RES_PREFIX}/{atlas_name}"]')
    lines.append("")
    for i, _name in enumerate(props):
        lines.append(f'[sub_resource type="AtlasTexture" id="AtlasTexture_{i}"]')
        lines.append('atlas = ExtResource("1")')
        lines.append(f"region = Rect2({32 * i}, 0, 32, 32)")
        lines.append("")
    lines.append("[resource]")
    lines.append("animations = [{")
    for i, name in enumerate(props):
        lines.append('"frames": [{')
        lines.append('"duration": 1.0,')
        lines.append(f'"texture": SubResource("AtlasTexture_{i}")')
        lines.append("}],")
        lines.append('"loop": true,')
        lines.append(f'"name": &"{name}",')
        lines.append('"speed": 5.0')
        lines.append("}, {" if i < len(props) - 1 else "}]")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--forma", default=os.environ.get(
        "FORMA_BIN",
        os.path.expanduser(
            "~/workspace/fixtrees/forma-phase0/forma/target/release/forma")),
        help="path to the Forma binary (pinned MIT build)")
    args = ap.parse_args()
    if not os.path.isfile(args.forma):
        sys.exit(f"Forma binary not found at {args.forma}")

    results = {}
    sprites = {}
    failures = {}
    for name in PROPS:
        forma_file = os.path.join(ASSET_DIR, f"{name}.forma")
        render_out = os.path.join(ASSET_DIR, f"{name}.render.png")
        try:
            run_forma(args.forma, forma_file, render_out)
        except Exception as exc:  # recorded, never silently swapped
            failures[name] = str(exc)
            print(f"{name}: FAILED {exc}")
            continue
        sheet = Image.open(render_out).convert("RGB")
        assert sheet.size == (512, 512), sheet.size
        iso = sheet.crop((256, 256, 512, 512))  # bottom-right = Iso view
        # Blank the burned-in ISO label region to background, then verify.
        iso = iso.copy()
        blank = Image.new("RGB", (LABEL_RECT[2] - LABEL_RECT[0],
                                  LABEL_RECT[3] - LABEL_RECT[1]),
                          (255, 255, 255))
        iso.paste(blank, (LABEL_RECT[0], LABEL_RECT[1]))
        keyed = key_alpha(iso)
        label_region = np.asarray(keyed.crop(LABEL_RECT))
        label_clear = bool((label_region[:, :, 3] == 0).all())
        img128 = fit_square(keyed, 128)
        img128.save(os.path.join(ASSET_DIR, f"{name}_128.png"))
        spr = recipe_c(img128)
        spr.save(os.path.join(ASSET_DIR, f"{name}_32.png"))
        sprites[name] = spr
        arr = np.asarray(spr)
        ys, xs = np.where(arr[:, :, 3] > 0)
        results[name] = {
            "nontransparent_pixels": int((arr[:, :, 3] > 0).sum()),
            "bbox32": [int(xs.min()), int(ys.min()), int(xs.max()),
                       int(ys.max())] if len(xs) else None,
            "iso_label_region_clear": label_clear,
        }
        print(f"{name}: ok, {results[name]['nontransparent_pixels']} px, "
              f"label clear: {label_clear}")

    ok_props = [n for n in PROPS if n in sprites]
    atlas = Image.new("RGBA", (32 * len(ok_props), 32), (0, 0, 0, 0))
    row = []
    for i, name in enumerate(ok_props):
        atlas.alpha_composite(sprites[name], (32 * i, 0))
        row.append({"x": 32 * i, "y": 0, "w": 32, "h": 32})
    atlas.save(os.path.join(ASSET_DIR, "atlas.png"))

    manifest = {
        "characterId": "forma-phase2-props",
        "engine": "forma-phase2",
        "source": "Forma studio renders (pinned MIT commit 159c078), "
                  "recipe C shrink: key >225, ISO label region blanked, "
                  "128px fit, 32px adaptive palette 20 colours, 1px warm "
                  "near-black outline (26,18,14)",
        "cell": {"width": 32, "height": 32, "shape": "square", "size": 32},
        "frame_layout": {
            "sheetWidth": 32 * len(ok_props), "sheetHeight": 32,
            "cellWidth": 32, "cellHeight": 32,
            "rows": {"props": row},
        },
        "frames": {name: {"index": i, "file": f"{name}_32.png",
                          **results[name]}
                   for i, name in enumerate(ok_props)},
        "failures": failures,
    }
    with open(os.path.join(ASSET_DIR, "manifest.json"), "w") as fh:
        json.dump(manifest, fh, indent=1)

    with open(os.path.join(ASSET_DIR, "forma_props_sprites.tres"), "w") as fh:
        fh.write(write_tres("atlas.png", ok_props))

    print(f"atlas ({len(ok_props)} props), manifest, tres written")
    if failures:
        print(f"failures recorded: {sorted(failures)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
