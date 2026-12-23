"""Family C parsers: Eclipse Origins 2.0-4.3.4, Crystalshire DE/Updated, Eclipse Worlds 1.2.7, Skywyre 3, & Final Frontier."""

from __future__ import annotations

from pathlib import Path

from ..ir import (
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
    Lost,
    SpellKind,
    TileAttrType,
)
from .eo_events import parse_event_file, parse_names_file
from .family_a import _is_map_populated, _normalize_legacy_drop_chance
from .ini_utils import extract_numeric_id, find_child_ci, ini_int, ini_str, read_ini_file
from .vb6_binary import VB6Reader

LAYER_NAMES_5 = ("Ground", "Mask", "Mask2", "Fringe", "Fringe2")
EX_LAYER_NAMES_6 = ("Mask3", "Mask4", "Mask5", "Fringe3", "Fringe4", "Fringe5")
STAT_NAMES_EO = ("strength", "endurance", "intelligence", "agility", "willpower")

_EO_TILE_ATTR_MAP: dict[int, TileAttrType] = {
    0: TileAttrType.WALKABLE,
    1: TileAttrType.BLOCKED,
    2: TileAttrType.WARP,
    3: TileAttrType.ITEM,
    4: TileAttrType.NPC_AVOID,
    5: TileAttrType.KEY,
    6: TileAttrType.KEY_OPEN,
    7: TileAttrType.RESOURCE,
    8: TileAttrType.WARP,  # TILE_TYPE_DOOR: a warp that shows an opening door
    9: TileAttrType.NPC_SPAWN,
    10: TileAttrType.SHOP,
    11: TileAttrType.BANK,
    12: TileAttrType.HEAL,
    13: TileAttrType.TRAP,
    14: TileAttrType.SLIDE,
    15: TileAttrType.SOUND,
    16: TileAttrType.HOUSE,
    17: TileAttrType.INSTANCE,
    18: TileAttrType.RANDOM_DUNGEON,
}

_EW_TILE_ATTR_MAP: dict[int, TileAttrType] = {
    0: TileAttrType.WALKABLE,
    1: TileAttrType.BLOCKED,
    2: TileAttrType.WARP,
    3: TileAttrType.ITEM,
    4: TileAttrType.NPC_AVOID,
    5: TileAttrType.RESOURCE,
    6: TileAttrType.NPC_SPAWN,
    7: TileAttrType.SHOP,
    8: TileAttrType.BANK,
    9: TileAttrType.HEAL,
    10: TileAttrType.TRAP,
    11: TileAttrType.SLIDE,
    12: TileAttrType.CHECKPOINT,
    13: TileAttrType.SOUND,
}


# Item(...).Data3 of a weapon must equal Resource(...).ToolRequired: 1, 2 or 3
ORIGINS_TOOLS = ("Hatchet", "Fishing Rod", "Pickaxe")

# Engines that roll ``Rnd <= DropChance`` store the chance as a fraction from 0 to 1.
FRACTION_DROP_VARIANTS = frozenset(
    {
        EngineVariant.CRYSTALSHIRE_DE,
        EngineVariant.CRYSTALSHIRE_UPDATED,
        EngineVariant.SKYWYRE_3,
        EngineVariant.ECLIPSE_WORLDS_127,
    }
)

# Folders under server/data that hold game content this converter does not read yet
_UNREAD_FOLDERS: dict[str, tuple[str, str]] = {
    "quests": ("Quest", "Rebuild it in Intersect's quest editor."),
    "convs": ("Conversation", "Crystalshire dialogue trees have no parser yet."),
    "pets": ("Pet", "Intersect has no pets."),
    "zones": ("Zone", "Zones that share monsters across maps have no counterpart."),
    "combos": ("Item combination", "Rebuild it as an Intersect crafting recipe."),
    "projectiles": ("Projectile", "Eclipse Origins projectiles have no parser yet."),
    "random dungeons": ("Random dungeon", "Intersect maps are fixed."),
    "pokemon": ("Pokémon record", "This belongs to the Pokémon Origins fork."),
}


# What records hold but no rule carries over (LegacyItem.lost and the like)
SHOOTER: Lost = ("Monster that shoots", "Projectiles are not converted yet.", "")
COLLECTOR: Lost = (
    "Monster that picks up items", "Intersect's monsters leave items on the ground.", ""
)
AIMED_AREA: Lost = (
    "Area spell with a direction", "Areas are round in Intersect. It hits on all sides now.", ""
)


def _combat_skill(skill: int, level: int) -> list[Lost]:
    """The Final Frontier trains a skill for each kind of weapon."""
    if skill <= 0:
        return []
    reason = "Intersect has no skills to train. It neither needs nor improves one now."
    return [("Combat skill", reason, f"skill {skill}, level {level}")]


def _eclipse_worlds_only(**settings: object) -> list[Lost]:
    reason = "The converter has no rule for it yet."
    return [
        ("Setting of Eclipse Worlds", reason, f"{name.replace('_', ' ')}: {value}")
        for name, value in settings.items()
        if value
    ]


def _fog_alpha(raw: int, variant: EngineVariant) -> int:
    """The fog's alpha value. All engines but Eclipse Worlds store how *transparent* it is."""
    return raw if variant == EngineVariant.ECLIPSE_WORLDS_127 else 255 - raw


def _fraction_chance(raw: float) -> float:
    """``If Rnd <= DropChance`` with a 0..1 fraction, as a percentage."""
    return round(max(0.0, min(1.0, raw)) * 100.0, 4)


def _decode_family_c_tile_attr(
    raw_type: int,
    d1: int,
    d2: int,
    d3: int,
    data4: str,
    variant: EngineVariant,
) -> LegacyTileAttr:
    if variant == EngineVariant.ECLIPSE_WORLDS_127:
        kind = _EW_TILE_ATTR_MAP.get(raw_type, TileAttrType.OTHER)
    elif variant in (EngineVariant.CRYSTALSHIRE_DE, EngineVariant.CRYSTALSHIRE_UPDATED):
        if raw_type == 15:
            kind = TileAttrType.CHAT
        elif raw_type == 16:
            kind = TileAttrType.OTHER
        elif raw_type == 17:
            kind = TileAttrType.SOUND
        else:
            kind = _EO_TILE_ATTR_MAP.get(raw_type, TileAttrType.OTHER)
    elif variant == EngineVariant.SKYWYRE_3:
        if raw_type == 16:
            kind = TileAttrType.LIGHT
        elif raw_type == 17:
            kind = TileAttrType.OTHER
        else:
            kind = _EO_TILE_ATTR_MAP.get(raw_type, TileAttrType.OTHER)
    elif variant == EngineVariant.FINAL_FRONTIER:
        if raw_type == 16:
            kind = TileAttrType.CHECKPOINT  # TILE_TYPE_PLAYERSPAWN
        else:
            kind = _EO_TILE_ATTR_MAP.get(raw_type, TileAttrType.OTHER)
    else:
        kind = _EO_TILE_ATTR_MAP.get(raw_type, TileAttrType.OTHER)

    attr = LegacyTileAttr(
        kind=kind,
        raw_type=raw_type,
        raw_data=(d1, d2, d3),
        raw_strings=(data4,) if data4 else (),
    )
    if kind == TileAttrType.WARP or (
        kind == TileAttrType.CHECKPOINT and variant == EngineVariant.ECLIPSE_WORLDS_127
    ):
        attr.warp_map, attr.warp_x, attr.warp_y = d1, d2, d3
    elif kind == TileAttrType.ITEM:
        attr.item_id, attr.item_amount = d1, max(1, d2) if d1 > 0 else d2
    elif kind == TileAttrType.KEY:
        attr.item_id, attr.take_item = d1, d2 == 1
    elif kind == TileAttrType.KEY_OPEN:
        attr.target_x, attr.target_y = d1, d2
    elif kind == TileAttrType.RESOURCE:
        attr.resource_id = d1
    elif kind == TileAttrType.NPC_SPAWN:
        attr.npc_slot, attr.npc_dir = d1, d2
    elif kind == TileAttrType.SHOP:
        attr.shop_id = d1
    elif kind == TileAttrType.HEAL:
        attr.heal_vital, attr.heal_amount = d1, d2
    elif kind == TileAttrType.TRAP:
        attr.damage = d1
    elif kind == TileAttrType.SLIDE:
        attr.slide_dir = d1
    elif kind == TileAttrType.SOUND:
        attr.sound_file = data4
    elif kind == TileAttrType.LIGHT:
        d4 = int(data4) if data4.strip().isdecimal() else 0
        strength, red, green, blue = (max(0, min(255, value)) for value in (d1, d2, d3, d4))
        attr.light = strength, red, green, blue
    return attr


