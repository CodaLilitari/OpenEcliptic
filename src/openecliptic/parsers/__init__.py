"""Unified parser entry point for all legacy VB6 MORPG engine families."""

from __future__ import annotations

from pathlib import Path

from ..ir import EngineFamily, EngineProfile, EngineVariant, LegacyProject
from .engine_rules import apply_engine_rules
from .family_a import parse_family_a
from .family_b import parse_family_b
from .family_c import parse_family_c
from .ini_utils import read_ini_file
from .vb6_binary import VB6Reader

__all__ = [
    "VB6Reader",
    "parse_family_a",
    "parse_family_b",
    "parse_family_c",
    "parse_legacy_project",
    "read_ini_file",
]


def parse_legacy_project(
    path: Path | str,
    profile: EngineProfile | None = None,
    variant_override: EngineVariant | None = None,
) -> LegacyProject:
    """Auto-detect (unless ``profile`` is provided) and parse a legacy MORPG directory into canonical IR."""
    if profile is None:
        from ..detect import detect_engine

        resolved_profile = detect_engine(Path(path), variant_override=variant_override)
    else:
        resolved_profile = profile
    parsers = {
        EngineFamily.FAMILY_A: parse_family_a,
        EngineFamily.FAMILY_B: parse_family_b,
        EngineFamily.FAMILY_C: parse_family_c,
    }
    parser = parsers.get(resolved_profile.family)
    if parser is not None:
        project = parser(resolved_profile)
        apply_engine_rules(project)
        return project

    project = LegacyProject(profile=resolved_profile, game_name=resolved_profile.root_dir.name)
    project.warnings.append(
        "The engine of this game was not recognised, so only its pictures and sounds can be "
        "converted. If you know which engine it uses, name it (command line: --family)."
    )
    return project
