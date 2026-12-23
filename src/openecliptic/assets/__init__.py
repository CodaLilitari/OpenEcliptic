"""Graphics & audio modernization pipeline converting legacy assets to Intersect Engine format."""

from __future__ import annotations

from pathlib import Path

from openecliptic.assets.audio import (
    AudioToolchain,
    convert_all_audio,
    convert_midi_file,
    convert_music_file,
    convert_sound_file,
    detect_audio_tools,
    is_ogg_vorbis,
    is_pcm_wav,
    resolve_music_dir,
    resolve_sound_dir,
)
from openecliptic.assets.graphics import (
    DEFAULT_MAX_TILESET_HEIGHT,
    apply_color_key,
    convert_all_graphics,
    convert_animations,
    convert_items,
    convert_paperdolls,
    convert_spell_icons,
    convert_sprites,
    convert_tileset_image,
    convert_tilesets,
    expand_3x4_to_rmxp_4x4,
    infer_animation_grid,
    is_fully_transparent,
    load_and_key_image,
    normalize_per_file_sprite,
    parse_rgb_color,
    repack_12frame_row_to_rmxp_4x4,
    resolve_graphics_dir,
    slice_item_mega_sheet,
    slice_mega_sprite_sheet,
)
from openecliptic.ir import AssetManifest, EngineProfile, TransparencyMode
from openecliptic.progress import Progress, silent


def _resolve_color_key_args(
    transparency_mode: TransparencyMode | str | None,
    explicit_rgb: tuple[int, int, int] | str | None,
    color_key: str | tuple[int, int, int] | None,
) -> tuple[TransparencyMode | None, tuple[int, int, int] | None]:
    """Normalize color_key / transparency_mode / explicit_rgb convenience arguments."""
    if color_key is not None:
        if isinstance(color_key, str):
            low = color_key.strip().lower()
            try:
                return TransparencyMode(low), (
                    parse_rgb_color(explicit_rgb) if explicit_rgb is not None else None
                )
            except ValueError:
                return TransparencyMode.EXPLICIT_RGB, parse_rgb_color(color_key)
        return TransparencyMode.EXPLICIT_RGB, parse_rgb_color(color_key)

    mode: TransparencyMode | None = None
    if transparency_mode is not None:
        mode = (
            transparency_mode
            if isinstance(transparency_mode, TransparencyMode)
            else TransparencyMode(transparency_mode.strip().lower())
        )
    rgb = parse_rgb_color(explicit_rgb) if explicit_rgb is not None else None
    return mode, rgb


def convert_assets(
    profile: EngineProfile,
    out_resources_dir: Path,
    *,
    max_tileset_height: int = DEFAULT_MAX_TILESET_HEIGHT,
    transparency_mode: TransparencyMode | str | None = None,
    explicit_rgb: tuple[int, int, int] | str | None = None,
    color_key: str | tuple[int, int, int] | None = None,
    skip_audio: bool = False,
    max_assets: int | None = None,
    soundfont: Path | None = None,
    keep_midi: bool = False,
    progress: Progress = silent,
) -> AssetManifest:
    """Convert all graphics (and optionally audio) for a legacy project into Intersect layout.

    Args:
        profile: Detected legacy ``EngineProfile``.
        out_resources_dir: Destination ``resources/`` directory (e.g. ``Client/resources``).
        max_tileset_height: Maximum PNG height for tilesets (default ``2048``, aligned to ``tile_height``).
        transparency_mode: Optional override of ``profile.transparency_mode``.
        explicit_rgb: Explicit ``(r, g, b)`` or ``"#RRGGBB"`` color-key when using ``EXPLICIT_RGB``.
        color_key: Convenience CLI arg accepting either a mode name or RGB/hex color.
        skip_audio: If True, skip music/sound conversion (graphics only).
        max_assets: Optional per-category cap for fast smoke tests; ``None`` converts losslessly.
        soundfont: Optional path to a `.sf2` soundfont for MIDI synthesis.
        keep_midi: Leave MIDI music for later, because converting it can take minutes.
        progress: Told how far the pictures, sounds and music are.

    Returns:
        Populated ``AssetManifest`` with tileset remap metadata, sprite/item/paperdoll/animation
        filenames, animation grids, audio maps, unconverted MIDI list, and structured warnings.
    """
    out_resources_dir = Path(out_resources_dir)
    out_resources_dir.mkdir(parents=True, exist_ok=True)
    manifest = AssetManifest(has_audio=not skip_audio)

    mode, rgb = _resolve_color_key_args(transparency_mode, explicit_rgb, color_key)

    convert_all_graphics(
        profile,
        out_resources_dir,
        manifest,
        max_tileset_height=max_tileset_height,
        transparency_mode=mode,
        explicit_rgb=rgb,
        max_assets=max_assets,
        progress=progress,
    )

    if not skip_audio:
        convert_all_audio(
            profile,
            out_resources_dir,
            manifest,
            max_assets=max_assets,
            soundfont=soundfont,
            keep_midi=keep_midi,
            progress=progress,
        )

    return manifest


__all__ = [
    "AudioToolchain",
    "DEFAULT_MAX_TILESET_HEIGHT",
    "apply_color_key",
    "convert_all_audio",
    "convert_all_graphics",
    "convert_animations",
    "convert_assets",
    "convert_items",
    "convert_midi_file",
    "convert_music_file",
    "convert_paperdolls",
    "convert_sound_file",
    "convert_spell_icons",
    "convert_sprites",
    "convert_tileset_image",
    "convert_tilesets",
    "detect_audio_tools",
    "expand_3x4_to_rmxp_4x4",
    "infer_animation_grid",
    "is_fully_transparent",
    "is_ogg_vorbis",
    "is_pcm_wav",
    "load_and_key_image",
    "normalize_per_file_sprite",
    "parse_rgb_color",
    "repack_12frame_row_to_rmxp_4x4",
    "resolve_graphics_dir",
    "resolve_music_dir",
    "resolve_sound_dir",
    "slice_item_mega_sheet",
    "slice_mega_sprite_sheet",
]