def _classify_family_c_item_type(
    raw_type: int, variant: EngineVariant, equip_slot_raw: int = 0
) -> tuple[ItemKind, EquipSlot]:
    if variant == EngineVariant.ECLIPSE_WORLDS_127:
        if raw_type == 0:
            return ItemKind.NONE, EquipSlot.NONE
        if raw_type == 1:
            slot_map = {
                1: EquipSlot.WEAPON,
                2: EquipSlot.ARMOR,
                3: EquipSlot.HELMET,
                4: EquipSlot.SHIELD,
                5: EquipSlot.GLOVES,
                6: EquipSlot.BOOTS,
                7: EquipSlot.RING,
                8: EquipSlot.NECKLACE,
            }
            return ItemKind.EQUIPMENT, slot_map.get(equip_slot_raw, EquipSlot.NONE)
        if raw_type == 2:
            return ItemKind.CONSUMABLE, EquipSlot.NONE
        if raw_type == 4:
            return ItemKind.SPELL, EquipSlot.NONE
        return ItemKind.OTHER, EquipSlot.NONE

    if variant == EngineVariant.ECLIPSE_ORIGINS_432:
        # EO 4.3.2 inserts Ring/Necklace/Gloves/Coat at 5..8, shifting >=5 by +4!
        return {
            0: (ItemKind.NONE, EquipSlot.NONE),
            1: (ItemKind.EQUIPMENT, EquipSlot.WEAPON),
            2: (ItemKind.EQUIPMENT, EquipSlot.ARMOR),
            3: (ItemKind.EQUIPMENT, EquipSlot.HELMET),
            4: (ItemKind.EQUIPMENT, EquipSlot.SHIELD),
            5: (ItemKind.EQUIPMENT, EquipSlot.RING),
            6: (ItemKind.EQUIPMENT, EquipSlot.NECKLACE),
            7: (ItemKind.EQUIPMENT, EquipSlot.GLOVES),
            8: (ItemKind.EQUIPMENT, EquipSlot.COAT),
            9: (ItemKind.CONSUMABLE, EquipSlot.NONE),
            10: (ItemKind.KEY, EquipSlot.NONE),
            11: (ItemKind.CURRENCY, EquipSlot.NONE),
            12: (ItemKind.SPELL, EquipSlot.NONE),
            13: (ItemKind.FURNITURE, EquipSlot.NONE),
        }.get(raw_type, (ItemKind.OTHER, EquipSlot.NONE))

    if variant == EngineVariant.CRYSTALSHIRE_UPDATED:
        return {
            0: (ItemKind.NONE, EquipSlot.NONE),
            1: (ItemKind.EQUIPMENT, EquipSlot.WEAPON),
            2: (ItemKind.EQUIPMENT, EquipSlot.ARMOR),
            3: (ItemKind.EQUIPMENT, EquipSlot.HELMET),
            4: (ItemKind.EQUIPMENT, EquipSlot.SHIELD),
            5: (ItemKind.EQUIPMENT, EquipSlot.LEGS),
            6: (ItemKind.EQUIPMENT, EquipSlot.BOOTS),
            7: (ItemKind.CONSUMABLE, EquipSlot.NONE),
            8: (ItemKind.KEY, EquipSlot.NONE),
            9: (ItemKind.CURRENCY, EquipSlot.NONE),
            10: (ItemKind.SPELL, EquipSlot.NONE),
            11: (ItemKind.OTHER, EquipSlot.NONE),
            12: (ItemKind.CONSUMABLE, EquipSlot.NONE),
        }.get(raw_type, (ItemKind.OTHER, EquipSlot.NONE))

    if variant == EngineVariant.SKYWYRE_3:
        return {
            0: (ItemKind.NONE, EquipSlot.NONE),
            1: (ItemKind.EQUIPMENT, EquipSlot.WEAPON),
            2: (ItemKind.EQUIPMENT, EquipSlot.ARMOR),
            3: (ItemKind.EQUIPMENT, EquipSlot.HELMET),
            4: (ItemKind.OTHER, EquipSlot.NONE),  # whetstone
            5: (ItemKind.EQUIPMENT, EquipSlot.BOOTS),
            6: (ItemKind.EQUIPMENT, EquipSlot.NECKLACE),  # charm
            7: (ItemKind.EQUIPMENT, EquipSlot.RING),
            8: (ItemKind.OTHER, EquipSlot.NONE),  # enchant
            9: (ItemKind.EQUIPMENT, EquipSlot.SHIELD),
            10: (ItemKind.CONSUMABLE, EquipSlot.NONE),
            11: (ItemKind.KEY, EquipSlot.NONE),
            12: (ItemKind.CURRENCY, EquipSlot.NONE),
            13: (ItemKind.SPELL, EquipSlot.NONE),
        }.get(raw_type, (ItemKind.OTHER, EquipSlot.NONE))

    # EO 2.0 / 2.3 / 3.0 / 4.2.2 / 4.3.4 / CSDE / EFF
    base = {
        0: (ItemKind.NONE, EquipSlot.NONE),
        1: (ItemKind.EQUIPMENT, EquipSlot.WEAPON),
        2: (ItemKind.EQUIPMENT, EquipSlot.ARMOR),
        3: (ItemKind.EQUIPMENT, EquipSlot.HELMET),
        4: (ItemKind.EQUIPMENT, EquipSlot.SHIELD),
        5: (ItemKind.CONSUMABLE, EquipSlot.NONE),
        6: (ItemKind.KEY, EquipSlot.NONE),
        7: (ItemKind.CURRENCY, EquipSlot.NONE),
        8: (ItemKind.SPELL, EquipSlot.NONE),
    }
    if raw_type in base:
        return base[raw_type]
    if raw_type == 9 and variant in (
        EngineVariant.ECLIPSE_ORIGINS_422,
        EngineVariant.ECLIPSE_ORIGINS_434,
    ):
        return ItemKind.FURNITURE, EquipSlot.NONE
    return ItemKind.OTHER, EquipSlot.NONE


def _classify_family_c_spell_type(raw_type: int, variant: EngineVariant) -> SpellKind:
    base = {
        0: SpellKind.DAMAGE_HP,
        1: SpellKind.DAMAGE_MP,
        2: SpellKind.HEAL_HP,
        3: SpellKind.HEAL_MP,
        4: SpellKind.WARP,
    }
    if raw_type in base:
        return base[raw_type]
    if raw_type == 5 and variant in (
        EngineVariant.ECLIPSE_ORIGINS_422,
        EngineVariant.ECLIPSE_ORIGINS_432,
        EngineVariant.ECLIPSE_ORIGINS_434,
    ):
        return SpellKind.PET
    if raw_type == 5 and variant == EngineVariant.CRYSTALSHIRE_UPDATED:
        return SpellKind.PROJECTILE
    return SpellKind.OTHER


def _clean_none_str(s: str) -> str:
    low = s.strip().lower()
    if low in ("", "none", "none."):
        return ""
    return s.strip()


def _attach_npc_spawn_tiles(
    npc_spawns: list[LegacyMapNpcSpawn], tiles: list[LegacyTile]
) -> None:
    """Propagate EO TILE_TYPE_NPCSPAWN (x, y, dir) onto matching map NPC spawn slots."""
    by_slot = {sp.slot: sp for sp in npc_spawns}
    for tile in tiles:
        if tile.attr.kind == TileAttrType.NPC_SPAWN and tile.attr.npc_slot in by_slot:
            sp = by_slot[tile.attr.npc_slot]
            if sp.x is None:
                sp.x = tile.x
                sp.y = tile.y
                sp.dir = tile.attr.npc_dir


_BOSS_ROOM = 2  # MAP_MORAL_BOSS, Crystalshire


def _safe_or_normal(moral: int) -> int:
    """Family C map types: 1 is a safe zone. 2 is a boss or party map, never an arena."""
    return 1 if moral == 1 else 0


def _load_companion_eventdata(map_path: Path, map_obj: LegacyMap) -> None:
    map_obj.events = parse_event_file(map_path.with_name(f"{map_path.stem}_eventdata.dat"))
    map_obj.event_count = len(map_obj.events)


