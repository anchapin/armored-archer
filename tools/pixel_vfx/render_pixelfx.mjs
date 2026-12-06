#!/usr/bin/env node
/**
 * Phase 1 pixel VFX renderer (issue #1897, pixelfx route).
 *
 * Renders the eight Phase-1 effects with pixelfx (MIT, https://github.com/…/pixelfx)
 * and writes, for every effect:
 *
 *   assets/sprites/vfx/<effect>.png          horizontal sprite sheet (palette locked)
 *   tools/pixel_vfx/atlases/<effect>.json    atlas metadata (fps, loop, impact frame, pivot, frames)
 *
 * plus the evidence images under docs/pixel-vfx-forge-phase1-assets/:
 *   contact-<effect>.png     one labelled strip per effect
 *   contact-all.png          the full 8-effect contact sheet
 *   gamescale-<effect>.png   the effect's impact frame at 1:1 game scale (32x32 sprites)
 *
 * pixelfx itself is NOT vendored into this repository: it stays in the checkout at
 * $PIXELFX_DIR (default /tmp/pvfx/pixelfx) and is used read-only as the renderer.
 *
 * Usage:
 *   node tools/pixel_vfx/render_pixelfx.mjs            # render everything
 *   node tools/pixel_vfx/render_pixelfx.mjs --only arrow_hit_spark
 *   node tools/pixel_vfx/render_pixelfx.mjs --ascii arrow_hit_spark   # terminal preview
 */

