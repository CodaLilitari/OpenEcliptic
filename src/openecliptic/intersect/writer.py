"""Intersect Engine v0.8.0-beta target database, config, and project writer + verifier."""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
import uuid
from collections import deque
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from openecliptic.intersect.lz4pickler import (
    inspect_header,
    pickle_string,
    unpickle_string,
)
from openecliptic.intersect.schema import (
    EF_PRODUCT_VERSION,
    GAME_MIGRATION_IDS,
    GAME_TABLES,
    GUID_COLUMNS_BY_TABLE,
    JSON_GUID_EMPTY,
    OWNED_NON_NULL_COLUMNS,
    RESERVED_RESOURCE_STATE_GUIDS,
    SQL_GUID_EMPTY,
    dotnet_time_binary,
    init_gamedata_db,
    json_guid,
    sql_guid,
)
from openecliptic.ir import (
    AssetManifest,
    ConversionReport,
    EquipSlot,
    ItemKind,
    LegacyAnimation,
    LegacyClass,
    LegacyItem,
    LegacyMap,
    LegacyNpc,
    LegacyProject,
    LegacyResource,
    LegacyShop,
    LegacySpell,
    LegacyTile,
    LegacyTileLayer,
    SpellKind,
    TileAttrType,
)

# Fixed project-level UUIDv5 root namespace for deterministic GUID generation.
OPENECLIPTIC_UUID_NAMESPACE = uuid.UUID("8f3b21c0-6e7b-4f8d-9b34-2e819a5d7f01")

# Intersect default 5 map layers
DEFAULT_LOWER_LAYERS: tuple[str, ...] = ("Ground", "Mask 1", "Mask 2")
DEFAULT_MIDDLE_LAYERS: tuple[str, ...] = ("Fringe 1",)
DEFAULT_UPPER_LAYERS: tuple[str, ...] = ("Fringe 2",)
ALL_INTERSECT_LAYERS: tuple[str, ...] = (
    *DEFAULT_LOWER_LAYERS,
    *DEFAULT_MIDDLE_LAYERS,
    *DEFAULT_UPPER_LAYERS,
)

# Intersect Framework assembly-qualified type strings (verified against IntersectTypeSerializationBinder)
_FW_ASM = "Intersect.Framework.Core"
_ATTR_NS = "Intersect.Framework.Core.GameObjects.Maps.Attributes"
_CMD_NS = "Intersect.Framework.Core.GameObjects.Events.Commands"
_MAPLIST_NS = "Intersect.Framework.Core.GameObjects.Maps.MapList"

VALID_MAP_ATTRIBUTE_TYPES: frozenset[str] = frozenset(
    {
        f"{_ATTR_NS}.MapBlockedAttribute, {_FW_ASM}",
        f"{_ATTR_NS}.MapItemAttribute, {_FW_ASM}",
        f"{_ATTR_NS}.MapZDimensionAttribute, {_FW_ASM}",
        f"{_ATTR_NS}.MapNpcAvoidAttribute, {_FW_ASM}",
        f"{_ATTR_NS}.MapWarpAttribute, {_FW_ASM}",
        f"{_ATTR_NS}.MapSoundAttribute, {_FW_ASM}",
        f"{_ATTR_NS}.MapResourceAttribute, {_FW_ASM}",
        f"{_ATTR_NS}.MapAnimationAttribute, {_FW_ASM}",
        f"{_ATTR_NS}.MapGrappleStoneAttribute, {_FW_ASM}",
        f"{_ATTR_NS}.MapSlideAttribute, {_FW_ASM}",
        f"{_ATTR_NS}.MapCritterAttribute, {_FW_ASM}",
    }
)

VALID_EVENT_COMMAND_TYPES: frozenset[str] = frozenset(
    {
        f"{_CMD_NS}.ShowTextCommand, {_FW_ASM}",
        f"{_CMD_NS}.AddChatboxTextCommand, {_FW_ASM}",
        f"{_CMD_NS}.OpenShopCommand, {_FW_ASM}",
        f"{_CMD_NS}.OpenBankCommand, {_FW_ASM}",
        f"{_CMD_NS}.RestoreHpCommand, {_FW_ASM}",
        f"{_CMD_NS}.RestoreMpCommand, {_FW_ASM}",
        f"{_CMD_NS}.WarpCommand, {_FW_ASM}",
    }
)

_UPPER_UUID_RE = re.compile(
    r"^[0-9A-F]{8}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{12}$"
)

_WHITE_COLOR_JSON = '{"A":255,"R":255,"G":255,"B":255}'
_ZERO_STATS_JSON = "[0,0,0,0,0]"
_ZERO_VITALS_JSON = "[0,0]"

# Canonical mapping from legacy EquipSlot to Intersect Equipment.Slots name
_EQUIP_SLOT_NAMES: dict[EquipSlot, str] = {
    EquipSlot.HELMET: "Helmet",
    EquipSlot.ARMOR: "Armor",
    EquipSlot.WEAPON: "Weapon",
    EquipSlot.SHIELD: "Shield",
    EquipSlot.BOOTS: "Boots",
    EquipSlot.LEGS: "Legs",
    EquipSlot.GLOVES: "Gloves",
    EquipSlot.RING: "Ring",
    EquipSlot.NECKLACE: "Necklace",
    EquipSlot.COAT: "Coat",
}

_DEFAULT_EQUIP_SLOTS: tuple[str, ...] = ("Helmet", "Armor", "Weapon", "Shield", "Boots")
_DEFAULT_TOOL_TYPES: tuple[str, ...] = ("Axe", "Pickaxe", "Shovel", "Fishing Rod")

# Legacy layer-name routing -> preferred Intersect layer (primary, fallback)
_LAYER_ROUTE: dict[str, tuple[str, str | None]] = {
    "ground": ("Ground", None),
    "mask": ("Mask 1", "Mask 2"),
    "mask1": ("Mask 1", "Mask 2"),
    "mask 1": ("Mask 1", "Mask 2"),
    "mask2": ("Mask 2", None),
    "mask 2": ("Mask 2", None),
    "anim": ("Mask 2", "Mask 1"),
    "maskanim": ("Mask 2", "Mask 1"),
    "mask_anim": ("Mask 2", "Mask 1"),
    "m1anim": ("Mask 2", "Mask 1"),
    "m2anim": ("Mask 2", None),
    "mask2anim": ("Mask 2", None),
    "mask3": ("Mask 2", None),
    "mask4": ("Mask 2", None),
    "mask5": ("Mask 2", None),
    "fringe": ("Fringe 1", "Fringe 2"),
    "fringe1": ("Fringe 1", "Fringe 2"),
    "fringe 1": ("Fringe 1", "Fringe 2"),
    "fringe2": ("Fringe 2", None),
    "fringe 2": ("Fringe 2", None),
    "fanim": ("Fringe 2", "Fringe 1"),
    "fringeanim": ("Fringe 2", "Fringe 1"),
    "fringe_anim": ("Fringe 2", "Fringe 1"),
    "f2anim": ("Fringe 2", None),
    "fringe2anim": ("Fringe 2", None),
    "fringe3": ("Fringe 2", None),
    "fringe4": ("Fringe 2", None),
    "fringe5": ("Fringe 2", None),
}


def _json_compact(obj: Any) -> str:
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False)


def _map_stats_dict(stats: dict[str, int], extra_defense: int = 0) -> list[int]:
    """Map heterogeneous legacy stat dictionaries onto Intersect's 5-element Stat array:
    [0: Attack, 1: AbilityPower, 2: Defense, 3: MagicResist, 4: Speed].
    """
    atk = abp = dfn = mres = spd = 0
    for raw_k, raw_v in stats.items():
        k = raw_k.strip().lower()
        v = int(raw_v)
        if k in ("str", "strength", "attack", "atk", "pwr", "power"):
            atk += v
        elif k in ("int", "intelligence", "magi", "magic", "ability_power", "abilitypower", "ap"):
            abp += v
        elif k in ("def", "defense", "end", "endurance", "vit", "vitality", "arm", "armor"):
            dfn += v
        elif k in ("will", "willpower", "mdef", "magic_resist", "magicresist", "spirit", "spr"):
            mres += v
        elif k in ("spd", "speed", "agi", "agility", "dex", "dexterity"):
            spd += v
    dfn += int(extra_defense)
    return [atk, abp, dfn, mres, spd]


def _default_light_dict() -> dict[str, Any]:
    return {
        "Color": {"A": 255, "R": 255, "G": 255, "B": 255},
        "Expand": 0.0,
        "Intensity": 255,
        "OffsetX": 0,
        "OffsetY": 0,
        "Size": 0,
        "TileX": -1,
        "TileY": -1,
    }


def _build_event_page(
    commands: list[dict[str, Any]],
    *,
    trigger: int = 0,
    passable: bool = True,
    layer: int = 1,
    graphic_sprite: str = "",
    cmd_list_guid: uuid.UUID,
) -> list[dict[str, Any]]:
    graphic: dict[str, Any]
    if graphic_sprite:
        graphic = {
            "Filename": graphic_sprite,
            "Height": 0,
            "Type": 1,
            "Width": 0,
            "X": 0,
            "Y": 0,
        }
    else:
        graphic = {
            "Filename": "",
            "Height": -1,
            "Type": 0,
            "Width": -1,
            "X": -1,
            "Y": -1,
        }
    return [
        {
            "AnimationId": JSON_GUID_EMPTY,
            "CommandLists": {json_guid(cmd_list_guid): commands},
            # ConditionListsSerializer expects {"Lists": "<json-string>"} (NOT a raw JSON array!)
            "ConditionLists": {"Lists": "[]"},
            "Description": "",
            "DirectionFix": False,
            "DisablePreview": True,
            "FaceGraphic": "",
            "Graphic": graphic,
            "HideName": True,
            "InteractionFreeze": trigger == 0,
            "Layer": layer,
            "Movement": {
                "Type": 0,
                "Frequency": 2,
                "Speed": 2,
                "Route": {
                    "Actions": [],
                    "IgnoreIfBlocked": False,
                    "RepeatRoute": False,
                    "Target": JSON_GUID_EMPTY,
                },
            },
            "Passable": passable,
            "Trigger": trigger,
            "CommonTrigger": 0,
            "TriggerCommand": None,
            "TriggerId": JSON_GUID_EMPTY,
            "TriggerVal": JSON_GUID_EMPTY,
            "WalkingAnimation": True,
            "IgnoreNpcAvoids": False,
        }
    ]


class _GuidAllocator:
    """Deterministic UUIDv5 allocator scoped to a single converted project."""

    def __init__(self, seed_key: str) -> None:
        self._ns = uuid.uuid5(OPENECLIPTIC_UUID_NAMESPACE, seed_key)

    def get(self, kind: str, key: int | str) -> uuid.UUID:
        u = uuid.uuid5(self._ns, f"{kind}:{key}")
        assert str(u).lower() not in RESERVED_RESOURCE_STATE_GUIDS
        assert str(u) != SQL_GUID_EMPTY
        return u