def _parse_csu_split_map(ini_path: Path, dat_path: Path, map_id: int) -> LegacyMap | None:
    """Parse Crystalshire Updated split map<N>.ini + pure-tile map<N>.dat (87B/tile)."""
    ini = read_ini_file(ini_path)
    if "general" not in ini:
        return None
    name = ini_str(ini, "General", "Name", "").strip()
    music = _clean_none_str(ini_str(ini, "General", "Music", ""))
    raw_moral = ini_int(ini, "General", "Moral", 0)
    moral = _safe_or_normal(raw_moral)
    up = ini_int(ini, "General", "Up", 0)
    down = ini_int(ini, "General", "Down", 0)
    left = ini_int(ini, "General", "Left", 0)
    right = ini_int(ini, "General", "Right", 0)
    boot_map = ini_int(ini, "General", "BootMap", 0)
    boot_x = ini_int(ini, "General", "BootX", 0)
    boot_y = ini_int(ini, "General", "BootY", 0)
    max_x = ini_int(ini, "General", "MaxX", 24)
    max_y = ini_int(ini, "General", "MaxY", 18)
    width, height = max_x + 1, max_y + 1
    if width <= 0 or height <= 0 or width > 256 or height > 256:
        return None

    weather = ini_int(ini, "General", "Weather", 0)
    weather_int = ini_int(ini, "General", "WeatherIntensity", 0)
    fog = ini_int(ini, "General", "Fog", 0)
    fog_spd = ini_int(ini, "General", "FogSpeed", 0)
    fog_op = ini_int(ini, "General", "FogOpacity", 0)
    tint = (
        ini_int(ini, "General", "Red", 0),
        ini_int(ini, "General", "Green", 0),
        ini_int(ini, "General", "Blue", 0),
        ini_int(ini, "General", "Alpha", 0),
    )
    boss_npc = ini_int(ini, "General", "BossNpc", 0)

    npc_spawns: list[LegacyMapNpcSpawn] = []
    for slot in range(1, 31):
        nid = ini_int(ini, "General", f"Npc{slot}", 0)
        if nid > 0:
            npc_spawns.append(LegacyMapNpcSpawn(slot=slot, npc_id=nid))

    grid: list[list[LegacyTile]] = [
        [LegacyTile(x=x, y=y) for x in range(width)] for y in range(height)
    ]

    if dat_path.is_file():
        data = dat_path.read_bytes()
        r = VB6Reader(data)
        expected = width * height * 87
        if len(data) >= expected:
            for x in range(width):
                for y in range(height):
                    t_type = r.byte()
                    d1, d2, d3, d4, _d5 = (
                        r.long(),
                        r.long(),
                        r.long(),
                        r.long(),
                        r.long(),
                    )
                    autotiles = [r.byte() for _ in range(5)]
                    raw_dir = r.byte()
                    layers: dict[str, LegacyTileLayer] = {}
                    for li, lname in enumerate(LAYER_NAMES_5):
                        # Note CSU SaveMap writes (Tileset, x, y) order!
                        tileset = r.long()
                        tx = r.long()
                        ty = r.long()
                        if tileset > 0:
                            layers[lname] = LegacyTileLayer(
                                tileset=tileset,
                                tile_x=tx,
                                tile_y=ty,
                                autotile=autotiles[li],
                            )
                    attr = _decode_family_c_tile_attr(
                        t_type,
                        d1,
                        d2,
                        d3,
                        str(d4) if d4 else "",
                        EngineVariant.CRYSTALSHIRE_UPDATED,
                    )
                    grid[y][x] = LegacyTile(
                        x=x,
                        y=y,
                        layers=layers,
                        attr=attr,
                        dir_block=(raw_dir >> 1) & 0x0F,
                    )

    tiles = [grid[y][x] for y in range(height) for x in range(width)]
    _attach_npc_spawn_tiles(npc_spawns, tiles)
    return LegacyMap(
        index=map_id,
        name=name,
        width=width,
        height=height,
        moral=moral,
        up=up,
        down=down,
        left=left,
        right=right,
        music=music,
        boot_map=boot_map,
        boot_x=boot_x,
        boot_y=boot_y,
        tiles=tiles,
        npc_spawns=npc_spawns,
        boss_npc=boss_npc if raw_moral == _BOSS_ROOM else 0,
        weather=weather,
        weather_intensity=weather_int,
        fog=fog,
        fog_speed=fog_spd,
        fog_opacity=_fog_alpha(fog_op, EngineVariant.CRYSTALSHIRE_UPDATED),
        tint_rgba=tint,
        source_file=str(dat_path if dat_path.is_file() else ini_path),
    )


def _parse_ew_map_file(path: Path, map_id: int) -> LegacyMap | None:
    """Parse Eclipse Worlds 1.2.7 map file (191B header, 5B TileDataRec, 50 interleaved NPCs)."""
    data = path.read_bytes()
    if len(data) < 191 + 400:
        return None
    r = VB6Reader(data)
    name = r.fixed_str(21)
    music = _clean_none_str(r.fixed_str(50))
    bgs = _clean_none_str(r.fixed_str(50))
    revision = r.long()
    moral = _safe_or_normal(r.byte())
    up, down, left, right = r.long(), r.long(), r.long(), r.long()
    boot_map = r.long()
    boot_x, boot_y = r.byte(), r.byte()
    weather, weather_int = r.long(), r.long()
    fog, fog_spd, fog_op = r.long(), r.long(), r.long()
    panorama = r.long()
    tint = (r.long(), r.long(), r.long(), r.long())
    max_x, max_y = r.byte(), r.byte()
    _npc_high = r.byte()

    width, height = max_x + 1, max_y + 1
    if width <= 0 or height <= 0 or width > 256 or height > 256:
        return None

    grid: list[list[LegacyTile]] = [
        [LegacyTile(x=x, y=y) for x in range(width)] for y in range(height)
    ]
    for x in range(width):
        for y in range(height):
            raw_layers = [(r.integer(), r.integer(), r.byte()) for _ in range(5)]
            autotiles = [r.byte() for _ in range(5)]
            t_type = r.byte()
            d1, d2, d3 = r.long(), r.long(), r.long()
            data4 = r.var_str()
            raw_dir = r.byte()
            layers: dict[str, LegacyTileLayer] = {}
            for li, (lname, (tx, ty, ts)) in enumerate(zip(LAYER_NAMES_5, raw_layers)):
                if ts > 0:
                    layers[lname] = LegacyTileLayer(
                        tileset=ts, tile_x=tx, tile_y=ty, autotile=autotiles[li]
                    )
            attr = _decode_family_c_tile_attr(
                t_type, d1, d2, d3, data4, EngineVariant.ECLIPSE_WORLDS_127
            )
            grid[y][x] = LegacyTile(
                x=x, y=y, layers=layers, attr=attr, dir_block=(raw_dir >> 1) & 0x0F
            )

    npc_spawns: list[LegacyMapNpcSpawn] = []
    for slot in range(1, 51):
        nid = r.long_or(0)
        stype = r.long_or(0)
        if nid > 0:
            npc_spawns.append(LegacyMapNpcSpawn(slot=slot, npc_id=nid, spawn_type=stype))

    tiles = [grid[y][x] for y in range(height) for x in range(width)]
    _attach_npc_spawn_tiles(npc_spawns, tiles)
    m = LegacyMap(
        index=map_id,
        name=name,
        width=width,
        height=height,
        revision=revision,
        moral=moral,
        up=up,
        down=down,
        left=left,
        right=right,
        music=music,
        bgs=bgs,
        boot_map=boot_map,
        boot_x=boot_x,
        boot_y=boot_y,
        tiles=tiles,
        npc_spawns=npc_spawns,
        weather=weather,
        weather_intensity=weather_int,
        fog=fog,
        fog_speed=fog_spd,
        fog_opacity=_fog_alpha(fog_op, EngineVariant.ECLIPSE_WORLDS_127),
        panorama=panorama,
        tint_rgba=tint,
        source_file=str(path),
    )
    _load_companion_eventdata(path, m)
    return m


def _detect_eo_map_format(data: bytes, variant: EngineVariant) -> str | None:
    """Detect exact per-file Family C map sub-format ('eo20', 'eo23', 'csde', 'eo30').

    Returns ``None`` if the binary file does not match any valid EO / CSDE map layout
    equation, preventing bogus 1x1 parses on unrelated MS4 prototypes.
    """
    size = len(data)
    if size > 69:
        w, h = data[67] + 1, data[68] + 1
        if 4 <= w <= 255 and 4 <= h <= 255:
            if size == 69 + w * h * 79 + 124:
                return "csde"
            if size == 69 + w * h * 74 + 120:
                return "eo20"
    if size > 89:
        w, h = data[87] + 1, data[88] + 1
        if 4 <= w <= 255 and 4 <= h <= 255:
            if size == 89 + w * h * 74 + 120:
                return "eo23"
    if size > 165:
        w, h = data[163] + 1, data[164] + 1
        if 4 <= w <= 255 and 4 <= h <= 255 and size >= 165 + w * h * 81 + 240:
            return "eo30"
    return None


