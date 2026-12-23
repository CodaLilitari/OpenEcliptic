"""Deterministic auto-detection and layout discovery for legacy VB6 MORPG directories."""

from __future__ import annotations

import os
import re
from pathlib import Path

from .ir import (
    EngineFamily,
    EngineProfile,
    EngineVariant,
    SpriteLayout,
    TransparencyMode,
)
from .parsers.ini_utils import find_child_ci, find_path_ci, ini_int, ini_str, read_ini_file
from .parsers.vb6_binary import find_2d_dyn_array_descriptors

_NON_WRAPPER_NAMES = {
    "server",
    "client",
    "big-client",
    "classic server",
    "midgard client",
    "data",
    "data files",
    "gfx",
    "graphics",
    "maps",
    "items",
    "npcs",
    "shops",
    "spells",
    "classes",
    "scripts",
    "music",
    "sfx",
    "sound",
    "sounds",
    "src",
    "source",
    "core files",
}

_SUBSTANTIVE_ROOT_FILES = {
    "data.ini",
    "options.ini",
    "classes.ini",
    "items.ini",
    "npcs.ini",
    "shops.ini",
    "spells.ini",
    "startareas.ini",
    "msg.pw",
    "tiles.bmp",
    "sprites.bmp",
}

# How far the search for programs and VB6 modules goes, see _program_files()
_MAX_DEPTH = 10
_MAX_FOLDERS = 5000


def unwrap_project_root(root: Path) -> Path:
    """Unwrap single-directory archive wrappers like ``foo/foo/`` or ``foo/Repo-main/``."""
    cur = root.resolve()
    for _ in range(3):
        if not cur.is_dir():
            break
        try:
            children = [c for c in cur.iterdir() if not c.name.startswith(".")]
        except OSError:
            break
        dirs = [c for c in children if c.is_dir()]
        files = [c for c in children if c.is_file()]
        if len(dirs) != 1:
            break
        only_dir = dirs[0]
        if only_dir.name.lower() in _NON_WRAPPER_NAMES:
            break
        has_substantive = any(
            f.name.lower() in _SUBSTANTIVE_ROOT_FILES
            or f.suffix.lower() in (".exe", ".vbp", ".dat", ".bas")
            for f in files
        )
        if has_substantive:
            break
        cur = only_dir
    return cur


def _find_subdir(root: Path, candidates: tuple[str, ...]) -> Path | None:
    for name in candidates:
        found = find_child_ci(root, name)
        if found is not None and found.is_dir():
            return found
    # Also scan direct child directories containing keyword tokens
    try:
        for child in sorted(root.iterdir()):
            if not child.is_dir():
                continue
            low = child.name.lower()
            for name in candidates:
                if name in low:
                    return child
    except OSError:
        pass
    return None


def _locate_dirs(root: Path) -> tuple[Path | None, Path | None, Path | None, Path | None, Path | None]:
    """Locate (server_dir, client_dir, graphics_dir, music_dir, sound_dir)."""
    server_dir = _find_subdir(
        root,
        ("server", "classic server", "eclipse server", "skywyre server", "mirage server"),
    )
    client_dir = _find_subdir(
        root,
        ("client", "midgard client", "big-client", "eclipse client", "skywyre client", "mirage client"),
    )

    # Fallback when user points directly at a server-only or flat directory
    if server_dir is None:
        if any(
            find_child_ci(root, marker) is not None
            for marker in (
                "data",
                "maps",
                "Data.ini",
                "options.ini",
                "items.ini",
                "classes.ini",
                "StartAreas.ini",
                "Core Files",
                "Classes",
            )
        ):
            server_dir = root

    if client_dir is None:
        if any(
            find_child_ci(root, marker) is not None
            for marker in ("GFX", "data files", "graphics", "tiles.bmp", "sprites.bmp", "msg.pw")
        ):
            client_dir = root

    # Read EO 4.x DataFolder if server/options.ini specifies one
    eo4_data_folder = ""
    if server_dir is not None:
        opt_path = find_child_ci(server_dir, "options.ini")
        if opt_path is not None and opt_path.is_file():
            opt = read_ini_file(opt_path)
            eo4_data_folder = ini_str(opt, "OPTIONS", "DataFolder", "").strip()

    graphics_dir: Path | None = None
    music_dir: Path | None = None
    sound_dir: Path | None = None

    search_roots = [d for d in (client_dir, root) if d is not None]
    for base in search_roots:
        if graphics_dir is None:
            gfx_candidates: list[tuple[str, ...]] = []
            if eo4_data_folder:
                gfx_candidates.append(("data files", eo4_data_folder, "graphics"))
            gfx_candidates.extend(
                [
                    ("data files", "default", "graphics"),
                    ("data files", "graphics"),
                    ("GFX",),
                    ("graphics",),
                    ("Core Files", "Graphics"),
                    ("core files", "gfx"),
                ]
            )
            for parts in gfx_candidates:
                p = find_path_ci(base, *parts)
                if p is not None and p.is_dir():
                    graphics_dir = p
                    break
            if graphics_dir is None and (
                find_child_ci(base, "tiles.bmp") is not None
                or find_child_ci(base, "sprites.bmp") is not None
            ):
                graphics_dir = base

        if music_dir is None:
            mus_candidates: list[tuple[str, ...]] = []
            if eo4_data_folder:
                mus_candidates.append(("data files", eo4_data_folder, "music"))
            mus_candidates.extend(
                [
                    ("data files", "default", "music"),
                    ("data files", "music"),
                    ("Music",),
                    ("Core Files", "Music"),
                ]
            )
            for parts in mus_candidates:
                p = find_path_ci(base, *parts)
                if p is not None and p.is_dir():
                    music_dir = p
                    break
            if music_dir is None and any(base.glob("music*.mid")):
                music_dir = base

        if sound_dir is None:
            snd_candidates: list[tuple[str, ...]] = []
            if eo4_data_folder:
                snd_candidates.append(("data files", eo4_data_folder, "sound"))
                snd_candidates.append(("data files", eo4_data_folder, "sounds"))
            snd_candidates.extend(
                [
                    ("data files", "default", "sound"),
                    ("data files", "sound"),
                    ("data files", "sounds"),
                    ("SFX",),
                    ("Sound",),
                    ("Sounds",),
                    ("Core Files", "SFX"),
                    ("Core Files", "Sounds"),
                ]
            )
            for parts in snd_candidates:
                p = find_path_ci(base, *parts)
                if p is not None and p.is_dir():
                    sound_dir = p
                    break

    return server_dir, client_dir, graphics_dir, music_dir, sound_dir


