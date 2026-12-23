"""A whole conversion, the same for the command line and for the window."""

from __future__ import annotations

import uuid
from pathlib import Path

from .assets import DEFAULT_MAX_TILESET_HEIGHT, convert_assets
from .assets.audio import resolve_music_dir, resolve_sound_dir
from .assets.graphics import resolve_graphics_dir
from .detect import detect_engine
from .intersect.writer import write_intersect_project
from .ir import (
    ConversionReport,
    EngineProfile,
    EngineVariant,
    EventCommandKind,
    LegacyProject,
)
from .parsers import parse_legacy_project
from .progress import Progress, silent

# Short names of engines, next to the names of all variants
_ALIASES: dict[str, EngineVariant] = {
    "ms3": EngineVariant.MS303,
    "pw": EngineVariant.PLAYERWORLDS_142,
    "playerworlds": EngineVariant.PLAYERWORLDS_142,
    "ee": EngineVariant.ECLIPSE_EVOLUTION_27,
    "eclipse_evolution": EngineVariant.ECLIPSE_EVOLUTION_27,
    "es": EngineVariant.ECLIPSE_STABLE,
    "eo": EngineVariant.ECLIPSE_ORIGINS_30,
    "eclipse_origins": EngineVariant.ECLIPSE_ORIGINS_30,
    "ew": EngineVariant.ECLIPSE_WORLDS_127,
    "csde": EngineVariant.CRYSTALSHIRE_DE,
}
# A family alone: what was detected if it belongs there, otherwise the family's main engine
_FAMILIES: dict[str, EngineVariant] = {
    "a": EngineVariant.MS303,
    "b": EngineVariant.ECLIPSE_STABLE,
    "c": EngineVariant.ECLIPSE_ORIGINS_30,
}


class UnknownEngineError(ValueError):
    """Nobody knows an engine of this name."""


def recognise(game: Path, engine: str | None = None) -> EngineProfile:
    """Detect the engine of a game, or build the profile of the one that ``engine`` names."""
    if not engine:
        return detect_engine(game)
    name = engine.strip().lower()
    family = name.removeprefix("family_")
    if family in _FAMILIES:
        detected = detect_engine(game)
        if detected.variant.family == _FAMILIES[family].family:
            return detected
        variant = _FAMILIES[family]
    elif name in _ALIASES:
        variant = _ALIASES[name]
    else:
        try:
            variant = EngineVariant(name)
        except ValueError:
            known = ", ".join(v.value for v in EngineVariant if v != EngineVariant.UNKNOWN)
            raise UnknownEngineError(f"Unknown engine {engine!r}. Known are: {known}") from None
    return detect_engine(game, variant_override=variant)


def find_game(folder: Path) -> Path:
    """The game's own folder, if somebody picked one just beside it.

    That happens easily: many games came in a folder inside a folder, and the client or the server
    alone looks like the game, too.
    """
    for candidate in (folder, *list(folder.parents)[:2]):
        game = _both_halves(candidate)
        if _is_known(game):
            return game
    inside = games_inside(folder)
    return inside[0] if len(inside) == 1 else folder


def games_inside(folder: Path) -> list[Path]:
    """The folders of this one that hold a game of their own."""
    return [child for child in _subfolders(folder).values() if _is_known(child)]


def is_empty(project: LegacyProject) -> bool:
    """There is nothing to convert: this is no game at all, or only the source code of an engine."""
    profile = project.profile
    records = (
        project.maps, project.items, project.npcs, project.shops, project.spells,
        project.resources, project.classes,
    )
    folders = (
        resolve_graphics_dir(profile), resolve_music_dir(profile), resolve_sound_dir(profile)
    )
    return not any(records) and not any(folders)


def _both_halves(folder: Path) -> Path:
    """The folder around it, if this is a client that has its server next to it, or the reverse."""
    name = folder.name.lower()
    for half, other in (("client", "server"), ("server", "client")):
        if half in name and any(other in sibling for sibling in _subfolders(folder.parent)):
            return folder.parent
    return folder


def _subfolders(folder: Path) -> dict[str, Path]:
    try:
        children = sorted(child for child in folder.iterdir() if child.is_dir())
    except OSError:
        return {}
    return {child.name.lower(): child for child in children[:50]}


def _is_known(folder: Path) -> bool:
    return detect_engine(folder).variant != EngineVariant.UNKNOWN


def database_of(output: Path) -> Path:
    """Where a converted game keeps its database. If it exists, converting again replaces it."""
    return output / "Server" / "resources" / "gamedata.db"


def is_inside(output: Path, game: Path) -> bool:
    """The old game stays untouched, so the new one must not go into its folder."""
    return output == game or game in output.parents


def suggest_output(game: Path, around: Path | None = None) -> Path:
    """A folder next to the old game, or in ``around``, that holds no converted game yet."""
    if around is None:
        around = game.parent if _is_writable(game.parent) else Path.home()
    name, number = f"{game.name or 'Game'} for Intersect", 1
    output = around / name
    while database_of(output).exists():
        number += 1
        output = around / f"{name} {number}"
    return output


def _is_writable(folder: Path) -> bool:
    """Not everybody may write to ``C:\\Program Files``, and nobody to a CD."""
    attempt = folder / f"OpenEcliptic {uuid.uuid4()}"  # tempfile hangs there until Python 3.11
    try:
        attempt.mkdir()
        attempt.rmdir()
    except OSError:
        return False
    return True


def output_in(chosen: Path, game: Path) -> Path:
    """Where the new game goes if somebody chooses this folder.

    Whoever takes the desktop wants it on the desktop, and not mixed with what is there.
    """
    try:
        is_full = any(chosen.iterdir())
    except OSError:  # It does not exist yet. If it is closed to us, converting will say so
        is_full = False
    if is_full and not database_of(chosen).exists():
        return suggest_output(game, chosen)
    return chosen


def count_staff_events(project: LegacyProject) -> int:
    """How many story commands would make a player a moderator or an admin."""
    return sum(
        command.kind == EventCommandKind.SET_ACCESS and command.data[0] > 0
        for m in project.maps.values()
        for event in m.events
        for page in event.pages
        for commands in page.lists.values()
        for command in commands
    )


def convert(
    project: LegacyProject,
    output: Path,
    *,
    overwrite: bool = False,
    keep_staff_events: bool = False,
    soundfont: Path | None = None,
    keep_midi: bool = False,
    skip_audio: bool = False,
    color_key: str | None = None,
    max_assets: int | None = None,
    max_tileset_height: int = DEFAULT_MAX_TILESET_HEIGHT,
    compress_maps: bool = True,
    editor_copy: bool = True,
    verify: bool = True,
    progress: Progress = silent,
) -> ConversionReport:
    """Turn a parsed game into an Intersect project in ``output``."""
    manifest = convert_assets(
        project.profile,
        output / "Client" / "resources",
        color_key=color_key,
        skip_audio=skip_audio,
        max_assets=max_assets,
        max_tileset_height=max_tileset_height,
        soundfont=soundfont,
        keep_midi=keep_midi,
        progress=progress,
    )
    return write_intersect_project(
        project,
        manifest,
        output,
        compress_maps=compress_maps,
        mirror_editor_resources=editor_copy,
        verify=verify,
        overwrite=overwrite,
        keep_staff_events=keep_staff_events,
        progress=progress,
    )


__all__ = [
    "UnknownEngineError",
    "convert",
    "count_staff_events",
    "database_of",
    "find_game",
    "games_inside",
    "is_empty",
    "is_inside",
    "output_in",
    "parse_legacy_project",
    "recognise",
    "suggest_output",
]