def _parse_eo_map_file(
    path: Path, map_id: int, variant: EngineVariant
) -> LegacyMap | None:
    data = path.read_bytes()
    if len(data) < 200:
        return None
    fmt = _detect_eo_map_format(data, variant)
    if fmt is None:
        return None
    r = VB6Reader(data)

    name = r.fixed_str(20)
    music_len = 20 if fmt in ("eo20", "csde") else 40
    music = _clean_none_str(r.fixed_str(music_len))
    bgs = _clean_none_str(r.fixed_str(40)) if fmt == "eo30" else ""
    revision = r.long()
    raw_moral = r.byte()
    moral = _safe_or_normal(raw_moral)
    up, down, left, right = r.long(), r.long(), r.long(), r.long()
    boot_map = r.long()
    boot_x, boot_y = r.byte(), r.byte()

    weather = weather_int = fog = fog_spd = fog_op = panorama = 0
    tint = (0, 0, 0, 0)
    if fmt == "eo30":
        weather, weather_int = r.long(), r.long()
        fog, fog_spd, fog_op = r.long(), r.long(), r.long()
        tint = (r.long(), r.long(), r.long(), r.long())

    max_x, max_y = r.byte(), r.byte()
    width, height = max_x + 1, max_y + 1
    if width < 4 or height < 4 or width > 256 or height > 256:
        return None

    has_autotile = fmt in ("csde", "eo30")
    has_data4 = fmt == "eo30"
    # Only EO 2.0 / 2.3 skip (x=0, y=0) tiles when rendering; EO 3.0+, EO 4.x, CSDE, Skywyre, EFF render all ts > 0.
    skip_zero_tile = fmt in ("eo20", "eo23")

    grid: list[list[LegacyTile]] = [
        [LegacyTile(x=x, y=y) for x in range(width)] for y in range(height)
    ]
    for x in range(width):
        for y in range(height):
            raw_layers = [(r.long(), r.long(), r.long()) for _ in range(5)]
            autotiles = [r.byte() for _ in range(5)] if has_autotile else [0] * 5
            t_type = r.byte()
            d1, d2, d3 = r.long(), r.long(), r.long()
            data4 = r.var_str() if has_data4 else ""
            raw_dir = r.byte()
            layers: dict[str, LegacyTileLayer] = {}
            for li, (lname, (tx, ty, ts)) in enumerate(zip(LAYER_NAMES_5, raw_layers)):
                if ts > 0 and (not skip_zero_tile or tx > 0 or ty > 0):
                    layers[lname] = LegacyTileLayer(
                        tileset=ts, tile_x=tx, tile_y=ty, autotile=autotiles[li]
                    )
            attr = _decode_family_c_tile_attr(t_type, d1, d2, d3, data4, variant)
            grid[y][x] = LegacyTile(
                x=x, y=y, layers=layers, attr=attr, dir_block=(raw_dir >> 1) & 0x0F
            )

    npc_spawns: list[LegacyMapNpcSpawn] = []
    boss_npc = 0
    if fmt == "eo30":
        for slot in range(1, 31):
            nid = r.long_or(0)
            stype = r.long_or(0)
            if nid > 0:
                npc_spawns.append(LegacyMapNpcSpawn(slot=slot, npc_id=nid, spawn_type=stype))
        # EO 4.x appended ExTile (6 extra layers x 12B + 6B autotile = 78B per tile)
        if r.remaining >= width * height * 78:
            for x in range(width):
                for y in range(height):
                    ex_layers = [(r.long(), r.long(), r.long()) for _ in range(6)]
                    ex_autos = [r.byte() for _ in range(6)]
                    for li, (lname, (tx, ty, ts)) in enumerate(zip(EX_LAYER_NAMES_6, ex_layers)):
                        if ts > 0:
                            grid[y][x].layers[lname] = LegacyTileLayer(
                                tileset=ts, tile_x=tx, tile_y=ty, autotile=ex_autos[li]
                            )
        elif variant == EngineVariant.SKYWYRE_3 and r.remaining >= 2:
            _day_night = r.byte_or(0)
            panorama = r.byte_or(0)
    else:
        for slot in range(1, 31):
            nid = r.long_or(0)
            if nid > 0:
                npc_spawns.append(LegacyMapNpcSpawn(slot=slot, npc_id=nid))
        if fmt == "csde":
            boss_npc = r.long_or(0)

    tiles = [grid[y][x] for y in range(height) for x in range(width)]
    _attach_npc_spawn_tiles(npc_spawns, tiles)
    m = LegacyMap(
        index=map_id,
        name=name,
        width=width,
        height=height,
        revision=revision,
        moral=moral,
        up=up,
        down=down,
        left=left,
        right=right,
        music=music,
        bgs=bgs,
        boot_map=boot_map,
        boot_x=boot_x,
        boot_y=boot_y,
        tiles=tiles,
        npc_spawns=npc_spawns,
        boss_npc=boss_npc if raw_moral == _BOSS_ROOM else 0,
        weather=weather,
        weather_intensity=weather_int,
        fog=fog,
        fog_speed=fog_spd,
        fog_opacity=_fog_alpha(fog_op, variant),
        panorama=panorama,
        tint_rgba=tint,
        source_file=str(path),
    )
    _load_companion_eventdata(path, m)
    return m


