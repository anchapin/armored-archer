extends AnimatedSprite2D

## Pixel VFX sprite effect (issue #1897, Phase 1 — pixelfx route).
##
## Plays a named SpriteFrames animation once and frees itself when the
## animation finishes. The SpriteFrames are sliced from the pixelfx sprite
## sheets (assets/sprite_frames/pixel_vfx_<effect>_frames.tres) with one
## AtlasTexture per frame.
##
## This is an ADDITIVE layer: it is spawned on top of the existing pooled
## GPUParticles2D combat VFX and changes no particle behaviour.

## Name of the SpriteFrames animation to play.
@export var animation_name: StringName = &"default"

var _finished: bool = false


func _ready() -> void:
	if sprite_frames == null:
		push_warning("PixelVFXEffect: no SpriteFrames assigned; effect skipped")
		queue_free()
		return
	if not sprite_frames.has_animation(animation_name):
		push_warning(
			"PixelVFXEffect: SpriteFrames has no animation '%s'; effect skipped" % animation_name
		)
		queue_free()
		return
	animation_finished.connect(_on_animation_finished)
	play(animation_name)


func _on_animation_finished() -> void:
	if _finished:
		return
	_finished = true
	queue_free()
