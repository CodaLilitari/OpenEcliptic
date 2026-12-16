"""Graphics modernization pipeline: legacy VB6 BMP/PNG assets -> Intersect Engine RGBA PNGs."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable

from PIL import Image, ImageChops

from openecliptic.ir import (
    AssetManifest,
    EngineFamily,
    EngineProfile,
    EngineVariant,
    SpriteLayout,
    TransparencyMode,
)

IMAGE_EXTENSIONS: tuple[str, ...] = (".png", ".bmp", ".gif", ".jpg", ".jpeg", ".tga")
DEFAULT_MAX_TILESET_HEIGHT = 2048
DEFAULT_MAX_TILESET_WIDTH = 2048

# Intersect RMXP 4-row order (verified in Intersect Entity.PickSpriteRow):
#   Row 0 = Down, Row 1 = Left, Row 2 = Right, Row 3 = Up
# Family A/B 12-frame horizontal strip order:
#   Dir 0 (cols 0..2) = Up
#   Dir 1 (cols 3..5) = Down
#   Dir 2 (cols 6..8) = Left
#   Dir 3 (cols 9..11) = Right
# Mapping from Intersect row -> legacy direction index:
_MEGA_STRIP_ROW_TO_LEGACY_DIR: tuple[int, int, int, int] = (1, 2, 3, 0)


# ---------------------------------------------------------------------------
# Color-key & transparency utilities
# ---------------------------------------------------------------------------


def parse_rgb_color(color: str | tuple[int, int, int]) -> tuple[int, int, int]:
    """Parse an RGB tuple or '#RRGGBB' / 'RRGGBB' / 'R,G,B' string."""
    if isinstance(color, tuple) and len(color) == 3:
        return (int(color[0]), int(color[1]), int(color[2]))
    s = str(color).strip()
    if "," in s:
        parts = [int(p.strip()) for p in s.split(",")]
        if len(parts) == 3:
            return (parts[0], parts[1], parts[2])
    if s.startswith("#"):
        s = s[1:]
    if len(s) == 6:
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    raise ValueError(f"Unsupported RGB color specification: {color!r}")


def _has_native_alpha(img: Image.Image) -> bool:
    """Return True if an image carries a native alpha channel or palette transparency."""
    if img.mode in ("RGBA", "LA", "PA"):
        return True
    if "transparency" in img.info:
        return True
    return False


def apply_color_key(
    img: Image.Image,
    key_rgb: tuple[int, int, int],
    tolerance: int = 0,
) -> Image.Image:
    """Convert pixels matching `key_rgb` (within `tolerance`) to alpha=0 in RGBA."""
    rgb = img.convert("RGB")
    bg = Image.new("RGB", rgb.size, key_rgb)
    diff = ImageChops.difference(rgb, bg)
    r, g, b = diff.split()
    max_diff = ImageChops.lighter(ImageChops.lighter(r, g), b)
    tol = max(0, min(255, int(tolerance)))
    lut = [0 if i <= tol else 255 for i in range(256)]
    alpha = max_diff.point(lut)
    rgba = rgb.convert("RGBA")
    rgba.putalpha(alpha)
    return rgba


def load_and_key_image(
    path: Path,
    transparency_mode: TransparencyMode | str = TransparencyMode.AUTO_TOP_LEFT,
    explicit_rgb: tuple[int, int, int] | str | None = None,
    tolerance: int = 0,
    key_opaque_non_bmp: bool = False,
) -> Image.Image:
    """Load an image file and normalize it to RGBA with the requested transparency rule.

    Behavior by mode:
      - ``AUTO_TOP_LEFT``:
          * PNG (or images with native alpha/tRNS): convert to RGBA preserving native alpha.
          * BMP (or GIF/non-alpha if ``key_opaque_non_bmp=True``): sample pixel ``(0, 0)``
            as transparent color-key (matching DirectDraw7 ``DDCKEY_SRCBLT``).
      - ``BLACK``: key ``#000000`` on BMPs (and non-alpha images if ``key_opaque_non_bmp``).
      - ``MAGENTA``: key ``#FF00FF`` (Crystalshire DE DX8 ``.bmp``).
      - ``ALPHA``: always preserve native alpha only; convert to RGBA without color-keying.
      - ``EXPLICIT_RGB``: key ``explicit_rgb`` to alpha=0.
    """
    if isinstance(transparency_mode, str):
        transparency_mode = TransparencyMode(transparency_mode.lower())

    ext = path.suffix.lower()
    with Image.open(path) as raw:
        raw.load()
        img = raw.copy()

    if transparency_mode == TransparencyMode.ALPHA:
        return img.convert("RGBA")

    if transparency_mode == TransparencyMode.EXPLICIT_RGB:
        if explicit_rgb is None:
            raise ValueError("explicit_rgb must be provided when transparency_mode is EXPLICIT_RGB")
        return apply_color_key(img, parse_rgb_color(explicit_rgb), tolerance=tolerance)

    # Native PNG / alpha-bearing images stay native-alpha in AUTO_TOP_LEFT, BLACK, and MAGENTA
    # unless it's explicitly a BMP (some 32-bit BMPs store garbage/255 alpha and still rely on color-key!).
    if ext == ".png" and transparency_mode in (
        TransparencyMode.AUTO_TOP_LEFT,
        TransparencyMode.BLACK,
        TransparencyMode.MAGENTA,
    ):
        rgba = img.convert("RGBA")
        # Special case: if Crystalshire DE MAGENTA mode is requested on an opaque PNG with
        # literal #FF00FF pixels and no existing transparency, still preserve native alpha if present.
        if transparency_mode == TransparencyMode.MAGENTA and not _image_has_any_transparency(rgba):
            tl = rgba.getpixel((0, 0))[:3]
            if tl == (255, 0, 255):
                return apply_color_key(rgba, (255, 0, 255), tolerance=tolerance)
        return rgba

    if ext == ".bmp":
        rgb = img.convert("RGB")
        if transparency_mode == TransparencyMode.BLACK:
            key = (0, 0, 0)
        elif transparency_mode == TransparencyMode.MAGENTA:
            key = (255, 0, 255)
        else:
            key = rgb.getpixel((0, 0))
        return apply_color_key(rgb, key, tolerance=tolerance)

    # GIF / JPG / TGA / other
    if _has_native_alpha(img):
        return img.convert("RGBA")
    if key_opaque_non_bmp:
        rgb = img.convert("RGB")
        if transparency_mode == TransparencyMode.BLACK:
            key = (0, 0, 0)
        elif transparency_mode == TransparencyMode.MAGENTA:
            key = (255, 0, 255)
        else:
            key = rgb.getpixel((0, 0))
        return apply_color_key(rgb, key, tolerance=tolerance)
    return img.convert("RGBA")


def _image_has_any_transparency(rgba: Image.Image) -> bool:
    """Return True if an RGBA image contains at least one pixel with alpha < 255."""
    alpha_extrema = rgba.getchannel("A").getextrema()
    return alpha_extrema[0] < 255


def is_fully_transparent(img: Image.Image) -> bool:
    """Return True if every pixel in an RGBA image has alpha == 0."""
    if img.mode != "RGBA":
        img = img.convert("RGBA")
    return img.getchannel("A").getbbox() is None


# ---------------------------------------------------------------------------
# Case-insensitive discovery helpers
# ---------------------------------------------------------------------------


def find_child_ci(parent: Path | None, *names: str) -> Path | None:
    """Find the first child of `parent` matching any name in `names` case-insensitively."""
    if parent is None or not parent.exists() or not parent.is_dir():
        return None
    wanted = {n.lower(): i for i, n in enumerate(names)}
    best: tuple[int, Path] | None = None
    for entry in parent.iterdir():
        rank = wanted.get(entry.name.lower())
        if rank is not None and (best is None or rank < best[0]):
            best = (rank, entry)
    return best[1] if best is not None else None


def find_path_ci(base: Path | None, *rel_candidates: str) -> Path | None:
    """Resolve a multi-segment relative path case-insensitively under `base`."""
    if base is None or not base.exists():
        return None
    for rel in rel_candidates:
        cur: Path | None = base
        for part in Path(rel).parts:
            cur = find_child_ci(cur, part)
            if cur is None:
                break
        if cur is not None:
            return cur
    return None


def extract_numeric_id(path: Path) -> int | None:
    """Extract numeric ID from filenames like '1.png', 'Tiles0.bmp', 'tiles10.bmp'."""
    stem = path.stem.strip()
    if stem.isdigit():
        return int(stem)
    m = re.search(r"(\d+)$", stem)
    if m:
        return int(m.group(1))
    return None


def _natural_sort_key(path: Path) -> tuple[int, int, str]:
    num = extract_numeric_id(path)
    if num is not None:
        return (0, num, path.name.lower())
    return (1, 0, path.name.lower())


def list_images_ci(
    directory: Path | None,
    exts: Iterable[str] = IMAGE_EXTENSIONS,
) -> list[Path]:
    """List image files in `directory` matching extensions case-insensitively in natural order."""
    if directory is None or not directory.exists() or not directory.is_dir():
        return []
    allowed = {e.lower() for e in exts}
    files = [
        p
        for p in directory.iterdir()
        if p.is_file() and p.suffix.lower() in allowed
    ]
    files.sort(key=_natural_sort_key)
    return files


def resolve_graphics_dir(profile: EngineProfile) -> Path | None:
    """Locate the client graphics root directory for an EngineProfile."""
    if profile.graphics_dir is not None and profile.graphics_dir.exists():
        return profile.graphics_dir
    roots = [r for r in (profile.client_dir, profile.root_dir) if r is not None and r.exists()]
    candidates = (
        "data files/graphics",
        "data files/default/graphics",
        "core files/graphics",
        "gfx",
        "graphics",
        "client/data files/graphics",
        "client/data files/default/graphics",
        "client/core files/graphics",
        "client/gfx",
        "client/graphics",
    )
    for root in roots:
        found = find_path_ci(root, *candidates)
        if found is not None and found.is_dir():
            return found
        # Handle EO 4.x custom ServerDir: data files/<subdir>/graphics
        df = find_path_ci(root, "data files", "client/data files")
        if df is not None and df.is_dir():
            for child in sorted(df.iterdir(), key=lambda p: p.name.lower()):
                if child.is_dir():
                    gfx = find_child_ci(child, "graphics")
                    if gfx is not None and gfx.is_dir():
                        return gfx
    # Mirage Source 3.0.3 keeps Tiles.bmp / Sprites.bmp / Items.bmp directly in client root
    for root in roots:
        if find_child_ci(root, "tiles.bmp", "sprites.bmp", "items.bmp") is not None:
            return root
    return None


# ---------------------------------------------------------------------------
# Tileset conversion & <= 2048px vertical slicing
# ---------------------------------------------------------------------------


def convert_tileset_image(
    src_path: Path,
    sheet_idx: int,
    out_tilesets_dir: Path,
    manifest: AssetManifest,
    *,
    tile_width: int = 32,
    tile_height: int = 32,
    max_tileset_height: int = DEFAULT_MAX_TILESET_HEIGHT,
    max_tileset_width: int = DEFAULT_MAX_TILESET_WIDTH,
    transparency_mode: TransparencyMode = TransparencyMode.AUTO_TOP_LEFT,
    explicit_rgb: tuple[int, int, int] | str | None = None,
    logical_columns: int | None = None,
) -> list[str]:
    """Convert one legacy tileset into 1..N <= max_tileset_height RGBA PNGs.

    Records slice ranges in ``manifest.tileset_parts[sheet_idx]``, logical columns in
    ``manifest.tileset_sheet_cols[sheet_idx]``, and filenames in ``manifest.tilesets``.
    """
    out_tilesets_dir.mkdir(parents=True, exist_ok=True)
    rgba = load_and_key_image(
        src_path,
        transparency_mode=transparency_mode,
        explicit_rgb=explicit_rgb,
    )
    w, h = rgba.size
    if w <= 0 or h <= 0:
        manifest.warnings.append(f"Tileset {src_path.name} has zero dimensions; skipped.")
        return []

    if w > max_tileset_width:
        manifest.warnings.append(
            f"Tileset {src_path.name} width {w}px exceeds {max_tileset_width}px Intersect warning threshold."
        )

    actual_cols = max(1, w // tile_width)
    # Round up partial trailing row so bottom tiles are never truncated
    total_rows = max(1, (h + tile_height - 1) // tile_height)
    aligned_max_h = max(tile_height, (max_tileset_height // tile_height) * tile_height)
    rows_per_slice = max(1, aligned_max_h // tile_height)

    manifest.tileset_sheet_cols[sheet_idx] = (
        logical_columns if (logical_columns is not None and logical_columns > 0) else actual_cols
    )

    emitted: list[str] = []
    parts_meta: list[tuple[str, int, int, int]] = []

    needs_slicing = h > aligned_max_h
    part_idx = 0
    start_row = 0
    while start_row < total_rows:
        row_count = min(rows_per_slice, total_rows - start_row)
        y0 = start_row * tile_height
        y1 = min(h, (start_row + row_count) * tile_height)
        target_h = row_count * tile_height
        crop = rgba.crop((0, y0, w, y1))
        if crop.height < target_h:
            padded = Image.new("RGBA", (w, target_h), (0, 0, 0, 0))
            padded.paste(crop, (0, 0))
            crop = padded

        if needs_slicing:
            filename = f"tileset_{sheet_idx}_part{part_idx}.png"
        else:
            filename = f"tileset_{sheet_idx}.png"

        crop.save(out_tilesets_dir / filename, format="PNG")
        emitted.append(filename)
        if filename not in manifest.tilesets:
            manifest.tilesets.append(filename)
        parts_meta.append((filename, start_row, row_count, actual_cols))

        start_row += row_count
        part_idx += 1

    manifest.tileset_parts[sheet_idx] = parts_meta
    return emitted


def convert_tilesets(
    profile: EngineProfile,
    gfx_dir: Path,
    out_resources_dir: Path,
    manifest: AssetManifest,
    *,
    max_tileset_height: int = DEFAULT_MAX_TILESET_HEIGHT,
    transparency_mode: TransparencyMode = TransparencyMode.AUTO_TOP_LEFT,
    explicit_rgb: tuple[int, int, int] | str | None = None,
    max_assets: int | None = None,
) -> int:
    """Convert all tilesets (Family A/B mega-sheets or Family C tilesets/ folder)."""
    out_dir = out_resources_dir / "tilesets"
    out_dir.mkdir(parents=True, exist_ok=True)
    count = 0

    tilesets_subdir = find_child_ci(gfx_dir, "tilesets", "tiles")
    if tilesets_subdir is not None and tilesets_subdir.is_dir():
        files = list_images_ci(tilesets_subdir)
        if max_assets is not None:
            files = files[:max_assets]
        next_fallback_idx = 1
        used_indices: set[int] = set()
        for src in files:
            num = extract_numeric_id(src)
            if num is None or num in used_indices:
                while next_fallback_idx in used_indices:
                    next_fallback_idx += 1
                sheet_idx = next_fallback_idx
            else:
                sheet_idx = num
            used_indices.add(sheet_idx)
            emitted = convert_tileset_image(
                src,
                sheet_idx,
                out_dir,
                manifest,
                tile_width=profile.tile_width,
                tile_height=profile.tile_height,
                max_tileset_height=max_tileset_height,
                transparency_mode=transparency_mode,
                explicit_rgb=explicit_rgb,
                logical_columns=profile.tileset_columns,
            )
            count += len(emitted)
        return count

    # Family A / B mega-sheets in GFX root: Tiles.bmp, Tiles0.bmp..Tiles10.bmp, Tiles1.bmp..
    candidates: list[tuple[int, Path]] = []
    for p in list_images_ci(gfx_dir, exts=(".bmp", ".png")):
        stem_l = p.stem.lower()
        if stem_l == "tiles":
            candidates.append((0, p))
        elif re.fullmatch(r"tiles\d+", stem_l):
            candidates.append((int(stem_l[5:]), p))
    candidates.sort(key=lambda pair: (pair[0], pair[1].name.lower()))
    if max_assets is not None:
        candidates = candidates[:max_assets]

    for sheet_idx, src in candidates:
        emitted = convert_tileset_image(
            src,
            sheet_idx,
            out_dir,
            manifest,
            tile_width=profile.tile_width,
            tile_height=profile.tile_height,
            max_tileset_height=max_tileset_height,
            transparency_mode=transparency_mode,
            explicit_rgb=explicit_rgb,
            logical_columns=profile.tileset_columns,
        )
        count += len(emitted)
    return count


# ---------------------------------------------------------------------------
# Sprite & Paperdoll modernization (12-frame U/D/L/R & 3x4 -> 4x4 RMXP D/L/R/U)
# ---------------------------------------------------------------------------


def repack_12frame_row_to_rmxp_4x4(
    row_img: Image.Image,
    frame_w: int,
    frame_h: int,
) -> Image.Image:
    """Repack a single 12-frame horizontal strip (U,D,L,R x 3) into a 4x4 RMXP sheet.

    Output rows: 0=Down, 1=Left, 2=Right, 3=Up.
    Output cols: [stand(0), walk1(1), stand(0), walk2(2)].
    """
    out = Image.new("RGBA", (frame_w * 4, frame_h * 4), (0, 0, 0, 0))
    for out_row, legacy_dir in enumerate(_MEGA_STRIP_ROW_TO_LEGACY_DIR):
        base_col = legacy_dir * 3
        frame_indices = (base_col + 0, base_col + 1, base_col + 0, base_col + 2)
        for out_col, src_col in enumerate(frame_indices):
            x0 = src_col * frame_w
            x1 = x0 + frame_w
            if x1 <= row_img.width:
                cell = row_img.crop((x0, 0, x1, min(frame_h, row_img.height)))
                out.paste(cell, (out_col * frame_w, out_row * frame_h))
    return out


def expand_3x4_to_rmxp_4x4(sheet_img: Image.Image) -> Image.Image:
    """Expand a 3-column x 4-row RMVX/Skywyre sheet into Intersect's 4x4 RMXP grid.

    RMVX columns are [walk_left(0), stand(1), walk_right(2)].
    Output columns are [stand(1), walk_left(0), stand(1), walk_right(2)].
    """
    w, h = sheet_img.size
    frame_w = w // 3
    frame_h = h // 4
    out = Image.new("RGBA", (frame_w * 4, frame_h * 4), (0, 0, 0, 0))
    col_map = (1, 0, 1, 2)
    for row in range(4):
        y0 = row * frame_h
        y1 = y0 + frame_h
        for out_col, src_col in enumerate(col_map):
            x0 = src_col * frame_w
            cell = sheet_img.crop((x0, y0, x0 + frame_w, y1))
            out.paste(cell, (out_col * frame_w, row * frame_h))
    return out


def _is_3x4_sprite_sheet(
    w: int,
    h: int,
    sprite_layout: SpriteLayout = SpriteLayout.PER_FILE_RMXP_4X4,
) -> bool:
    """Heuristic to detect 3-column x 4-row (RMVX / Skywyre) sprite sheets."""
    if sprite_layout == SpriteLayout.PER_FILE_RMVX_3X4:
        return w >= 3 and h >= 4 and w % 3 == 0 and h % 4 == 0
    if w < 24 or h < 32 or w % 3 != 0 or h % 4 != 0:
        return False
    # Exact square-frame 3x4 (e.g. 96x128 = 32x32, 144x192 = 48x48, 72x96 = 24x24)
    if (w // 3) == (h // 4):
        return True
    # Divisible by 3 but not by 4, with aspect ratio near 3:4
    if w % 4 != 0 and 0.5 <= (w / h) <= 0.9:
        return True
    return False


def _is_single_row_12frame_strip(w: int, h: int) -> bool:
    """Detect single-row 12-frame strips (e.g. ms4dmba 384x32, pokemon_origins 384x38)."""
    return w >= 192 and h > 0 and w >= h * 3 and (w % 12 == 0 or abs(w - 384) <= 2)


def normalize_per_file_sprite(
    rgba: Image.Image,
    sprite_layout: SpriteLayout = SpriteLayout.PER_FILE_RMXP_4X4,
) -> Image.Image:
    """Normalize a single-character sprite or paperdoll image into 4x4 RMXP RGBA."""
    w, h = rgba.size
    if _is_single_row_12frame_strip(w, h):
        frame_w = w // 12
        return repack_12frame_row_to_rmxp_4x4(rgba, frame_w, h)
    if _is_3x4_sprite_sheet(w, h, sprite_layout=sprite_layout):
        return expand_3x4_to_rmxp_4x4(rgba)
    return rgba


def slice_mega_sprite_sheet(
    src_path: Path,
    out_dir: Path,
    *,
    frame_w: int = 32,
    frame_h: int = 32,
    transparency_mode: TransparencyMode = TransparencyMode.AUTO_TOP_LEFT,
    explicit_rgb: tuple[int, int, int] | str | None = None,
    filename_prefix: str = "",
    max_assets: int | None = None,
) -> dict[int, str]:
    """Slice a Family A/B mega-sheet (Sprites.bmp / BigSprites.bmp / paperdoll.bmp).

    Skips completely empty/transparent rows while preserving exact 0-based legacy IDs.
    Returns ``{legacy_row_idx: output_filename}``.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    rgba = load_and_key_image(
        src_path,
        transparency_mode=transparency_mode,
        explicit_rgb=explicit_rgb,
    )
    w, h = rgba.size
    strip_w = min(w, frame_w * 12)
    total_rows = h // frame_h
    emitted: dict[int, str] = {}

    for row_idx in range(total_rows):
        if max_assets is not None and len(emitted) >= max_assets:
            break
        y0 = row_idx * frame_h
        row_img = rgba.crop((0, y0, strip_w, y0 + frame_h))
        if is_fully_transparent(row_img):
            continue
        rmxp = repack_12frame_row_to_rmxp_4x4(row_img, frame_w, frame_h)
        fname = f"{filename_prefix}{row_idx}.png".lower()
        rmxp.save(out_dir / fname, format="PNG")
        emitted[row_idx] = fname

    return emitted