def _collect_dat_sizes(directory: Path | None, skip_eventdata: bool = True) -> set[int]:
    if directory is None or not directory.is_dir():
        return set()
    sizes: set[int] = set()
    try:
        for p in directory.iterdir():
            if not p.is_file():
                continue
            suf = p.suffix.lower()
            if suf not in (".dat", ".map"):
                continue
            if skip_eventdata and "_eventdata" in p.name.lower():
                continue
            sizes.add(p.stat().st_size)
            if len(sizes) >= 16:
                break
    except OSError:
        pass
    return sizes


def _largest_map_file(maps_dir: Path | None) -> Path | None:
    if maps_dir is None or not maps_dir.is_dir():
        return None
    best: Path | None = None
    best_size = -1
    try:
        for p in sorted(maps_dir.iterdir()):
            if not p.is_file() or p.suffix.lower() not in (".dat", ".map"):
                continue
            if "_eventdata" in p.name.lower():
                continue
            sz = p.stat().st_size
            if sz > best_size:
                best = p
                best_size = sz
    except OSError:
        return None
    return best


def _has_pure_numeric_dat(directory: Path | None) -> bool:
    if directory is None or not directory.is_dir():
        return False
    try:
        for p in directory.iterdir():
            if p.is_file() and p.suffix.lower() == ".dat" and p.stem.isdecimal():
                return True
    except OSError:
        pass
    return False


def _detect_gfx_ext(graphics_dir: Path | None) -> str:
    if graphics_dir is None or not graphics_dir.is_dir():
        return ""
    png_count = 0
    bmp_count = 0
    for sub in (graphics_dir, find_child_ci(graphics_dir, "tilesets"), find_child_ci(graphics_dir, "characters")):
        if sub is None or not sub.is_dir():
            continue
        try:
            for p in sub.iterdir():
                if not p.is_file():
                    continue
                suf = p.suffix.lower()
                if suf == ".png":
                    png_count += 1
                elif suf == ".bmp":
                    bmp_count += 1
                if png_count + bmp_count >= 25:
                    break
        except OSError:
            pass
    if png_count > bmp_count:
        return ".png"
    if bmp_count > 0:
        return ".bmp"
    return ""


def _program_files(root: Path) -> dict[str, list[Path]]:
    """The VB6 projects, modules and programs below ``root``, by extension.

    Old games are a few folders deep. Somebody who picks a whole disk by mistake should get an
    answer too, so the search has limits.
    """
    found: dict[str, list[Path]] = {".vbp": [], ".bas": [], ".exe": []}
    top = len(root.parts)
    for seen, (folder, subfolders, names) in enumerate(os.walk(root)):
        if seen >= _MAX_FOLDERS:
            break
        if len(Path(folder).parts) - top >= _MAX_DEPTH:
            subfolders.clear()
        for name in names:
            extension = os.path.splitext(name)[1].lower()
            if extension in found:
                found[extension].append(Path(folder, name))
    return found


def _read_vbp_hints(projects: list[Path]) -> dict[str, str]:
    hints: dict[str, str] = {}
    for vbp in sorted(projects)[:6]:
        try:
            txt = vbp.read_text(encoding="cp1252", errors="replace")
        except OSError:
            continue
        if "dx8vb.dll" in txt.lower():
            hints["dx8"] = "1"
        if "dx7vb.dll" in txt.lower():
            hints["dx7"] = "1"
        if "vbmp" in txt.lower():
            hints["vbmp"] = "1"
        for key in ("Title", "ExeName32", "Name", "MajorVer", "MinorVer", "RevisionVer"):
            m = re.search(rf"(?im)^{key}\s*=\s*\"?([^\"\r\n]+)\"?", txt)
            if m and key.lower() not in hints:
                hints[key.lower()] = m.group(1).strip()
    return hints


def _probe_eo_map_header(map_file: Path | None) -> tuple[str | None, int, int]:
    """Validate Family C map binary equations to distinguish EO 2.0 / 2.3 / 3.0 / 4.x / CSDE / EW."""
    if map_file is None or not map_file.is_file():
        return None, 0, 0
    try:
        data = map_file.read_bytes()
    except OSError:
        return None, 0, 0
    size = len(data)
    if size < 200:
        return None, 0, 0

    # EO 2.0: 69 + W*H*74 + 120
    if size > 69:
        w, h = data[67] + 1, data[68] + 1
        if 4 <= w <= 255 and 4 <= h <= 255:
            if size == 69 + w * h * 74 + 120:
                return "eo20", w, h
            if size == 69 + w * h * 79 + 124:
                return "csde", w, h

    # EO 2.3: 89 + W*H*74 + 120
    if size > 89:
        w, h = data[87] + 1, data[88] + 1
        if 4 <= w <= 255 and 4 <= h <= 255:
            if size == 89 + w * h * 74 + 120:
                return "eo23", w, h

    # EO 3.0 / 4.x / Skywyre / EFF: 165B header, MaxX at 163, MaxY at 164
    if size > 165:
        w, h = data[163] + 1, data[164] + 1
        if 4 <= w <= 255 and 4 <= h <= 255:
            min_eo3 = 165 + w * h * 81 + 240
            min_eo4 = 165 + w * h * 159 + 240
            if size >= min_eo4:
                return "eo4", w, h
            if size >= min_eo3:
                return "eo30", w, h

    # Eclipse Worlds 1.2.7: 191B header, MaxX at 188, MaxY at 189
    if size > 191:
        w, h = data[188] + 1, data[189] + 1
        if 4 <= w <= 255 and 4 <= h <= 255:
            if size >= 191 + w * h * 46 + 400:
                return "ew127", w, h

    return None, 0, 0


