extends GutTest

## Issue #1897 (Phase 1, pixelfx route) — headless load + playback tests for
## the eight Phase-1 pixel VFX SpriteFrames.
##
## The SpriteFrames under test are sliced from the pixelfx sprite sheets
## (assets/sprites/vfx/<effect>.png) using the frame rects, fps and loop flag
## recorded in the atlas JSONs (tools/pixel_vfx/atlases/<effect>.json).
##
## These tests assert the contract the Phase-0 Godot check used:
##   * every SpriteFrames resource loads and has its animation;
##   * frame count, fps and loop flag match the atlas JSON exactly;
##   * every frame texture is a non-null AtlasTexture whose region is
##     non-zero and lies inside the sheet;
##   * the animation actually plays (and finishes) on an AnimatedSprite2D;
##   * the additive effect script (scenes/vfx/pixel_vfx_effect.gd) plays the
##     animation once and frees itself.
##
## Headless-safe: no rendering assumptions, only resource and playback state.

const EFFECTS := [
	"arrow_hit_spark",
	"explosion",
	"poison_nova",
	"frost_nova",
	"ember_burst",
	"heal_sparkle",
	"shield_block_spark",
	"level_up_burst",
]
const ANIMATION := "default"

var _stage: Node2D
var _previous_scene: Node


func before_each() -> void:
	_stage = Node2D.new()
	_stage.name = "PixelVfxStage"
	get_tree().root.add_child(_stage)
	_previous_scene = get_tree().current_scene
	get_tree().current_scene = _stage


func after_each() -> void:
	get_tree().current_scene = _previous_scene
	if is_instance_valid(_stage):
		_stage.queue_free()


# --- Helpers ---


func _frames_path(effect: String) -> String:
	return "res://assets/sprite_frames/pixel_vfx_%s_frames.tres" % effect


func _atlas_path(effect: String) -> String:
	return "res://tools/pixel_vfx/atlases/%s.json" % effect


# The atlas JSON is read straight from disk (FileAccess) so the test does not
# depend on the JSON importer being present in an exported build.
func _read_atlas(effect: String) -> Dictionary:
	var file := FileAccess.open(_atlas_path(effect), FileAccess.READ)
	if file == null:
		fail_test("cannot open atlas JSON for '%s'" % effect)
		return {}
	var parsed: Variant = JSON.parse_string(file.get_as_text())
	file.close()
	if not (parsed is Dictionary):
		fail_test("atlas JSON for '%s' is not an object" % effect)
		return {}
	return parsed


func _load_frames(effect: String) -> SpriteFrames:
	var frames: SpriteFrames = load(_frames_path(effect))
	if frames == null:
		fail_test("SpriteFrames for '%s' failed to load" % effect)
	return frames


# --- Tests ---


func test_all_sprite_frames_load_with_animation() -> void:
	for effect in EFFECTS:
		var frames := _load_frames(effect)
		if frames == null:
			continue
		assert_not_null(frames, "%s SpriteFrames must load" % effect)
		assert_true(
			frames.has_animation(ANIMATION),
			"%s SpriteFrames must have the '%s' animation" % [effect, ANIMATION]
		)


func test_frame_count_and_fps_match_atlas_json() -> void:
	for effect in EFFECTS:
		var atlas := _read_atlas(effect)
		if atlas.is_empty():
			continue
		var frames := _load_frames(effect)
		if frames == null:
			continue
		var expected_count: int = int(atlas["frames"].size())
		var expected_fps: int = int(atlas["fps"])
		assert_eq(
			frames.get_frame_count(ANIMATION),
			expected_count,
			"%s must have %d frames (atlas JSON)" % [effect, expected_count]
		)
		assert_eq(
			int(round(frames.get_animation_speed(ANIMATION))),
			expected_fps,
			"%s must play at %d fps (atlas JSON)" % [effect, expected_fps]
		)
		assert_false(
			frames.get_animation_loop(ANIMATION),
			"%s animation must not loop (atlas JSON loop=false)" % effect
		)