def _parse_family_c_item(data: bytes, iid: int, variant: EngineVariant) -> LegacyItem | None:
    r = VB6Reader(data)
    lost: list[Lost] = []
    class_any: tuple[int, ...] = ()
    tool = 0
    if variant == EngineVariant.ECLIPSE_WORLDS_127:
        name = r.fixed_str_or(21)
        if not name:
            return None
        desc = r.fixed_str_or(256)
        sound = _clean_none_str(r.fixed_str_or(50))
        pic = r.integer_or(0)
        raw_type = r.byte_or(0)
        eq_slot_raw = r.byte_or(0)
        d1, d2, d3 = r.integer_or(0), r.integer_or(0), r.integer_or(0)
        cls_req = r.byte_or(0)
        acc_req = r.byte_or(0)
        lvl_req = r.byte_or(0)
        gender_req = r.byte_or(0)
        proficiency_req = r.byte_or(0)
        price = r.long_or(0)
        add_stats = [r.integer_or(0) for _ in range(5)]
        rarity = r.byte_or(0)
        speed = r.long_or(0)
        _handed = r.long_or(0)
        bind_type = r.byte_or(0)
        req_stats = [r.integer_or(0) for _ in range(5)]
        anim = r.long_or(0)
        paperdoll = r.long_or(0)
        add_hp = r.long_or(0)
        add_mp = r.long_or(0)
        add_exp = r.long_or(0)
        cast_spell = r.long_or(0)
        _insta = r.byte_or(0)
        chance_modifier = r.byte_or(0)
        reusable = r.boolean_or(False)
        tool = r.integer_or(0)
        heal_over_time = r.byte_or(0)
        two_handed = r.byte_or(0) != 0
        stackable = r.byte_or(0) != 0
        indestructible = r.byte_or(0)
        skill_req = r.byte_or(0)
        lost = _eclipse_worlds_only(
            gender=gender_req,
            proficiency=proficiency_req,
            chance_modifier=chance_modifier,
            is_reusable=reusable,
            heal_over_time=heal_over_time,
            indestructible=indestructible,
            skill=skill_req,
        )
        kind, slot = _classify_family_c_item_type(raw_type, variant, eq_slot_raw)
    else:
        name = r.fixed_str_or(20)
        if not name:
            return None
        desc = r.fixed_str_or(255)
        sound = _clean_none_str(r.fixed_str_or(20))

        # Final Frontier inserts CombatTypeReq + CombatLvlReq before Pic!
        if variant == EngineVariant.FINAL_FRONTIER and len(data) > 600:
            lost = _combat_skill(r.byte_or(0), r.byte_or(0))

        pic = r.long_or(0)
        raw_type = r.byte_or(0)
        d1, d2, d3 = r.long_or(0), r.long_or(0), r.long_or(0)

        if variant == EngineVariant.SKYWYRE_3 and len(data) >= 460:
            allowed = tuple(i + 1 for i in range(12) if r.byte_or(0))
            cls_req = allowed[0] if len(allowed) == 1 else 0
            class_any = allowed if 1 < len(allowed) < 12 else ()
            acc_req = r.long_or(0)
            lvl_req = r.long_or(0)
            _mastery = r.byte_or(0)
            price = r.long_or(0)
            add_stats = [r.long_or(0) for _ in range(5)]
            rarity = r.byte_or(0)
            speed = r.long_or(0)
            handed = r.long_or(0)
            bind_type = r.byte_or(0)
            req_stats = [r.long_or(0) for _ in range(5)]
            anim = r.long_or(0)
            paperdoll = r.long_or(0)
            add_hp = r.long_or(0)
            add_mp = r.long_or(0)
            add_exp = r.long_or(0)
            cast_spell = r.long_or(0)
            _insta = r.byte_or(0)
            stackable = r.byte_or(0) != 0
            two_handed = r.boolean_or(False) or (handed == 1)
        else:
            stat_count = 6 if (variant == EngineVariant.FINAL_FRONTIER and len(data) > 600) else 5
            cls_req = r.long_or(0)
            acc_req = r.long_or(0)
            lvl_req = r.long_or(0)
            _mastery = r.byte_or(0)
            price = r.long_or(0)
            add_stats = [r.byte_or(0) for _ in range(stat_count)]
            rarity = r.byte_or(0)
            speed = r.long_or(0)
            handed = r.long_or(0)
            bind_type = r.byte_or(0)
            req_stats = [r.byte_or(0) for _ in range(stat_count)]
            anim = r.long_or(0)
            paperdoll = r.long_or(0)
            add_hp = r.long_or(0)
            add_mp = r.long_or(0)
            add_exp = r.long_or(0)
            cast_spell = r.long_or(0)
            _insta = r.byte_or(0)
            stackable = (
                r.byte_or(0) != 0
                if (
                    variant
                    in (
                        EngineVariant.ECLIPSE_ORIGINS_422,
                        EngineVariant.ECLIPSE_ORIGINS_432,
                        EngineVariant.ECLIPSE_ORIGINS_434,
                        EngineVariant.FINAL_FRONTIER,
                    )
                    and r.remaining >= 1
                )
                else False
            )
            two_handed = handed == 1
        kind, slot = _classify_family_c_item_type(raw_type, variant)

    item = LegacyItem(
        index=iid,
        name=name,
        description=desc,
        sound=sound,
        pic=pic,
        paperdoll=paperdoll,
        animation=anim,
        kind=kind,
        equip_slot=slot,
        two_handed=two_handed,
        speed=speed,
        price=price,
        stackable=stackable or (kind == ItemKind.CURRENCY),
        bound=bind_type != 0,
        add_hp=add_hp,
        add_mp=add_mp,
        add_exp=add_exp,
        stat_bonuses={k: v for k, v in zip(STAT_NAMES_EO, add_stats) if v},
        stat_reqs={k: v for k, v in zip(STAT_NAMES_EO, req_stats) if v},
        level_req=lvl_req,
        class_req=cls_req,
        class_any=class_any,
        access_req=acc_req,
        tool=tool,
        cast_spell=cast_spell,
        rarity=rarity,
        raw_type=raw_type,
        raw_data=(d1, d2, d3),
        lost=lost,
    )
    if slot == EquipSlot.WEAPON:
        item.damage = d2
        if variant != EngineVariant.ECLIPSE_WORLDS_127:
            item.tool = d3
    elif slot != EquipSlot.NONE:
        item.defense = d2
    elif kind == ItemKind.SPELL:
        item.teach_spell = d1
    if kind != ItemKind.CONSUMABLE:
        # modPlayer.bas UseItem reads AddHP, AddMP, AddEXP and CastSpell for consumables only
        item.add_hp = item.add_mp = item.add_exp = item.cast_spell = 0
    return item


def _parse_family_c_npc(data: bytes, nid: int, variant: EngineVariant) -> LegacyNpc | None:
    r = VB6Reader(data)
    size = len(data)

    if variant == EngineVariant.ECLIPSE_WORLDS_127:
        name = r.fixed_str_or(21)
        if not name:
            return None
        title = r.fixed_str_or(21)
        music = _clean_none_str(r.fixed_str_or(50))
        sound = _clean_none_str(r.fixed_str_or(50))
        sprite = r.integer_or(0)
        spawn_secs = r.long_or(0)
        behavior = r.byte_or(0)
        rng = r.byte_or(0)
        d_chances = [r.double_or(0.0) for _ in range(25)]
        d_items = [r.byte_or(0) for _ in range(25)]
        d_vals = [r.integer_or(0) for _ in range(25)]
        damage = r.long_or(0)
        stats_raw = [r.integer_or(0) for _ in range(5)]
        hp = r.long_or(0)
        mp = r.long_or(0)
        exp = r.long_or(0)
        anim = r.long_or(0)
        level = r.byte_or(1)
        spells = [s for s in (r.integer_or(0) for _ in range(5)) if s > 0]
        faction = r.byte_or(0)
        attack_say = r.fixed_str_or(100)
        # Eclipse Worlds has 2 = guard and 3 = quest giver, who cannot be attacked
        behavior = {2: 4, 3: 2}.get(behavior, behavior)
        drops = [
            LegacyNpcDrop(item_id=di, quantity=max(1, dv), chance=_fraction_chance(dc))
            for dc, di, dv in zip(d_chances, d_items, d_vals)
            if di > 0 and dc > 0
        ]
        return LegacyNpc(
            index=nid,
            name=name,
            attack_say=attack_say,
            sound=sound,
            sprite=sprite,
            spawn_secs=spawn_secs,
            behavior=behavior,
            range=rng,
            level=max(1, level),
            max_hp=hp,
            max_mp=mp,
            damage=damage,
            exp=exp,
            stats=dict(zip(STAT_NAMES_EO, stats_raw)),
            drops=drops,
            spells=spells,
            animation=anim,
            lost=_eclipse_worlds_only(title=title, music=music, faction=faction),
        )

    name = r.fixed_str_or(20)
    if not name:
        return None
    attack_say = r.fixed_str_or(100)
    sound = _clean_none_str(r.fixed_str_or(20))
    sprite = r.long_or(0)
    spawn_secs = r.long_or(0)
    behavior = r.byte_or(0)

    # Crystalshire DE (553B) & Crystalshire Updated (557B with Mission:Long, mixed 553B)
    if variant in (EngineVariant.CRYSTALSHIRE_DE, EngineVariant.CRYSTALSHIRE_UPDATED) and size >= 500:
        if size == 557:
            r.long_or(0)  # Mission. The report names the quests themselves
        rng = r.byte_or(0)
        stats_raw = [r.byte_or(0) for _ in range(5)]
        hp = r.long_or(0)
        exp = r.long_or(0)
        anim = r.long_or(0)
        damage = r.long_or(0)
        level = r.long_or(1)
        r.long_or(0)  # Conv. The report names the conversations themselves
        d_chances = [r.double_or(0.0) for _ in range(30)]
        d_items = [r.byte_or(0) for _ in range(30)]
        d_vals = [r.integer_or(0) for _ in range(30)]
        _spirit = r.long_or(0)
        spells = [s for s in (r.long_or(0) for _ in range(10)) if s > 0]
        drops = [
            LegacyNpcDrop(item_id=di, quantity=max(1, dv), chance=_fraction_chance(dc))
            for dc, di, dv in zip(d_chances, d_items, d_vals)
            if di > 0 and dc > 0
        ]
        return LegacyNpc(
            index=nid,
            name=name,
            attack_say=attack_say,
            sound=sound,
            sprite=sprite,
            spawn_secs=spawn_secs,
            behavior=behavior,
            range=rng,
            level=max(1, level),
            max_hp=hp,
            damage=damage,
            exp=exp,
            stats=dict(zip(STAT_NAMES_EO, stats_raw)),
            drops=drops,
            spells=spells,
            animation=anim,
        )

    rng = r.byte_or(0)

    # Skywyre 3 (399B)
    if variant == EngineVariant.SKYWYRE_3 and size >= 350:
        d_chances = [r.double_or(0.0) for _ in range(10)]
        d_items = [r.long_or(0) for _ in range(10)]
        d_vals = [r.long_or(0) for _ in range(10)]
        stats_raw = [r.long_or(0) for _ in range(5)]
        hp = r.long_or(0)
        exp = r.long_or(0)
        anim = r.long_or(0)
        damage = r.long_or(0)
        level = r.long_or(1)
        r.long_or(0)  # Speed
        r.byte_or(0)  # Quest
        r.long_or(0)  # QuestNum
        projectile = r.long_or(0)
        _proj_rng = r.byte_or(0)
        _rot = r.integer_or(0)
        _atk_spd = r.integer_or(0)
        spells = [s for s in (r.long_or(0) for _ in range(5)) if s > 0]
        drops = [
            LegacyNpcDrop(item_id=di, quantity=max(1, dv), chance=_fraction_chance(dc))
            for dc, di, dv in zip(d_chances, d_items, d_vals)
            if di > 0 and dc > 0
        ]
        return LegacyNpc(
            index=nid,
            name=name,
            attack_say=attack_say,
            sound=sound,
            sprite=sprite,
            spawn_secs=spawn_secs,
            behavior=behavior,
            range=rng,
            level=max(1, level),
            max_hp=hp,
            damage=damage,
            exp=exp,
            stats=dict(zip(STAT_NAMES_EO, stats_raw)),
            drops=drops,
            spells=spells,
            animation=anim,
            lost=[SHOOTER] if projectile > 0 else [],
        )

    # Final Frontier (473B)
    if variant == EngineVariant.FINAL_FRONTIER and size >= 400:
        drops = []
        for _ in range(10):
            dc = r.long_or(0)
            di = r.long_or(0)
            dv = r.long_or(0)
            varies = r.byte_or(0) != 0  # RandCurrency
            shares = [share for share in (0.05, 0.1, 0.2) if r.long_or(0)]  # P_5, P_10, P_20
            if di > 0 and dc >= 0:
                drops.append(
                    LegacyNpcDrop(
                        item_id=di,
                        quantity=max(1, dv),
                        chance=_normalize_legacy_drop_chance(dc),
                        spread=shares[-1] if varies and shares else 0.0,
                    )
                )
        stats_raw = [r.byte_or(0) for _ in range(6)]
        hp = r.long_or(0)
        exp = r.long_or(0)
        anim = r.long_or(0)
        damage = r.long_or(0)
        level = r.long_or(1)
        eff_stat_names = (*STAT_NAMES_EO, "skills")
        return LegacyNpc(
            index=nid,
            name=name,
            attack_say=attack_say,
            sound=sound,
            sprite=sprite,
            spawn_secs=spawn_secs,
            behavior=behavior,
            range=rng,
            level=max(1, level),
            max_hp=hp,
            damage=damage,
            exp=exp,
            stats=dict(zip(eff_stat_names, stats_raw)),
            drops=drops,
            animation=anim,
        )

    # Standard EO 2.0/2.3/3.0 (187B), EO 4.2.2/4.3.4 (228B), EO 4.3.2 (232B)
    drop_chance = r.long_or(0)
    drop_item = r.long_or(0)
    drop_val = r.long_or(0)
    stats_raw = [r.byte_or(0) for _ in range(5)]
    hp = r.long_or(0)
    exp = r.long_or(0)
    anim = r.long_or(0)
    damage = r.long_or(0)
    level = r.long_or(1)

    drops = []
    lost: list[Lost] = []
    if r.remaining >= 41:
        # Origins 4 rolls ten drops: Rnd <= DropChances(n) / 100. It no longer reads the
        # single drop above, which only survives in the record layout.
        eo4_chances = [r.byte_or(0) for _ in range(10)]
        eo4_items = [r.byte_or(0) for _ in range(10)]
        eo4_vals = [r.integer_or(0) for _ in range(10)]
        if r.byte_or(0) == 1:  # ItemBehaviour
            lost.append(COLLECTOR)
        for dc, di, dv in zip(eo4_chances, eo4_items, eo4_vals):
            if di > 0 and dc > 0:
                drops.append(
                    LegacyNpcDrop(
                        item_id=di,
                        quantity=max(1, dv),
                        chance=float(min(100, dc)),
                    )
                )
        if r.remaining >= 4 and r.long_or(0) > 0:  # Projectile
            lost.append(SHOOTER)
    elif drop_item > 0 and drop_chance >= 0:
        # Origins 2 and 3: n = Int(Rnd * DropChance) + 1: If n = 1 Then
        drops.append(
            LegacyNpcDrop(
                item_id=drop_item,
                quantity=max(1, drop_val),
                chance=_normalize_legacy_drop_chance(drop_chance),
            )
        )

    return LegacyNpc(
        index=nid,
        name=name,
        attack_say=attack_say,
        sound=sound,
        sprite=sprite,
        spawn_secs=spawn_secs,
        behavior=behavior,
        range=rng,
        level=max(1, level),
        max_hp=hp,
        damage=damage,
        exp=exp,
        stats=dict(zip(STAT_NAMES_EO, stats_raw)),
        drops=drops,
        animation=anim,
        lost=lost,
    )


