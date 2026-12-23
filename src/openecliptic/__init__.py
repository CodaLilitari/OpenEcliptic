"""OpenEcliptic — Legacy PlayerWorlds & Eclipse VB6 MORPG → Intersect Engine converter."""

from __future__ import annotations

__version__ = "0.2.0.dev0"

from .detect import detect_engine
from .ir import (
    AssetManifest,
    ConversionReport,
    EngineFamily,
    EngineProfile,
    EngineVariant,
    EquipSlot,
    ItemKind,
    LegacyAnimation,
    LegacyClass,
    LegacyItem,
    LegacyMap,
    LegacyMapNpcSpawn,
    LegacyNpc,
    LegacyNpcDrop,
    LegacyProject,
    LegacyResource,
    LegacyShop,
    LegacyShopTrade,
    LegacySpell,
    LegacyTile,
    LegacyTileAttr,
    LegacyTileLayer,
    SpellKind,
    SpriteLayout,
    TileAttrType,
    TilesetSliceRef,
    TransparencyMode,
)
from .parsers import parse_legacy_project
from .vb6_probe import probe_target, probe_vb6_exe

__all__ = [
    "__version__",
    "AssetManifest",
    "ConversionReport",
    "EngineFamily",
    "EngineProfile",
    "EngineVariant",
    "EquipSlot",
    "ItemKind",
    "LegacyAnimation",
    "LegacyClass",
    "LegacyItem",
    "LegacyMap",
    "LegacyMapNpcSpawn",
    "LegacyNpc",
    "LegacyNpcDrop",
    "LegacyProject",
    "LegacyResource",
    "LegacyShop",
    "LegacyShopTrade",
    "LegacySpell",
    "LegacyTile",
    "LegacyTileAttr",
    "LegacyTileLayer",
    "SpellKind",
    "SpriteLayout",
    "TileAttrType",
    "TilesetSliceRef",
    "TransparencyMode",
    "detect_engine",
    "parse_legacy_project",
    "probe_target",
    "probe_vb6_exe",
]