def _resolve_equipment_slots(project: LegacyProject) -> list[str]:
    slots = list(_DEFAULT_EQUIP_SLOTS)
    for item in project.items.values():
        if item.kind == ItemKind.EQUIPMENT and item.equip_slot in _EQUIP_SLOT_NAMES:
            name = _EQUIP_SLOT_NAMES[item.equip_slot]
            if name not in slots:
                slots.append(name)
    return slots


def _compute_map_dimensions(
    project: LegacyProject, warnings: list[str]
) -> tuple[int, int]:
    """Compute valid Intersect MapWidth & MapHeight within strict [10, 64] bounds."""
    if project.maps:
        max_w = max(m.width for m in project.maps.values())
        max_h = max(m.height for m in project.maps.values())
    else:
        max_w = project.profile.map_width
        max_h = project.profile.map_height

    if max_w > 64 or max_h > 64:
        warnings.append(
            f"Legacy map dimensions ({max_w}x{max_h}) exceed Intersect's maximum 64x64 limit; "
            f"clamping config.json to {min(64, max_w)}x{min(64, max_h)} and clipping out-of-range tiles."
        )
    if max_w < 10 or max_h < 10:
        warnings.append(
            f"Legacy map dimensions ({max_w}x{max_h}) are below Intersect's minimum 10x10 limit; "
            f"padding maps to {max(10, max_w)}x{max(10, max_h)}."
        )
    return max(10, min(64, max_w)), max(10, min(64, max_h))


def _sanitize_map_neighbors(
    maps: dict[int, LegacyMap], warnings: list[str]
) -> dict[int, dict[str, int]]:
    """Enforce Intersect `MapGrid` invariants: strictly bidirectional AND planar 2D grid.

    Returns `{map_idx: {'up': id_or_0, 'down': id_or_0, 'left': id_or_0, 'right': id_or_0}}`.
    """
    opp = {"up": "down", "down": "up", "left": "right", "right": "left"}
    deltas = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}

    # Step 1: Collect strictly bidirectional edges among existing maps.
    links: dict[int, dict[str, int]] = {
        idx: {"up": 0, "down": 0, "left": 0, "right": 0} for idx in maps
    }
    one_way_dropped = 0
    for idx, m in maps.items():
        for d in ("up", "down", "left", "right"):
            target = getattr(m, d)
            if target <= 0 or target == idx or target not in maps:
                continue
            target_map = maps[target]
            if getattr(target_map, opp[d]) == idx:
                links[idx][d] = target
            else:
                one_way_dropped += 1
    if one_way_dropped:
        warnings.append(
            f"Cleared {one_way_dropped} non-bidirectional map border link(s) "
            f"(Intersect MapGrid requires strictly symmetric Up/Down and Left/Right links)."
        )

    # Step 2: Enforce planar 2D embedding per connected component.
    visited: set[int] = set()
    non_planar_dropped = 0
    for start_idx in sorted(maps):
        if start_idx in visited:
            continue
        coords: dict[int, tuple[int, int]] = {start_idx: (0, 0)}
        occupied: dict[tuple[int, int], int] = {(0, 0): start_idx}
        queue: deque[int] = deque([start_idx])
        visited.add(start_idx)

        while queue:
            cur = queue.popleft()
            cx, cy = coords[cur]
            for d in ("up", "down", "left", "right"):
                nxt = links[cur][d]
                if nxt == 0:
                    continue
                dx, dy = deltas[d]
                nx, ny = cx + dx, cy + dy
                if nxt in coords:
                    if coords[nxt] != (nx, ny):
                        # Non-planar loop conflict -> sever both directions
                        links[cur][d] = 0
                        links[nxt][opp[d]] = 0
                        non_planar_dropped += 1
                elif (nx, ny) in occupied:
                    # Two distinct maps want the same grid cell -> sever edge
                    links[cur][d] = 0
                    links[nxt][opp[d]] = 0
                    non_planar_dropped += 1
                else:
                    coords[nxt] = (nx, ny)
                    occupied[(nx, ny)] = nxt
                    visited.add(nxt)
                    queue.append(nxt)

    if non_planar_dropped:
        warnings.append(
            f"Severed {non_planar_dropped} non-planar map border edge(s) to guarantee collision-free Intersect MapGrid embedding."
        )
    return links