def convert_sprites(
    profile: EngineProfile,
    gfx_dir: Path,
    out_resources_dir: Path,
    manifest: AssetManifest,
    *,
    transparency_mode: TransparencyMode = TransparencyMode.AUTO_TOP_LEFT,
    explicit_rgb: tuple[int, int, int] | str | None = None,
    max_assets: int | None = None,
) -> int:
    """Convert legacy sprites (mega-sheet or per-file) into Intersect entities/*.png."""
    out_dir = out_resources_dir / "entities"
    out_dir.mkdir(parents=True, exist_ok=True)
    count = 0

    chars_subdir = find_child_ci(gfx_dir, "characters", "sprites", "entities")
    if chars_subdir is not None and chars_subdir.is_dir():
        files = list_images_ci(chars_subdir)
        if max_assets is not None:
            files = files[:max_assets]
        next_id = 1
        for src in files:
            rgba = load_and_key_image(
                src,
                transparency_mode=transparency_mode,
                explicit_rgb=explicit_rgb,
            )
            norm = normalize_per_file_sprite(rgba, sprite_layout=profile.sprite_layout)
            sid = extract_numeric_id(src)
            if sid is None or sid in manifest.sprites:
                while next_id in manifest.sprites:
                    next_id += 1
                sid = next_id
            fname = f"{sid}.png"
            norm.save(out_dir / fname, format="PNG")
            manifest.sprites[sid] = fname
            count += 1
        return count

    # Family A / B mega-sheets: Sprites.bmp and optional BigSprites.bmp
    sprites_bmp = find_child_ci(gfx_dir, "sprites.bmp", "sprites.png")
    if sprites_bmp is not None:
        frame_w = profile.sprite_width if profile.sprite_width > 0 else 32
        frame_h = profile.sprite_height if profile.sprite_height > 0 else 32
        emitted = slice_mega_sprite_sheet(
            sprites_bmp,
            out_dir,
            frame_w=frame_w,
            frame_h=frame_h,
            transparency_mode=transparency_mode,
            explicit_rgb=explicit_rgb,
            filename_prefix="",
            max_assets=max_assets,
        )
        manifest.sprites.update(emitted)
        count += len(emitted)

    big_sprites_bmp = find_child_ci(gfx_dir, "bigsprites.bmp", "bigsprites.png")
    if big_sprites_bmp is not None:
        emitted_big = slice_mega_sprite_sheet(
            big_sprites_bmp,
            out_dir,
            frame_w=64,
            frame_h=64,
            transparency_mode=transparency_mode,
            explicit_rgb=explicit_rgb,
            filename_prefix="big_",
            max_assets=max_assets,
        )
        manifest.big_sprites.update(emitted_big)
        count += len(emitted_big)

    return count


