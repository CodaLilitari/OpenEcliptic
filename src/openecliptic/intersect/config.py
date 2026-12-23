"""Builds the settings files next to the database: both ``config.json`` and ``formulas.json``."""

from __future__ import annotations

from typing import Any

from ..ir import AssetManifest, LegacyProject


def build_server_config(
    project: LegacyProject,
    *,
    map_width: int,
    map_height: int,
    equip_slots: list[str],
    tool_types: tuple[str, ...],
    layers: tuple[list[str], list[str], list[str]],
    max_stat: int = 255,
    enable_diagonal: bool = False,
) -> dict[str, Any]:
    """Contents of ``Server/resources/config.json``. Settings left out keep their default."""
    paperdoll_order = ["Player", *equip_slots]
    lower, middle, upper = layers
    combat = project.combat
    return {
        "GameName": project.game_name or project.profile.root_dir.name or "OpenEcliptic Game",
        "ServerPort": 5400,
        "GameDatabase": {"Type": "SQLite", "LogLevel": "Error"},
        "PlayerDatabase": {"Type": "SQLite", "LogLevel": "Error"},
        "LoggingDatabase": {"Type": "SQLite", "LogLevel": "Error"},
        "Player": {
            "MaxLevel": max(1, project.max_level),
            # The editor refuses to open a record whose stats are above this
            "MaxStat": max(255, max_stat),
            "ExpLossOnDeathPercent": combat.death_exp_loss_percent,
        },
        "Combat": {
            "RegenVitalsInCombat": project.regen_in_combat,
            # A slide only starts once the step onto its tile has ended. If its time is up by
            # then, the client skips it and shows the player one tile off.
            "MaxDashSpeed": round(combat.step_ms() * 1.6),
        },
        "Map": {
            "TileWidth": project.profile.tile_width or 32,
            "TileHeight": project.profile.tile_height or 32,
            "MapWidth": map_width,
            "MapHeight": map_height,
            "EnableDiagonalMovement": enable_diagonal,
            "GameBorderStyle": "Seamless",
            "ZDimensionVisible": False,
            "ItemAttributeRespawnTime": project.item_respawn_ms or 15_000,
            "Layers": {
                "LowerLayers": lower,
                "MiddleLayers": middle,
                "UpperLayers": upper,
                "DestroyOrphanedLayers": False,
            },
        },
        "Sprites": {
            "IdleFrames": 4,
            "IdleFrameDuration": 200,
            "IdleStartDelay": 4000,
            "NormalFrames": 4,
            "NormalAttackFrame": 3,
            "NormalBlockFrame": 2,
            "NormalCastFrame": 2,
            "NormalDashFrame": 1,
            "MovingFrameDuration": 200,
            "AttackFrames": 4,
            "CastFrames": 4,
            "ShootFrames": 4,
            "WeaponFrames": 4,
        },
        "Equipment": {
            "WeaponSlot": equip_slots.index("Weapon") if "Weapon" in equip_slots else 2,
            "ShieldSlot": equip_slots.index("Shield") if "Shield" in equip_slots else 3,
            "Slots": equip_slots,
            "ToolTypes": list(tool_types),
            "Paperdoll": {
                "Up": list(paperdoll_order),
                "Down": list(paperdoll_order),
                "Left": list(paperdoll_order),
                "Right": list(paperdoll_order),
            },
        },
    }


def build_client_config(manifest: AssetManifest, menu_music: str = "") -> dict[str, Any]:
    """Contents of ``Client/resources/config.json``."""
    # Without a setting for it: Eclipse Evolution comes with a Title.mid for this purpose
    menu = next(filter(None, map(manifest.resolve_music, (menu_music, "title", "menu"))), "")
    return {
        "Host": "localhost",
        "Port": 5400,
        "GameFont": "sourcesansproblack",
        "UIFont": "sourcesanspro,10",
        "ChatLines": 100,
        "MenuMusic": menu,
        "MenuBackground": ["background.png"],
        "IntroImages": [],
        "UiSkin": "IntersectSkin",
    }