def build_server_config(
    project: LegacyProject,
    *,
    map_width: int,
    map_height: int,
    equip_slots: list[str],
    enable_diagonal: bool = False,
) -> dict[str, Any]:
    """Build a valid Intersect v0.8.0-beta `Server/resources/config.json` dict."""
    paperdoll_order = ["Player", *equip_slots]
    return {
        "GameName": project.game_name or project.profile.root_dir.name or "OpenEcliptic Game",
        "ServerPort": 5400,
        "GameDatabase": {"Type": "SQLite", "LogLevel": "Error"},
        "PlayerDatabase": {"Type": "SQLite", "LogLevel": "Error"},
        "LoggingDatabase": {"Type": "SQLite", "LogLevel": "Error"},
        "Map": {
            "TileWidth": project.profile.tile_width or 32,
            "TileHeight": project.profile.tile_height or 32,
            "MapWidth": map_width,
            "MapHeight": map_height,
            "EnableDiagonalMovement": enable_diagonal,
            "GameBorderStyle": "Seamless",
            "ZDimensionVisible": False,
            "Layers": {
                "LowerLayers": list(DEFAULT_LOWER_LAYERS),
                "MiddleLayers": list(DEFAULT_MIDDLE_LAYERS),
                "UpperLayers": list(DEFAULT_UPPER_LAYERS),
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
            "ToolTypes": list(_DEFAULT_TOOL_TYPES),
            "Paperdoll": {
                "Up": list(paperdoll_order),
                "Down": list(paperdoll_order),
                "Left": list(paperdoll_order),
                "Right": list(paperdoll_order),
            },
        },
    }


def build_client_config(manifest: AssetManifest) -> dict[str, Any]:
    """Build a clean Intersect v0.8.0-beta `Client/resources/config.json` dict."""
    first_music = next(iter(sorted(set(manifest.music.values()))), "")
    return {
        "Host": "localhost",
        "Port": 5400,
        "GameFont": "sourcesansproblack",
        "UIFont": "sourcesanspro,10",
        "ChatLines": 100,
        "MenuMusic": first_music,
        "MenuBackground": ["background.png"],
        "IntroImages": [],
        "UiSkin": "IntersectSkin",
    }


def _mirror_client_to_editor(client_resources: Path, editor_resources: Path) -> None:
    """Mirror converted media directories from Client/resources to Editor/resources."""
    media_dirs = (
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
    editor_resources.mkdir(parents=True, exist_ok=True)
    for sub in media_dirs:
        src = client_resources / sub
        dst = editor_resources / sub
        dst.mkdir(parents=True, exist_ok=True)
        if not src.is_dir():
            continue
        for item in src.iterdir():
            if item.is_file():
                target = dst / item.name
                if not target.exists():
                    shutil.copy2(item, target)


def write_intersect_project(
    project: LegacyProject,
    manifest: AssetManifest,
    output_dir: Path | str,
    *,
    compress_maps: bool = True,
    mirror_editor_resources: bool = True,
    verify: bool = True,
) -> ConversionReport:
    """Write a complete Intersect v0.8.0-beta project (`Server/`, `Client/`, `Editor/`)
    from a parsed `LegacyProject` and converted `AssetManifest`.
    """
    out_root = Path(output_dir)
    server_res = out_root / "Server" / "resources"
    client_res = out_root / "Client" / "resources"
    editor_res = out_root / "Editor" / "resources"
    server_res.mkdir(parents=True, exist_ok=True)
    client_res.mkdir(parents=True, exist_ok=True)

    warnings: list[str] = list(project.warnings) + list(manifest.warnings)
    errors: list[str] = []

    seed_key = f"{project.profile.variant.value}:{project.game_name or project.profile.root_dir.name}"
    guids = _GuidAllocator(seed_key)
    base_unix = 1_700_000_000.0
    tick_seq = 0

    def next_time() -> int:
        nonlocal tick_seq
        tick_seq += 1
        return dotnet_time_binary(base_unix, offset_ticks=tick_seq * 1000)

    map_width, map_height = _compute_map_dimensions(project, warnings)
    equip_slots = _resolve_equipment_slots(project)
    slot_index = {name: i for i, name in enumerate(equip_slots)}

    # Ensure at least 1 map exists so Intersect Server loads cleanly without auto-seeding
    maps_to_write: dict[int, LegacyMap] = dict(project.maps)
    if not maps_to_write:
        warnings.append("No legacy maps found; synthesized empty Starter Map (index 1).")
        maps_to_write[1] = LegacyMap(
            index=1,
            name="Starter Map",
            width=map_width,
            height=map_height,
        )

    # Pre-allocate deterministic GUIDs for all cross-referenced entities
    tileset_names = sorted({name.strip().lower() for name in manifest.tilesets if name.strip()})
    tileset_guids: dict[str, uuid.UUID] = {
        name: guids.get("tileset", name) for name in tileset_names
    }
    anim_guids: dict[int, uuid.UUID] = {
        idx: guids.get("animation", idx) for idx in sorted(project.animations)
    }
    spell_guids: dict[int, uuid.UUID] = {
        idx: guids.get("spell", idx) for idx in sorted(project.spells)
    }
    item_guids: dict[int, uuid.UUID] = {
        idx: guids.get("item", idx) for idx in sorted(project.items)
    }
    npc_guids: dict[int, uuid.UUID] = {
        idx: guids.get("npc", idx) for idx in sorted(project.npcs)
    }
    shop_guids: dict[int, uuid.UUID] = {
        idx: guids.get("shop", idx) for idx in sorted(project.shops)
    }
    resource_guids: dict[int, uuid.UUID] = {
        idx: guids.get("resource", idx) for idx in sorted(project.resources)
    }
    map_guids: dict[int, uuid.UUID] = {
        idx: guids.get("map", idx) for idx in sorted(maps_to_write)
    }
    class_guids: dict[int, uuid.UUID] = {
        idx: guids.get("class", idx) for idx in sorted(project.classes)
    }

    db_path = server_res / "gamedata.db"
    conn = init_gamedata_db(db_path, overwrite=True)
    event_count = 0

    try:
        # 1. Tilesets
        for ts_name in tileset_names:
            conn.execute(
                'INSERT INTO "Tilesets" ("Id", "Name", "TimeCreated") VALUES (?, ?, ?)',
                (sql_guid(tileset_guids[ts_name]), ts_name, next_time()),
            )

        # 2. Animations
        for idx in sorted(project.animations):
            anim = project.animations[idx]
            lower_sprite = manifest.animations.get(anim.lower_sprite, "") if anim.lower_sprite >= 0 else ""
            upper_sprite = manifest.animations.get(anim.upper_sprite, "") if anim.upper_sprite >= 0 else ""
            lx, ly = manifest.animation_grids.get(lower_sprite, (max(1, anim.lower_frames), 1)) if lower_sprite else (1, 1)
            ux, uy = manifest.animation_grids.get(upper_sprite, (max(1, anim.upper_frames), 1)) if upper_sprite else (1, 1)
            l_frames = max(1, min(anim.lower_frames or (lx * ly), lx * ly)) if lower_sprite else 1
            u_frames = max(1, min(anim.upper_frames or (ux * uy), ux * uy)) if upper_sprite else 1
            l_lights = _json_compact([_default_light_dict() for _ in range(l_frames)])
            u_lights = _json_compact([_default_light_dict() for _ in range(u_frames)])
            sound = manifest.resolve_sound(anim.sound) if anim.sound else ""
            conn.execute(
                """
                INSERT INTO "Animations" (
                    "Id", "Name", "CompleteSound", "Folder", "Sound", "TimeCreated",
                    "Lower_AlternateRenderLayer", "Lower_DisableRotations", "Lower_FrameCount",
                    "Lower_FrameSpeed", "Lower_Light", "Lower_LoopCount", "Lower_Sprite",
                    "Lower_XFrames", "Lower_YFrames",
                    "Upper_AlternateRenderLayer", "Upper_DisableRotations", "Upper_FrameCount",
                    "Upper_FrameSpeed", "Upper_Light", "Upper_LoopCount", "Upper_Sprite",
                    "Upper_XFrames", "Upper_YFrames"
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    sql_guid(anim_guids[idx]),
                    anim.name or f"Animation {idx}",
                    0,
                    "",
                    sound,
                    next_time(),
                    0,
                    0,
                    l_frames,
                    max(1, anim.lower_frame_ms or 100),
                    l_lights,
                    max(0, (anim.lower_loop_count or 1) - 1),
                    lower_sprite,
                    max(1, lx),
                    max(1, ly),
                    0,
                    0,
                    u_frames,
                    max(1, anim.upper_frame_ms or 100),
                    u_lights,
                    max(0, (anim.upper_loop_count or 1) - 1),
                    upper_sprite,
                    max(1, ux),
                    max(1, uy),
                ),
            )

        # 3. Spells
        for idx in sorted(project.spells):
            sp = project.spells[idx]
            spell_type = 1 if sp.kind == SpellKind.WARP else 0
            friendly = 1 if sp.kind in (SpellKind.HEAL_HP, SpellKind.HEAL_MP, SpellKind.HEAL_SP) else 0
            if sp.is_aoe or sp.aoe_radius > 0:
                target_type = 2  # AoE
            elif friendly and sp.range <= 0:
                target_type = 0  # Self
            else:
                target_type = 1  # Single

            # Intersect Entity.cs:1874-1884: positive VitalDiff = damage/drain, negative = heal/restore
            vital_diff = [0, 0]
            if sp.kind == SpellKind.DAMAGE_HP:
                vital_diff[0] = abs(int(sp.vital_delta))
            elif sp.kind == SpellKind.HEAL_HP:
                vital_diff[0] = -abs(int(sp.vital_delta))
            elif sp.kind == SpellKind.DAMAGE_MP:
                vital_diff[1] = abs(int(sp.vital_delta))
            elif sp.kind == SpellKind.HEAL_MP:
                vital_diff[1] = -abs(int(sp.vital_delta))

            cast_anim_id = sql_guid(anim_guids.get(sp.cast_anim))
            hit_anim_id = sql_guid(anim_guids.get(sp.spell_anim))
            warp_map_id = sql_guid(map_guids.get(sp.warp_map)) if sp.kind == SpellKind.WARP else SQL_GUID_EMPTY
            warp_x = max(0, min(map_width - 1, int(sp.warp_x))) if sp.kind == SpellKind.WARP else 0
            warp_y = max(0, min(map_height - 1, int(sp.warp_y))) if sp.kind == SpellKind.WARP else 0
            icon = manifest.spell_icons.get(sp.icon, "") if sp.icon > 0 else ""
            effect = 2 if sp.stun_ms > 0 else 0  # SpellEffect.Stun = 2
            duration = max(int(sp.duration_ms), int(sp.stun_ms))
            is_hot_dot = 1 if (sp.duration_ms > 0 and sp.interval_ms > 0) else 0

            conn.execute(
                """
                INSERT INTO "Spells" (
                    "Id", "Name", "Bound", "CannotCastMessage", "CastAnimation", "CastDuration",
                    "CastSpriteOverride", "CooldownDuration", "CooldownGroup", "Description",
                    "Event", "Folder", "HitAnimation", "Icon", "IgnoreCooldownReduction",
                    "IgnoreGlobalCooldown", "CastRequirements", "SpellType", "TickAnimation",
                    "TimeCreated", "VitalCost",
                    "Combat_CastRange", "Combat_CritChance", "Combat_CritMultiplier",
                    "Combat_DamageType", "Combat_Duration", "Combat_Effect", "Combat_Friendly",
                    "Combat_HitRadius", "Combat_HoTDoT", "Combat_HotDotInterval", "OnHit",
                    "PercentageStatDiff", "Projectile", "Combat_Scaling", "Combat_ScalingStat",
                    "StatDiff", "Combat_TargetType", "Combat_TransformSprite", "Trap", "VitalDiff",
                    "Dash_IgnoreActiveResources", "Dash_IgnoreInactiveResources",
                    "Dash_IgnoreMapBlocks", "Dash_IgnoreZDimensionAttributes",
                    "Warp_Dir", "Warp_MapId", "Warp_X", "Warp_Y"
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    sql_guid(spell_guids[idx]),
                    sp.name or f"Spell {idx}",
                    0,
                    "",
                    cast_anim_id,
                    max(0, int(sp.cast_time_ms)),
                    None,
                    max(0, int(sp.cooldown_ms)),
                    "",
                    sp.description or "",
                    SQL_GUID_EMPTY,
                    "",
                    hit_anim_id,
                    icon,
                    0,
                    0,
                    "[]",
                    spell_type,
                    SQL_GUID_EMPTY,
                    next_time(),
                    _json_compact([0, max(0, int(sp.mp_cost))]),
                    max(0, int(sp.range)),
                    0,
                    1.5,
                    1,  # DamageType.Magic
                    max(0, duration),
                    effect,
                    friendly,
                    max(0, int(sp.aoe_radius)),
                    is_hot_dot,
                    max(0, int(sp.interval_ms)),
                    0,
                    _ZERO_STATS_JSON,
                    SQL_GUID_EMPTY,
                    0,
                    1,  # Stat.AbilityPower
                    _ZERO_STATS_JSON,
                    target_type,
                    "",
                    0,
                    _json_compact(vital_diff),
                    0,
                    0,
                    0,
                    0,
                    # SpellWarpDescriptor.Dir: 0=Retain, 1=Up, 2=Down, 3=Left, 4=Right (Entity.cs:2651)
                    int(sp.warp_dir) if 0 <= int(sp.warp_dir) <= 4 else 0,
                    warp_map_id,
                    warp_x,
                    warp_y,
                ),
            )

        # 4. Items
        first_currency_guid: uuid.UUID | None = None
        for idx in sorted(project.items):
            item = project.items[idx]
            if item.kind == ItemKind.EQUIPMENT:
                item_type = 1
                eq_slot_name = _EQUIP_SLOT_NAMES.get(item.equip_slot)
                eq_slot = slot_index.get(eq_slot_name, -1) if eq_slot_name else -1
            elif item.kind == ItemKind.CONSUMABLE:
                item_type = 2
                eq_slot = -1
            elif item.kind == ItemKind.CURRENCY:
                item_type = 3
                eq_slot = -1
                if first_currency_guid is None:
                    first_currency_guid = item_guids[idx]
            elif item.kind == ItemKind.SPELL:
                item_type = 4
                eq_slot = -1
            elif item.kind == ItemKind.SCRIPTED:
                item_type = 5
                eq_slot = -1
            else:
                item_type = 0
                eq_slot = -1

            # Consumable owned data (MUST be non-NULL for EF Core!)
            cons_type = 0
            cons_val = 0
            if item_type == 2:
                if item.add_hp != 0:
                    cons_type, cons_val = 0, int(item.add_hp)
                elif item.add_mp != 0:
                    cons_type, cons_val = 1, int(item.add_mp)
                elif item.add_exp != 0:
                    cons_type, cons_val = 2, int(item.add_exp)

            stats_given = _map_stats_dict(item.stat_bonuses, extra_defense=item.defense)
            vitals_given = [
                int(item.add_hp) if item_type == 1 else 0,
                int(item.add_mp) if item_type == 1 else 0,
            ]
            icon = manifest.items.get(item.pic, "") if item.pic >= 0 else ""
            pd = manifest.paperdolls.get(item.paperdoll, "") if item.paperdoll > 0 else ""
            atk_anim = sql_guid(anim_guids.get(item.animation))
            linked_spell_idx = item.teach_spell or item.cast_spell
            linked_spell = sql_guid(spell_guids.get(linked_spell_idx))
            # CRITICAL: SQLite column "Bound" maps to C# ItemDescriptor.CanDrop (1=droppable, 0=bound)
            can_drop_bound_col = 0 if item.bound else 1
            stackable = 1 if (item.stackable or item_type == 3) and item_type != 1 else 0

            conn.execute(
                """
                INSERT INTO "Items" (
                    "Id", "Name", "Animation", "AttackAnimation", "AttackSpeedModifier",
                    "AttackSpeedValue", "BlockAbsorption", "BlockAmount", "BlockChance",
                    "CanBag", "CanBank", "Bound", "CanGuildBank", "CanSell", "CanTrade",
                    "CannotUseMessage", "Cooldown", "CooldownGroup", "CritChance",
                    "CritMultiplier", "Damage", "DamageType", "Description", "DespawnTime",
                    "DropChanceOnDeath", "Effects", "EquipmentAnimation", "EquipmentSlot",
                    "Event", "EventTriggers", "FemalePaperdoll", "Folder", "Icon",
                    "IgnoreCooldownReduction", "IgnoreGlobalCooldown", "ItemType", "Color",
                    "UsageRequirements", "MalePaperdoll", "MaxBankStack", "MaxInventoryStack",
                    "PercentageStatsGiven", "PercentageVitalsGiven", "Price", "Projectile",
                    "QuickCast", "Rarity", "Scaling", "ScalingStat", "DestroySpell",
                    "SlotCount", "Speed", "Spell", "Stackable", "StatsGiven", "TimeCreated",
                    "Tool", "TwoHanded", "VitalsGiven", "VitalsRegen", "WeaponSpriteOverride",
                    "Consumable_Percentage", "Consumable_Type", "Consumable_Value"
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    sql_guid(item_guids[idx]),
                    item.name or f"Item {idx}",
                    SQL_GUID_EMPTY,
                    atk_anim,
                    0,
                    0,
                    0,
                    0,
                    0,
                    1,
                    1,
                    can_drop_bound_col,
                    1,
                    1,
                    1,
                    "",
                    0,
                    "",
                    0,
                    1.5,
                    max(0, int(item.damage)),
                    0,  # DamageType.Physical
                    item.description or "",
                    0,
                    0,
                    "[]",
                    SQL_GUID_EMPTY,
                    eq_slot,
                    SQL_GUID_EMPTY,
                    "{}",
                    pd,
                    "",
                    icon,
                    0,
                    0,
                    item_type,
                    _WHITE_COLOR_JSON,
                    "[]",
                    pd,
                    1_000_000,
                    1_000_000,
                    _ZERO_STATS_JSON,
                    _ZERO_VITALS_JSON,
                    max(0, int(item.price)),
                    SQL_GUID_EMPTY,
                    1 if (item_type == 4 and item.cast_spell and not item.teach_spell) else 0,
                    max(0, int(item.rarity)),
                    100 if item_type == 1 and eq_slot == slot_index.get("Weapon", 2) else 0,
                    0,
                    1,
                    0,
                    int(item.speed) if item.speed > 0 else 10,
                    linked_spell,
                    stackable,
                    _json_compact(stats_given),
                    next_time(),
                    -1,
                    1 if item.two_handed else 0,
                    _json_compact(vitals_given),
                    _ZERO_VITALS_JSON,
                    None,
                    0,
                    cons_type,
                    cons_val,
                ),
            )

        # 5. NPCs
        for idx in sorted(project.npcs):
            npc = project.npcs[idx]
            sprite = ""
            if npc.sprite >= 0:
                if npc.big_sprite and npc.sprite in manifest.big_sprites:
                    sprite = manifest.big_sprites[npc.sprite]
                else:
                    sprite = manifest.sprites.get(npc.sprite, "")
            drops_json_list = []
            for d in npc.drops:
                if d.item_id in item_guids and d.chance > 0:
                    qty = max(1, int(d.quantity))
                    drops_json_list.append(
                        {
                            "Chance": round(min(100.0, max(0.0, float(d.chance))), 4),
                            "ItemId": json_guid(item_guids[d.item_id]),
                            "MinQuantity": qty,
                            "MaxQuantity": qty,
                        }
                    )
            npc_spell_ids = [
                json_guid(spell_guids[sid]) for sid in npc.spells if sid in spell_guids
            ]
            # Legacy behavior: 0=AttackOnSight, 1=AttackWhenAttacked, 2=Friendly, 3=Shopkeeper, 4=Guard
            aggressive = 1 if npc.behavior == 0 else 0
            movement = 2 if npc.behavior == 3 else 0  # StandStill for shopkeepers, else MoveRandomly
            max_hp = max(1, int(npc.max_hp) if npc.max_hp > 0 else 10)
            max_mp = max(0, int(npc.max_mp))
            stats = _map_stats_dict(npc.stats)

            conn.execute(
                """
                INSERT INTO "Npcs" (
                    "Id", "Name", "Aggressive", "AttackAllies", "AttackAnimation",
                    "AttackOnSightConditions", "AttackSpeedModifier", "AttackSpeedValue",
                    "Spells", "CritChance", "CritMultiplier", "Damage", "DamageType",
                    "Experience", "FleeHealthPercentage", "FocusHighestDamageDealer",
                    "Folder", "Immunities", "IndividualizedLoot", "AggroList", "Color",
                    "Drops", "MaxVital", "Stats", "Level", "Movement", "NpcVsNpcEnabled",
                    "OnDeathEvent", "OnDeathPartyEvent", "PlayerCanAttackConditions",
                    "PlayerFriendConditions", "VitalRegen", "ResetRadius", "Scaling",
                    "ScalingStat", "SightRange", "SpawnDuration", "SpellFrequency",
                    "Sprite", "Swarm", "Tenacity", "TimeCreated"
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    sql_guid(npc_guids[idx]),
                    npc.name or f"NPC {idx}",
                    aggressive,
                    0,
                    sql_guid(anim_guids.get(npc.animation)),
                    "[]",
                    0,
                    0,
                    _json_compact(npc_spell_ids),
                    0,
                    1.5,
                    max(1, int(npc.damage)) if npc.damage > 0 else 1,
                    0,
                    max(0, int(npc.exp)),
                    0,
                    1,
                    "",
                    "[]",
                    0,
                    "[]",
                    _WHITE_COLOR_JSON,
                    _json_compact(drops_json_list),
                    _json_compact([max_hp, max_mp]),
                    _json_compact(stats),
                    max(1, int(npc.level)),
                    movement,
                    0,
                    SQL_GUID_EMPTY,
                    SQL_GUID_EMPTY,
                    "[]",
                    "[]",
                    _ZERO_VITALS_JSON,
                    0,
                    100,
                    0,
                    max(0, int(npc.range)),
                    max(0, int(npc.spawn_secs) * 1000),
                    2,
                    sprite,
                    0,
                    0.0,
                    next_time(),
                ),
            )

        # 6. Shops
        for idx in sorted(project.shops):
            shop = project.shops[idx]
            curr_guid = item_guids.get(shop.currency_item_id) or first_currency_guid
            selling_items = []
            for tr in shop.trades:
                if tr.item_id not in item_guids:
                    continue
                cost_guid = item_guids.get(tr.cost_item_id) or curr_guid
                selling_items.append(
                    {
                        "CostItemId": json_guid(cost_guid),
                        "CostItemQuantity": max(0, int(tr.cost_amount)),
                        "ItemId": json_guid(item_guids[tr.item_id]),
                    }
                )
            conn.execute(
                """
                INSERT INTO "Shops" (
                    "Id", "Name", "BuySound", "BuyingWhitelist", "DefaultCurrency",
                    "Folder", "BuyingItems", "SellingItems", "SellSound", "TimeCreated"
                ) VALUES (?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    sql_guid(shop_guids[idx]),
                    shop.name or f"Shop {idx}",
                    None,
                    0 if shop.buys_items else 1,  # 0=blacklist (buys all), 1=whitelist (empty -> buys none)
                    sql_guid(curr_guid),
                    "",
                    "[]",
                    _json_compact(selling_items),
                    None,
                    next_time(),
                ),
            )

        # 7. Resources (v0.8.0 ResourceStates schema with fresh non-reserved state GUIDs!)
        for idx in sorted(project.resources):
            res = project.resources[idx]
            alive_tex = manifest.resources.get(res.alive_image, "") if res.alive_image > 0 else ""
            exhausted_tex = manifest.resources.get(res.exhausted_image, "") if res.exhausted_image > 0 else ""
            exhausted_state_id = guids.get("resource_state_exhausted", idx)
            initial_state_id = guids.get("resource_state_initial", idx)
            states = {
                json_guid(exhausted_state_id): {
                    "Id": json_guid(exhausted_state_id),
                    "Name": "Exhausted",
                    "TextureName": exhausted_tex,
                    "TextureType": 0,  # ResourceTextureSource.Resource
                    "RenderBelowEntities": True,
                    "AnimationId": JSON_GUID_EMPTY,
                    "MinimumHealth": 0,
                    "MaximumHealth": 0,
                    "X": 0,
                    "Y": 0,
                    "Width": 0,
                    "Height": 0,
                },
                json_guid(initial_state_id): {
                    "Id": json_guid(initial_state_id),
                    "Name": "Initial",
                    "TextureName": alive_tex,
                    "TextureType": 0,
                    "RenderBelowEntities": False,
                    "AnimationId": JSON_GUID_EMPTY,
                    "MinimumHealth": 1,
                    "MaximumHealth": 100,
                    "X": 0,
                    "Y": 0,
                    "Width": 0,
                    "Height": 0,
                },
            }
            res_drops = []
            if res.item_reward in item_guids:
                min_q = max(1, int(res.reward_min))
                max_q = max(min_q, int(res.reward_max))
                res_drops.append(
                    {
                        "Chance": 100.0,
                        "ItemId": json_guid(item_guids[res.item_reward]),
                        "MinQuantity": min_q,
                        "MaxQuantity": max_q,
                    }
                )
            tool_idx = int(res.tool_required) - 1 if res.tool_required > 0 else -1
            if tool_idx >= len(_DEFAULT_TOOL_TYPES):
                tool_idx = -1
            hp = max(1, int(res.health))

            conn.execute(
                """
                INSERT INTO "Resources" (
                    "Id", "Name", "CannotHarvestMessage", "DeathAnimation", "Event",
                    "Folder", "Drops", "HarvestingRequirements", "States", "MaxHp",
                    "MinHp", "SpawnDuration", "TimeCreated", "Tool",
                    "UseExplicitMaxHealthForResourceStates", "VitalRegen",
                    "WalkableAfter", "WalkableBefore"
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    sql_guid(resource_guids[idx]),
                    res.name or f"Resource {idx}",
                    res.empty_message or "",
                    sql_guid(anim_guids.get(res.animation)),
                    SQL_GUID_EMPTY,
                    "",
                    _json_compact(res_drops),
                    "[]",
                    _json_compact(states),
                    hp,
                    hp,
                    max(0, int(res.respawn_ms)),
                    next_time(),
                    tool_idx,
                    0,
                    0,
                    1,
                    1 if res.walkthrough else 0,
                ),
            )

        # 8. Maps (+ local Events synthesized from interactive legacy attributes)
        safe_neighbors = _sanitize_map_neighbors(maps_to_write, warnings)
        map_list_items: list[dict[str, Any]] = []
        clipped_tiles_total = 0
        dropped_extra_layers_total = 0
        unmapped_tiles_total = 0
        partial_dir_blocks_total = 0
        dangling_warps_total = 0

        for idx in sorted(maps_to_write):
            lmap = maps_to_write[idx]
            m_guid = map_guids[idx]
            m_time = next_time()

            # Allocate empty 2D grids indexed [x][y] (outer=map_width, inner=map_height)
            layer_grids: dict[str, list[list[dict[str, Any]]]] = {
                layer_name: [[{} for _ in range(map_height)] for _ in range(map_width)]
                for layer_name in ALL_INTERSECT_LAYERS
            }
            attr_grid: list[list[dict[str, Any] | None]] = [
                [None for _ in range(map_height)] for _ in range(map_width)
            ]
            map_lights: list[dict[str, Any]] = []
            map_event_ids: list[str] = []
            map_npc_spawns: list[dict[str, Any]] = []

            # Populate explicit map NPC spawns
            for sp in lmap.npc_spawns:
                if sp.npc_id not in npc_guids:
                    continue
                sx = int(sp.x) if sp.x is not None else -1
                sy = int(sp.y) if sp.y is not None else -1
                if sx >= map_width or sy >= map_height:
                    sx, sy = -1, -1
                # NpcSpawnDirection: 0=Random, 1=Up, 2=Down, 3=Left, 4=Right
                sdir = int(sp.dir) + 1 if 0 <= int(sp.dir) <= 3 else 0
                map_npc_spawns.append(
                    {
                        "Direction": sdir if (sx >= 0 and sy >= 0) else 0,
                        "NpcId": json_guid(npc_guids[sp.npc_id]),
                        "X": sx,
                        "Y": sy,
                    }
                )

            def _add_local_event(
                ev_suffix: str,
                ev_name: str,
                ex: int,
                ey: int,
                commands: list[dict[str, Any]],
                *,
                trigger: int = 0,
                passable: bool = True,
            ) -> None:
                nonlocal event_count
                ev_guid = guids.get("map_event", f"{idx}:{ex}:{ey}:{ev_suffix}")
                cmd_guid = guids.get("map_event_cmdlist", f"{idx}:{ex}:{ey}:{ev_suffix}")
                pages = _build_event_page(
                    commands,
                    trigger=trigger,
                    passable=passable,
                    cmd_list_guid=cmd_guid,
                )
                conn.execute(
                    """
                    INSERT INTO "Events" (
                        "Id", "Name", "CanRunInParallel", "CommonEvent", "Folder",
                        "Global", "MapId", "Pages", "SpawnX", "SpawnY", "TimeCreated"
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        sql_guid(ev_guid),
                        ev_name,
                        0,
                        0,
                        "",
                        0,
                        sql_guid(m_guid),
                        _json_compact(pages),
                        ex,
                        ey,
                        next_time(),
                    ),
                )
                map_event_ids.append(json_guid(ev_guid))
                event_count += 1

            for tile in lmap.tiles:
                tx, ty = tile.x, tile.y
                if tx < 0 or ty < 0 or tx >= map_width or ty >= map_height:
                    clipped_tiles_total += 1
                    continue

                # Route tile layers
                for raw_lname, tlayer in tile.layers.items():
                    if project.profile.zero_tile_transparent:
                        if tlayer.tileset <= 0 or (
                            tlayer.tile_x == 0
                            and tlayer.tile_y == 0
                            and tlayer.autotile == 0
                        ):
                            continue

                    route = _LAYER_ROUTE.get(raw_lname.strip().lower())
                    if route is None:
                        dropped_extra_layers_total += 1
                        continue
                    primary, fallback = route
                    dest_layer = primary
                    if layer_grids[dest_layer][tx][ty]:
                        if fallback and not layer_grids[fallback][tx][ty]:
                            dest_layer = fallback
                        else:
                            dropped_extra_layers_total += 1
                            continue

                    ref = manifest.remap_tile(tlayer.tileset, tlayer.tile_x, tlayer.tile_y)
                    if ref is None and tlayer.raw_tile_index is not None:
                        ref = manifest.remap_linear_tile(
                            tlayer.tileset,
                            tlayer.raw_tile_index,
                            project.profile.tileset_columns,
                        )
                    if ref is None:
                        unmapped_tiles_total += 1
                        continue

                    ts_key = ref.filename.strip().lower()
                    ts_guid = tileset_guids.get(ts_key)
                    if ts_guid is None:
                        unmapped_tiles_total += 1
                        continue

                    cell: dict[str, Any] = {
                        "TilesetId": json_guid(ts_guid),
                        "X": ref.tile_x,
                        "Y": ref.tile_y,
                    }
                    if tlayer.autotile > 0:
                        cell["Autotile"] = int(tlayer.autotile)
                    layer_grids[dest_layer][tx][ty] = cell

                # Map tile attribute
                attr = tile.attr
                ak = attr.kind
                if ak == TileAttrType.WALKABLE:
                    if tile.dir_block == 0x0F:
                        attr_grid[tx][ty] = {
                            "$type": f"{_ATTR_NS}.MapBlockedAttribute, {_FW_ASM}",
                            "Type": 1,
                        }
                    elif tile.dir_block != 0:
                        partial_dir_blocks_total += 1
                elif ak in (
                    TileAttrType.BLOCKED,
                    TileAttrType.KEY,
                    TileAttrType.KEY_OPEN,
                    TileAttrType.DOOR,
                    TileAttrType.CLASS_BLOCK,
                    TileAttrType.GUILD_BLOCK,
                    TileAttrType.ROOF_BLOCK,
                ):
                    attr_grid[tx][ty] = {
                        "$type": f"{_ATTR_NS}.MapBlockedAttribute, {_FW_ASM}",
                        "Type": 1,
                    }
                elif ak == TileAttrType.WARP:
                    target_m_guid = map_guids.get(attr.warp_map)
                    if target_m_guid is not None:
                        wx = max(0, min(map_width - 1, int(attr.warp_x)))
                        wy = max(0, min(map_height - 1, int(attr.warp_y)))
                        wdir = int(attr.warp_dir)
                        # Intersect WarpDirection: 0=Retain, 1=Up, 2=Down, 3=Left, 4=Right
                        if wdir < 0 or wdir > 4:
                            wdir = 0
                        attr_grid[tx][ty] = {
                            "$type": f"{_ATTR_NS}.MapWarpAttribute, {_FW_ASM}",
                            "MapId": json_guid(target_m_guid),
                            "X": wx,
                            "Y": wy,
                            "Direction": wdir,
                            "ChangeInstance": False,
                            "InstanceType": 0,
                            "WarpSound": None,
                            "Type": 5,
                        }
                    else:
                        dangling_warps_total += 1
                elif ak == TileAttrType.ITEM:
                    if attr.item_id in item_guids:
                        attr_grid[tx][ty] = {
                            "$type": f"{_ATTR_NS}.MapItemAttribute, {_FW_ASM}",
                            "ItemId": json_guid(item_guids[attr.item_id]),
                            "Quantity": max(1, int(attr.item_amount)),
                            "RespawnTime": 15000,
                            "Type": 2,
                        }
                elif ak == TileAttrType.NPC_AVOID:
                    attr_grid[tx][ty] = {
                        "$type": f"{_ATTR_NS}.MapNpcAvoidAttribute, {_FW_ASM}",
                        "Type": 4,
                    }
                elif ak == TileAttrType.RESOURCE:
                    if attr.resource_id in resource_guids:
                        attr_grid[tx][ty] = {
                            "$type": f"{_ATTR_NS}.MapResourceAttribute, {_FW_ASM}",
                            "ResourceId": json_guid(resource_guids[attr.resource_id]),
                            "SpawnLevel": 0,
                            "Type": 7,
                        }
                elif ak == TileAttrType.SLIDE:
                    sdir = int(attr.slide_dir) if 0 <= int(attr.slide_dir) <= 3 else 1
                    attr_grid[tx][ty] = {
                        "$type": f"{_ATTR_NS}.MapSlideAttribute, {_FW_ASM}",
                        "Direction": sdir,
                        "Type": 10,
                    }
                elif ak == TileAttrType.SOUND:
                    snd = manifest.resolve_sound(attr.sound_file) if attr.sound_file else ""
                    if snd:
                        attr_grid[tx][ty] = {
                            "$type": f"{_ATTR_NS}.MapSoundAttribute, {_FW_ASM}",
                            "File": snd,
                            "Distance": 10,
                            "LoopInterval": 0,
                            "Type": 6,
                        }
                elif ak == TileAttrType.HOOKSHOT:
                    attr_grid[tx][ty] = {
                        "$type": f"{_ATTR_NS}.MapGrappleStoneAttribute, {_FW_ASM}",
                        "Type": 9,
                    }
                elif ak == TileAttrType.LIGHT:
                    map_lights.append(
                        {
                            "Color": {"A": 255, "R": 255, "G": 240, "B": 200},
                            "Expand": 0.0,
                            "Intensity": 220,
                            "OffsetX": 0,
                            "OffsetY": 0,
                            "Size": 128,
                            "TileX": tx,
                            "TileY": ty,
                        }
                    )
                elif ak == TileAttrType.SHOP:
                    if attr.shop_id in shop_guids:
                        _add_local_event(
                            "shop",
                            f"Shop {attr.shop_id}",
                            tx,
                            ty,
                            [
                                {
                                    "$type": f"{_CMD_NS}.OpenShopCommand, {_FW_ASM}",
                                    "ShopId": json_guid(shop_guids[attr.shop_id]),
                                }
                            ],
                            trigger=1,  # PlayerCollide
                            passable=True,
                        )
                elif ak == TileAttrType.BANK:
                    _add_local_event(
                        "bank",
                        "Bank",
                        tx,
                        ty,
                        [{"$type": f"{_CMD_NS}.OpenBankCommand, {_FW_ASM}"}],
                        trigger=0,  # ActionButton
                        passable=True,
                    )
                elif ak in (TileAttrType.SIGN, TileAttrType.NOTICE, TileAttrType.CHAT):
                    msg = "\n".join(line for line in attr.text_lines if line.strip()).strip()
                    if msg:
                        _add_local_event(
                            ak.value,
                            f"{ak.value.title()} ({tx},{ty})",
                            tx,
                            ty,
                            [
                                {
                                    "$type": f"{_CMD_NS}.ShowTextCommand, {_FW_ASM}",
                                    "Text": msg,
                                    "Face": "",
                                }
                            ],
                            trigger=0 if ak == TileAttrType.SIGN else 1,
                            passable=(ak != TileAttrType.SIGN),
                        )
                elif ak == TileAttrType.HEAL:
                    amt = max(1, int(attr.heal_amount)) if attr.heal_amount else 9999
                    cmds: list[dict[str, Any]] = []
                    if attr.heal_vital in (0, 1):
                        cmds.append(
                            {
                                "$type": f"{_CMD_NS}.RestoreHpCommand, {_FW_ASM}",
                                "Amount": amt,
                            }
                        )
                    if attr.heal_vital in (0, 2):
                        cmds.append(
                            {
                                "$type": f"{_CMD_NS}.RestoreMpCommand, {_FW_ASM}",
                                "Amount": amt,
                            }
                        )
                    if cmds:
                        _add_local_event(
                            "heal",
                            "Heal Tile",
                            tx,
                            ty,
                            cmds,
                            trigger=1,
                            passable=True,
                        )
                elif ak in (TileAttrType.TRAP, TileAttrType.KILL):
                    dmg = max(1, int(attr.damage)) if attr.damage else 9999
                    _add_local_event(
                        ak.value,
                        f"{ak.value.title()} Tile",
                        tx,
                        ty,
                        [
                            {
                                "$type": f"{_CMD_NS}.RestoreHpCommand, {_FW_ASM}",
                                "Amount": -dmg,
                            }
                        ],
                        trigger=1,
                        passable=True,
                    )
                elif ak == TileAttrType.NPC_SPAWN:
                    # Resolve map-local NPC slot (1-based) to NPC id if available
                    slot_num = attr.npc_slot
                    matched_npc_id = 0
                    for sp in lmap.npc_spawns:
                        if sp.slot == slot_num and sp.npc_id in npc_guids:
                            matched_npc_id = sp.npc_id
                            break
                    if matched_npc_id:
                        ndir = int(attr.npc_dir) + 1 if 0 <= int(attr.npc_dir) <= 3 else 0
                        map_npc_spawns.append(
                            {
                                "Direction": ndir,
                                "NpcId": json_guid(npc_guids[matched_npc_id]),
                                "X": tx,
                                "Y": ty,
                            }
                        )

                if tile.light > 0 and ak != TileAttrType.LIGHT:
                    map_lights.append(
                        {
                            "Color": {"A": 255, "R": 255, "G": 240, "B": 200},
                            "Expand": 0.0,
                            "Intensity": 200,
                            "OffsetX": 0,
                            "OffsetY": 0,
                            "Size": 128,
                            "TileX": tx,
                            "TileY": ty,
                        }
                    )

            tile_blob = pickle_string(_json_compact(layer_grids), compress=compress_maps)
            attr_blob = pickle_string(_json_compact(attr_grid), compress=compress_maps)

            nb = safe_neighbors[idx]
            music_file = manifest.resolve_music(lmap.music) if lmap.music else ""
            sound_file = manifest.resolve_sound(lmap.bgs) if lmap.bgs else ""
            fog_file = manifest.fogs.get(lmap.fog, "") if lmap.fog > 0 else ""
            r_hue, g_hue, b_hue, a_hue = lmap.tint_rgba
            # MapZone: 0=Normal, 1=Safe, 2=Arena (legacy moral: 0=None, 1=Safe, 2=Arena/NoPenalty)
            zone_type = lmap.moral if lmap.moral in (0, 1, 2) else 0

            conn.execute(
                """
                INSERT INTO "Maps" (
                    "Id", "Name", "AHue", "Attributes", "BHue", "Brightness",
                    "Down", "Events", "Fog", "FogTransparency", "FogXSpeed", "FogYSpeed",
                    "GHue", "HideEquipment", "IsIndoors", "Left", "Lights", "Music",
                    "NpcSpawns", "OverlayGraphic", "Panorama", "PlayerLightColor",
                    "PlayerLightExpand", "PlayerLightIntensity", "PlayerLightSize",
                    "RHue", "Revision", "Right", "Sound", "TileData", "TimeCreated",
                    "Up", "WeatherAnimation", "WeatherIntensity", "WeatherXSpeed",
                    "WeatherYSpeed", "ZoneType"
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    sql_guid(m_guid),
                    lmap.name or f"Map {idx}",
                    int(a_hue),
                    sqlite3.Binary(attr_blob),
                    int(b_hue),
                    100,
                    sql_guid(map_guids.get(nb["down"])),
                    _json_compact(map_event_ids),
                    fog_file or None,
                    int(lmap.fog_opacity),
                    int(lmap.fog_speed),
                    0,
                    int(g_hue),
                    0,
                    1 if lmap.indoors else 0,
                    sql_guid(map_guids.get(nb["left"])),
                    _json_compact(map_lights),
                    music_file or None,
                    _json_compact(map_npc_spawns),
                    None,
                    None,
                    _WHITE_COLOR_JSON,
                    0.0,
                    255,
                    300,
                    int(r_hue),
                    max(0, int(lmap.revision)),
                    sql_guid(map_guids.get(nb["right"])),
                    sound_file or None,
                    sqlite3.Binary(tile_blob),
                    m_time,
                    sql_guid(map_guids.get(nb["up"])),
                    SQL_GUID_EMPTY,
                    max(0, int(lmap.weather_intensity)),
                    0,
                    0,
                    zone_type,
                ),
            )

            map_list_items.append(
                {
                    "$type": f"{_MAPLIST_NS}.MapListMap, {_FW_ASM}",
                    "MapId": json_guid(m_guid),
                    "TimeCreated": m_time,
                    "Name": lmap.name or f"Map {idx}",
                    "Type": 1,
                }
            )

        if clipped_tiles_total:
            warnings.append(
                f"Clipped {clipped_tiles_total} tile(s) outside {map_width}x{map_height} Intersect map bounds."
            )
        if dropped_extra_layers_total:
            warnings.append(
                f"Truncated {dropped_extra_layers_total} extra-layer tile placement(s) exceeding Intersect's 5 default layers."
            )
        if unmapped_tiles_total:
            warnings.append(
                f"Skipped {unmapped_tiles_total} tile placement(s) whose legacy tileset/coordinates had no converted PNG slice."
            )
        if partial_dir_blocks_total:
            warnings.append(
                f"Encountered {partial_dir_blocks_total} partial directional-block tile(s) (Intersect only supports full-tile Blocked attributes; kept walkable)."
            )
        if dangling_warps_total:
            warnings.append(
                f"Skipped {dangling_warps_total} warp attribute(s) pointing to non-existent legacy map indices."
            )

        # 9. MapFolders (singleton MapList tree)
        map_list_guid = guids.get("singleton", "map_folders")
        map_list_json = _json_compact(
            {
                "Id": json_guid(map_list_guid),
                "Items": map_list_items,
            }
        )
        conn.execute(
            'INSERT INTO "MapFolders" ("Id", "JsonData") VALUES (?, ?)',
            (sql_guid(map_list_guid), map_list_json),
        )

        # 10. Classes (ensure >= 1 valid class so Intersect doesn't auto-create broken Base_Male.png)
        first_map_idx = sorted(maps_to_write)[0]
        first_map_guid = map_guids[first_map_idx]
        first_sprite = next(iter(manifest.sprites.values()), "")

        classes_to_write: dict[int, LegacyClass] = dict(project.classes)
        if not classes_to_write:
            warnings.append("No legacy classes found; synthesized default 'Adventurer' class.")
            classes_to_write[1] = LegacyClass(
                index=1,
                name="Adventurer",
                male_sprites=[next(iter(manifest.sprites.keys()), 0)] if manifest.sprites else [],
                female_sprites=[],
                base_hp=100,
                base_mp=30,
                spawn_map=first_map_idx,
                spawn_x=min(5, map_width - 1),
                spawn_y=min(5, map_height - 1),
                spawn_dir=1,
            )
            class_guids[1] = guids.get("class", 1)

        for idx in sorted(classes_to_write):
            cls = classes_to_write[idx]
            spawn_map_guid = map_guids.get(cls.spawn_map, first_map_guid)
            sx = max(0, min(map_width - 1, int(cls.spawn_x)))
            sy = max(0, min(map_height - 1, int(cls.spawn_y)))
            sdir = int(cls.spawn_dir) if 0 <= int(cls.spawn_dir) <= 3 else 1

            cls_sprites: list[dict[str, Any]] = []
            for sid in cls.male_sprites:
                fname = manifest.sprites.get(sid, "")
                if fname:
                    cls_sprites.append({"Face": "", "Gender": 0, "Sprite": fname})
            for sid in cls.female_sprites:
                fname = manifest.sprites.get(sid, "")
                if fname:
                    cls_sprites.append({"Face": "", "Gender": 1, "Sprite": fname})
            if not cls_sprites and first_sprite:
                cls_sprites.append({"Face": "", "Gender": 0, "Sprite": first_sprite})
                cls_sprites.append({"Face": "", "Gender": 1, "Sprite": first_sprite})

            cls_items = [
                {"Id": json_guid(item_guids[item_id]), "Quantity": max(1, int(qty))}
                for item_id, qty in cls.start_items
                if item_id in item_guids
            ]
            cls_spells = [
                {"Id": json_guid(spell_guids[sp_id]), "Level": 1}
                for sp_id in cls.start_spells
                if sp_id in spell_guids
            ]
            base_stats = _map_stats_dict(cls.stats)
            if all(v == 0 for v in base_stats):
                base_stats = [10, 10, 10, 10, 10]
            base_vitals = [max(1, int(cls.base_hp)), max(0, int(cls.base_mp))]

            conn.execute(
                """
                INSERT INTO "Classes" (
                    "Id", "Name", "AttackAnimation", "AttackSpeedModifier", "AttackSpeedValue",
                    "AttackSpriteOverride", "BaseExp", "BasePoints", "CritChance",
                    "CritMultiplier", "Damage", "DamageType", "ExpIncrease",
                    "ExperienceOverrides", "Folder", "IncreasePercentage", "BaseStats",
                    "BaseVitals", "Items", "Spells", "Sprites", "Locked", "PointIncrease",
                    "VitalRegen", "Scaling", "ScalingStat", "SpawnDir", "SpawnMap",
                    "SpawnX", "SpawnY", "StatIncreases", "TimeCreated", "VitalIncreases"
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    sql_guid(class_guids[idx]),
                    cls.name or f"Class {idx}",
                    SQL_GUID_EMPTY,
                    0,
                    0,
                    None,
                    100,
                    0,
                    0,
                    1.5,
                    1,
                    0,
                    50,
                    "{}",
                    "",
                    0,
                    _json_compact(base_stats),
                    _json_compact(base_vitals),
                    _json_compact(cls_items),
                    _json_compact(cls_spells),
                    _json_compact(cls_sprites),
                    1 if cls.locked else 0,
                    1,
                    _ZERO_VITALS_JSON,
                    100,
                    0,
                    sdir,
                    sql_guid(spawn_map_guid),
                    sx,
                    sy,
                    _ZERO_STATS_JSON,
                    next_time(),
                    _ZERO_VITALS_JSON,
                ),
            )

        # 11. Time (singleton DaylightCycleDescriptor row)
        time_guid = guids.get("singleton", "daylight_cycle")
        daylight_hues = _json_compact(
            [
                {"A": 255, "R": 255, "G": 255, "B": 255},
                {"A": 255, "R": 255, "G": 255, "B": 255},
            ]
        )
        conn.execute(
            'INSERT INTO "Time" ("Id", "DaylightHues", "RangeInterval", "Rate", "SyncTime") VALUES (?,?,?,?,?)',
            (sql_guid(time_guid), daylight_hues, 720, 1.0, 1),
        )

        conn.commit()
    finally:
        conn.close()

    # Write Server/resources/config.json and Client/resources/config.json
    server_cfg = build_server_config(
        project,
        map_width=map_width,
        map_height=map_height,
        equip_slots=equip_slots,
    )
    (server_res / "config.json").write_text(
        json.dumps(server_cfg, indent=2) + "\n", encoding="utf-8"
    )
    client_cfg = build_client_config(manifest)
    (client_res / "config.json").write_text(
        json.dumps(client_cfg, indent=2) + "\n", encoding="utf-8"
    )

    if mirror_editor_resources:
        _mirror_client_to_editor(client_res, editor_res)

    # Verify generated DB
    verification_passed = True
    if verify:
        has_media_files = any(
            (client_res / d).is_dir() and any((client_res / d).iterdir())
            for d in ("tilesets", "entities", "items", "paperdolls", "animations", "resources")
        )
        vres = verify_gamedata_db(
            db_path,
            client_resources_dir=client_res if has_media_files else None,
            check_assets_exist=has_media_files,
        )
        verification_passed = vres.passed
        errors.extend(vres.errors)
        warnings.extend(vres.warnings)

    report = ConversionReport(
        source_dir=str(project.profile.root_dir),
        output_dir=str(out_root),
        engine_family=project.profile.family.value,
        engine_variant=project.profile.variant.value,
        version_guess=project.profile.version_guess,
        counts={
            "tilesets": len(tileset_names),
            "maps": len(maps_to_write),
            "events": event_count,
            "items": len(project.items),
            "npcs": len(project.npcs),
            "shops": len(project.shops),
            "spells": len(project.spells),
            "resources": len(project.resources),
            "animations": len(project.animations),
            "classes": len(classes_to_write),
        },
        asset_counts={
            "tilesets": len(tileset_names),
            "sprites": len(manifest.sprites) + len(manifest.big_sprites),
            "items": len(manifest.items),
            "paperdolls": len(manifest.paperdolls),
            "animations": len(manifest.animations),
            "spell_icons": len(manifest.spell_icons),
            "faces": len(manifest.faces),
            "fogs": len(manifest.fogs),
            "resources": len(manifest.resources),
            "music": len(set(manifest.music.values())),
            "sounds": len(set(manifest.sounds.values())),
            "unconverted_midi": len(manifest.unconverted_midi),
        },
        warnings=warnings,
        errors=errors,
        verification_passed=verification_passed,
        metadata={
            "intersect_map_width": map_width,
            "intersect_map_height": map_height,
            "tile_width": project.profile.tile_width,
            "tile_height": project.profile.tile_height,
            "equipment_slots": equip_slots,
            "gamedata_db": str(db_path),
            "server_config": str(server_res / "config.json"),
        },
    )

    (out_root / "conversion_report.json").write_text(
        json.dumps(report.to_dict(), indent=2) + "\n", encoding="utf-8"
    )
    (out_root / "CONVERSION_REPORT.md").write_text(
        report.to_markdown(), encoding="utf-8"
    )
    return report


@dataclass
class VerificationResult:
    """Structured result of `verify_gamedata_db()`."""

    db_path: str
    passed: bool
    table_counts: dict[str, int] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    checked_maps: int = 0
    checked_assets: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def verify_gamedata_db(
    db_path: Path | str,
    client_resources_dir: Path | str | None = None,
    *,
    check_assets_exist: bool = True,
) -> VerificationResult:
    """Audit an Intersect `gamedata.db` for full structural, binary, GUID,
    referential, and (optionally) on-disk asset integrity.
    """
    path = Path(db_path)
    errors: list[str] = []
    warnings: list[str] = []
    table_counts: dict[str, int] = {}
    checked_maps = 0
    checked_assets = 0

    if not path.is_file():
        return VerificationResult(
            db_path=str(path),
            passed=False,
            errors=[f"Database file does not exist: {path}"],
        )

    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    try:
        # 1. SQLite integrity & FK check
        ic = conn.execute("PRAGMA integrity_check;").fetchone()
        if not ic or ic[0] != "ok":
            errors.append(f"SQLite PRAGMA integrity_check failed: {ic}")
        fk_violations = conn.execute("PRAGMA foreign_key_check;").fetchall()
        if fk_violations:
            errors.append(f"SQLite foreign key violations: {len(fk_violations)}")

        # 2. All 21 game tables + __EFMigrationsHistory present
        tables = {
            r[0]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        expected = GAME_TABLES | {"__EFMigrationsHistory"}
        missing_tables = sorted(expected - tables)
        if missing_tables:
            errors.append(f"Missing required tables: {missing_tables}")
            return VerificationResult(
                db_path=str(path), passed=False, errors=errors, warnings=warnings
            )

        for t in sorted(GAME_TABLES):
            table_counts[t] = conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]

        # 3. All 65 EF Core migrations present
        migs = {
            r["MigrationId"]: r["ProductVersion"]
            for r in conn.execute('SELECT "MigrationId", "ProductVersion" FROM "__EFMigrationsHistory"')
        }
        missing_migs = [m for m in GAME_MIGRATION_IDS if m not in migs]
        if missing_migs:
            errors.append(f"Missing {len(missing_migs)} __EFMigrationsHistory entries (e.g. {missing_migs[:3]})")
        bad_pv = [m for m, pv in migs.items() if pv != EF_PRODUCT_VERSION]
        if bad_pv:
            warnings.append(f"{len(bad_pv)} migrations have ProductVersion != {EF_PRODUCT_VERSION}")

        # 4. Uppercase SQLite GUID TEXT check across ALL 21 tables
        for table, cols in GUID_COLUMNS_BY_TABLE.items():
            col_sql = ", ".join(f'"{c}"' for c in cols)
            for row in conn.execute(f'SELECT {col_sql} FROM "{table}"'):
                for col in cols:
                    val = row[col]
                    if val is None:
                        errors.append(f"{table}.{col} has NULL GUID")
                    elif not isinstance(val, str) or not _UPPER_UUID_RE.match(val):
                        errors.append(
                            f"{table}.{col} invalid/non-uppercase SQLite GUID: {val!r}"
                        )

        # 5. Non-NULL [Owned] value-type column check
        for table, cols in OWNED_NON_NULL_COLUMNS.items():
            col_sql = ", ".join(f'"{c}"' for c in cols)
            for row in conn.execute(f'SELECT {col_sql} FROM "{table}"'):
                for col in cols:
                    if row[col] is None:
                        errors.append(
                            f"{table}.{col} is NULL (violates EF Core [Owned] non-nullable CLR property)"
                        )

        # Collect known ID sets (lowercase for JSON lookup, uppercase for SQL lookup)
        def _id_set(table: str) -> set[str]:
            return {
                r[0].lower() for r in conn.execute(f'SELECT "Id" FROM "{table}"')
            }

        tileset_ids = _id_set("Tilesets")
        map_ids = _id_set("Maps")
        item_ids = _id_set("Items")
        npc_ids = _id_set("Npcs")
        shop_ids = _id_set("Shops")
        spell_ids = _id_set("Spells")
        resource_ids = _id_set("Resources")
        anim_ids = _id_set("Animations")
        event_ids = _id_set("Events")

        # 6. Verify Maps: LZ4Pickler TileData + Attributes, $type strings, neighbor symmetry, refs
        map_neighbors: dict[str, dict[str, str]] = {}
        for row in conn.execute('SELECT * FROM "Maps"'):
            checked_maps += 1
            mid = row["Id"].lower()
            map_neighbors[mid] = {
                "up": row["Up"].lower(),
                "down": row["Down"].lower(),
                "left": row["Left"].lower(),
                "right": row["Right"].lower(),
            }

            # TileData LZ4Pickler round-trip
            tile_blob = row["TileData"]
            if not isinstance(tile_blob, (bytes, bytearray)) or len(tile_blob) == 0:
                errors.append(f"Maps[{mid}].TileData is missing or empty")
            else:
                try:
                    inspect_header(tile_blob)
                    tile_json = json.loads(unpickle_string(tile_blob))
                    if not isinstance(tile_json, dict) or not tile_json:
                        errors.append(f"Maps[{mid}].TileData decoded to non-dict/empty")
                    else:
                        for lname, grid in tile_json.items():
                            if not isinstance(grid, list) or not grid:
                                errors.append(f"Maps[{mid}].TileData[{lname}] is empty")
                                continue
                            for col_arr in grid:
                                for cell in col_arr:
                                    if not isinstance(cell, dict):
                                        continue
                                    tid = cell.get("TilesetId", "")
                                    if tid and tid.lower() != JSON_GUID_EMPTY and tid.lower() not in tileset_ids:
                                        errors.append(
                                            f"Maps[{mid}] references missing TilesetId {tid}"
                                        )
                except Exception as exc:
                    errors.append(f"Maps[{mid}].TileData failed LZ4/JSON decode: {exc}")

            # Attributes LZ4Pickler round-trip + $type validation
            attr_blob = row["Attributes"]
            if not isinstance(attr_blob, (bytes, bytearray)) or len(attr_blob) == 0:
                errors.append(f"Maps[{mid}].Attributes is missing or empty")
            else:
                try:
                    inspect_header(attr_blob)
                    attr_json = json.loads(unpickle_string(attr_blob))
                    if not isinstance(attr_json, list):
                        errors.append(f"Maps[{mid}].Attributes decoded to non-list")
                    else:
                        for col_arr in attr_json:
                            for cell in col_arr:
                                if cell is None:
                                    continue
                                tstr = cell.get("$type")
                                if tstr not in VALID_MAP_ATTRIBUTE_TYPES:
                                    errors.append(
                                        f"Maps[{mid}] attribute has invalid $type: {tstr!r}"
                                    )
                                if tstr and "MapWarpAttribute" in tstr:
                                    wmid = str(cell.get("MapId", "")).lower()
                                    if wmid != JSON_GUID_EMPTY and wmid not in map_ids:
                                        errors.append(f"Maps[{mid}] warp points to missing MapId {wmid}")
                                elif tstr and "MapItemAttribute" in tstr:
                                    iid = str(cell.get("ItemId", "")).lower()
                                    if iid != JSON_GUID_EMPTY and iid not in item_ids:
                                        errors.append(f"Maps[{mid}] item attr points to missing ItemId {iid}")
                                elif tstr and "MapResourceAttribute" in tstr:
                                    rid = str(cell.get("ResourceId", "")).lower()
                                    if rid != JSON_GUID_EMPTY and rid not in resource_ids:
                                        errors.append(f"Maps[{mid}] resource attr points to missing ResourceId {rid}")
                                elif tstr and "MapAnimationAttribute" in tstr:
                                    aid = str(cell.get("AnimationId", "")).lower()
                                    if aid != JSON_GUID_EMPTY and aid not in anim_ids:
                                        errors.append(f"Maps[{mid}] anim attr points to missing AnimationId {aid}")
                except Exception as exc:
                    errors.append(f"Maps[{mid}].Attributes failed LZ4/JSON decode: {exc}")

            # Map NpcSpawns & Events refs
            for sp in json.loads(row["NpcSpawns"] or "[]"):
                nid = str(sp.get("NpcId", "")).lower()
                if nid != JSON_GUID_EMPTY and nid not in npc_ids:
                    errors.append(f"Maps[{mid}] NpcSpawn references missing NpcId {nid}")
            for eid in json.loads(row["Events"] or "[]"):
                el = str(eid).lower()
                if el not in event_ids:
                    errors.append(f"Maps[{mid}] Events references missing EventId {eid}")
                else:
                    ev_row = conn.execute(
                        'SELECT "MapId", "CommonEvent" FROM "Events" WHERE "Id" = ?',
                        (el.upper(),),
                    ).fetchone()
                    if ev_row and ev_row["CommonEvent"] == 0 and ev_row["MapId"].lower() != mid:
                        errors.append(
                            f"Maps[{mid}] local Event[{el}] has mismatched MapId={ev_row['MapId']}"
                        )

        # Map neighbor bidirectionality
        opp = {"up": "down", "down": "up", "left": "right", "right": "left"}
        for mid, nb in map_neighbors.items():
            for d, target in nb.items():
                if target == JSON_GUID_EMPTY:
                    continue
                if target not in map_neighbors:
                    errors.append(f"Maps[{mid}].{d} points to non-existent MapId {target}")
                elif map_neighbors[target][opp[d]] != mid:
                    errors.append(
                        f"Maps[{mid}].{d}={target} is not bidirectional ({target}.{opp[d]}={map_neighbors[target][opp[d]]})"
                    )

        # 7. Verify Resources.States JSON & no reserved GUIDs
        for row in conn.execute('SELECT "Id", "States", "Drops", "DeathAnimation" FROM "Resources"'):
            rid = row["Id"].lower()
            states = json.loads(row["States"] or "{}")
            if not isinstance(states, dict) or not states:
                errors.append(f"Resources[{rid}].States must be a non-empty JSON object")
            for skey in states:
                if skey.lower() in RESERVED_RESOURCE_STATE_GUIDS:
                    errors.append(f"Resources[{rid}].States uses reserved GUID {skey}")
            for d in json.loads(row["Drops"] or "[]"):
                iid = str(d.get("ItemId", "")).lower()
                if iid != JSON_GUID_EMPTY and iid not in item_ids:
                    errors.append(f"Resources[{rid}] drop references missing ItemId {iid}")

        # 8. Verify Animations Light array lengths >= FrameCount
        for row in conn.execute(
            'SELECT "Id", "Lower_FrameCount", "Lower_Light", "Upper_FrameCount", "Upper_Light" FROM "Animations"'
        ):
            aid = row["Id"].lower()
            for prefix in ("Lower", "Upper"):
                fc = row[f"{prefix}_FrameCount"]
                lights = json.loads(row[f"{prefix}_Light"] or "[]")
                if not isinstance(lights, list) or len(lights) < fc:
                    errors.append(
                        f"Animations[{aid}].{prefix}_Light length ({len(lights)}) < FrameCount ({fc})"
                    )

        # 9. Verify Shops / Npcs / Classes / Events / MapFolders refs
        for row in conn.execute('SELECT "Id", "DefaultCurrency", "SellingItems", "BuyingItems" FROM "Shops"'):
            sid = row["Id"].lower()
            dc = row["DefaultCurrency"].lower()
            if dc != JSON_GUID_EMPTY and dc not in item_ids:
                errors.append(f"Shops[{sid}].DefaultCurrency missing ItemId {dc}")
            for col in ("SellingItems", "BuyingItems"):
                for entry in json.loads(row[col] or "[]"):
                    iid = str(entry.get("ItemId", "")).lower()
                    cid = str(entry.get("CostItemId", "")).lower()
                    if iid != JSON_GUID_EMPTY and iid not in item_ids:
                        errors.append(f"Shops[{sid}].{col} missing ItemId {iid}")
                    if cid != JSON_GUID_EMPTY and cid not in item_ids:
                        errors.append(f"Shops[{sid}].{col} missing CostItemId {cid}")

        for row in conn.execute('SELECT "Id", "Drops", "Spells" FROM "Npcs"'):
            nid = row["Id"].lower()
            for d in json.loads(row["Drops"] or "[]"):
                iid = str(d.get("ItemId", "")).lower()
                if iid != JSON_GUID_EMPTY and iid not in item_ids:
                    errors.append(f"Npcs[{nid}].Drops missing ItemId {iid}")
            for spid in json.loads(row["Spells"] or "[]"):
                if str(spid).lower() not in spell_ids:
                    errors.append(f"Npcs[{nid}].Spells missing SpellId {spid}")

        for row in conn.execute('SELECT "Id", "SpawnMap", "Items", "Spells" FROM "Classes"'):
            cid = row["Id"].lower()
            sm = row["SpawnMap"].lower()
            if sm != JSON_GUID_EMPTY and sm not in map_ids:
                errors.append(f"Classes[{cid}].SpawnMap missing MapId {sm}")
            for ci in json.loads(row["Items"] or "[]"):
                iid = str(ci.get("Id", "")).lower()
                if iid != JSON_GUID_EMPTY and iid not in item_ids:
                    errors.append(f"Classes[{cid}].Items missing ItemId {iid}")
            for cs in json.loads(row["Spells"] or "[]"):
                spid = str(cs.get("Id", "")).lower()
                if spid != JSON_GUID_EMPTY and spid not in spell_ids:
                    errors.append(f"Classes[{cid}].Spells missing SpellId {spid}")

        for row in conn.execute('SELECT "Id", "JsonData" FROM "MapFolders"'):
            ml = json.loads(row["JsonData"] or "{}")
            for item in ml.get("Items", []):
                if item.get("Type") == 1:
                    mid = str(item.get("MapId", "")).lower()
                    if mid not in map_ids:
                        errors.append(f"MapFolders references missing MapId {mid}")

        # 9b. Verify Events.Pages JSON contract (ConditionListsSerializer string + valid command $type)
        for row in conn.execute('SELECT "Id", "Pages" FROM "Events"'):
            eid = row["Id"].lower()
            try:
                pages = json.loads(row["Pages"] or "[]")
            except Exception as exc:
                errors.append(f"Events[{eid}].Pages invalid JSON: {exc}")
                continue
            if not isinstance(pages, list):
                errors.append(f"Events[{eid}].Pages must be a JSON list")
                continue
            for p_idx, page in enumerate(pages):
                if not isinstance(page, dict):
                    errors.append(f"Events[{eid}].Pages[{p_idx}] is not a JSON object")
                    continue
                cl = page.get("ConditionLists")
                if not isinstance(cl, dict) or not isinstance(cl.get("Lists"), str):
                    errors.append(
                        f"Events[{eid}].Pages[{p_idx}].ConditionLists.Lists must be a JSON string (ConditionListsSerializer), got {type(cl.get('Lists') if isinstance(cl, dict) else cl).__name__}"
                    )
                else:
                    try:
                        parsed_cl = json.loads(cl["Lists"])
                        if not isinstance(parsed_cl, list):
                            errors.append(f"Events[{eid}].Pages[{p_idx}].ConditionLists.Lists JSON does not decode to a list")
                    except Exception as exc:
                        errors.append(f"Events[{eid}].Pages[{p_idx}].ConditionLists.Lists invalid inner JSON: {exc}")

                cmd_lists = page.get("CommandLists", {})
                if not isinstance(cmd_lists, dict):
                    errors.append(f"Events[{eid}].Pages[{p_idx}].CommandLists must be an object")
                    continue
                for cl_id, cmds in cmd_lists.items():
                    if not isinstance(cmds, list):
                        errors.append(f"Events[{eid}].Pages[{p_idx}].CommandLists[{cl_id}] must be a list")
                        continue
                    for c_idx, cmd in enumerate(cmds):
                        tstr = cmd.get("$type") if isinstance(cmd, dict) else None
                        if not isinstance(tstr, str) or not tstr.startswith(f"{_CMD_NS}.") or not tstr.endswith(f", {_FW_ASM}"):
                            errors.append(
                                f"Events[{eid}].Pages[{p_idx}].CommandLists[{cl_id}][{c_idx}] invalid $type: {tstr!r}"
                            )
                        elif "OpenShopCommand" in tstr:
                            sh_id = str(cmd.get("ShopId", "")).lower()
                            if sh_id != JSON_GUID_EMPTY and sh_id not in shop_ids:
                                errors.append(
                                    f"Events[{eid}] OpenShopCommand references missing ShopId {sh_id}"
                                )

        # 10. Optional on-disk asset existence check
        if client_resources_dir is not None and check_assets_exist:
            res_root = Path(client_resources_dir)
            checked_pairs: set[tuple[str, str]] = set()

            def _check_file(subdir: str, filename: str | None, context: str) -> None:
                nonlocal checked_assets
                if not filename or not filename.strip():
                    return
                fname = filename.strip()
                key = (subdir, fname.lower())
                if key in checked_pairs:
                    return
                checked_pairs.add(key)
                checked_assets += 1
                target = res_root / subdir / fname
                if not target.is_file():
                    # Try case-insensitive fallback match on Linux
                    dpath = res_root / subdir
                    found = False
                    if dpath.is_dir():
                        low = fname.lower()
                        found = any(p.name.lower() == low for p in dpath.iterdir())
                    if not found:
                        errors.append(f"Missing asset file '{subdir}/{fname}' referenced by {context}")

            for row in conn.execute('SELECT "Name" FROM "Tilesets"'):
                _check_file("tilesets", row["Name"], "Tilesets")
            for row in conn.execute('SELECT "Name", "Icon", "MalePaperdoll", "FemalePaperdoll" FROM "Items"'):
                _check_file("items", row["Icon"], f"Item({row['Name']})")
                _check_file("paperdolls", row["MalePaperdoll"], f"Item({row['Name']})")
                _check_file("paperdolls", row["FemalePaperdoll"], f"Item({row['Name']})")
            for row in conn.execute('SELECT "Name", "Sprite" FROM "Npcs"'):
                _check_file("entities", row["Sprite"], f"Npc({row['Name']})")
            for row in conn.execute('SELECT "Name", "Icon" FROM "Spells"'):
                _check_file("spells", row["Icon"], f"Spell({row['Name']})")
            for row in conn.execute('SELECT "Name", "Sound", "Lower_Sprite", "Upper_Sprite" FROM "Animations"'):
                _check_file("sounds", row["Sound"], f"Animation({row['Name']})")
                _check_file("animations", row["Lower_Sprite"], f"Animation({row['Name']})")
                _check_file("animations", row["Upper_Sprite"], f"Animation({row['Name']})")
            for row in conn.execute('SELECT "Name", "Sprites" FROM "Classes"'):
                for sp in json.loads(row["Sprites"] or "[]"):
                    _check_file("entities", sp.get("Sprite"), f"Class({row['Name']})")
                    _check_file("faces", sp.get("Face"), f"Class({row['Name']})")
            for row in conn.execute('SELECT "Name", "States" FROM "Resources"'):
                for st in json.loads(row["States"] or "{}").values():
                    sub = "tilesets" if st.get("TextureType") == 1 else "resources"
                    _check_file(sub, st.get("TextureName"), f"Resource({row['Name']})")
            for row in conn.execute('SELECT "Name", "Music", "Sound", "Fog" FROM "Maps"'):
                _check_file("music", row["Music"], f"Map({row['Name']})")
                _check_file("sounds", row["Sound"], f"Map({row['Name']})")
                _check_file("fogs", row["Fog"], f"Map({row['Name']})")
            for row in conn.execute('SELECT "Name", "BuySound", "SellSound" FROM "Shops"'):
                _check_file("sounds", row["BuySound"], f"Shop({row['Name']})")
                _check_file("sounds", row["SellSound"], f"Shop({row['Name']})")

    finally:
        conn.close()

    return VerificationResult(
        db_path=str(path),
        passed=(len(errors) == 0),
        table_counts=table_counts,
        errors=errors,
        warnings=warnings,
        checked_maps=checked_maps,
        checked_assets=checked_assets,
    )