def _parse_family_c_shop(data: bytes, sid: int, variant: EngineVariant) -> LegacyShop | None:
    r = VB6Reader(data)
    if variant == EngineVariant.ECLIPSE_WORLDS_127:
        name = r.fixed_str_or(21)
        if not name:
            return None
        buy_rate = r.integer_or(100)
        _sell_rate = r.integer_or(100)
        trades: list[LegacyShopTrade] = []
        for _ in range(30):
            if r.remaining < 24:
                break
            item_id = r.long_or(0)
            item_val = r.long_or(0)
            cost_item = r.long_or(0)
            cost_val = r.long_or(0)
            _cost_item2 = r.long_or(0)
            _cost_val2 = r.long_or(0)
            if item_id > 0:
                trades.append(
                    LegacyShopTrade(
                        item_id=item_id,
                        item_quantity=max(1, item_val),
                        cost_item_id=cost_item,
                        cost_amount=max(0, cost_val),
                    )
                )
        can_fix = r.byte_or(0) != 0
        return LegacyShop(
            index=sid, name=name, buy_rate=buy_rate, fixes_items=can_fix, trades=trades
        )

    name = r.fixed_str_or(20)
    if not name:
        return None
    buy_rate = r.long_or(100)
    trades = []
    # Automatically handles both MAX_TRADES=30 (504B) and CSU MAX_TRADES=35 (584B)
    while r.remaining >= 16:
        item_id = r.long_or(0)
        item_val = r.long_or(0)
        cost_item = r.long_or(0)
        cost_val = r.long_or(0)
        if item_id > 0:
            trades.append(
                LegacyShopTrade(
                    item_id=item_id,
                    item_quantity=max(1, item_val),
                    cost_item_id=cost_item,
                    cost_amount=max(0, cost_val),
                )
            )
    return LegacyShop(index=sid, name=name, buy_rate=buy_rate, trades=trades)


def _parse_family_c_spell(data: bytes, spid: int, variant: EngineVariant) -> LegacySpell | None:
    r = VB6Reader(data)
    lost: list[Lost] = []
    size = len(data)
    if variant == EngineVariant.ECLIPSE_WORLDS_127:
        name = r.fixed_str_or(21)
        if not name:
            return None
        desc = r.fixed_str_or(256)
        sound = _clean_none_str(r.fixed_str_or(50))
        raw_type = r.byte_or(0)
        mp_cost = r.long_or(0)
        lvl_req = r.byte_or(0)
        acc_req = r.byte_or(0)
        cls_req = r.byte_or(0)
        cast_time = r.long_or(0)
        cd_time = r.long_or(0)
        icon = r.long_or(0)
        w_map = r.long_or(0)
        w_x = r.long_or(0)
        w_y = r.long_or(0)
        w_dir = r.byte_or(0)
        vital = r.long_or(0)
        duration = r.long_or(0)
        interval = r.long_or(0)
        rng = r.byte_or(0)
        aoe = r.long_or(0)
        is_aoe = r.boolean_or(False)
        cast_anim = r.long_or(0)
        spell_anim = r.long_or(0)
        stun = r.long_or(0)
    else:
        name = r.fixed_str_or(20)
        if not name:
            return None
        desc = r.fixed_str_or(255)
        sound = _clean_none_str(r.fixed_str_or(20))
        if variant == EngineVariant.FINAL_FRONTIER and size in (370, 382):
            lost = _combat_skill(r.byte_or(0), r.byte_or(0))
        raw_type = r.byte_or(0)
        mp_cost = r.long_or(0)
        lvl_req = r.long_or(0)
        acc_req = r.long_or(0)
        cls_req = r.long_or(0)
        cast_time = r.long_or(0)
        cd_time = r.long_or(0)
        icon = r.long_or(0)
        w_map = r.long_or(0)
        w_x = r.long_or(0)
        w_y = r.long_or(0)
        w_dir = r.byte_or(0)
        vital = r.long_or(0)
        duration = r.long_or(0)
        interval = r.long_or(0)
        rng = r.byte_or(0)
        is_aoe = r.boolean_or(False)
        if variant == EngineVariant.CRYSTALSHIRE_UPDATED and size >= 420:
            rad_x = r.long_or(0)
            rad_y = r.long_or(0)
            aoe = max(rad_x, rad_y)
            if r.boolean_or(False):  # IsDirectional
                lost.append(AIMED_AREA)
            for _ in range(8):
                r.long_or(0)  # DirectionAoE(1..4) As XYRec
        else:
            aoe = r.long_or(0)
        cast_anim = r.long_or(0)
        spell_anim = r.long_or(0)
        stun = r.long_or(0)

    return LegacySpell(
        index=spid,
        name=name,
        description=desc,
        sound=sound,
        kind=_classify_family_c_spell_type(raw_type, variant),
        icon=icon,
        mp_cost=mp_cost,
        level_req=lvl_req,
        class_req=cls_req,
        access_req=acc_req,
        # Every engine in this family stores these in seconds and multiplies by 1000 when used
        cast_time_ms=max(0, cast_time) * 1000,
        cooldown_ms=max(0, cd_time) * 1000,
        vital_delta=vital,
        duration_ms=max(0, duration) * 1000,
        interval_ms=max(0, interval) * 1000,
        range=rng,
        is_aoe=is_aoe,
        aoe_radius=aoe,
        stun_ms=max(0, stun) * 1000,
        cast_anim=cast_anim,
        spell_anim=spell_anim,
        warp_map=w_map,
        warp_x=w_x,
        warp_y=w_y,
        warp_dir=w_dir,
        raw_type=raw_type,
        lost=lost,
    )