def _detect_family_b_or_ed_dims(
    server_dir: Path | None, client_dir: Path | None, maps_dir: Path | None
) -> tuple[int, int, int | None, int | None]:
    """Read Data.ini scrolling/dimensions and probe first map for 18B VB6 dynamic descriptor.

    Returns (width, height, dyn_desc_offset, est_tile_stride).
    """
    width, height = 20, 15
    dyn_off: int | None = None
    est_stride: int | None = None

    if server_dir is not None:
        data_ini_p = find_child_ci(server_dir, "Data.ini")
        if data_ini_p is not None and data_ini_p.is_file():
            ini = read_ini_file(data_ini_p)
            scrolling = ini_int(ini, "CONFIG", "Scrolling", 0)
            if scrolling:
                sx = ini_int(ini, "CONFIG", "ScrollX", 30)
                sy = ini_int(ini, "CONFIG", "ScrollY", 30)
                width, height = sx + 1, sy + 1

    # Probe server maps, fallback to client maps
    candidates: list[Path] = []
    for d in (maps_dir, find_child_ci(client_dir, "Maps") if client_dir else None):
        sample = _largest_map_file(d)
        if sample is not None:
            candidates.append(sample)

    for sample in candidates:
        try:
            data = sample.read_bytes()
        except OSError:
            continue
        hits = find_2d_dyn_array_descriptors(data, min_dim=10, max_dim=128, start=30, end=220)
        if hits:
            h = hits[0]
            width, height = h.width, h.height
            dyn_off = h.offset
            avail = len(data) - (h.offset + 18)
            if h.width * h.height > 0:
                est_stride = avail // (h.width * h.height)
            break
    return width, height, dyn_off, est_stride


def _check_compiled_only(root: Path, files: dict[str, list[Path]]) -> bool:
    has_engine_bas = any(
        "plugins" not in {part.lower() for part in p.relative_to(root).parts}
        for p in files[".bas"]
    )
    return not has_engine_bas and bool(files[".exe"])


def _infer_sprite_layout_from_chars(graphics_dir: Path | None, default: SpriteLayout) -> SpriteLayout:
    """Detect 3x4 RMVX vs 4x4 RMXP per-file sprite sheets when PNG/BMP images exist."""
    if graphics_dir is None:
        return default
    chars_dir = find_child_ci(graphics_dir, "characters")
    if chars_dir is None or not chars_dir.is_dir():
        return default
    try:
        from PIL import Image
    except ImportError:
        return default
    for p in sorted(chars_dir.iterdir()):
        if not p.is_file() or p.suffix.lower() not in (".png", ".bmp"):
            continue
        try:
            with Image.open(p) as im:
                w, h = im.size
        except Exception:
            continue
        if w > 0 and h > 0:
            # RMVX 3x4 has width/height ~ 0.75 (e.g. 96x128); RMXP 4x4 has ~1.0 (e.g. 128x192 or 128x128)
            if w % 3 == 0 and w % 4 != 0 and h % 4 == 0:
                return SpriteLayout.PER_FILE_RMVX_3X4
            if (w, h) == (96, 128):
                return SpriteLayout.PER_FILE_RMVX_3X4
        break
    return default


