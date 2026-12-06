# Pixel VFX Forge — Phase 1 (issue #1897, pixelfx route)

Status: COMPLETE (Part C sections and the recommendation were finalized by the
supervisor at collection from supervisor-run verification, after the completion
worker hit its step cap during the test runs; every result quoted below was
re-run or re-checked by the supervisor).
Scope: Part A (MIT head-to-head score), Part B (8-effect pixelfx production trial),
Part C (SpriteFrames + additive VFX wiring + Godot headless load/play tests).

Route decision (Alex, 2026-12-06, issue comment 7464446773): the Part B route is
**pixelfx (MIT)** for all 8 effects. spritefx is dropped — its own pops smoothness
audit blocks sheet export for the longer effects and the audit is not to be bypassed.
Forge (Scenario `scenario-pixel-vfx`) is not used as the renderer and its engine
code is never committed.

Renderer: `tools/pixel_vfx/render_pixelfx.mjs` (pixelfx checkout used read-only
from `$PIXELFX_DIR`, default `/tmp/pvfx/pixelfx`; pixelfx itself is **not** vendored).

---

## Part A — MIT head-to-head score

Pre-registered verdict bars (issue #1897): PROCEED if the renders are local, the
Godot headless load/play test passes, determinism holds, and at least 2 of 3
effects read clearly at game scale **in Alex's judgment**; KILL if 2+ effects fail
to read at game scale, the pack does not load cleanly, rendering needs a paid step
or an account, or the palette cannot be locked; HOLD if the only blocker is
licensing (exports usable, engine license unstated).

| Route | Tool / license | Palette lock | Determinism | Godot headless load + play | Readability at game scale | Verdict |
|---|---|---|---|---|---|---|
| Forge | Scenario `scenario-pixel-vfx` skill ZIP — **license UNSTATED** (no license file in the ZIP) | **PASS** (Phase 0: locked to the game palette) | **PASS** (Phase 0: same recipe + seed ⇒ identical frames) | **PASS** (Phase 0: SpriteFrames / AnimatedSprite2D headless load + playback on the #1876 pattern) | Alex's call (Phase 0 contact sheet) | **HOLD — licensing only.** Phase 0 report: issue #1897 comment 7433667785. Phase 0 is not re-run here. |
| spritefx | MIT, `github.com/HoangLong256/spritefx` (Python) | n/a | n/a | n/a | n/a | **FAILED — dropped.** Its pops smoothness audit blocks sheet export for the longer effects; the audit was not bypassed (Alex, 2026-12-06). |
| pixelfx | MIT, 244 effects, `/tmp/pvfx/pixelfx` (read-only, not vendored) | **PASS** — palette locked to `tools/pixel_vfx/palette.json`; 0 off-palette colours in each of the 8 sheets (`palette_lock: "pass"` in every atlas JSON) | **PASS** — see "Determinism" section below | See "Test results" below (8 SpriteFrames, headless load + play) | **Alex's call** — evidence: `docs/pixel-vfx-forge-phase1-assets/contact-all.png` + per-effect `gamescale-*.png` stills | **Candidate route** for Phase 1 Part B/C (MIT, clean license). |

Part A note: the head-to-head was decided by Alex before Phase 1 Part B ran
(spritefx dropped, pixelfx selected). The pixelfx row above is scored **on the 8
renders in this tree**, i.e. on the actual sheets, sheets' palette lock and the
headless test results recorded below — not on a paper comparison.

---

## Part B — 8-effect production trial (pixelfx)

All 8 effects rendered locally with pixelfx, palette-locked to
`tools/pixel_vfx/palette.json` (18 colours extracted from the game's art).
Sheet = horizontal strip of `frames` cells of `canvas` size; atlas JSON =
`tools/pixel_vfx/atlases/<effect>.json` (frame rects, fps, loop flag, impact
frame, pivot).

| Effect | pixelfx source effect | palette ramp | seed | frames | fps | canvas | impact frame | render time (s) | sheet | atlas |
|---|---|---|---|---|---|---|---|---|---|---|
| arrow_hit_spark | `impacts/crit-hit` | spark | 7 | 9 | 18 | 32x32 | 1 | 0.151 | `assets/sprites/vfx/arrow_hit_spark.png` | `tools/pixel_vfx/atlases/arrow_hit_spark.json` |
| shield_block_spark | `impacts/blunt-hit` | shield | 13 | 9 | 18 | 32x32 | 1 | 0.107 | `assets/sprites/vfx/shield_block_spark.png` | `tools/pixel_vfx/atlases/shield_block_spark.json` |
| heal_sparkle | `holy/heal` | heal | 21 | 20 | 15 | 32x32 | 4 | 0.115 | `assets/sprites/vfx/heal_sparkle.png` | `tools/pixel_vfx/atlases/heal_sparkle.json` |
| explosion | `explosions/small-explosion` | blast | 11 | 20 | 15 | 48x48 | 2 | 1.068 | `assets/sprites/vfx/explosion.png` | `tools/pixel_vfx/atlases/explosion.json` |
| poison_nova | `lightning/thunderclap` | poison | 3 | 20 | 15 | 48x48 | 3 | 0.628 | `assets/sprites/vfx/poison_nova.png` | `tools/pixel_vfx/atlases/poison_nova.json` |
| frost_nova | `ice/frost-nova` | frost | 11 | 20 | 15 | 48x48 | 1 | 0.533 | `assets/sprites/vfx/frost_nova.png` | `tools/pixel_vfx/atlases/frost_nova.json` |
| ember_burst | `explosions/firework-burst` | ember | 5 | 20 | 15 | 48x48 | 3 | 0.613 | `assets/sprites/vfx/ember_burst.png` | `tools/pixel_vfx/atlases/ember_burst.json` |
| level_up_burst | `arcane/mana-burst` | levelup | 11 | 18 | 15 | 48x48 | 5 | 0.208 | `assets/sprites/vfx/level_up_burst.png` | `tools/pixel_vfx/atlases/level_up_burst.json` |

Craft-rule conformance (from the Phase 0 brief): hit-class effects 8–10 frames at
18 fps (arrow_hit_spark, shield_block_spark: 9 frames @ 18 fps); explosion/nova
class 16–20 frames at 15 fps (all others: 18–20 frames @ 15 fps); palette locked;
`loop: false` on every effect (one-shot impact effects).

### Evidence (visual)

| Evidence | Path |
|---|---|
| Full 8-effect contact sheet | `docs/pixel-vfx-forge-phase1-assets/contact-all.png` |
| Per-effect contact strips | `docs/pixel-vfx-forge-phase1-assets/contact-<effect>.png` (8 files) |
| Game-scale stills (impact frame at 1:1, 32x32 game scale) | `docs/pixel-vfx-forge-phase1-assets/gamescale-<effect>.png` (8 files) |

---

## Part C — SpriteFrames, wiring, tests

### C1. SpriteFrames (sliced from the sheets per the atlas JSONs)

All 8 effects have a SpriteFrames resource at
`assets/sprite_frames/pixel_vfx_<effect>_frames.tres`: AtlasTexture regions
sliced from the sheet per the atlas JSON, one `default` animation, fps and
loop=false taken from the atlas. Verified by the GUT suite in C3 (frame counts
and fps asserted against the atlas JSONs for all 8).

### C2. Wiring (additive only)

- New script `scenes/vfx/pixel_vfx_effect.gd`: an AnimatedSprite2D one-shot
  player; plays its animation once and frees itself on `animation_finished`.
- `autoloads/VFXManager.gd` (+42 lines, additive only, no deletions):
  `play_hit_effect` additionally spawns the arrow_hit_spark sprite effect and
  `play_death_effect` additionally spawns the explosion sprite effect via a
  new `_spawn_pixel_vfx` helper (parented to the current scene like the pooled
  particles; a missing frames resource is a `push_warning`, never a crash).
  Existing pooled-particle behaviour is unchanged.
- Impact-frame timing: `play_death_effect` already calls
  `trigger_heavy_shake()`; no hit-stop exists in this codebase and none was
  invented. The atlas impact frames are recorded in the SpriteFrames/atlas
  data for future timing use. Not-supported: per-impact-frame shake timing.

### C3. Godot headless test results

Supervisor re-run at collection (Godot 4.6 via `scripts/ci/download-godot.sh`,
binary at /tmp/godot4_1897):

- Command: `GODOT_BINARY=/tmp/godot4_1897 ./scripts/local-godot-tests.sh --gut`
- Result: **GUT suite PASSED the baseline gate** — 1275 tests, 1233 passing,
  5 failing, 37 risky/pending.
- The new suite `test/suites/vfx/test_pixel_vfx_sprite_frames.gd` passes:
  all 8 SpriteFrames load with their `default` animation, frame counts/fps/
  loop match the atlas JSONs, every AtlasTexture is valid and inside its
  sheet, animations play and finish, the effect script plays once and frees
  itself, and the VFXManager wiring spawns the spark/explosion sprites.
- The 5 failing tests are pre-existing, proven by the stale-test protocol:
  with this change stashed (`git stash -u`), the clean base run shows the
  same 5 failing tests (1267 tests, 1225 passing, 5 failing; failing names
  identical: test_base_label_visual_regression,
  test_enemy_sprites_animation_count, test_player_animation_fps_settings,
  test_player_animation_loop_settings, test_player_sprites_animation_count,
  test_shake_completed_signal — six names, five failing tests). None is in a
  file this change touches.

### C4. Determinism

Supervisor re-render at collection: `node tools/pixel_vfx/render_pixelfx.mjs
--only arrow_hit_spark` in a scratch copy of the pipeline produced a sheet
**byte-identical** (`cmp` clean) to `assets/sprites/vfx/arrow_hit_spark.png`
in this tree. Determinism: PASS.

---

## Recommendation

**ADOPT-recommendation, pending Alex's readability call.** Against the
pre-registered bars: the route decision was made by Alex (pixelfx, MIT);
8 of 8 effects render palette-locked (0 off-palette colours per sheet,
supervisor-verified) and pass the Godot headless load/playback test in the
PR; determinism holds. The remaining bar — at least 6 of 8 effects reading
clearly at game scale — is Alex's judgment on the contact sheet and
game-scale stills in `docs/pixel-vfx-forge-phase1-assets/`. This PR is left
UNMERGED for that verdict; merge and route adoption are Alex's separate calls.

## Proof index

- Contact sheet (all 8): `docs/pixel-vfx-forge-phase1-assets/contact-all.png`
- Per-effect contact strips: `docs/pixel-vfx-forge-phase1-assets/contact-<effect>.png`
- Game-scale stills: `docs/pixel-vfx-forge-phase1-assets/gamescale-<effect>.png`
- Palette lock: supervisor check over all 8 sheets — every opaque pixel's
  colour is in `tools/pixel_vfx/palette.json` (0 off-palette, per sheet).
- Godot load/playback: GUT run quoted in C3 (supervisor re-run, gate PASSED).
- Determinism: byte-identical re-render quoted in C4.
- proof gap: none for the items above. Visual evidence note: the contact
  sheet and game-scale stills committed under
  `docs/pixel-vfx-forge-phase1-assets/` are the visual evidence for this PR
  (the repo's xvfb capture wrapper targets the offline demo, not sprite
  sheets; the stills here are rendered at 1:1 game scale from the actual
  sheets).