def _parse_family_c_resource(data: bytes, rid: int, variant: EngineVariant) -> LegacyResource | None:
    r = VB6Reader(data)
    if variant == EngineVariant.ECLIPSE_WORLDS_127:
        name = r.fixed_str_or(21)
        if not name:
            return None
        succ = r.fixed_str_or(21)
        empty = r.fixed_str_or(21)
        fail = r.fixed_str_or(21)
        sound = _clean_none_str(r.fixed_str_or(50))
        res_type = r.byte_or(0)
        skill_exp = r.integer_or(0)
        alive_img = r.byte_or(0)
        exh_img = r.byte_or(0)
        item_rew = r.long_or(0)
        tool_req = r.long_or(0)
        rew_min = max(1, r.byte_or(1))
        rew_max = max(rew_min, r.byte_or(rew_min))
        respawn = r.long_or(0)
        anim = r.long_or(0)
        return LegacyResource(
            index=rid,
            name=name,
            success_message=succ,
            empty_message=empty,
            sound=sound,
            resource_type=res_type,
            alive_image=alive_img,
            exhausted_image=exh_img,
            item_reward=item_rew,
            reward_min=rew_min,
            reward_max=rew_max,
            tool_required=tool_req,
            health=1,
            respawn_ms=max(0, respawn) * 1000,
            animation=anim,
            lost=_eclipse_worlds_only(fail_message=fail, skill_experience=skill_exp),
        )

    name = r.fixed_str_or(20)
    if not name:
        return None
    succ = r.fixed_str_or(20)
    empty = r.fixed_str_or(20)
    sound = _clean_none_str(r.fixed_str_or(20))
    res_type = r.byte_or(0)
    alive_img = r.long_or(0)
    exh_img = r.long_or(0)
    item_rew = r.long_or(0)
    tool_req = r.long_or(0)
    health = r.long_or(1)
    respawn = r.long_or(0)
    walkthrough = r.boolean_or(False)
    anim = r.long_or(0)
    rew_amt = r.long_or(1) if (variant == EngineVariant.FINAL_FRONTIER and r.remaining >= 4) else 1
    return LegacyResource(
        index=rid,
        name=name,
        success_message=succ,
        empty_message=empty,
        sound=sound,
        resource_type=res_type,
        alive_image=alive_img,
        exhausted_image=exh_img,
        item_reward=item_rew,
        reward_min=max(1, rew_amt),
        reward_max=max(1, rew_amt),
        tool_required=tool_req,
        health=max(1, health),
        respawn_ms=max(0, respawn) * 1000,
        walkthrough=walkthrough,
        animation=anim,
    )


def _parse_family_c_animation(data: bytes, aid: int, variant: EngineVariant) -> LegacyAnimation | None:
    r = VB6Reader(data)
    if variant == EngineVariant.ECLIPSE_WORLDS_127:
        name = r.fixed_str_or(21)
        if not name:
            return None
        sound = _clean_none_str(r.fixed_str_or(50))
    else:
        name = r.fixed_str_or(20)
        if not name:
            return None
        sound = _clean_none_str(r.fixed_str_or(20))

    sp0, sp1 = r.long_or(0), r.long_or(0)
    fr0, fr1 = r.long_or(1), r.long_or(1)
    lc0, lc1 = r.long_or(1), r.long_or(1)
    lt0, lt1 = r.long_or(100), r.long_or(100)
    return LegacyAnimation(
        index=aid,
        name=name,
        sound=sound,
        lower_sprite=sp0,
        lower_frames=max(1, fr0),
        lower_loop_count=max(1, lc0),
        lower_frame_ms=max(10, lt0),
        upper_sprite=sp1,
        upper_frames=max(1, fr1),
        upper_loop_count=max(1, lc1),
        upper_frame_ms=max(10, lt1),
    )


def _parse_sprite_list(raw: str) -> list[int]:
    out: list[int] = []
    for part in raw.split(","):
        part = part.strip()
        if part.isdecimal():
            out.append(int(part))
    return out


def _parse_family_c_classes(project: LegacyProject, data_dir: Path, variant: EngineVariant) -> None:
    # Eclipse Worlds binary classes (data/classes/<N>.dat, 471B)
    if variant == EngineVariant.ECLIPSE_WORLDS_127:
        cls_dir = find_child_ci(data_dir, "classes")
        if cls_dir is not None and cls_dir.is_dir():
            for p in sorted(cls_dir.iterdir()):
                if not p.is_file() or p.suffix.lower() != ".dat":
                    continue
                cid = extract_numeric_id(p.name)
                if cid is None:
                    continue
                r = VB6Reader(p.read_bytes())
                name = r.fixed_str_or(21)
                if not name:
                    continue
                stats_raw = [r.integer_or(0) for _ in range(5)]
                ms = r.integer_or(0)
                fs = r.integer_or(0)
                start_item_ids = [r.long_or(0) for _ in range(35)]
                start_item_vals = [r.long_or(0) for _ in range(35)]
                start_spells = [s for s in (r.long_or(0) for _ in range(35)) if s > 0]
                locked = r.byte_or(0) != 0
                _mface, _fface = r.integer_or(0), r.integer_or(0)
                _color = r.long_or(0)
                s_map = r.integer_or(1)
                s_x = r.byte_or(0)
                s_y = r.byte_or(0)
                s_dir = r.byte_or(1)
                start_items = [
                    (iid, max(1, iv))
                    for iid, iv in zip(start_item_ids, start_item_vals)
                    if iid > 0
                ]
                project.classes[cid] = LegacyClass(
                    index=cid,
                    name=name,
                    male_sprites=[ms] if ms > 0 else [],
                    female_sprites=[fs] if fs > 0 else [],
                    stats=dict(zip(STAT_NAMES_EO, stats_raw)),
                    spawn_map=max(1, s_map),
                    spawn_x=s_x,
                    spawn_y=s_y,
                    spawn_dir=s_dir,
                    start_items=start_items,
                    start_spells=start_spells,
                    locked=locked,
                )
            return

    # Standard EO data/classes.ini (1-based [CLASS1..N])
    cls_p = find_child_ci(data_dir, "classes.ini")
    if cls_p is None or not cls_p.is_file():
        return
    ini = read_ini_file(cls_p)
    max_cls = ini_int(ini, "INIT", "MaxClasses", 0)
    sec_ids = list(range(1, max_cls + 1)) if max_cls > 0 else []
    if not sec_ids:
        for sec in ini:
            if sec.startswith("class") and sec[5:].isdecimal():
                sec_ids.append(int(sec[5:]))
        sec_ids.sort()
    for cid in sec_ids:
        sec = f"class{cid}"
        if sec not in ini:
            continue
        name = ini_str(ini, sec, "Name", "").strip()
        if not name:
            continue
        # Handle EO 2.0/2.3 typo "Maleprite" / "Femaleprite" as well as "MaleSprite"
        m_raw = ini_str(ini, sec, "MaleSprite", ini_str(ini, sec, "Maleprite", ""))
        f_raw = ini_str(ini, sec, "FemaleSprite", ini_str(ini, sec, "Femaleprite", m_raw))
        stats = {
            "strength": ini_int(ini, sec, "Strength", 0),
            "endurance": ini_int(ini, sec, "Endurance", 0),
            "intelligence": ini_int(ini, sec, "Intelligence", 0),
            "agility": ini_int(ini, sec, "Agility", 0),
            "willpower": ini_int(ini, sec, "Willpower", ini_int(ini, sec, "Spirit", 0)),
        }
        start_items: list[tuple[int, int]] = []
        icnt = ini_int(ini, sec, "StartItemCount", 0)
        for i in range(1, icnt + 1):
            iid = ini_int(ini, sec, f"StartItem{i}", 0)
            ival = ini_int(ini, sec, f"StartValue{i}", 1)
            if iid > 0:
                start_items.append((iid, max(1, ival)))
        start_spells: list[int] = []
        scnt = ini_int(ini, sec, "StartSpellCount", 0)
        for i in range(1, scnt + 1):
            spid = ini_int(ini, sec, f"StartSpell{i}", 0)
            if spid > 0:
                start_spells.append(spid)
        project.classes[cid] = LegacyClass(
            index=cid,
            name=name,
            description=ini_str(ini, sec, "Desc", ini_str(ini, sec, "Description", "")),
            male_sprites=_parse_sprite_list(m_raw),
            female_sprites=_parse_sprite_list(f_raw),
            stats=stats,
            # Map 0 = not stated: the engine's fixed start position applies (engine_rules.py)
            spawn_map=ini_int(ini, sec, "StartMap", ini_int(ini, sec, "Map", 0)),
            spawn_x=ini_int(ini, sec, "StartX", ini_int(ini, sec, "X", 0)),
            spawn_y=ini_int(ini, sec, "StartY", ini_int(ini, sec, "Y", 0)),
            start_items=start_items,
            start_spells=start_spells,
        )