def _build_profile_for_variant(
    variant: EngineVariant,
    root: Path,
    server_dir: Path | None,
    client_dir: Path | None,
    graphics_dir: Path | None,
    music_dir: Path | None,
    sound_dir: Path | None,
    compiled_only: bool,
    notes: list[str],
    confidence: float = 0.95,
) -> EngineProfile:
    gfx_ext = _detect_gfx_ext(graphics_dir)
    data_ini = {}
    if server_dir is not None:
        di = find_child_ci(server_dir, "Data.ini")
        if di is not None and di.is_file():
            data_ini = read_ini_file(di)

    # Family A defaults
    if variant in (
        EngineVariant.MS303,
        EngineVariant.PLAYERWORLDS_142,
        EngineVariant.MIDGARD_CLASSIC,
        EngineVariant.KONFUZE_CLASSIC,
    ):
        # Konfuze Classic calls SetMaskColorFromPixel(0, 0) (modDirectX.bas:129-151)
        # with #26EF0B backgrounds, whereas MS3 / PW / Midgard hardcode #000000 black.
        trans_a = (
            TransparencyMode.AUTO_TOP_LEFT
            if variant == EngineVariant.KONFUZE_CLASSIC
            else TransparencyMode.BLACK
        )
        return EngineProfile(
            family=EngineFamily.FAMILY_A,
            variant=variant,
            version_guess=variant.value,
            root_dir=root,
            client_dir=client_dir,
            server_dir=server_dir,
            graphics_dir=graphics_dir,
            music_dir=music_dir,
            sound_dir=sound_dir,
            map_width=16,
            map_height=12,
            tile_width=32,
            tile_height=32,
            tileset_columns=7,
            sprite_width=32,
            sprite_height=32,
            sprite_layout=SpriteLayout.MEGA_STRIP_12,
            transparency_mode=trans_a,
            paperdoll_enabled=False,
            zero_tile_transparent=False,
            animation_layout="mega_row_32",
            compiled_only=compiled_only,
            confidence=confidence,
            notes=notes,
        )

    if variant in (EngineVariant.ELYSIUM_DIAMOND, EngineVariant.KONFUZE_DEBUGGED):
        maps_dir = find_child_ci(server_dir, "maps") if server_dir else None
        w, h, _, _ = _detect_family_b_or_ed_dims(server_dir, client_dir, maps_dir)
        if not ini_int(data_ini, "CONFIG", "Scrolling", 0) and (w, h) == (20, 15):
            w, h = 20, 14
        sprite_h = 64 if ini_int(data_ini, "CONFIG", "32x64", 0) == 1 else 32
        paperdoll = ini_int(data_ini, "CONFIG", "PaperDoll", 0) != 0
        return EngineProfile(
            family=EngineFamily.FAMILY_A,
            variant=variant,
            version_guess=variant.value,
            root_dir=root,
            client_dir=client_dir,
            server_dir=server_dir,
            graphics_dir=graphics_dir,
            music_dir=music_dir,
            sound_dir=sound_dir,
            map_width=w,
            map_height=h,
            tile_width=32,
            tile_height=32,
            tileset_columns=14,
            sprite_width=32,
            sprite_height=sprite_h,
            sprite_layout=SpriteLayout.MEGA_STRIP_12,
            transparency_mode=TransparencyMode.AUTO_TOP_LEFT,
            paperdoll_enabled=paperdoll,
            zero_tile_transparent=False,
            animation_layout="mega_row_32",
            compiled_only=compiled_only,
            confidence=confidence,
            notes=notes,
        )

    if variant.family == EngineFamily.FAMILY_B:
        maps_dir = find_child_ci(server_dir, "Maps") if server_dir else None
        w, h, _, _ = _detect_family_b_or_ed_dims(server_dir, client_dir, maps_dir)
        sprite_size_flag = ini_int(data_ini, "CONFIG", "SpriteSize", -1)
        if sprite_size_flag == 1:
            sw, sh = 32, 64
        elif sprite_size_flag == 2:
            sw, sh = 64, 64
        elif ini_int(data_ini, "CONFIG", "32x64", 0) == 1:
            sw, sh = 32, 64
        else:
            sw, sh = 32, 32
        paperdoll = ini_int(data_ini, "CONFIG", "PaperDoll", 0) != 0
        return EngineProfile(
            family=EngineFamily.FAMILY_B,
            variant=variant,
            version_guess=variant.value,
            root_dir=root,
            client_dir=client_dir,
            server_dir=server_dir,
            graphics_dir=graphics_dir,
            music_dir=music_dir,
            sound_dir=sound_dir,
            map_width=w,
            map_height=h,
            tile_width=32,
            tile_height=32,
            tileset_columns=14,
            sprite_width=sw,
            sprite_height=sh,
            sprite_layout=SpriteLayout.MEGA_STRIP_12,
            transparency_mode=TransparencyMode.AUTO_TOP_LEFT,
            paperdoll_enabled=paperdoll,
            zero_tile_transparent=False,
            animation_layout="mega_row_32",
            compiled_only=compiled_only,
            confidence=confidence,
            notes=notes,
        )

    # Family C defaults
    maps_dir = (
        find_path_ci(server_dir, "data", "maps") if server_dir else None
    ) or (find_child_ci(server_dir, "maps") if server_dir else None)
    _, mw, mh = _probe_eo_map_header(_largest_map_file(maps_dir))
    if mw <= 0 or mh <= 0:
        if variant in (EngineVariant.ECLIPSE_ORIGINS_422, EngineVariant.ECLIPSE_ORIGINS_432, EngineVariant.ECLIPSE_ORIGINS_434):
            mw, mh = 25, 20
        elif variant == EngineVariant.ECLIPSE_WORLDS_127:
            mw, mh = 26, 21
        elif variant in (EngineVariant.CRYSTALSHIRE_DE, EngineVariant.CRYSTALSHIRE_UPDATED, EngineVariant.SKYWYRE_3):
            mw, mh = 25, 19
        else:
            mw, mh = 15, 12

    if variant == EngineVariant.CRYSTALSHIRE_DE:
        trans = TransparencyMode.MAGENTA if gfx_ext != ".png" else TransparencyMode.ALPHA
        anim_layout = "grid_5col_192"
        spr_layout = SpriteLayout.PER_FILE_RMXP_4X4
    elif variant == EngineVariant.CRYSTALSHIRE_UPDATED:
        trans = TransparencyMode.ALPHA if gfx_ext == ".png" else TransparencyMode.MAGENTA
        anim_layout = "grid_5col_192"
        spr_layout = SpriteLayout.PER_FILE_RMXP_4X4
    elif variant == EngineVariant.ECLIPSE_WORLDS_127:
        trans = TransparencyMode.ALPHA if gfx_ext == ".png" else TransparencyMode.AUTO_TOP_LEFT
        anim_layout = "grid_5col_square"
        spr_layout = SpriteLayout.PER_FILE_RMXP_4X4
    elif variant == EngineVariant.SKYWYRE_3:
        trans = TransparencyMode.ALPHA if gfx_ext == ".png" else TransparencyMode.AUTO_TOP_LEFT
        anim_layout = "horizontal_strip"
        spr_layout = _infer_sprite_layout_from_chars(graphics_dir, SpriteLayout.PER_FILE_RMVX_3X4)
    elif variant in (EngineVariant.ECLIPSE_ORIGINS_20, EngineVariant.ECLIPSE_ORIGINS_23):
        trans = TransparencyMode.ALPHA if gfx_ext == ".png" else TransparencyMode.AUTO_TOP_LEFT
        anim_layout = "horizontal_strip"
        spr_layout = SpriteLayout.PER_FILE_RMXP_4X4
    else:
        trans = TransparencyMode.ALPHA if gfx_ext == ".png" else TransparencyMode.AUTO_TOP_LEFT
        anim_layout = "horizontal_strip"
        spr_layout = _infer_sprite_layout_from_chars(graphics_dir, SpriteLayout.PER_FILE_RMXP_4X4)
        # Check EO 4.x modular parts mode if characters/ is absent and body/ exists
        if variant in (
            EngineVariant.ECLIPSE_ORIGINS_422,
            EngineVariant.ECLIPSE_ORIGINS_432,
            EngineVariant.ECLIPSE_ORIGINS_434,
        ) and graphics_dir is not None:
            chars_d = find_child_ci(graphics_dir, "characters")
            body_d = find_child_ci(graphics_dir, "body")
            has_chars = chars_d is not None and any(chars_d.glob("*.*"))
            if not has_chars and body_d is not None:
                spr_layout = SpriteLayout.MODULAR_PARTS

    paperdoll = graphics_dir is not None and find_child_ci(graphics_dir, "paperdolls") is not None
    # Only EO 2.0 / 2.3 skip (x=0, y=0) tiles when rendering (modDirectDraw7.bas:560-563);
    # EO 3.0+, EO 4.x, CSDE, CSU, Skywyre 3, Final Frontier, and EW 1.2.7 all render (0, 0) whenever Tileset > 0.
    zero_tile_transparent = variant in (
        EngineVariant.ECLIPSE_ORIGINS_20,
        EngineVariant.ECLIPSE_ORIGINS_23,
    )

    return EngineProfile(
        family=EngineFamily.FAMILY_C,
        variant=variant,
        version_guess=variant.value,
        root_dir=root,
        client_dir=client_dir,
        server_dir=server_dir,
        graphics_dir=graphics_dir,
        music_dir=music_dir,
        sound_dir=sound_dir,
        map_width=mw,
        map_height=mh,
        tile_width=32,
        tile_height=32,
        tileset_columns=None,
        sprite_width=32,
        sprite_height=32,
        sprite_layout=spr_layout,
        transparency_mode=trans,
        paperdoll_enabled=paperdoll,
        zero_tile_transparent=zero_tile_transparent,
        animation_layout=anim_layout,
        compiled_only=compiled_only,
        confidence=confidence,
        notes=notes,
    )


