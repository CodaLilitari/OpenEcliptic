"""Unified parser entry point for all legacy VB6 MORPG engine families."""

from __future__ import annotations

from pathlib import Path

from ..ir import EngineFamily, EngineProfile, EngineVariant, LegacyProject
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
    if resolved_profile.family == EngineFamily.FAMILY_A:
        return parse_family_a(resolved_profile)
    if resolved_profile.family == EngineFamily.FAMILY_B:
        return parse_family_b(resolved_profile)
    if resolved_profile.family == EngineFamily.FAMILY_C:
        return parse_family_c(resolved_profile)

    project = LegacyProject(profile=resolved_profile, game_name=resolved_profile.root_dir.name)
    project.warnings.append(
        f"Unrecognized legacy engine family at {resolved_profile.root_dir}; no records parsed."
    )
    return project