def parse_family_c(profile: EngineProfile) -> LegacyProject:
    """Parse any Family C project (EO 2.0-4.3.4, CSDE, CSU, EW 1.2.7, Skywyre 3, Final Frontier)."""
    srv = profile.server_dir or profile.root_dir
    data_dir = find_child_ci(srv, "data") or srv
    project = LegacyProject(profile=profile)

    # Game name from server/options.ini or server/data/options.ini
    for opt_parent in (srv, data_dir):
        opt_p = find_child_ci(opt_parent, "options.ini")
        if opt_p is not None and opt_p.is_file():
            opt = read_ini_file(opt_p)
            gn = ini_str(opt, "OPTIONS", "Game_Name", "").strip()
            if gn:
                project.game_name = gn
                break
    if not project.game_name:
        project.game_name = profile.root_dir.name

    # Maps
    maps_dir = find_child_ci(data_dir, "maps")
    if maps_dir is not None and maps_dir.is_dir():
        if profile.variant == EngineVariant.CRYSTALSHIRE_UPDATED:
            ini_files = sorted(
                p for p in maps_dir.iterdir() if p.is_file() and p.suffix.lower() == ".ini"
            )
            for ini_p in ini_files:
                mid = extract_numeric_id(ini_p.name)
                if mid is None:
                    continue
                dat_p = ini_p.with_suffix(".dat")
                try:
                    m = _parse_csu_split_map(ini_p, dat_p, mid)
                except Exception as exc:
                    project.warnings.append(f"Failed to parse {ini_p.name}: {exc}")
                    continue
                if m is not None and _is_map_populated(m):
                    project.maps[mid] = m
        else:
            skipped_maps: list[tuple[str, int]] = []
            for p in sorted(maps_dir.iterdir()):
                if not p.is_file() or p.suffix.lower() not in (".dat", ".map"):
                    continue
                if "_eventdata" in p.name.lower():
                    continue
                mid = extract_numeric_id(p.name)
                if mid is None:
                    continue
                try:
                    if profile.variant == EngineVariant.ECLIPSE_WORLDS_127:
                        m = _parse_ew_map_file(p, mid)
                    else:
                        m = _parse_eo_map_file(p, mid, profile.variant)
                except Exception as exc:
                    project.warnings.append(f"Failed to parse {p.name}: {exc}")
                    continue
                if m is None:
                    sz = p.stat().st_size
                    if sz >= 200:
                        skipped_maps.append((p.name, sz))
                elif _is_map_populated(m):
                    project.maps[mid] = m
            if skipped_maps:
                sample_name, sample_sz = skipped_maps[0]
                project.warnings.append(
                    f"Skipped {len(skipped_maps)} map file(s) with unrecognized non-EO binary "
                    f"layout (e.g. {sample_name}: {sample_sz}B)"
                )

    # Items
    items_dir = find_child_ci(data_dir, "items")
    if items_dir is not None and items_dir.is_dir():
        for p in sorted(items_dir.iterdir()):
            if not p.is_file() or p.suffix.lower() != ".dat":
                continue
            iid = extract_numeric_id(p.name)
            if iid is None:
                continue
            item = _parse_family_c_item(p.read_bytes(), iid, profile.variant)
            if item is not None:
                project.items[iid] = item

    # NPCs
    npcs_dir = find_child_ci(data_dir, "npcs")
    if npcs_dir is not None and npcs_dir.is_dir():
        for p in sorted(npcs_dir.iterdir()):
            if not p.is_file() or p.suffix.lower() != ".dat":
                continue
            nid = extract_numeric_id(p.name)
            if nid is None:
                continue
            npc = _parse_family_c_npc(p.read_bytes(), nid, profile.variant)
            if npc is not None:
                project.npcs[nid] = npc

    # Shops
    shops_dir = find_child_ci(data_dir, "shops")
    if shops_dir is not None and shops_dir.is_dir():
        for p in sorted(shops_dir.iterdir()):
            if not p.is_file() or p.suffix.lower() != ".dat":
                continue
            sid = extract_numeric_id(p.name)
            if sid is None:
                continue
            shop = _parse_family_c_shop(p.read_bytes(), sid, profile.variant)
            if shop is not None:
                project.shops[sid] = shop

    # Spells
    spells_dir = find_child_ci(data_dir, "spells")
    if spells_dir is not None and spells_dir.is_dir():
        for p in sorted(spells_dir.iterdir()):
            if not p.is_file() or p.suffix.lower() != ".dat":
                continue
            spid = extract_numeric_id(p.name)
            if spid is None:
                continue
            spell = _parse_family_c_spell(p.read_bytes(), spid, profile.variant)
            if spell is not None:
                project.spells[spid] = spell

    # Resources
    res_dir = find_child_ci(data_dir, "resources")
    if res_dir is not None and res_dir.is_dir():
        for p in sorted(res_dir.iterdir()):
            if not p.is_file() or p.suffix.lower() != ".dat":
                continue
            rid = extract_numeric_id(p.name)
            if rid is None:
                continue
            res = _parse_family_c_resource(p.read_bytes(), rid, profile.variant)
            if res is not None:
                project.resources[rid] = res

    # Animations
    anim_dir = find_child_ci(data_dir, "animations")
    if anim_dir is not None and anim_dir.is_dir():
        for p in sorted(anim_dir.iterdir()):
            if not p.is_file() or p.suffix.lower() != ".dat":
                continue
            aid = extract_numeric_id(p.name)
            if aid is None:
                continue
            anim = _parse_family_c_animation(p.read_bytes(), aid, profile.variant)
            if anim is not None:
                project.animations[aid] = anim

    # Classes
    _parse_family_c_classes(project, data_dir, profile.variant)

    project.tool_names = ORIGINS_TOOLS
    project.switch_names = parse_names_file(
        find_child_ci(data_dir, "switches.ini"), "Switches", "Switch"
    )
    project.variable_names = parse_names_file(
        find_child_ci(data_dir, "variables.ini"), "Variables", "Variable"
    )
    _note_unread_folders(project, data_dir)
    return project


def _note_unread_folders(project: LegacyProject, data_dir: Path) -> None:
    """Report named records in content folders that have no parser."""
    for folder, (kind, reason) in _UNREAD_FOLDERS.items():
        path = find_child_ci(data_dir, folder)
        if path is None or not path.is_dir():
            continue
        for p in sorted(path.iterdir(), key=lambda q: (extract_numeric_id(q.name) or 0, q.name)):
            if not p.is_file():
                continue
            head = p.read_bytes()[:20]
            name = head.split(b"\0")[0].decode("cp1252", errors="replace").strip()
            # Blank records hold spaces or zero bytes; default zones are called "Zone"
            if len(name) >= 2 and name.isprintable() and name.lower() not in ("none", "zone"):
                project.losses.add(kind, reason, name)
