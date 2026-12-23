"""Command-line interface for OpenEcliptic (legacy PlayerWorlds/Eclipse -> Intersect converter)."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from openecliptic import __version__, job
from openecliptic.ir import ConversionReport
from openecliptic.intersect.verify import verify_gamedata_db
from openecliptic.progress import Progress, Step
from openecliptic.vb6_probe import probe_target

_SHOWN = 12  # Entries of a list on the screen. The report file has them all


def _cmd_inspect(args: argparse.Namespace) -> int:
    legacy_dir = Path(args.legacy_dir).resolve()
    if not legacy_dir.exists():
        print(f"Error: path does not exist: {legacy_dir}", file=sys.stderr)
        return 2

    try:
        profile = job.recognise(legacy_dir, args.family)
    except job.UnknownEngineError as exc:
        print(f"Error: --family: {exc}", file=sys.stderr)
        return 2
    project = job.parse_legacy_project(legacy_dir, profile=profile)
    probe = probe_target(legacy_dir)

    summary: dict[str, Any] = {
        "source_dir": str(legacy_dir),
        "family": profile.family.value,
        "variant": profile.variant.value,
        "version_guess": profile.version_guess,
        "confidence": profile.confidence,
        "compiled_only": profile.compiled_only,
        "map_dimensions": [profile.map_width, profile.map_height],
        "tile_dimensions": [profile.tile_width, profile.tile_height],
        "sprite_layout": profile.sprite_layout.value,
        "transparency_mode": profile.transparency_mode.value,
        "counts": {
            "maps": len(project.maps),
            "items": len(project.items),
            "npcs": len(project.npcs),
            "shops": len(project.shops),
            "spells": len(project.spells),
            "resources": len(project.resources),
            "animations": len(project.animations),
            "classes": len(project.classes),
            "scripts": len(project.scripts),
        },
        "profile_notes": list(profile.notes),
        "warnings": list(project.warnings),
        "executables": [
            {
                "path": e.path,
                "is_vb6": e.is_vb6,
                "compilation_mode": e.compilation_mode,
                "project_name": e.project_name,
                "runtime_imports": e.runtime_imports,
            }
            for e in probe.executables
        ],
        "modernization_notes": probe.modernization_notes,
    }

    if args.json:
        print(json.dumps(summary, indent=2))
        return 0

    print(f"OpenEcliptic Inspect: {legacy_dir}")
    print(f"  Engine     : {profile.family.value} / {profile.variant.value}"
          + (f" ({profile.version_guess})" if profile.version_guess else "")
          + f" [confidence={profile.confidence:.2f}]")
    print(f"  Map / Tile : {profile.map_width}x{profile.map_height} tiles ({profile.tile_width}x{profile.tile_height}px)")
    print(f"  Sprites    : {profile.sprite_layout.value} ({profile.sprite_width}x{profile.sprite_height}px), key={profile.transparency_mode.value}")
    print(f"  Compiled   : {'compiled-only (no .bas source)' if profile.compiled_only else 'source present'}")
    print("  Parsed Data:")
    for k, v in summary["counts"].items():
        print(f"    {k:12s}: {v}")
    if probe.executables:
        print(f"  VB6 Executables ({len(probe.executables)}):")
        for e in probe.executables:
            print(f"    - {Path(e.path).name}: vb6={e.is_vb6}, mode={e.compilation_mode}, imports={','.join(e.runtime_imports)}")
    if profile.notes:
        print("  Notes:")
        for note in profile.notes:
            print(f"    - {note}")
    if project.warnings:
        print(f"  Warnings ({len(project.warnings)}):")
        for w in project.warnings[:15]:
            print(f"    - {w}")
    return 0


def _cmd_probe_exe(args: argparse.Namespace) -> int:
    target = Path(args.target).resolve()
    if not target.exists():
        print(f"Error: path does not exist: {target}", file=sys.stderr)
        return 2

    summary = probe_target(target)
    if args.json:
        print(json.dumps(summary.to_dict(), indent=2))
        return 0

    print(f"OpenEcliptic VB6 Probe: {target}")
    print(f"  Executables scanned : {len(summary.executables)}")
    for exe in summary.executables:
        print(
            f"    - {Path(exe.path).name} ({exe.file_size:,} B): "
            f"vb6={exe.is_vb6}, mode={exe.compilation_mode}, "
            f"project={exe.project_name or '-'}, forms={exe.form_count}"
        )
        if exe.runtime_imports:
            print(f"      imports : {', '.join(exe.runtime_imports)}")
        if exe.color_key_hints:
            print(f"      colorkey: {', '.join(exe.color_key_hints)}")
        for note in exe.notes:
            print(f"      note    : {note}")
    print(f"  .dat/.map dirs      : {len(summary.dat_fingerprints)}")
    for fp in summary.dat_fingerprints:
        top_sizes = ", ".join(f"{sz}B×{cnt}" for sz, cnt in list(fp.size_histogram.items())[:5])
        print(f"    - {fp.directory}: {fp.file_count} files ({top_sizes})")
        for note in fp.notes:
            print(f"      {note}")
    for note in summary.modernization_notes:
        print(f"  Note: {note}")
    return 0


def _cmd_convert(args: argparse.Namespace) -> int:
    legacy_dir = Path(args.legacy_dir).resolve()
    out_dir = Path(args.output).resolve()
    if not legacy_dir.exists():
        print(f"Error: legacy directory does not exist: {legacy_dir}", file=sys.stderr)
        return 2

    if job.is_inside(out_dir, legacy_dir):
        print(
            f"Error: the output folder {out_dir} lies inside the legacy game. "
            "Choose a folder outside of it, so that the original stays untouched.",
            file=sys.stderr,
        )
        return 2
    existing = job.database_of(out_dir)
    if existing.exists() and not args.force:
        print(
            f"Error: {existing} already exists. Converting again would replace it, with "
            "everything that was changed in the Intersect editor. Choose another folder, or "
            "add --force to overwrite it.",
            file=sys.stderr,
        )
        return 2

    if args.soundfont and not args.soundfont.is_file():
        print(f"Error: there is no SoundFont at {args.soundfont}", file=sys.stderr)
        return 2

    try:
        profile = job.recognise(legacy_dir, args.family)
    except job.UnknownEngineError as exc:
        print(f"Error: --family: {exc}", file=sys.stderr)
        return 2
    project = job.parse_legacy_project(legacy_dir, profile=profile)
    try:
        report = job.convert(
            project,
            out_dir,
            overwrite=args.force,
            keep_staff_events=args.keep_staff_events,
            soundfont=args.soundfont,
            keep_midi=args.keep_midi,
            skip_audio=args.skip_audio,
            color_key=args.color_key,
            max_assets=args.max_assets,
            max_tileset_height=args.max_tileset_height,
            compress_maps=not args.no_compress,
            editor_copy=not args.no_editor_mirror,
            verify=not args.no_verify,
            progress=_announce_music(),
        )
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if args.report_json:
        rpath = Path(args.report_json)
        rpath.parent.mkdir(parents=True, exist_ok=True)
        rpath.write_text(json.dumps(report.to_dict(), indent=2) + "\n", encoding="utf-8")

    _print_report(report, legacy_dir, out_dir)
    return 1 if report.errors else 0


def _announce_music() -> Progress:
    """Only the music can take minutes, so that is the only step worth a line."""
    announced = False

    def show(step: Step, done: int, total: int) -> None:
        nonlocal announced
        if step == Step.MUSIC and total > done and not announced:
            announced = True
            print(f"Converting {total} music track(s) to .ogg ...", flush=True)

    return show


def _print_report(report: ConversionReport, legacy_dir: Path, out_dir: Path) -> None:
    def counts(values: dict[str, int]) -> str:
        return ", ".join(f"{k}={v}" for k, v in sorted(values.items()) if v) or "none"

    print(
        f"Converted [{report.engine_family}/{report.engine_variant}] "
        f"{legacy_dir.name} -> {out_dir}"
    )
    print(f"  DB Objects : {counts(report.counts)}")
    print(f"  Assets     : {counts(report.asset_counts)}")
    print(f"  Verify     : {'PASSED' if report.verification_passed else 'FAILED'}")
    if report.warnings:
        print(f"  Please note ({len(report.warnings)}):")
        for warning in report.warnings[:_SHOWN]:
            print(f"    - {warning}")
    if report.not_converted:
        print("  Left for you to rebuild:")
        for entry in report.not_converted[:_SHOWN]:
            print(f"    - {entry['count']} x {entry['kind']}: {entry['reason']}")
        if len(report.not_converted) > _SHOWN:
            print(f"    - and {len(report.not_converted) - _SHOWN} more kinds")
    if report.warnings or report.not_converted:
        print(f"  Details    : {out_dir / 'CONVERSION_REPORT.md'}")
    for error in report.errors[:_SHOWN]:
        print(f"  ERROR: {error}", file=sys.stderr)


def _cmd_verify_db(args: argparse.Namespace) -> int:
    db_path = Path(args.db_path).resolve()
    res_dir = Path(args.resources).resolve() if args.resources else None
    result = verify_gamedata_db(db_path, client_resources_dir=res_dir)

    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
        return 0 if result.passed else 1

    print(f"OpenEcliptic DB Verify: {db_path}")
    print(f"  Status       : {'PASSED' if result.passed else 'FAILED'}")
    print(f"  Maps checked : {result.checked_maps}")
    if res_dir:
        print(f"  Assets check : {result.checked_assets} referenced files verified in {res_dir}")
    non_zero = ", ".join(f"{k}={v}" for k, v in sorted(result.table_counts.items()) if v > 0)
    print(f"  Tables (>0)  : {non_zero or '(all empty)'}")
    if result.warnings:
        print(f"  Warnings ({len(result.warnings)}):")
        for w in result.warnings[:20]:
            print(f"    - {w}")
    if result.errors:
        print(f"  Errors ({len(result.errors)}):", file=sys.stderr)
        for e in result.errors[:30]:
            print(f"    - {e}", file=sys.stderr)
        return 1
    return 0


def _cmd_gui(args: argparse.Namespace) -> int:
    try:
        import tkinter
    except ImportError:
        print(
            "Error: the window needs Tk, which this Python comes without. On Debian and Ubuntu, "
            "`sudo apt install python3-tk` adds it.",
            file=sys.stderr,
        )
        return 2
    from openecliptic.gui.app import main as open_window

    try:
        return open_window(args.legacy_dir)
    except tkinter.TclError as exc:
        print(f"Error: the window could not be opened: {exc}", file=sys.stderr)
        return 2


_FAMILY_HELP = (
    "Name the engine instead of detecting it, for example eclipse_origins_3.0. "
    "A wrong name lists all of them."
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="openecliptic",
        description="Convert legacy PlayerWorlds & Eclipse VB6 MORPG projects into authentic Intersect Engine v0.8.0-beta projects.",
    )
    parser.add_argument("--version", action="version", version=f"OpenEcliptic {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_gui = sub.add_parser("gui", help="Open a window instead. Shows the old maps, and needs no other options.")
    p_gui.add_argument("legacy_dir", nargs="?", default=None, help="Old game to open right away.")
    p_gui.set_defaults(func=_cmd_gui)

    p_inspect = sub.add_parser("inspect", help="Auto-detect and inspect a legacy MORPG directory.")
    p_inspect.add_argument("legacy_dir", help="Path to the legacy engine/game directory.")
    p_inspect.add_argument("--family", default=None, help=_FAMILY_HELP)
    p_inspect.add_argument("--json", action="store_true", help="Emit machine-readable JSON output.")
    p_inspect.set_defaults(func=_cmd_inspect)

    p_probe = sub.add_parser("probe-exe", help="Probe compiled VB6 .exe binaries and .dat record sizes.")
    p_probe.add_argument("target", help="Path to a .exe file or legacy game directory.")
    p_probe.add_argument("--json", action="store_true", help="Emit machine-readable JSON output.")
    p_probe.set_defaults(func=_cmd_probe_exe)

    p_conv = sub.add_parser("convert", help="Convert a legacy MORPG project to an Intersect Engine project.")
    p_conv.add_argument("legacy_dir", help="Path to the legacy engine/game directory.")
    p_conv.add_argument("-o", "--output", required=True, help="Destination Intersect project directory.")
    p_conv.add_argument("--family", default=None, help=_FAMILY_HELP)
    p_conv.add_argument("--force", action="store_true", help="Replace the gamedata.db of an earlier conversion.")
    p_conv.add_argument("--keep-staff-events", action="store_true", help="Keep story events that make players moderators or admins. They are left out otherwise.")
    p_conv.add_argument("--color-key", default=None, help="Transparency mode (auto_top_left|black|magenta|alpha) or #RRGGBB hex color.")
    p_conv.add_argument("--skip-audio", action="store_true", help="Skip audio transcoding (graphics + DB only).")
    p_conv.add_argument("--soundfont", type=Path, default=None, help="General MIDI SoundFont (.sf2) that turns MIDI music into .ogg, with FluidSynth.")
    p_conv.add_argument("--keep-midi", action="store_true", help="Leave MIDI music for later. Converting it can take minutes.")
    p_conv.add_argument("--max-assets", type=int, default=None, help="Optional per-category asset cap for quick dry runs.")
    p_conv.add_argument("--max-tileset-height", type=int, default=2048, help="Max output tileset PNG height in px (default: 2048).")
    p_conv.add_argument("--no-compress", action="store_true", help="Write K4os uncompressed (0x00) TileData/Attributes.")
    p_conv.add_argument("--no-editor-mirror", action="store_true", help="Do not mirror Client/resources into Editor/resources.")
    p_conv.add_argument("--no-verify", action="store_true", help="Skip post-conversion gamedata.db verification.")
    p_conv.add_argument("--report-json", default=None, help="Optional extra path to write JSON conversion report.")
    p_conv.set_defaults(func=_cmd_convert)

    p_ver = sub.add_parser("verify-db", help="Verify an Intersect gamedata.db (schema, GUIDs, LZ4Pickler, refs, assets).")
    p_ver.add_argument("db_path", help="Path to Server/resources/gamedata.db.")
    p_ver.add_argument("--resources", default=None, help="Optional Client/resources directory for on-disk asset checks.")
    p_ver.add_argument("--json", action="store_true", help="Emit machine-readable JSON output.")
    p_ver.set_defaults(func=_cmd_verify_db)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except OSError as exc:  # Read-only folder, full disk, or a file that another program holds
        hint = ""
        if isinstance(exc, PermissionError):
            hint = " If Intersect's server or editor is running from that folder, close it first."
        print(f"Error: {exc}.{hint}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
