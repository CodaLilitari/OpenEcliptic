"""Writes a complete Intersect v0.8.0-beta project from a parsed legacy game."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from .. import __version__
from ..ir import AssetManifest, ConversionReport, LegacyClass, LegacyMap, LegacyProject
from ..progress import Progress, Step, silent
from . import records
from .animated_tiles import AnimatedTiles
from .boot_points import write_boot_points
from .config import build_client_config, build_server_config
from .layout import MAX_MAP_SIZE, MIN_MAP_SIZE, MapLayout, choose_map_size
from .maps import MapWriter, used_layers
from .missing_files import missing_files
from .schema import init_gamedata_db, sql_guid
from .session import BuildSession, GuidAllocator, compact_json
from .spell_icons import add_missing_spell_icons
from .verify import verify_gamedata_db

_MEDIA_FOLDERS = (
    "tilesets",
    "entities",
    "paperdolls",
    "items",
    "spells",
    "animations",
    "faces",
    "fogs",
    "images",
    "resources",
    "gui",
    "misc",
    "sounds",
    "music",
)


class OutputExistsError(FileExistsError):
    """The output folder already holds a game database."""


def write_intersect_project(
    project: LegacyProject,
    manifest: AssetManifest,
    output_dir: Path | str,
    *,
    compress_maps: bool = True,
    mirror_editor_resources: bool = True,
    verify: bool = True,
    overwrite: bool = False,
    keep_staff_events: bool = False,
    progress: Progress = silent,
) -> ConversionReport:
    """Write ``Server/``, ``Client/`` and ``Editor/`` for a parsed game.

    An existing ``gamedata.db`` is only replaced with ``overwrite=True``: it may hold work done
    in the Intersect editor since the last conversion. Events that make players staff are left out
    unless ``keep_staff_events=True``.
    """
    out_root = Path(output_dir)
    server_res = out_root / "Server" / "resources"
    client_res = out_root / "Client" / "resources"
    editor_res = out_root / "Editor" / "resources"
    db_path = server_res / "gamedata.db"
    if db_path.exists() and not overwrite:
        raise OutputExistsError(
            f"{db_path} already exists. Converting again would replace it, with everything that "
            "was changed in the Intersect editor. Choose another folder or allow overwriting."
        )
    server_res.mkdir(parents=True, exist_ok=True)
    client_res.mkdir(parents=True, exist_ok=True)

    warnings: list[str] = list(project.warnings) + list(manifest.warnings)
    warnings += missing_files(project, manifest)
    _fill_empty_project(project, manifest, warnings)

    size = choose_map_size(project.maps.values())
    layers = used_layers(project.maps)
    guids = GuidAllocator(
        f"{project.profile.variant.value}:{project.game_name or project.profile.root_dir.name}"
    )
    # Under another name until it is complete: a conversion that fails must not cost a good database
    unfinished = server_res / "gamedata.db.unfinished"
    conn = init_gamedata_db(unfinished, overwrite=True)
    try:
        session = BuildSession(project, manifest, conn, guids)
        session.warnings = warnings
        session.equip_slots = records.equipment_slots(project.items.values())
        session.tool_types = project.tool_names or records.DEFAULT_TOOL_TYPES
        session.layout = MapLayout(project.maps, size, guids.get)
        session.events.locate = session.layout.locate
        session.events.keep_staff_events = keep_staff_events
        _note_layout(session.layout, warnings)

        records.write_animations(session)
        add_missing_spell_icons(session, client_res)
        records.write_spells(session)
        records.write_items(session)
        records.write_npcs(session)
        records.write_shops(session)
        records.write_resources(session)
        animated = AnimatedTiles(
            client_res / "tilesets",
            project.profile.tile_width or 32,
            project.profile.tile_height or 32,
        )
        map_writer = MapWriter(
            session, session.layout, [*layers[0], *layers[1], *layers[2]], animated,
            compress=compress_maps,
        )
        map_writer.write_all(progress)
        _note_staff_events(session.events.staff_events, warnings)
        write_boot_points(session)
        animated.save()
        records.write_classes(session, project.classes)
        records.write_variables(session)
        records.note_dead_stats(session)
        _write_tilesets(session)
        _write_daylight(session)
        conn.commit()
        conn.close()
        _replace_database(unfinished, db_path)
    finally:
        conn.close()
        unfinished.unlink(missing_ok=True)

    progress(Step.CHECK, 0, 1)
    server_config = build_server_config(
        project,
        map_width=size[0],
        map_height=size[1],
        equip_slots=session.equip_slots,
        tool_types=session.tool_types,
        layers=layers,
        max_stat=session.highest_stat,
    )
    _write_json(server_res / "config.json", server_config)
    formulas = project.combat.formulas()
    if formulas:
        _write_json(server_res / "formulas.json", formulas)
    _write_json(client_res / "config.json", build_client_config(manifest, project.menu_music))
    if mirror_editor_resources:
        _mirror_client_to_editor(client_res, editor_res)

    errors: list[str] = []
    passed = True
    if verify:
        has_media = any(
            (client_res / d).is_dir() and any((client_res / d).iterdir())
            for d in ("tilesets", "entities", "items", "paperdolls", "animations", "resources")
        )
        result = verify_gamedata_db(
            db_path,
            client_resources_dir=client_res if has_media else None,
            check_assets_exist=has_media,
        )
        passed = result.passed
        errors.extend(result.errors)
        warnings.extend(result.warnings)

    still_midi = {f"{Path(name).stem}.ogg" for name in manifest.unconverted_midi}
    report = ConversionReport(
        source_dir=str(project.profile.root_dir),
        output_dir=str(out_root),
        engine_family=project.profile.family.value,
        engine_variant=project.profile.variant.value,
        version_guess=project.profile.version_guess,
        counts={
            "tilesets": len(session.tilesets),
            "maps": sum(len(c) for c in session.layout.chunks.values()),
            "events": session.event_count,
            "items": len(project.items),
            "npcs": len(project.npcs),
            "shops": len(project.shops),
            "spells": len(project.spells),
            "resources": len(project.resources),
            "animations": len(project.animations),
            "classes": len(project.classes),
        },
        asset_counts={
            "tilesets": len(session.tilesets),
            "animated_tiles": len(animated),
            "sprites": len(manifest.sprites) + len(manifest.big_sprites),
            "items": len(manifest.items),
            "paperdolls": len(manifest.paperdolls),
            "animations": len(manifest.animations),
            "spell_icons": len(manifest.spell_icons),
            "faces": len(manifest.faces),
            "fogs": len(manifest.fogs),
            "resources": len(manifest.resources),
            "music": len(set(manifest.music.values()) - still_midi),
            "sounds": len(set(manifest.sounds.values())),
            "unconverted_midi": len(manifest.unconverted_midi),
        },
        warnings=warnings,
        errors=errors,
        not_converted=project.losses.entries(),
        verification_passed=passed,
        converter_version=__version__,
        metadata={
            "intersect_map_width": size[0],
            "intersect_map_height": size[1],
            "tile_width": project.profile.tile_width,
            "tile_height": project.profile.tile_height,
            "equipment_slots": session.equip_slots,
            "combat_rules": project.combat.name,
            "gamedata_db": str(db_path),
            "server_config": str(server_res / "config.json"),
        },
    )
    _write_json(out_root / "conversion_report.json", report.to_dict())
    (out_root / "CONVERSION_REPORT.md").write_text(report.to_markdown(), encoding="utf-8")
    progress(Step.CHECK, 1, 1)
    return report


def _fill_empty_project(
    project: LegacyProject, manifest: AssetManifest, warnings: list[str]
) -> None:
    """Without a map or a class, Intersect would create its own on the first start."""
    if not project.maps:
        warnings.append("No maps found in the source. An empty starting map was added.")
        width = max(MIN_MAP_SIZE, min(MAX_MAP_SIZE, project.profile.map_width))
        height = max(MIN_MAP_SIZE, min(MAX_MAP_SIZE, project.profile.map_height))
        project.maps[1] = LegacyMap(index=1, name="Starter Map", width=width, height=height)
    if not project.classes:
        warnings.append("No classes found in the source. A class 'Adventurer' was added.")
        first = project.maps[min(project.maps)]
        project.classes[1] = LegacyClass(
            index=1,
            name="Adventurer",
            male_sprites=[min(manifest.sprites)] if manifest.sprites else [],
            spawn_map=first.index,
            spawn_x=first.width // 2,
            spawn_y=first.height // 2,
        )


def _note_layout(layout: MapLayout, warnings: list[str]) -> None:
    split = [m for m in layout.maps.values() if len(layout.chunks[m.index]) > 1]
    if split:
        names = ", ".join(f"{m.name or m.index} ({m.width}x{m.height})" for m in split[:5])
        warnings.append(
            f"{len(split)} map(s) were cut into pieces that join without a seam, because all "
            f"Intersect maps share one size ({layout.width}x{layout.height} here): {names}"
            + (" ..." if len(split) > 5 else "")
        )


def _note_staff_events(places: list[str], warnings: list[str]) -> None:
    if places:
        warnings.append(
            "Players become staff here, as in the original: "
            + "; ".join(dict.fromkeys(places))
            + ". Staff can ban players, and admins can also edit the game. Look at these events "
            "before you let strangers play."
        )


def _write_tilesets(session: BuildSession) -> None:
    for name, guid in sorted(session.tilesets.items()):
        session.insert("Tilesets", Id=sql_guid(guid), Name=name, TimeCreated=session.next_time())


def _write_daylight(session: BuildSession) -> None:
    """One row of settings for day and night: always bright, as in the old engines."""
    white = {"A": 255, "R": 255, "G": 255, "B": 255}
    session.insert(
        "Time",
        Id=sql_guid(session.guids.get("singleton", "daylight_cycle")),
        DaylightHues=compact_json([white, white]),
        RangeInterval=720,
        Rate=1.0,
        SyncTime=1,
    )


def _replace_database(new: Path, old: Path) -> None:
    for suffix in ("-wal", "-shm", "-journal"):  # SQLite would replay these into the new file
        old.with_name(old.name + suffix).unlink(missing_ok=True)
    os.replace(new, old)


def _write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def _mirror_client_to_editor(client_resources: Path, editor_resources: Path) -> None:
    """The editor needs its own copy of all pictures and sounds."""
    editor_resources.mkdir(parents=True, exist_ok=True)
    for folder in _MEDIA_FOLDERS:
        source, target = client_resources / folder, editor_resources / folder
        target.mkdir(parents=True, exist_ok=True)
        if not source.is_dir():
            continue
        for item in source.iterdir():
            if item.is_file():
                shutil.copy2(item, target / item.name)