def detect_engine(
    path: Path, variant_override: EngineVariant | None = None
) -> EngineProfile:
    """Detect the legacy VB6 engine family, variant, and asset layout of ``path``."""
    raw_path = Path(path).resolve()
    root = unwrap_project_root(raw_path)
    server_dir, client_dir, graphics_dir, music_dir, sound_dir = _locate_dirs(root)
    program_files = _program_files(root)
    compiled_only = _check_compiled_only(root, program_files)
    notes: list[str] = []
    if root != raw_path:
        notes.append(f"Unwrapped single-child archive folder -> {root.name}")

    if variant_override is not None and variant_override != EngineVariant.UNKNOWN:
        notes.append(f"Variant explicitly overridden to {variant_override.value}")
        return _build_profile_for_variant(
            variant_override,
            root,
            server_dir,
            client_dir,
            graphics_dir,
            music_dir,
            sound_dir,
            compiled_only,
            notes,
            confidence=1.0,
        )

    vbp_hints = _read_vbp_hints(program_files[".vbp"])
    gfx_ext = _detect_gfx_ext(graphics_dir)
    # The names of the game's own folders. What lies above them says nothing about the engine.
    path_hint_lower = " ".join((raw_path.name, *root.relative_to(raw_path).parts)).lower()

    # Common directory probes
    srv = server_dir or root
    cli = client_dir or root
    srv_data = find_child_ci(srv, "data")
    data_base = srv_data if (srv_data is not None and srv_data.is_dir()) else srv

    maps_dir = find_child_ci(data_base, "maps")
    items_dir = find_child_ci(data_base, "items")
    npcs_dir = find_child_ci(data_base, "npcs")
    shops_dir = find_child_ci(data_base, "shops")
    spells_dir = find_child_ci(data_base, "spells")
    resources_dir = find_child_ci(data_base, "resources")
    classes_dir = find_child_ci(data_base, "classes")
    scripts_dir = find_child_ci(srv, "scripts")
    core_files_dir = find_child_ci(srv, "Core Files")

    item_sizes = _collect_dat_sizes(items_dir)
    npc_sizes = _collect_dat_sizes(npcs_dir)
    shop_sizes = _collect_dat_sizes(shops_dir)
    spell_sizes = _collect_dat_sizes(spells_dir)
    res_sizes = _collect_dat_sizes(resources_dir)
    map_sizes = _collect_dat_sizes(maps_dir)
    cli_maps_dir = find_child_ci(cli, "maps")
    cli_map_sizes = _collect_dat_sizes(cli_maps_dir)

    # ---- Stage 1: Unambiguous Family A signatures ----
    # 1. PlayerWorlds 1.4.2
    if (
        find_child_ci(srv, "StartAreas.ini") is not None
        or (scripts_dir is not None and find_child_ci(scripts_dir, "Main.as") is not None)
        or find_child_ci(cli, "msg.pw") is not None
    ):
        notes.append("Matched PlayerWorlds signature (StartAreas.ini / Main.as / msg.pw)")
        return _build_profile_for_variant(
            EngineVariant.PLAYERWORLDS_142,
            root, server_dir, client_dir, graphics_dir, music_dir, sound_dir,
            compiled_only, notes, confidence=0.99,
        )

    # 2. Konfuze Classic
    if core_files_dir is not None and find_child_ci(core_files_dir, "classes.ini") is not None:
        notes.append("Matched Konfuze Classic signature (Core Files/classes.ini)")
        return _build_profile_for_variant(
            EngineVariant.KONFUZE_CLASSIC,
            root, server_dir, client_dir, graphics_dir, music_dir, sound_dir,
            compiled_only, notes, confidence=0.98,
        )

    # 3. Root INI entity family (Midgard Classic vs MS 3.0.3)
    has_root_inis = (
        find_child_ci(srv, "items.ini") is not None
        and find_child_ci(srv, "npcs.ini") is not None
        and find_child_ci(srv, "classes.ini") is not None
    )
    if has_root_inis:
        all_ms_sizes = map_sizes | cli_map_sizes
        if (
            "midgard" in path_hint_lower
            or 2931 in all_ms_sizes
            or 2939 in all_ms_sizes
            or find_child_ci(root, "Midgard Client") is not None
        ):
            notes.append(f"Matched Midgard Classic (INI entities + map sizes {sorted(all_ms_sizes)[:4]})")
            return _build_profile_for_variant(
                EngineVariant.MIDGARD_CLASSIC,
                root, server_dir, client_dir, graphics_dir, music_dir, sound_dir,
                compiled_only, notes, confidence=0.97,
            )
        notes.append(f"Matched Mirage Source 3.0.3 (root entity INIs + map sizes {sorted(all_ms_sizes)[:4]})")
        return _build_profile_for_variant(
            EngineVariant.MS303,
            root, server_dir, client_dir, graphics_dir, music_dir, sound_dir,
            compiled_only, notes, confidence=0.96,
        )

    # ---- Stage 2: Family C (EO / CSDE / CSU / EW / Skywyre / Final Frontier) ----
    has_eo_data_layout = srv_data is not None and srv_data.is_dir() and (
        maps_dir is not None or items_dir is not None or find_child_ci(srv_data, "classes.ini") is not None
    )
    if has_eo_data_layout:
        # 2a. Eclipse Worlds 1.2.7: pure numeric filenames (data/maps/1.dat + data/classes/1.dat)
        if (
            _has_pure_numeric_dat(maps_dir)
            or _has_pure_numeric_dat(classes_dir)
            or 417 in item_sizes
            or 613 in npc_sizes
            or 746 in shop_sizes
        ):
            notes.append("Matched Eclipse Worlds 1.2.7 (pure numeric .dat filenames / binary classes)")
            return _build_profile_for_variant(
                EngineVariant.ECLIPSE_WORLDS_127,
                root, server_dir, client_dir, graphics_dir, music_dir, sound_dir,
                compiled_only, notes, confidence=0.99,
            )

        # 2b. Crystalshire Updated: split data/maps/map*.ini + map*.dat
        has_map_ini = maps_dir is not None and any(maps_dir.glob("map*.ini"))
        if has_map_ini or 394 in item_sizes or 584 in shop_sizes or 557 in npc_sizes:
            notes.append("Matched Crystalshire Updated (split map*.ini + raw tile .dat / 394B items)")
            return _build_profile_for_variant(
                EngineVariant.CRYSTALSHIRE_UPDATED,
                root, server_dir, client_dir, graphics_dir, music_dir, sound_dir,
                compiled_only, notes, confidence=0.99,
            )

        # 2c. Crystalshire DE
        has_convs = find_child_ci(srv_data, "convs") is not None
        eo_probe, _, _ = _probe_eo_map_header(_largest_map_file(maps_dir))
        if has_convs or 553 in npc_sizes or 380 in spell_sizes or eo_probe == "csde":
            notes.append("Matched Crystalshire DE (convs/ / 553B NPC / 79B+BossNpc map)")
            return _build_profile_for_variant(
                EngineVariant.CRYSTALSHIRE_DE,
                root, server_dir, client_dir, graphics_dir, music_dir, sound_dir,
                compiled_only, notes, confidence=0.99,
            )

        # 2d. Skywyre 3
        if 476 in item_sizes or 399 in npc_sizes or 394 in spell_sizes or 119 in res_sizes:
            notes.append("Matched Skywyre 3 (476B item / 399B NPC / 394B spell / 119B resource)")
            return _build_profile_for_variant(
                EngineVariant.SKYWYRE_3,
                root, server_dir, client_dir, graphics_dir, music_dir, sound_dir,
                compiled_only, notes, confidence=0.99,
            )

        # 2e. Eclipse: The Final Frontier
        if (
            1427 in item_sizes
            or 1459 in item_sizes
            or 473 in npc_sizes
            or 151 in res_sizes
            or "final_frontier" in path_hint_lower
            or "final-frontier" in path_hint_lower
        ):
            notes.append("Matched Eclipse: The Final Frontier (1427/1459B item / 473B NPC / 151B resource)")
            return _build_profile_for_variant(
                EngineVariant.FINAL_FRONTIER,
                root, server_dir, client_dir, graphics_dir, music_dir, sound_dir,
                compiled_only, notes, confidence=0.99,
            )

        # 2f. Eclipse Origins 4.x (4.2.2 vs 4.3.2 vs 4.3.4)
        has_root_options = find_child_ci(srv, "options.ini") is not None
        has_projectiles = find_child_ci(srv_data, "projectiles") is not None
        has_zones = find_child_ci(srv_data, "zones") is not None
        if 511 in item_sizes or 228 in npc_sizes or 232 in npc_sizes or has_projectiles or has_zones or has_root_options or eo_probe == "eo4":
            if 232 in npc_sizes or (
                vbp_hints.get("minorver") == "3" and vbp_hints.get("revisionver") == "2"
            ):
                variant = EngineVariant.ECLIPSE_ORIGINS_432
                notes.append("Matched Eclipse Origins 4.3.2 (232B NPC / 511B item / +4 ITEM_TYPE shift)")
            elif "4.3.4" in path_hint_lower or "4_3_4" in path_hint_lower:
                variant = EngineVariant.ECLIPSE_ORIGINS_434
                notes.append("Matched Eclipse Origins 4.3.4 release (511B item / 228B NPC / EO 4.2.2 item enum)")
            else:
                variant = EngineVariant.ECLIPSE_ORIGINS_422
                notes.append("Matched Eclipse Origins 4.2.2 (511B item / 228B NPC / ExTile maps)")
            return _build_profile_for_variant(
                variant,
                root, server_dir, client_dir, graphics_dir, music_dir, sound_dir,
                compiled_only, notes, confidence=0.98,
            )

        # 2g. Eclipse Origins 3.0 vs 2.3 vs 2.0
        has_eventdata = maps_dir is not None and any(maps_dir.glob("*_eventdata.dat"))
        if eo_probe == "eo30" or (has_eventdata and (gfx_ext == ".png" or vbp_hints.get("dx8") == "1")):
            notes.append("Matched Eclipse Origins 3.0 (165B map hdr / Autotiles + Data4 / PNG alpha)")
            return _build_profile_for_variant(
                EngineVariant.ECLIPSE_ORIGINS_30,
                root, server_dir, client_dir, graphics_dir, music_dir, sound_dir,
                compiled_only, notes, confidence=0.98,
            )
        if eo_probe == "eo23" or has_eventdata:
            notes.append("Matched Eclipse Origins 2.3 (89B map hdr + *_eventdata.dat)")
            return _build_profile_for_variant(
                EngineVariant.ECLIPSE_ORIGINS_23,
                root, server_dir, client_dir, graphics_dir, music_dir, sound_dir,
                compiled_only, notes, confidence=0.97,
            )

        # Require positive EO 2.0 evidence before claiming ECLIPSE_ORIGINS_20 so
        # custom Mirage Source 4 prototypes (e.g. ms4dmba 3699B maps / 29B items,
        # robin.pokemon_origins 5144B maps / 72B items) are not misclassified.
        has_eo2_evidence = (
            eo_probe == "eo20"
            or 374 in item_sizes
            or 187 in npc_sizes
            or 504 in shop_sizes
            or 368 in spell_sizes
            or 111 in res_sizes
            or (not map_sizes and not item_sizes and find_child_ci(srv_data, "classes.ini") is not None)
        )
        if has_eo2_evidence:
            notes.append("Matched Eclipse Origins 2.0 (69B map hdr / 374B item / 187B NPC)")
            return _build_profile_for_variant(
                EngineVariant.ECLIPSE_ORIGINS_20,
                root, server_dir, client_dir, graphics_dir, music_dir, sound_dir,
                compiled_only, notes, confidence=0.95,
            )
        notes.append(
            f"Unrecognized Mirage Source 4 / custom data/ layout "
            f"(map sizes={sorted(map_sizes)[:3]}, item sizes={sorted(item_sizes)[:3]})"
        )

    # ---- Stage 3: Family A (Elysium Diamond) vs Family B (TE / EE / ES / Eight Destinies) ----
    data_ini_p = find_child_ci(srv, "Data.ini")
    data_ini = read_ini_file(data_ini_p) if (data_ini_p and data_ini_p.is_file()) else {}

    # 3a. Eight Destinies (Elysium/EE1.0 custom elemental fork)
    if (
        312 in item_sizes
        or 5981 in shop_sizes
        or 1111 in npc_sizes
        or 466 in npc_sizes
        or 101 in spell_sizes
        or "eight_destinies" in path_hint_lower
        or "eight destinies" in ini_str(data_ini, "CONFIG", "GameName", "").lower()
    ):
        notes.append("Matched Eight Destinies (312B item / 5981B shop / 1111B NPC / 101B spell)")
        return _build_profile_for_variant(
            EngineVariant.EIGHT_DESTINIES,
            root, server_dir, client_dir, graphics_dir, music_dir, sound_dir,
            compiled_only, notes, confidence=0.99,
        )

    # 3b. Elysium Diamond 3.2.0 / 3.3.0
    # Note: Total Eclipse 1.0 also has Classes/info.ini, but TE 1.0 uses 0-based Class0.ini,
    # Data.ini key "32x64", and 68B Byte-set tiles (not Elysium's 95B Long-set tiles).
    has_classes_info = classes_dir is not None and find_child_ci(classes_dir, "info.ini") is not None
    has_class0 = classes_dir is not None and find_child_ci(classes_dir, "Class0.ini") is not None
    has_32x64_key = "32x64" in data_ini.get("config", {})
    has_speech_dir = find_child_ci(srv, "speech") is not None
    _, _, dyn_off, est_stride = _detect_family_b_or_ed_dims(server_dir, client_dir, maps_dir)
    if (
        has_speech_dir
        or 244 in item_sizes
        or 6557 in shop_sizes
        or (has_classes_info and not has_class0 and not has_32x64_key)
        or (est_stride is not None and est_stride >= 90 and dyn_off is not None and dyn_off >= 70)
    ):
        notes.append("Matched Elysium Diamond 3.2/3.3 (Classes/info.ini / 244B item / 95B+ tile stride)")
        return _build_profile_for_variant(
            EngineVariant.ELYSIUM_DIAMOND,
            root, server_dir, client_dir, graphics_dir, music_dir, sound_dir,
            compiled_only, notes, confidence=0.98,
        )

    # 3c. Eclipse Stable
    has_main_ess = scripts_dir is not None and find_child_ci(scripts_dir, "Main.ess") is not None
    has_es_keys = bool(
        ini_str(data_ini, "CONFIG", "GameVersion", "")
        or ini_str(data_ini, "CONFIG", "WalkFix", "")
    )
    if has_main_ess or has_es_keys or 325 in shop_sizes:
        notes.append("Matched Eclipse Stable (Main.ess / GameVersion / 325B Long ShopItemRec)")
        return _build_profile_for_variant(
            EngineVariant.ECLIPSE_STABLE,
            root, server_dir, client_dir, graphics_dir, music_dir, sound_dir,
            compiled_only, notes, confidence=0.99,
        )

    # 3d. Total Eclipse 1.0 / Eclipse Evolution 1.0
    if (
        has_32x64_key
        or 252 in item_sizes
        or 7613 in shop_sizes
        or (dyn_off is not None and dyn_off >= 70 and est_stride is not None and 64 <= est_stride <= 80)
        or "eclipsetotal" in path_hint_lower
    ):
        variant = (
            EngineVariant.TOTAL_ECLIPSE_10
            if (compiled_only or has_32x64_key or "total" in path_hint_lower)
            else EngineVariant.ECLIPSE_EVOLUTION_10
        )
        notes.append(f"Matched {variant.value} (EE 1.0 MapRec dyn desc @ {dyn_off}, ~{est_stride}B/tile)")
        return _build_profile_for_variant(
            variant,
            root, server_dir, client_dir, graphics_dir, music_dir, sound_dir,
            compiled_only, notes, confidence=0.96,
        )

    # 3e. Eclipse Evolution 2.7 / 2.8
    # Guard against compact-tile custom Konfuze/Mirage forks (e.g. Deloria: 31B/tile, 72B items)
    is_compact_custom_fork = (
        (est_stride is not None and est_stride < 55)
        or (72 in item_sizes and 254 not in item_sizes)
    )
    if (
        not is_compact_custom_fork
        and (
            has_class0
            or 175 in shop_sizes
            or 254 in item_sizes
            or 287 in npc_sizes
            or (dyn_off is not None and (est_stride is None or est_stride >= 60))
        )
    ):
        variant = (
            EngineVariant.ECLIPSE_EVOLUTION_28
            if ("2.8" in path_hint_lower or "2_8" in path_hint_lower)
            else EngineVariant.ECLIPSE_EVOLUTION_27
        )
        notes.append(f"Matched {variant.value} (175B shop / 254B item / 287B NPC / dyn desc @ {dyn_off})")
        return _build_profile_for_variant(
            variant,
            root, server_dir, client_dir, graphics_dir, music_dir, sound_dir,
            compiled_only, notes, confidence=0.97,
        )
    if is_compact_custom_fork:
        notes.append(
            f"Unrecognized compact-tile Mirage/Konfuze derivative "
            f"(est_stride={est_stride}B/tile, item sizes={sorted(item_sizes)[:3]})"
        )

    # ---- Stage 4: Source-only / pre-first-run Family C checkouts (e.g., EW 1.2.7, EO 4.3.2) ----
    if find_child_ci(cli, "bass.dll") is not None or "eclipse worlds" in vbp_hints.get("title", "").lower() or "eclipseworlds" in path_hint_lower:
        notes.append("Matched Eclipse Worlds 1.2.7 (source/client layout with bass.dll)")
        return _build_profile_for_variant(
            EngineVariant.ECLIPSE_WORLDS_127,
            root, server_dir, client_dir, graphics_dir, music_dir, sound_dir,
            compiled_only, notes, confidence=0.92,
        )

    srv_const = find_path_ci(srv, "src", "modConstants.bas")
    if srv_const is not None and srv_const.is_file():
        try:
            const_txt = srv_const.read_text(encoding="cp1252", errors="replace")
        except OSError:
            const_txt = ""
        if "FILE_LENGTH" in const_txt and "NAME_LENGTH As Byte = 21" in const_txt:
            notes.append("Matched Eclipse Worlds 1.2.7 (source modConstants.bas)")
            return _build_profile_for_variant(
                EngineVariant.ECLIPSE_WORLDS_127,
                root, server_dir, client_dir, graphics_dir, music_dir, sound_dir,
                compiled_only, notes, confidence=0.92,
            )
        if "ITEM_TYPE_COAT" in const_txt and "ITEM_TYPE_FURNITURE" in const_txt:
            notes.append("Matched Eclipse Origins 4.3.2 (source modConstants.bas ITEM_TYPE_COAT + FURNITURE)")
            return _build_profile_for_variant(
                EngineVariant.ECLIPSE_ORIGINS_432,
                root, server_dir, client_dir, graphics_dir, music_dir, sound_dir,
                compiled_only, notes, confidence=0.92,
            )
        if "ITEM_TYPE_FURNITURE" in const_txt:
            notes.append("Matched Eclipse Origins 4.2.2 (source modConstants.bas ITEM_TYPE_FURNITURE)")
            return _build_profile_for_variant(
                EngineVariant.ECLIPSE_ORIGINS_422,
                root, server_dir, client_dir, graphics_dir, music_dir, sound_dir,
                compiled_only, notes, confidence=0.90,
            )

    # 3f. XtremeWorlds / fallback
    if "xtremeworlds" in path_hint_lower or "xtreme" in vbp_hints.get("title", "").lower():
        notes.append("Matched XtremeWorlds source")
        return _build_profile_for_variant(
            EngineVariant.XTREMEWORLDS,
            root, server_dir, client_dir, graphics_dir, music_dir, sound_dir,
            compiled_only, notes, confidence=0.80,
        )

    notes.append("Could not definitively fingerprint engine; returning UNKNOWN profile")
    return EngineProfile(
        family=EngineFamily.UNKNOWN,
        variant=EngineVariant.UNKNOWN,
        root_dir=root,
        client_dir=client_dir,
        server_dir=server_dir,
        graphics_dir=graphics_dir,
        music_dir=music_dir,
        sound_dir=sound_dir,
        compiled_only=compiled_only,
        confidence=0.0,
        notes=notes,
    )