# ---------------------------------------------------------------------------
# Items, Spell Icons, & Paperdolls
# ---------------------------------------------------------------------------


def _crop_icon_32x32(rgba: Image.Image) -> Image.Image:
    """Normalize EO 64x32 dual-slot item/spell icons to a single 32x32 icon.

    EO 2.x/3.0 stores transparent ground/ready sprite on the left 32x32 and an
    opaque-boxed inventory/cooldown variant on the right 32x32.
    """
    w, h = rgba.size
    if w == 64 and h == 32:
        left = rgba.crop((0, 0, 32, 32))
        if not is_fully_transparent(left):
            return left
        return rgba.crop((32, 0, 64, 32))
    return rgba


def slice_item_mega_sheet(
    src_path: Path,
    out_dir: Path,
    *,
    tile_w: int = 32,
    tile_h: int = 32,
    columns: int | None = None,
    transparency_mode: TransparencyMode = TransparencyMode.AUTO_TOP_LEFT,
    explicit_rgb: tuple[int, int, int] | str | None = None,
    max_assets: int | None = None,
) -> dict[int, str]:
    """Slice a Family A/B Items.bmp mega-sheet into individual 32x32 items/<id>.png.

    Column rules verified from source:
      - width <= 32 (MS3 / PW / Konfuze / Midgard / Elysium): 1 column
      - width >= 192 (Deloria / Eight Destinies / TE / EE / ES): 6 columns (`Pic Mod 6`)
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    rgba = load_and_key_image(
        src_path,
        transparency_mode=transparency_mode,
        explicit_rgb=explicit_rgb,
    )
    w, h = rgba.size
    if columns is not None and columns > 0:
        cols = columns
    elif w < tile_w * 2:
        cols = 1
    else:
        cols = min(6, max(1, w // tile_w))
    rows = h // tile_h

    emitted: dict[int, str] = {}
    for row in range(rows):
        for col in range(cols):
            if max_assets is not None and len(emitted) >= max_assets:
                return emitted
            idx = row * cols + col
            cell = rgba.crop((col * tile_w, row * tile_h, (col + 1) * tile_w, (row + 1) * tile_h))
            if is_fully_transparent(cell):
                continue
            fname = f"{idx}.png"
            cell.save(out_dir / fname, format="PNG")
            emitted[idx] = fname
    return emitted


def convert_items(
    profile: EngineProfile,
    gfx_dir: Path,
    out_resources_dir: Path,
    manifest: AssetManifest,
    *,
    transparency_mode: TransparencyMode = TransparencyMode.AUTO_TOP_LEFT,
    explicit_rgb: tuple[int, int, int] | str | None = None,
    max_assets: int | None = None,
) -> int:
    """Convert items into Intersect items/*.png."""
    out_dir = out_resources_dir / "items"
    out_dir.mkdir(parents=True, exist_ok=True)
    count = 0

    items_subdir = find_child_ci(gfx_dir, "items")
    if items_subdir is not None and items_subdir.is_dir():
        files = list_images_ci(items_subdir)
        if max_assets is not None:
            files = files[:max_assets]
        next_id = 1
        for src in files:
            rgba = load_and_key_image(
                src,
                transparency_mode=transparency_mode,
                explicit_rgb=explicit_rgb,
            )
            icon = _crop_icon_32x32(rgba)
            iid = extract_numeric_id(src)
            if iid is None or iid in manifest.items:
                while next_id in manifest.items:
                    next_id += 1
                iid = next_id
            fname = f"{iid}.png"
            icon.save(out_dir / fname, format="PNG")
            manifest.items[iid] = fname
            count += 1
        return count

    items_bmp = find_child_ci(gfx_dir, "items.bmp", "items.png")
    if items_bmp is not None:
        emitted = slice_item_mega_sheet(
            items_bmp,
            out_dir,
            tile_w=profile.tile_width,
            tile_h=profile.tile_height,
            transparency_mode=transparency_mode,
            explicit_rgb=explicit_rgb,
            max_assets=max_assets,
        )
        manifest.items.update(emitted)
        count += len(emitted)
    return count


def convert_paperdolls(
    profile: EngineProfile,
    gfx_dir: Path,
    out_resources_dir: Path,
    manifest: AssetManifest,
    *,
    transparency_mode: TransparencyMode = TransparencyMode.AUTO_TOP_LEFT,
    explicit_rgb: tuple[int, int, int] | str | None = None,
    max_assets: int | None = None,
) -> int:
    """Convert paperdolls into Intersect paperdolls/*.png (plural directory!)."""
    out_dir = out_resources_dir / "paperdolls"
    out_dir.mkdir(parents=True, exist_ok=True)
    count = 0

    pd_subdir = find_child_ci(gfx_dir, "paperdolls", "paperdoll")
    if pd_subdir is not None and pd_subdir.is_dir():
        files = list_images_ci(pd_subdir)
        if max_assets is not None:
            files = files[:max_assets]
        next_id = 1
        for src in files:
            rgba = load_and_key_image(
                src,
                transparency_mode=transparency_mode,
                explicit_rgb=explicit_rgb,
            )
            norm = normalize_per_file_sprite(rgba, sprite_layout=profile.sprite_layout)
            pid = extract_numeric_id(src)
            if pid is None or pid in manifest.paperdolls:
                while next_id in manifest.paperdolls:
                    next_id += 1
                pid = next_id
            fname = f"{pid}.png"
            norm.save(out_dir / fname, format="PNG")
            manifest.paperdolls[pid] = fname
            count += 1
        return count

    # Family B mega-sheet paperdoll: dedicated paperdoll.bmp (Total Eclipse) or
    # dual-mode Items.bmp when PaperDoll=1 and width >= 384 (EE / ES).
    pd_bmp = find_child_ci(gfx_dir, "paperdoll.bmp", "paperdolls.bmp")
    if pd_bmp is None and profile.paperdoll_enabled:
        cand = find_child_ci(gfx_dir, "items.bmp")
        if cand is not None:
            with Image.open(cand) as im:
                if im.width >= 384:
                    pd_bmp = cand

    if pd_bmp is not None:
        frame_h = profile.sprite_height if profile.sprite_height >= 32 else 64
        emitted = slice_mega_sprite_sheet(
            pd_bmp,
            out_dir,
            frame_w=32,
            frame_h=frame_h,
            transparency_mode=transparency_mode,
            explicit_rgb=explicit_rgb,
            filename_prefix="",
            max_assets=max_assets,
        )
        manifest.paperdolls.update(emitted)
        count += len(emitted)
    return count


def convert_spell_icons(
    profile: EngineProfile,
    gfx_dir: Path,
    out_resources_dir: Path,
    manifest: AssetManifest,
    *,
    transparency_mode: TransparencyMode = TransparencyMode.AUTO_TOP_LEFT,
    explicit_rgb: tuple[int, int, int] | str | None = None,
    max_assets: int | None = None,
) -> int:
    """Convert Family C spellicons/ into Intersect spells/*.png."""
    out_dir = out_resources_dir / "spells"
    out_dir.mkdir(parents=True, exist_ok=True)
    subdir = find_child_ci(gfx_dir, "spellicons", "spells")
    if subdir is None or not subdir.is_dir():
        return 0
    files = list_images_ci(subdir)
    if max_assets is not None:
        files = files[:max_assets]
    count = 0
    next_id = 1
    for src in files:
        rgba = load_and_key_image(
            src,
            transparency_mode=transparency_mode,
            explicit_rgb=explicit_rgb,
        )
        icon = _crop_icon_32x32(rgba)
        sid = extract_numeric_id(src)
        if sid is None or sid in manifest.spell_icons:
            while next_id in manifest.spell_icons:
                next_id += 1
            sid = next_id
        fname = f"{sid}.png"
        icon.save(out_dir / fname, format="PNG")
        manifest.spell_icons[sid] = fname
        count += 1
    return count


# ---------------------------------------------------------------------------
# Animations, Faces, Fogs, Resources
# ---------------------------------------------------------------------------


def infer_animation_grid(
    width: int,
    height: int,
    animation_layout: str = "horizontal_strip",
) -> tuple[int, int]:
    """Infer ``(h_frames, v_frames)`` for a converted animation sheet."""
    if width <= 0 or height <= 0:
        return (1, 1)

    layout = (animation_layout or "").lower()
    if layout == "grid_5col_192":
        h_frames = 5 if width >= 192 * 5 else max(1, round(width / 192))
        v_frames = max(1, round(height / 192))
        return (h_frames, v_frames)

    if layout == "grid_5col_square":
        frame_size = max(1, width // 5)
        v_frames = max(1, round(height / frame_size))
        return (5, v_frames)

    # Auto-detect 5-column RMXP/EW multi-row grids even if layout wasn't explicitly set
    if width == 960 and height >= 192 and height % 192 == 0:
        return (5, height // 192)
    if width % 5 == 0:
        cell = width // 5
        if cell >= 32 and height > cell and height % cell == 0:
            return (5, height // cell)

    # Standard EO single horizontal strip (e.g. 480x96 -> 5x1, 1152x96 -> 12x1)
    if width >= height:
        return (max(1, round(width / height)), 1)

    # Vertical strip fallback
    return (1, max(1, round(height / width)))


def convert_animations(
    profile: EngineProfile,
    gfx_dir: Path,
    out_resources_dir: Path,
    manifest: AssetManifest,
    *,
    transparency_mode: TransparencyMode = TransparencyMode.AUTO_TOP_LEFT,
    explicit_rgb: tuple[int, int, int] | str | None = None,
    max_assets: int | None = None,
) -> int:
    """Convert animations (EO strips, CSDE 5x192 grids, EW square grids, or Family A/B Spells.bmp)."""
    out_dir = out_resources_dir / "animations"
    out_dir.mkdir(parents=True, exist_ok=True)
    count = 0

    anim_subdir = find_child_ci(gfx_dir, "animations")
    if anim_subdir is not None and anim_subdir.is_dir():
        files = list_images_ci(anim_subdir)
        if max_assets is not None:
            files = files[:max_assets]
        next_id = 1
        for src in files:
            rgba = load_and_key_image(
                src,
                transparency_mode=transparency_mode,
                explicit_rgb=explicit_rgb,
            )
            aid = extract_numeric_id(src)
            if aid is None or aid in manifest.animations:
                while next_id in manifest.animations:
                    next_id += 1
                aid = next_id
            fname = f"{aid}.png"
            rgba.save(out_dir / fname, format="PNG")
            manifest.animations[aid] = fname
            manifest.animation_grids[fname] = infer_animation_grid(
                rgba.width, rgba.height, animation_layout=profile.animation_layout
            )
            count += 1
        return count

    # Family A / B mega-sheet Spells.bmp (1 spell animation per 32px row, frames across)
    spells_bmp = find_child_ci(gfx_dir, "spells.bmp", "spells.png")
    if spells_bmp is not None:
        rgba = load_and_key_image(
            spells_bmp,
            transparency_mode=transparency_mode,
            explicit_rgb=explicit_rgb,
        )
        row_h = profile.tile_height if profile.tile_height > 0 else 32
        frame_w = profile.tile_width if profile.tile_width > 0 else 32
        h_frames = max(1, rgba.width // frame_w)
        total_rows = rgba.height // row_h
        for row_idx in range(total_rows):
            if max_assets is not None and count >= max_assets:
                break
            strip = rgba.crop((0, row_idx * row_h, h_frames * frame_w, (row_idx + 1) * row_h))
            if is_fully_transparent(strip):
                continue
            fname = f"{row_idx}.png"
            strip.save(out_dir / fname, format="PNG")
            manifest.animations[row_idx] = fname
            manifest.animation_grids[fname] = (h_frames, 1)
            count += 1
    return count


def _convert_simple_indexed_folder(
    gfx_dir: Path,
    src_folder_names: tuple[str, ...],
    out_dir: Path,
    target_map: dict[int, str],
    *,
    transparency_mode: TransparencyMode,
    explicit_rgb: tuple[int, int, int] | str | None,
    max_assets: int | None,
) -> int:
    """Convert a simple per-file folder (faces, fogs, resources) into lowercase RGBA PNGs."""
    out_dir.mkdir(parents=True, exist_ok=True)
    subdir = find_child_ci(gfx_dir, *src_folder_names)
    if subdir is None or not subdir.is_dir():
        return 0
    files = list_images_ci(subdir)
    if max_assets is not None:
        files = files[:max_assets]
    count = 0
    next_id = 1
    for src in files:
        rgba = load_and_key_image(
            src,
            transparency_mode=transparency_mode,
            explicit_rgb=explicit_rgb,
        )
        idx = extract_numeric_id(src)
        if idx is None or idx in target_map:
            while next_id in target_map:
                next_id += 1
            idx = next_id
        fname = f"{idx}.png"
        rgba.save(out_dir / fname, format="PNG")
        target_map[idx] = fname
        count += 1
    return count


def convert_all_graphics(
    profile: EngineProfile,
    out_resources_dir: Path,
    manifest: AssetManifest,
    *,
    max_tileset_height: int = DEFAULT_MAX_TILESET_HEIGHT,
    transparency_mode: TransparencyMode | str | None = None,
    explicit_rgb: tuple[int, int, int] | str | None = None,
    max_assets: int | None = None,
) -> AssetManifest:
    """Run all graphics conversions for `profile` into `out_resources_dir`."""
    gfx_dir = resolve_graphics_dir(profile)
    # Always ensure standard Intersect resource directories exist
    for folder in (
        "tilesets",
        "entities",
        "paperdolls",
        "items",
        "spells",
        "animations",
        "faces",
        "fogs",
        "resources",
    ):
        (out_resources_dir / folder).mkdir(parents=True, exist_ok=True)

    if gfx_dir is None or not gfx_dir.exists():
        manifest.warnings.append(
            f"Graphics directory not found under {profile.client_dir or profile.root_dir}."
        )
        return manifest

    if transparency_mode is None:
        mode = profile.transparency_mode
    elif isinstance(transparency_mode, str):
        mode = TransparencyMode(transparency_mode.lower())
    else:
        mode = transparency_mode

    # Crystalshire DE DX8 uses hardcoded #FF00FF on .bmp even if caller left default
    if (
        transparency_mode is None
        and profile.variant == EngineVariant.CRYSTALSHIRE_DE
        and mode == TransparencyMode.AUTO_TOP_LEFT
    ):
        mode = TransparencyMode.MAGENTA

    convert_tilesets(
        profile,
        gfx_dir,
        out_resources_dir,
        manifest,
        max_tileset_height=max_tileset_height,
        transparency_mode=mode,
        explicit_rgb=explicit_rgb,
        max_assets=max_assets,
    )
    convert_sprites(
        profile,
        gfx_dir,
        out_resources_dir,
        manifest,
        transparency_mode=mode,
        explicit_rgb=explicit_rgb,
        max_assets=max_assets,
    )
    convert_items(
        profile,
        gfx_dir,
        out_resources_dir,
        manifest,
        transparency_mode=mode,
        explicit_rgb=explicit_rgb,
        max_assets=max_assets,
    )
    convert_paperdolls(
        profile,
        gfx_dir,
        out_resources_dir,
        manifest,
        transparency_mode=mode,
        explicit_rgb=explicit_rgb,
        max_assets=max_assets,
    )
    convert_spell_icons(
        profile,
        gfx_dir,
        out_resources_dir,
        manifest,
        transparency_mode=mode,
        explicit_rgb=explicit_rgb,
        max_assets=max_assets,
    )
    convert_animations(
        profile,
        gfx_dir,
        out_resources_dir,
        manifest,
        transparency_mode=mode,
        explicit_rgb=explicit_rgb,
        max_assets=max_assets,
    )
    _convert_simple_indexed_folder(
        gfx_dir,
        ("faces",),
        out_resources_dir / "faces",
        manifest.faces,
        transparency_mode=mode,
        explicit_rgb=explicit_rgb,
        max_assets=max_assets,
    )
    _convert_simple_indexed_folder(
        gfx_dir,
        ("fogs", "fog"),
        out_resources_dir / "fogs",
        manifest.fogs,
        transparency_mode=mode,
        explicit_rgb=explicit_rgb,
        max_assets=max_assets,
    )
    _convert_simple_indexed_folder(
        gfx_dir,
        ("resources",),
        out_resources_dir / "resources",
        manifest.resources,
        transparency_mode=mode,
        explicit_rgb=explicit_rgb,
        max_assets=max_assets,
    )

    return manifest