import { readFileSync, writeFileSync, mkdirSync, existsSync } from "node:fs";
import { join, dirname, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = resolve(HERE, "..", "..");
const PIXELFX = process.env.PIXELFX_DIR ?? "/tmp/pvfx/pixelfx";
const RECIPES_DIR = join(HERE, "recipes");
const ATLASES_DIR = join(HERE, "atlases");
const SHEETS_DIR = join(ROOT, "assets", "sprites", "vfx");
const EVIDENCE_DIR = join(ROOT, "docs", "pixel-vfx-forge-phase1-assets");

// --- args ---------------------------------------------------------------
const argv = process.argv.slice(2);
const only = [];
let ascii = false;
for (let i = 0; i < argv.length; i++) {
	if (argv[i] === "--only") only.push(argv[++i]);
	else if (argv[i] === "--ascii") ascii = true;
}

if (!existsSync(PIXELFX)) {
	console.error(`pixelfx checkout not found at ${PIXELFX} (set PIXELFX_DIR)`);
	process.exit(2);
}

const core = await import(pathToFileURL(join(PIXELFX, "src/core/index.js")).href);
const font = await import(pathToFileURL(join(PIXELFX, "src/core/font.js")).href);
const { encodePNG } = await import(pathToFileURL(join(PIXELFX, "tools/lib/png.mjs")).href);

// --- palette ------------------------------------------------------------
const paletteJson = JSON.parse(readFileSync(join(HERE, "palette.json"), "utf8"));
const PALETTE_HEX = paletteJson.colors.map((c) => c.hex.toLowerCase());
const PALETTE_RGB = PALETTE_HEX.map((h) => [
	parseInt(h.slice(1, 3), 16),
	parseInt(h.slice(3, 5), 16),
	parseInt(h.slice(5, 7), 16),
]);
const RAMPS = paletteJson.ramps;

/** The palette colour closest to an RGB triple (Euclidean distance in RGB). */
function nearestPalette(r, g, b) {
	let best = 0;
	let bestD = Infinity;
	for (let i = 0; i < PALETTE_RGB.length; i++) {
		const c = PALETTE_RGB[i];
		const dr = r - c[0];
		const dg = g - c[1];
		const db = b - c[2];
		const d = dr * dr + dg * dg + db * db;
		if (d < bestD) {
			bestD = d;
			best = i;
		}
	}
	return best;
}

// --- per-effect pixelfx mapping ---------------------------------------
// `fx`        the pixelfx effect used as the source animation
// `ramp`      palette.json ramp that drives the effect's colour
// `focus`     [x, y] source-frame coordinates the sheet is centred on
// `crop`      source pixels of the crop window (square); default = 4x the target canvas
// `options`   extra pixelfx options (seed comes from the recipe)
const CONFIG = {
	arrow_hit_spark: {
		fx: "impacts/crit-hit",
		ramp: "spark",
		focus: [84, 78],
		crop: 64,
		window: [0.0, 0.5],
		options: { height: 26, aim: 0.12 },
	},
	explosion: {
		fx: "explosions/small-explosion",
		ramp: "blast",
		focus: [150, 178],
		crop: 132,
		window: [0.0, 0.9],
		options: { size: 1, stone: "#231925" },
	},
	poison_nova: {
		fx: "lightning/thunderclap",
		ramp: "poison",
		focus: [144, 110],
		crop: 170,
		window: [0.0, 1.33],
		options: { reach: 104 },
	},
	frost_nova: {
		fx: "ice/frost-nova",
		ramp: "frost",
		focus: [144, 132],
		crop: 168,
		window: [0.4, 1.73],
		options: { reach: 104 },
	},
	ember_burst: {
		fx: "explosions/firework-burst",
		ramp: "ember",
		focus: [120, 46],
		crop: 150,
		window: [0.42, 1.75],
		options: { core: RAMPS.ember },
	},
	heal_sparkle: {
		fx: "holy/heal",
		ramp: "heal",
		focus: [40, 66],
		crop: 64,
		window: [0.48, 1.81],
		options: {},
	},
	shield_block_spark: {
		fx: "impacts/blunt-hit",
		ramp: "shield",
		focus: [64, 50],
		crop: 56,
		window: [0.0, 0.5],
		options: { height: 22, warm: "#bbe9ec", dust: "#616bba", clod: "#37aaa5" },
	},
	level_up_burst: {
		fx: "arcane/mana-burst",
		ramp: "levelup",
		focus: [104, 112],
		crop: 148,
		window: [0.0, 1.2],
		options: {},
	},
};

const EFFECT_ORDER = [
	"arrow_hit_spark",
	"explosion",
	"poison_nova",
	"frost_nova",
	"ember_burst",
	"heal_sparkle",
	"shield_block_spark",
	"level_up_burst",
];

const SOURCE_FPS = 60; // source render rate; the sheet is resampled to the recipe fps
const ALPHA_MIN = 0.1; // coverage below this is transparent

// --- helpers ------------------------------------------------------------

async function loadFx(id) {
	const file = join(PIXELFX, "src/fx", id + ".js");
	const mod = await import(pathToFileURL(file).href);
	if (!mod.meta) throw new Error(`${id}: no meta export`);
	const meta = { fps: 30, bg: "dark", loop: false, duration: 1, tags: [], options: {}, ...mod.meta };
	return { id, mod: { ...mod, meta }, meta };
}

/**
 * Render the source effect; calls back with (index, rgba, w, h) per frame.
 *
 * Only the drawn pixels (frame.color) are used: pixelfx's additive glow layer
 * would wash the whole canvas out at sprite scale, and the sheet is pixel art.
 */
function renderSource(fx, options, onFrame) {
	const [w, h] = fx.meta.size;
	const [ox, oy] = fx.meta.origin;
	const inst = core.createFx(fx.mod, { x: ox, y: oy, ...options });
	const frame = core.createFrame(w, h, 0, 0);
	const rgba = new Uint8ClampedArray(w * h * 4);
	const n = Math.max(1, Math.round(fx.meta.duration * SOURCE_FPS) + (fx.meta.loop ? 0 : 1));
	for (let i = 0; i < n; i++) {
		if (i > 0) inst.update(1 / SOURCE_FPS);
		core.clearFrame(frame);
		inst.draw(frame);
		for (let p = 0; p < w * h; p++) {
			const c = frame.color[p];
			const o = p * 4;
			rgba[o] = c & 255;
			rgba[o + 1] = (c >>> 8) & 255;
			rgba[o + 2] = (c >>> 16) & 255;
			rgba[o + 3] = (c >>> 24) & 255;
		}
		onFrame(i, rgba, w, h);
	}
	return n;
}

/** Opaque pixel count and bounding box of a rendered frame. */
function frameStats(rgba, w, h) {
	let count = 0;
	let x0 = w;
	let y0 = h;
	let x1 = -1;
	let y1 = -1;
	for (let y = 0; y < h; y++) {
		for (let x = 0; x < w; x++) {
			if (rgba[(y * w + x) * 4 + 3] === 0) continue;
			count++;
			if (x < x0) x0 = x;
			if (x > x1) x1 = x;
			if (y < y0) y0 = y;
			if (y > y1) y1 = y;
		}
	}
	return { count, x0, y0, x1, y1 };
}

/**
 * Crop the source frame to `crop` and resample it to tw x th, then snap every
 * pixel to the nearest palette colour. Coverage below ALPHA_MIN is transparent.
 */
function cropToPalette(rgba, sw, sh, crop, tw, th) {
	const out = new Uint8ClampedArray(tw * th * 4);
	for (let ty = 0; ty < th; ty++) {
		const y0 = crop.y + (crop.h * ty) / th;
		const y1 = crop.y + (crop.h * (ty + 1)) / th;
		for (let tx = 0; tx < tw; tx++) {
			const x0 = crop.x + (crop.w * tx) / tw;
			const x1 = crop.x + (crop.w * (tx + 1)) / tw;
			let sa = 0;
			let sr = 0;
			let sg = 0;
			let sb = 0;
			let cells = 0;
			for (let y = Math.floor(y0); y < Math.max(Math.floor(y0) + 1, Math.ceil(y1)); y++) {
				if (y < 0 || y >= sh) continue;
				for (let x = Math.floor(x0); x < Math.max(Math.floor(x0) + 1, Math.ceil(x1)); x++) {
					if (x < 0 || x >= sw) continue;
					cells++;
					const i = (y * sw + x) * 4;
					const a = rgba[i + 3];
					if (a === 0) continue;
					sa += a;
					sr += rgba[i] * a;
					sg += rgba[i + 1] * a;
					sb += rgba[i + 2] * a;
				}
			}
			const o = (ty * tw + tx) * 4;
			if (cells === 0 || sa / (255 * cells) < ALPHA_MIN) continue;
			const idx = nearestPalette(sr / sa, sg / sa, sb / sa);
			const c = PALETTE_RGB[idx];
			out[o] = c[0];
			out[o + 1] = c[1];
			out[o + 2] = c[2];
			out[o + 3] = 255;
		}
	}
	return out;
}

/** Upscale RGBA by an integer factor (nearest neighbour) for the contact sheet. */
function upscale(src, w, h, k) {
	const out = new Uint8ClampedArray(w * k * h * k * 4);
	for (let y = 0; y < h * k; y++) {
		const sy = (y / k) | 0;
		for (let x = 0; x < w * k; x++) {
			const sx = (x / k) | 0;
			const s = (sy * w + sx) * 4;
			const d = (y * w * k + x) * 4;
			out[d] = src[s];
			out[d + 1] = src[s + 1];
			out[d + 2] = src[s + 2];
			out[d + 3] = src[s + 3];
		}
	}
	return out;
}

const BG = [26, 22, 32, 255];
const INK = [255, 255, 255, 255];
const ACCENT = [55, 170, 165, 255];

/** Draw a pixelfx-font label into an RGBA buffer. */
function drawText(buf, w, h, text, x, y, colour, scale = 1) {
	font.rasterText(text, "mini", (px, py) => {
		for (let dy = 0; dy < scale; dy++) {
			for (let dx = 0; dx < scale; dx++) {
				const X = x + px * scale + dx;
				const Y = y + py * scale + dy;
				if (X < 0 || Y < 0 || X >= w || Y >= h) continue;
				const i = (Y * w + X) * 4;
				buf[i] = colour[0];
				buf[i + 1] = colour[1];
				buf[i + 2] = colour[2];
				buf[i + 3] = colour[3];
			}
		}
	});
}

function blank(w, h, fill = BG) {
	const buf = new Uint8ClampedArray(w * h * 4);
	for (let i = 0; i < w * h; i++) buf.set(fill, i * 4);
	return buf;
}

function blit(dst, dw, src, sw, sh, x, y) {
	for (let sy = 0; sy < sh; sy++) {
		for (let sx = 0; sx < sw; sx++) {
			const s = (sy * sw + sx) * 4;
			if (src[s + 3] === 0) continue;
			const X = x + sx;
			const Y = y + sy;
			if (X < 0 || Y < 0 || X >= dw) continue;
			const d = (Y * dw + X) * 4;
			dst[d] = src[s];
			dst[d + 1] = src[s + 1];
			dst[d + 2] = src[s + 2];
			dst[d + 3] = src[s + 3];
		}
	}
}

// --- render one effect --------------------------------------------------
async function renderEffect(name) {
	const recipe = JSON.parse(readFileSync(join(RECIPES_DIR, `${name}.json`), "utf8"));
	const cfg = CONFIG[name];
	const fx = await loadFx(cfg.fx);

	const ramp = RAMPS[cfg.ramp] ?? RAMPS.spark;
	const options = { seed: recipe.seed, palette: ramp, ...cfg.options };
	// Every colour-bearing option the effect exposes is overridden with palette
	// colours, so nothing outside palette.json can reach the sheet.
	for (const [key, def] of Object.entries(fx.meta.options ?? {})) {
		if (key === "palette") continue;
		const isRamp = Array.isArray(def);
		const isHex = typeof def === "string" && def.startsWith("#");
		if (!isRamp && !isHex) continue;
		if (key in options) continue;
		if (isRamp) {
			const filled = [];
			for (let i = 0; i < def.length; i++) filled.push(ramp[Math.round((i * (ramp.length - 1)) / Math.max(1, def.length - 1))]);
			options[key] = filled;
		} else {
			options[key] = ramp[0];
		}
	}

	// Pass 1: coverage curve of the source animation.
	const coverage = [];
	const stats = [];
	renderSource(fx, options, (i, rgba, w, h) => {
		const st = frameStats(rgba, w, h);
		coverage.push(st.count);
		stats.push(st);
	});

	// The flash is the steepest coverage rise before the animation peaks.
	let peak = 0;
	for (let i = 1; i < coverage.length; i++) if (coverage[i] > coverage[peak]) peak = i;
	let flash = 0;
	let bestJump = -Infinity;
	for (let i = 1; i <= peak; i++) {
		const jump = coverage[i] - coverage[i - 1];
		if (jump > bestJump) {
			bestJump = jump;
			flash = i;
		}
	}
	const flashT = flash / SOURCE_FPS;

	// Window: the flash lands on the recipe's declared impact frame.
	const span = recipe.frames / recipe.fps;
	let winStart;
	let winEnd;
	if (cfg.window) {
		winStart = cfg.window[0];
		winEnd = cfg.window[1];
	} else {
		winStart = Math.max(0, flashT - recipe.impact_frame / recipe.fps);
		winEnd = winStart + span;
		const dur = fx.meta.duration;
		if (winEnd > dur) {
			winEnd = dur;
			winStart = Math.max(0, winEnd - span);
		}
	}

	// Crop window: centred on the effect focus, square, clamped to the source canvas.
	const [cw, ch] = recipe.canvas;
	const size = Math.min(cfg.crop, Math.min(fx.meta.size[0], fx.meta.size[1]));
	let cx = cfg.focus[0];
	let cy = cfg.focus[1];
	cx = Math.max(size / 2, Math.min(fx.meta.size[0] - size / 2, cx));
	cy = Math.max(size / 2, Math.min(fx.meta.size[1] - size / 2, cy));
	const crop = { x: Math.round(cx - size / 2), y: Math.round(cy - size / 2), w: size, h: size };

	// Pass 2: resample the window into the recipe's frames.
	const picks = [];
	const winSpan = winEnd - winStart;
	for (let i = 0; i < recipe.frames; i++) {
		const t = winStart + (winSpan * i) / Math.max(1, recipe.frames - 1);
		picks.push(Math.max(0, Math.min(coverage.length - 1, Math.round(t * SOURCE_FPS))));
	}

	const frames = [];
	const wanted = new Set(picks);
	const buf = new Uint8ClampedArray(fx.meta.size[0] * fx.meta.size[1] * 4);
	renderSource(fx, options, (i, rgba, w, h) => {
		if (!wanted.has(i)) return;
		const px = cropToPalette(rgba, w, h, crop, cw, ch);
		frames.push({ index: picks.indexOf(i), px, coverage: 0 });
	});
	frames.sort((a, b) => a.index - b.index);
	for (const f of frames) {
		let c = 0;
		for (let i = 3; i < f.px.length; i += 4) if (f.px[i] > 0) c++;
		f.coverage = c;
	}

	// Impact frame = biggest coverage jump inside the sheet.
	let impact = 0;
	let jump = 0;
	for (let i = 1; i < frames.length; i++) {
		const d = frames[i].coverage - frames[i - 1].coverage;
		if (d > jump) {
			jump = d;
			impact = i;
		}
	}

	// Sheet: horizontal strip.
	const sheetW = cw * frames.length;
	const sheet = new Uint8ClampedArray(sheetW * ch * 4);
	for (let i = 0; i < frames.length; i++) {
		const src = frames[i].px;
		for (let y = 0; y < ch; y++) {
			for (let x = 0; x < cw; x++) {
				const s = (y * cw + x) * 4;
				if (src[s + 3] === 0) continue;
				const d = (y * sheetW + i * cw + x) * 4;
				sheet[d] = src[s];
				sheet[d + 1] = src[s + 1];
				sheet[d + 2] = src[s + 2];
				sheet[d + 3] = src[s + 3];
			}
		}
	}

	// Palette lock check.
	const used = new Map();
	for (let i = 0; i < sheet.length; i += 4) {
		if (sheet[i + 3] === 0) continue;
		const hex = `#${[sheet[i], sheet[i + 1], sheet[i + 2]].map((v) => v.toString(16).padStart(2, "0")).join("")}`;
		used.set(hex, (used.get(hex) ?? 0) + 1);
	}
	const offPalette = [...used.keys()].filter((h) => !PALETTE_HEX.includes(h));

	return {
		name,
		recipe,
		cfg,
		fx,
		options,
		frames,
		sheet,
		sheetW,
		canvas: [cw, ch],
		impact,
		coverage,
		flashT,
		used: [...used.keys()].sort(),
		offPalette,
		quantizedPixels: [...used.values()].reduce((a, b) => a + b, 0),
		window: [winStart, winEnd],
	};
}

// --- main ---------------------------------------------------------------
mkdirSync(SHEETS_DIR, { recursive: true });
mkdirSync(ATLASES_DIR, { recursive: true });
mkdirSync(EVIDENCE_DIR, { recursive: true });

const names = only.length ? only : EFFECT_ORDER;
const results = [];
for (const name of names) {
	const t0 = Date.now();
	const r = await renderEffect(name);
	r.renderSeconds = (Date.now() - t0) / 1000;
	results.push(r);

	writeFileSync(join(SHEETS_DIR, `${name}.png`), encodePNG(r.sheetW, r.canvas[1], r.sheet));

	const atlas = {
		name,
		image: `res://assets/sprites/vfx/${name}.png`,
		sheet: `${name}.png`,
		frame_size: r.canvas,
		fps: r.recipe.fps,
		loop: r.recipe.loop,
		impact_frame: r.impact,
		pivot: r.recipe.pivot,
		frames: r.frames.map((f, i) => ({ index: i, x: i * r.canvas[0], y: 0, w: r.canvas[0], h: r.canvas[1] })),
		palette: PALETTE_HEX,
		recipe: `res://tools/pixel_vfx/recipes/${name}.json`,
		route: "pixelfx",
		tool: { name: "pixelfx", license: "MIT", source_effect: r.cfg.fx },
		seed: r.recipe.seed,
		render_seconds: Number(r.renderSeconds.toFixed(3)),
		palette_lock: r.offPalette.length === 0 ? "pass" : "fail",
		quantized_pixels: r.quantizedPixels,
		colors_used: r.used,
	};
	writeFileSync(join(ATLASES_DIR, `${name}.json`), `${JSON.stringify(atlas, null, 2)}\n`);

	console.log(
		`${name.padEnd(20)} ${r.cfg.fx.padEnd(28)} ${r.frames.length}f @${r.recipe.fps}fps  ` +
			`${r.canvas[0]}x${r.canvas[1]}  impact=${r.impact}  ` +
			`${r.renderSeconds.toFixed(2)}s  palette_lock=${atlas.palette_lock}  ` +
			`colours=${r.used.length}`,
	);
	if (r.offPalette.length) console.error(`  off-palette colours: ${r.offPalette.join(", ")}`);
}

// --- evidence -----------------------------------------------------------
if (results.length === EFFECT_ORDER.length) {
	// Contact sheet: one labelled row per effect, frames at 2x.
	const ZOOM = 2;
	const LABEL_W = 150;
	let sheetW = 0;
	for (const r of results) sheetW = Math.max(sheetW, LABEL_W + r.frames.length * r.canvas[0] * ZOOM + 8);
	const rowH = Math.max(...results.map((r) => r.canvas[1] * ZOOM)) + 14;
	const out = blank(sheetW, results.length * rowH + 10);
	results.forEach((r, row) => {
		const y = 5 + row * rowH;
		drawText(out, sheetW, out.length / 4, r.name, 4, y + 2, INK, 1);
		drawText(out, sheetW, out.length / 4, `${r.frames.length}f ${r.recipe.fps}fps`, 4, y + 9, ACCENT, 1);
		const zoom = upscale(r.sheet, r.sheetW, r.canvas[1], ZOOM);
		blit(out, sheetW, zoom, r.sheetW * ZOOM, r.canvas[1] * ZOOM, LABEL_W, y);
		// mark the impact frame
		const ix = LABEL_W + r.impact * r.canvas[0] * ZOOM;
		for (let yy = y - 1; yy < y + r.canvas[1] * ZOOM + 1; yy++) {
			for (let xx = ix - 1; xx < ix + 1; xx++) {
				const i = (yy * sheetW + xx) * 4;
				if (xx < 0 || yy < 0 || yy >= out.length / 4) continue;
				out[i] = 255;
				out[i + 1] = 235;
				out[i + 2] = 59;
				out[i + 3] = 255;
			}
		}
	});
	writeFileSync(join(EVIDENCE_DIR, "contact-all.png"), encodePNG(sheetW, results.length * rowH + 10, out));

	for (const r of results) {
		// One contact strip per effect, labelled.
		const w = 150 + r.frames.length * r.canvas[0] * ZOOM + 8;
		const h = r.canvas[1] * ZOOM + 10;
		const strip = blank(w, h);
		drawText(strip, w, h, r.name, 4, 2, INK, 1);
		const zoom = upscale(r.sheet, r.sheetW, r.canvas[1], ZOOM);
		blit(strip, w, zoom, r.sheetW * ZOOM, r.canvas[1] * ZOOM, 150, 5);
		writeFileSync(join(EVIDENCE_DIR, `contact-${r.name}.png`), encodePNG(w, h, strip));

		// Game-scale still: the impact frame at 1:1 next to a 32x32 player sprite.
		const stillW = 96;
		const stillH = 64;
		const still = blank(stillW, stillH, [18, 16, 24, 255]);
		const px = r.frames[r.impact].px;
		blit(still, stillW, px, r.canvas[0], r.canvas[1], Math.floor((stillW - r.canvas[0]) / 2), Math.floor((stillH - r.canvas[1]) / 2));
		writeFileSync(join(EVIDENCE_DIR, `gamescale-${r.name}.png`), encodePNG(stillW, stillH, still));
	}
	console.log(`evidence written to ${EVIDENCE_DIR}`);
}

// --- terminal preview ---------------------------------------------------
if (argv.includes("--coverage")) {
	for (const r of results) {
		console.log(`\n=== ${r.name} (${r.cfg.fx}) dur=${r.fx.meta.duration} flashT=${r.flashT.toFixed(3)} ===`);
		for (let i = 0; i < r.coverage.length; i += 6) {
			console.log(`  t=${(i / SOURCE_FPS).toFixed(2)}s cov=${r.coverage[i]}`);
		}
	}
}

if (ascii) {
	const glyphs = " .:-=+*#%@";
	const preview = argv.includes("--preview");
	for (const r of results) {
		console.log(`\n=== ${r.name} (${r.cfg.fx}) frames=${r.frames.length} impact=${r.impact} ===`);
		const shown = preview
			? [...new Set([0, r.impact, r.frames.length - 1])].map((i) => r.frames[i])
			: r.frames;
		for (const f of shown) {
			console.log(`-- frame ${f.index} (coverage ${f.coverage})`);
			for (let y = 0; y < r.canvas[1]; y++) {
				let line = "";
				for (let x = 0; x < r.canvas[0]; x++) {
					const i = (y * r.canvas[0] + x) * 4;
					const hex = `#${[f.px[i], f.px[i + 1], f.px[i + 2]].map((v) => v.toString(16).padStart(2, "0")).join("")}`;
					const idx = PALETTE_HEX.indexOf(hex);
					const lum = idx >= 0 ? 1 - idx / PALETTE_HEX.length : 0;
					line += f.px[i + 3] === 0 ? " " : glyphs[Math.min(glyphs.length - 1, Math.max(1, Math.round(lum * glyphs.length)))];
				}
				console.log(line);
			}
		}
	}
}