func test_every_frame_is_an_atlas_texture_inside_the_sheet() -> void:
	for effect in EFFECTS:
		var atlas := _read_atlas(effect)
		if atlas.is_empty():
			continue
		var frames := _load_frames(effect)
		if frames == null:
			continue
		var sheet_size := Vector2.ZERO
		var atlas_regions: Array = atlas["frames"]
		for index in range(frames.get_frame_count(ANIMATION)):
			var texture: Texture2D = frames.get_frame_texture(ANIMATION, index)
			assert_not_null(texture, "%s frame %d must have a texture" % [effect, index])
			if texture == null:
				continue
			assert_true(
				texture is AtlasTexture,
				"%s frame %d must be an AtlasTexture" % [effect, index]
			)
			if not (texture is AtlasTexture):
				continue
			var region: Rect2 = (texture as AtlasTexture).region
			assert_gt(
				region.size.x,
				0.0,
				"%s frame %d region must have non-zero width" % [effect, index]
			)
			assert_gt(
				region.size.y,
				0.0,
				"%s frame %d region must have non-zero height" % [effect, index]
			)
			var sheet: Texture2D = (texture as AtlasTexture).atlas
			assert_not_null(sheet, "%s frame %d must reference a sheet" % [effect, index])
			if sheet == null:
				continue
			if sheet_size == Vector2.ZERO:
				sheet_size = sheet.get_size()
			assert_true(
				region.position.x >= 0.0 and region.position.y >= 0.0,
				"%s frame %d region must start inside the sheet" % [effect, index]
			)
			assert_true(
				region.end.x <= sheet_size.x and region.end.y <= sheet_size.y,
				"%s frame %d region must end inside the sheet" % [effect, index]
			)
			# The region must match the atlas JSON rect for this frame.
			if index < atlas_regions.size():
				var rect: Dictionary = atlas_regions[index]
				assert_eq(
					region,
					Rect2(
						float(rect["x"]),
						float(rect["y"]),
						float(rect["w"]),
						float(rect["h"])
					),
					"%s frame %d region must match the atlas JSON rect" % [effect, index]
				)


func test_animation_plays_on_animated_sprite() -> void:
	for effect in EFFECTS:
		var frames := _load_frames(effect)
		if frames == null:
			continue
		var sprite := AnimatedSprite2D.new()
		sprite.sprite_frames = frames
		_stage.add_child(sprite)
		sprite.play(ANIMATION)
		assert_true(sprite.is_playing(), "%s animation must be playing" % effect)
		assert_eq(
			sprite.animation,
			ANIMATION,
			"%s AnimatedSprite2D must play the '%s' animation" % [effect, ANIMATION]
		)
		sprite.queue_free()


func test_animation_finishes_when_played() -> void:
	for effect in EFFECTS:
		var frames := _load_frames(effect)
		if frames == null:
			continue
		var sprite := AnimatedSprite2D.new()
		sprite.sprite_frames = frames
		# Speed the playback up so the headless run stays fast; the frame
		# sequence is identical, only the wall-clock time changes.
		sprite.speed_scale = 20.0
		_stage.add_child(sprite)
		var finished := [false]
		sprite.animation_finished.connect(func() -> void: finished[0] = true)
		sprite.play(ANIMATION)
		var guard := 0
		while not finished[0] and guard < 240:
			await get_tree().process_frame
			guard += 1
		assert_true(finished[0], "%s animation must finish and emit animation_finished" % effect)
		sprite.queue_free()


func test_pixel_vfx_effect_script_plays_once_and_frees_itself() -> void:
	for effect in EFFECTS:
		var frames := _load_frames(effect)
		if frames == null:
			continue
		var script: Script = load("res://scenes/vfx/pixel_vfx_effect.gd")
		assert_not_null(script, "pixel_vfx_effect.gd must load")
		if script == null:
			return
		var effect_node: AnimatedSprite2D = script.new()
		effect_node.sprite_frames = frames
		effect_node.speed_scale = 20.0
		_stage.add_child(effect_node)
		var guard := 0
		while is_instance_valid(effect_node) and guard < 240:
			await get_tree().process_frame
			guard += 1
		assert_false(
			is_instance_valid(effect_node),
			"%s pixel VFX effect must free itself after its animation" % effect
		)


# --- Wiring (additive VFX seam) ---


func test_play_hit_effect_spawns_arrow_hit_spark_pixel_vfx() -> void:
	var vfx := get_node_or_null("/root/VFXManager")
	if vfx == null:
		fail_test("VFXManager autoload not registered")
		return
	vfx.call("play_hit_effect", Vector2(64.0, 32.0))
	assert_true(
		_stage.has_node("PixelVFX_arrow_hit_spark"),
		"play_hit_effect must spawn the arrow_hit_spark pixel VFX"
	)


func test_play_death_effect_spawns_explosion_pixel_vfx() -> void:
	var vfx := get_node_or_null("/root/VFXManager")
	if vfx == null:
		fail_test("VFXManager autoload not registered")
		return
	vfx.call("play_death_effect", Vector2(64.0, 32.0))
	assert_true(
		_stage.has_node("PixelVFX_explosion"),
		"play_death_effect must spawn the explosion pixel VFX"
	)
