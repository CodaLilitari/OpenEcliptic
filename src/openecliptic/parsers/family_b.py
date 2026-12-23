"""Family B parsers: Total Eclipse 1.0, Eclipse Evolution 1.0/2.7/2.8, Eclipse Stable, & Eight Destinies."""

from __future__ import annotations

import struct
from pathlib import Path

from ..ir import (
    EngineProfile,
    EngineVariant,
    EquipSlot,
    ItemKind,
    LegacyClass,
    LegacyItem,
    LegacyMap,
    LegacyMapNpcSpawn,
    LegacyNpc,
    LegacyNpcDrop,
    LegacyProject,
    LegacyShop,
    LegacyShopTrade,
    LegacySpell,
    LegacyTile,
    LegacyTileAttr,
    LegacyTileLayer,
    SpellKind,
    TileAttrType,
)
from .engine_rules import add_spell_effect
from .family_a import (
    BOW,
    ELEMENTS,
    LAYER_NAMES_9,
    _apply_mirage_potion,
    _is_map_populated,
    _load_scripts,
    _normalize_legacy_drop_chance,
)
from .ini_utils import extract_numeric_id, find_child_ci, ini_int, ini_str, read_ini_file
from .vb6_binary import VB6Reader

# Eclipse Evolution 2.7 / Eclipse Stable TILE_TYPE_* enum (0..31)
_FAMILY_B_TILE_ATTR_MAP: dict[int, TileAttrType] = {
    0: TileAttrType.WALKABLE,
    1: TileAttrType.BLOCKED,
    2: TileAttrType.WARP,
    3: TileAttrType.ITEM,
    4: TileAttrType.NPC_AVOID,
    5: TileAttrType.KEY,
    6: TileAttrType.KEY_OPEN,
    7: TileAttrType.HEAL,
    8: TileAttrType.KILL,
    9: TileAttrType.SHOP,
    10: TileAttrType.CLASS_BLOCK,
    11: TileAttrType.ARENA,
    12: TileAttrType.SOUND,
    13: TileAttrType.SPRITE_CHANGE,
    14: TileAttrType.SIGN,
    15: TileAttrType.DOOR,
    16: TileAttrType.NOTICE,
    17: TileAttrType.CHEST,
    18: TileAttrType.CLASS_CHANGE,
    19: TileAttrType.SCRIPTED,
    20: TileAttrType.NPC_SPAWN,
    21: TileAttrType.HOUSE,
    23: TileAttrType.BANK,
    25: TileAttrType.GUILD_BLOCK,
    26: TileAttrType.HOOKSHOT,
    27: TileAttrType.WALKTHRU,
    28: TileAttrType.ROOF,
    29: TileAttrType.ROOF_BLOCK,
    30: TileAttrType.ONCLICK,
    31: TileAttrType.TRAP,  # TILE_TYPE_LOWER_STAT
}

# Eclipse Evolution gained a "two-handed" item type in 2.5, which moved every later number by one
OLD_ITEM_TYPE_VARIANTS = frozenset(
    {
        EngineVariant.TOTAL_ECLIPSE_10,
        EngineVariant.ECLIPSE_EVOLUTION_10,
        EngineVariant.ECLIPSE_EVOLUTION_24,
    }
)


def _decode_family_b_tile_attr(
    raw_type: int,
    d1: int,
    d2: int,
    d3: int,
    s1: str,
    s2: str,
    s3: str,
    variant: EngineVariant,
) -> LegacyTileAttr:
    kind = _FAMILY_B_TILE_ATTR_MAP.get(raw_type, TileAttrType.OTHER)
    if variant == EngineVariant.EIGHT_DESTINIES and raw_type == 21:
        kind = TileAttrType.ARROW_PASS  # Stops players, lets arrows through
    attr = LegacyTileAttr(
        kind=kind,
        raw_type=raw_type,
        raw_data=(d1, d2, d3),
        raw_strings=(s1, s2, s3) if (s1 or s2 or s3) else (),
    )
    if kind in (TileAttrType.WARP, TileAttrType.ARENA):
        attr.warp_map, attr.warp_x, attr.warp_y = d1, d2, d3
    elif kind == TileAttrType.ITEM:
        attr.item_id, attr.item_amount = d1, max(1, d2) if d1 > 0 else d2
    elif kind == TileAttrType.KEY:
        attr.item_id, attr.take_item = d1, d2 == 1
    elif kind == TileAttrType.KEY_OPEN:
        attr.target_x, attr.target_y = d1, d2
        if s1:
            attr.text_lines = [s1]
    elif kind == TileAttrType.SHOP:
        attr.shop_id = d1
    elif kind == TileAttrType.SOUND:
        attr.sound_file = s1
    elif kind == TileAttrType.SIGN:
        attr.text_lines = [line for line in (s1, s2, s3) if line]
    elif kind == TileAttrType.NOTICE:
        attr.text_lines = [line for line in (s1, s2) if line]
        attr.sound_file = s3
    elif kind in (TileAttrType.SCRIPTED, TileAttrType.ONCLICK):
        attr.script_id = d1
    elif kind == TileAttrType.NPC_SPAWN:
        # modNPCSpawn.bas SpawnAttributeNpc: Data1 = NPC, Data2 = how many, Data3 = radius
        attr.spawn_npc, attr.spawn_count, attr.target_x = d1, d2, d3
    elif kind == TileAttrType.TRAP:
        attr.damage, attr.mana_damage = max(0, d1), max(0, d2)
        attr.text_lines = [s1] if s1 else []
    elif kind == TileAttrType.CLASS_BLOCK:
        # Compared with the 0-based class number; LegacyProject.classes counts from 1
        attr.class_ids = tuple(sorted({d + 1 for d in (d1, d2, d3) if d >= 0}))
    elif kind == TileAttrType.CLASS_CHANGE:
        attr.class_ids = (d1 + 1, d2 + 1 if d2 > -1 else 0)
    elif kind == TileAttrType.SPRITE_CHANGE:
        attr.item_id, attr.item_amount = d2, d3  # Price; the new sprite is raw_data[0]
    elif kind == TileAttrType.HOUSE:
        attr.item_id, attr.item_amount = d1, d2
    return attr


def _classify_family_b_item_type(
    raw_type: int, variant: EngineVariant, *, old_numbering: bool = False
) -> tuple[ItemKind, EquipSlot, bool]:
    """Return (ItemKind, EquipSlot, is_two_handed)."""
    if old_numbering and raw_type >= 2:
        raw_type += 1  # Same list as below, before "two-handed" was inserted as type 2
    if variant == EngineVariant.EIGHT_DESTINIES:
        mapping: dict[int, tuple[ItemKind, EquipSlot, bool]] = {
            0: (ItemKind.NONE, EquipSlot.NONE, False),
            1: (ItemKind.EQUIPMENT, EquipSlot.WEAPON, False),
            2: (ItemKind.EQUIPMENT, EquipSlot.WEAPON, True),
            3: (ItemKind.EQUIPMENT, EquipSlot.ARMOR, False),
            4: (ItemKind.EQUIPMENT, EquipSlot.HELMET, False),
            5: (ItemKind.EQUIPMENT, EquipSlot.SHIELD, False),
            6: (ItemKind.CONSUMABLE, EquipSlot.NONE, False),
            7: (ItemKind.CONSUMABLE, EquipSlot.NONE, False),
            8: (ItemKind.CONSUMABLE, EquipSlot.NONE, False),
            9: (ItemKind.CONSUMABLE, EquipSlot.NONE, False),
            10: (ItemKind.CONSUMABLE, EquipSlot.NONE, False),
            11: (ItemKind.CONSUMABLE, EquipSlot.NONE, False),
            12: (ItemKind.KEY, EquipSlot.NONE, False),
            13: (ItemKind.CURRENCY, EquipSlot.NONE, False),
            14: (ItemKind.SPELL, EquipSlot.NONE, False),
            15: (ItemKind.EQUIPMENT, EquipSlot.GLOVES, False),
            16: (ItemKind.EQUIPMENT, EquipSlot.BOOTS, False),
            17: (ItemKind.EQUIPMENT, EquipSlot.ARMOR, False),  # BELT
            18: (ItemKind.EQUIPMENT, EquipSlot.LEGS, False),
            19: (ItemKind.EQUIPMENT, EquipSlot.RING, False),
            20: (ItemKind.EQUIPMENT, EquipSlot.NECKLACE, False),
        }
        return mapping.get(raw_type, (ItemKind.OTHER, EquipSlot.NONE, False))

    ee_mapping: dict[int, tuple[ItemKind, EquipSlot, bool]] = {
        0: (ItemKind.NONE, EquipSlot.NONE, False),
        1: (ItemKind.EQUIPMENT, EquipSlot.WEAPON, False),
        2: (ItemKind.EQUIPMENT, EquipSlot.WEAPON, True),
        3: (ItemKind.EQUIPMENT, EquipSlot.ARMOR, False),
        4: (ItemKind.EQUIPMENT, EquipSlot.HELMET, False),
        5: (ItemKind.EQUIPMENT, EquipSlot.SHIELD, False),
        6: (ItemKind.EQUIPMENT, EquipSlot.LEGS, False),
        7: (ItemKind.EQUIPMENT, EquipSlot.RING, False),
        8: (ItemKind.EQUIPMENT, EquipSlot.NECKLACE, False),
        9: (ItemKind.CONSUMABLE, EquipSlot.NONE, False),
        10: (ItemKind.CONSUMABLE, EquipSlot.NONE, False),
        11: (ItemKind.CONSUMABLE, EquipSlot.NONE, False),
        12: (ItemKind.CONSUMABLE, EquipSlot.NONE, False),
        13: (ItemKind.CONSUMABLE, EquipSlot.NONE, False),
        14: (ItemKind.CONSUMABLE, EquipSlot.NONE, False),
        15: (ItemKind.KEY, EquipSlot.NONE, False),
        16: (ItemKind.CURRENCY, EquipSlot.NONE, False),
        17: (ItemKind.SPELL, EquipSlot.NONE, False),
        18: (ItemKind.SCRIPTED, EquipSlot.NONE, False),
    }
    return ee_mapping.get(raw_type, (ItemKind.OTHER, EquipSlot.NONE, False))


def _classify_family_b_spell_type(raw_type: int) -> SpellKind:
    return {
        0: SpellKind.HEAL_HP,
        1: SpellKind.HEAL_MP,
        2: SpellKind.HEAL_SP,
        3: SpellKind.DAMAGE_HP,
        4: SpellKind.DAMAGE_MP,
        5: SpellKind.DAMAGE_SP,
        6: SpellKind.SCRIPTED,
    }.get(raw_type, SpellKind.OTHER)


def _is_valid_2d_desc_at(data: bytes, off: int) -> bool:
    if off < 0 or off + 18 > len(data):
        return False
    c_dims, w, lb_x, h, lb_y = struct.unpack_from("<Hiiii", data, off)
    return c_dims == 2 and 8 <= w <= 256 and 8 <= h <= 256 and lb_x in (0, 1) and lb_y in (0, 1)


def _detect_map_header_style(data: bytes, variant: EngineVariant) -> str | None:
    """Distinguish 'ee27' (40B+L pre-tile) vs 'ee10' (74B+L pre-tile) map header directly from bytes.

    Returns ``None`` if neither Family B dynamic-array descriptor offset matches (e.g., compact custom forks).
    """
    # Check EE 2.7 / ES layout first: music len at offset 31, followed by 7B before dyn desc
    if len(data) >= 58:
        mlen_27 = struct.unpack_from("<H", data, 31)[0]
        if mlen_27 < 260 and _is_valid_2d_desc_at(data, 33 + mlen_27 + 7):
            return "ee27"
    # Check EE 1.0 / TE 1.0 / Eight Destinies layout: music len at offset 61, followed by 11B before dyn desc
    if len(data) >= 92:
        mlen_10 = struct.unpack_from("<H", data, 61)[0]
        if mlen_10 < 260 and _is_valid_2d_desc_at(data, 63 + mlen_10 + 11):
            return "ee10"
    return None


def _parse_family_b_map_file(
    path: Path, map_id: int, variant: EngineVariant
) -> LegacyMap | None:
    data = path.read_bytes()
    if len(data) < 60:
        return None
    style = _detect_map_header_style(data, variant)
    if style is None:
        return None
    r = VB6Reader(data)

    if style == "ee10":
        name = r.fixed_str(40)
        revision = r.long()
        moral = r.byte()
        up = r.long()
        down = r.long()
        left = r.long()
        right = r.long()
        music = r.var_str()
        boot_map = r.long()
        boot_x = r.byte()
        boot_y = r.byte()
        shop = r.long()
        indoors = r.byte() != 0
    else:
        name = r.fixed_str(20)
        revision = r.integer()
        moral = r.byte()
        up = r.integer()
        down = r.integer()
        left = r.integer()
        right = r.integer()
        music = r.var_str()
        boot_map = r.integer()
        boot_x = r.byte()
        boot_y = r.byte()
        shop = r.integer()
        indoors = r.byte() != 0

    dims = r.dyn_array_desc()
    if len(dims) != 2:
        return None

    width, height = dims[0][0], dims[1][0]
    if width < 4 or height < 4 or width > 256 or height > 256:
        return None

    # Standard Family B TileRec is >=68B/tile (or >=95B if Long sets). Reject compact non-EE forks.
    est_per_tile = r.remaining / float(width * height)
    if est_per_tile < 60.0:
        return None
    use_long_sets = est_per_tile >= 93.0
    cols = 14
    tiles: list[LegacyTile] = []

    for y in range(height):
        for x in range(width):
            layer_vals = [r.long() for _ in range(9)]
            t_type = r.byte()
            d1 = r.long()
            d2 = r.long()
            d3 = r.long()
            s1 = r.var_str()
            s2 = r.var_str()
            s3 = r.var_str()
            light = r.long()
            layer_sets = [r.long() if use_long_sets else r.byte() for _ in range(9)]

            layers: dict[str, LegacyTileLayer] = {}
            for lname, val, sheet in zip(LAYER_NAMES_9, layer_vals, layer_sets):
                if val > 0:
                    layers[lname] = LegacyTileLayer(
                        tileset=sheet,
                        tile_x=val % cols,
                        tile_y=val // cols,
                        raw_tile_index=val,
                    )
            attr = _decode_family_b_tile_attr(t_type, d1, d2, d3, s1, s2, s3, variant)
            tiles.append(LegacyTile(x=x, y=y, layers=layers, attr=attr, light=light))

    npc_spawns: list[LegacyMapNpcSpawn] = []
    weather = 0
    if style == "ee10":
        npc_ids = [r.long_or(0) for _ in range(15)]
        _owner = r.var_str_or("")
        for idx, nid in enumerate(npc_ids):
            if nid > 0:
                npc_spawns.append(LegacyMapNpcSpawn(slot=idx + 1, npc_id=nid))
    else:
        npc_ids = [r.integer_or(0) for _ in range(15)]
        spawn_xs = [r.byte_or(0) for _ in range(15)]
        spawn_ys = [r.byte_or(0) for _ in range(15)]
        _owner = r.var_str_or("")
        _scrolling = r.byte_or(0)
        weather = r.integer_or(0)
        for idx, nid in enumerate(npc_ids):
            if nid > 0:
                sx = spawn_xs[idx] if (spawn_xs[idx] > 0 or spawn_ys[idx] > 0) else None
                sy = spawn_ys[idx] if sx is not None else None
                npc_spawns.append(LegacyMapNpcSpawn(slot=idx + 1, npc_id=nid, x=sx, y=sy))

    return LegacyMap(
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
        boot_map=boot_map,
        boot_x=boot_x,
        boot_y=boot_y,
        shop=shop,
        indoors=indoors,
        tiles=tiles,
        npc_spawns=npc_spawns,
        weather=weather,
        source_file=str(path),
    )


def _parse_family_b_item(data: bytes, iid: int, variant: EngineVariant) -> LegacyItem | None:
    r = VB6Reader(data)
    name = r.fixed_str_or(20)
    if not name:
        return None
    desc = r.fixed_str_or(150)
    pic = r.long_or(0)
    raw_type = r.byte_or(0)
    d1, d2, d3 = r.long_or(0), r.long_or(0), r.long_or(0)

    is_ed = variant == EngineVariant.EIGHT_DESTINIES or len(data) == 312
    is_ee10 = (not is_ed) and (
        len(data) == 252
        or variant in (EngineVariant.TOTAL_ECLIPSE_10, EngineVariant.ECLIPSE_EVOLUTION_10)
    )

    lvl_req = 0
    price = 0
    elements = 0
    stackable = False
    bound = False
    two_handed_flag = False

    if is_ed:
        str_req = r.long_or(0)
        def_req = r.long_or(0)
        spd_req = r.long_or(0)
        mag_req = r.long_or(0)
        lvl_req = r.long_or(0)
        cls_req = r.long_or(0)
        acc_req = r.byte_or(0)
        elements = sum(r.long_or(0) != 0 for _ in range(16))  # FireSTR..DarkDEF
        add_hp = r.long_or(0)
        add_mp = r.long_or(0)
        add_sp = r.long_or(0)
        add_str = r.long_or(0)
        add_def = r.long_or(0)
        add_mag = r.long_or(0)
        add_spd = r.long_or(0)
        add_exp = r.long_or(0)
        atk_spd = r.long_or(0)
    elif is_ee10:
        str_req = r.long_or(0)
        def_req = r.long_or(0)
        spd_req = r.long_or(0)
        mag_req = 0
        cls_req = r.long_or(0)
        acc_req = r.byte_or(0)
        add_hp = r.long_or(0)
        add_mp = r.long_or(0)
        add_sp = r.long_or(0)
        add_str = r.long_or(0)
        add_def = r.long_or(0)
        add_mag = r.long_or(0)
        add_spd = r.long_or(0)
        add_exp = r.long_or(0)
        atk_spd = r.long_or(0)
        price = r.long_or(0)
        stackable = r.long_or(0) != 0
        bound = r.long_or(0) != 0
    else:
        str_req = r.long_or(0)
        def_req = r.long_or(0)
        spd_req = r.long_or(0)
        mag_req = r.long_or(0)
        cls_req = r.long_or(0)
        acc_req = r.byte_or(0)
        add_hp = r.long_or(0)
        add_mp = r.long_or(0)
        add_sp = r.long_or(0)
        add_str = r.long_or(0)
        add_def = r.long_or(0)
        add_mag = r.long_or(0)
        add_spd = r.long_or(0)
        add_exp = r.long_or(0)
        atk_spd = r.long_or(0)
        price = r.long_or(0)
        stackable = r.byte_or(0) != 0
        bound = r.byte_or(0) != 0
        two_handed_flag = r.long_or(0) != 0

    old_numbering = is_ee10 or variant in OLD_ITEM_TYPE_VARIANTS
    kind, slot, two_handed_by_type = _classify_family_b_item_type(
        raw_type, variant, old_numbering=old_numbering
    )
    item = LegacyItem(
        index=iid,
        name=name,
        description=desc,
        pic=pic,
        kind=kind,
        equip_slot=slot,
        two_handed=two_handed_by_type or two_handed_flag,
        speed=atk_spd,
        price=price,
        stackable=stackable or (kind == ItemKind.CURRENCY),
        bound=bound,
        add_hp=add_hp,
        add_mp=add_mp,
        add_sp=add_sp,
        add_exp=add_exp,
        stat_bonuses={
            k: v
            for k, v in (
                ("strength", add_str),
                ("defense", add_def),
                ("magic", add_mag),
                ("speed", add_spd),
            )
            if v
        },
        stat_reqs={
            k: v
            for k, v in (
                ("strength", str_req),
                ("defense", def_req),
                ("speed", spd_req),
                ("magic", mag_req),
            )
            if v
        },
        level_req=lvl_req,
        class_req=cls_req + 1 if cls_req > -1 else 0,  # -1 = any class, otherwise 0-based
        access_req=acc_req,
        raw_type=raw_type,
        raw_data=(d1, d2, d3),
        lost=[ELEMENTS] if elements else [],
    )

    if slot == EquipSlot.WEAPON:
        item.damage = d2
        if d3 > 0:  # The number of an arrow (Arrows.ini)
            item.lost.append(BOW)
    elif slot in (EquipSlot.RING, EquipSlot.NECKLACE) and not is_ed:
        # GetPlayerDamage adds a ring's and necklace's Data2 to the hit, not to protection.
        # Half of the Attack stat reaches the hit (engine_rules.py), so give twice the amount.
        if d2:
            item.stat_bonuses["strength"] = item.stat_bonuses.get("strength", 0) + 2 * d2
    elif slot != EquipSlot.NONE:
        item.defense = d2
    elif kind == ItemKind.CONSUMABLE:
        first_potion = 6 if is_ed else (8 if old_numbering else 9)
        _apply_mirage_potion(item, raw_type - first_potion + 5, d1)
    elif kind == ItemKind.SPELL:
        item.teach_spell = d1
    return item


def _parse_family_b_npc(data: bytes, nid: int, variant: EngineVariant) -> LegacyNpc | None:
    r = VB6Reader(data)
    name = r.fixed_str_or(20)
    if not name:
        return None

    if variant == EngineVariant.EIGHT_DESTINIES or len(data) in (1111, 466):
        say_len = 625 if len(data) >= 1000 else 100
        attack_say = r.fixed_str_or(say_len)
        sprite = r.long_or(0)
        spawn_secs = r.long_or(0)
        behavior = r.byte_or(0)
        rng = r.byte_or(0)
        str_v = r.long_or(0)
        def_v = r.long_or(0)
        elements = sum(r.long_or(0) != 0 for _ in range(16))
        spd_v = r.long_or(0)
        mag_v = r.long_or(0)
        big = r.long_or(0)
        max_hp = r.long_or(0)
        exp_v = r.long_or(0)
        spawn_time = r.long_or(0)
        drop_slots = 30 if len(data) >= 1000 else 20
        drops: list[LegacyNpcDrop] = []
        for _ in range(drop_slots):
            d_item = r.long_or(0)
            d_val = r.long_or(0)
            d_chance = r.long_or(0)
            if d_item > 0 and d_chance >= 0:
                drops.append(
                    LegacyNpcDrop(
                        item_id=d_item,
                        quantity=max(1, d_val),
                        chance=_normalize_legacy_drop_chance(d_chance),
                    )
                )
        return LegacyNpc(
            index=nid,
            name=name,
            attack_say=attack_say,
            sprite=sprite,
            big_sprite=big != 0,
            spawn_secs=spawn_secs,
            behavior=behavior,
            range=rng,
            max_hp=max_hp,
            damage=str_v,
            exp=exp_v,
            stats={"strength": str_v, "defense": def_v, "speed": spd_v, "magic": mag_v},
            drops=drops,
            spawn_time=spawn_time,
            lost=[ELEMENTS] if elements else [],
        )

    # Standard EE 1.0 / 2.7 / 2.8 / Eclipse Stable (286B or 287B)
    attack_say = r.fixed_str_or(100)
    sprite = r.long_or(0)
    spawn_secs = r.long_or(0)
    behavior = r.byte_or(0)
    rng = r.byte_or(0)
    str_v = r.long_or(0)
    def_v = r.long_or(0)
    spd_v = r.long_or(0)
    mag_v = r.long_or(0)
    big = r.long_or(0)
    max_hp = r.long_or(0)
    exp_v = r.long_or(0)
    spawn_time = r.long_or(0)
    drops = []
    for _ in range(10):
        d_item = r.long_or(0)
        d_val = r.long_or(0)
        d_chance = r.long_or(0)
        if d_item > 0 and d_chance >= 0:
            drops.append(
                LegacyNpcDrop(
                    item_id=d_item,
                    quantity=max(1, d_val),
                    chance=_normalize_legacy_drop_chance(d_chance),
                )
            )
    element = r.long_or(0)
    sprite_size = r.byte_or(0)
    return LegacyNpc(
        index=nid,
        name=name,
        attack_say=attack_say,
        sprite=sprite,
        big_sprite=big != 0,
        sprite_size=sprite_size,
        spawn_secs=spawn_secs,
        behavior=behavior,
        range=rng,
        max_hp=max_hp,
        damage=str_v,
        exp=exp_v,
        stats={"strength": str_v, "defense": def_v, "speed": spd_v, "magic": mag_v},
        drops=drops,
        spawn_time=spawn_time,
        lost=[ELEMENTS] if element else [],
    )


def _parse_family_b_shop(data: bytes, sid: int, variant: EngineVariant) -> LegacyShop | None:
    r = VB6Reader(data)
    name = r.fixed_str_or(20)
    if not name:
        return None
    size = len(data)

    # Old multi-category trade-grid shops: Eight Destinies (5,981B), Elysium (6,557B), EE 1.0 (7,613B)
    if size >= 1000:
        join_say = r.fixed_str_or(100)
        leave_say = r.fixed_str_or(100)
        fixes = r.byte_or(0) != 0
        if size == 5981:
            cats, slots = 6, 60
        elif size == 6557:
            cats, slots = 6, 66
        else:
            cats, slots = 7, 66
        trades: list[LegacyShopTrade] = []
        for _ in range(cats * slots):
            if r.remaining < 16:
                break
            give_item = r.long_or(0)
            give_val = r.long_or(0)
            get_item = r.long_or(0)
            get_val = r.long_or(0)
            if get_item > 0 and give_item > 0:
                trades.append(
                    LegacyShopTrade(
                        item_id=get_item,
                        item_quantity=max(1, get_val),
                        cost_item_id=give_item,
                        cost_amount=max(1, give_val),
                    )
                )
        return LegacyShop(
            index=sid,
            name=name,
            join_say=join_say,
            leave_say=leave_say,
            fixes_items=fixes,
            buys_items=False,  # Selling to shops came with Eclipse Evolution 2.7
            trades=trades,
        )

    # EE 2.7 / 2.8 (175B, Integer ShopItemRec) vs Eclipse Stable (325B, Long ShopItemRec)
    fixes = r.byte_or(0) != 0
    buys = r.byte_or(0) != 0
    _show_info = r.byte_or(0)
    use_long = size >= 300 or variant == EngineVariant.ECLIPSE_STABLE
    raw_slots: list[tuple[int, int, int]] = []
    for _ in range(25):
        if use_long:
            item_num = r.long_or(0)
            price = r.long_or(0)
            amount = r.long_or(0)
        else:
            item_num = r.integer_or(0)
            price = r.integer_or(0)
            amount = r.integer_or(0)
        raw_slots.append((item_num, price, amount))
    currency_item = r.integer_or(0)

    trades = []
    for item_num, price, amount in raw_slots:
        if item_num > 0:
            trades.append(
                LegacyShopTrade(
                    item_id=item_num,
                    item_quantity=max(1, amount),
                    cost_item_id=currency_item,
                    cost_amount=max(0, price),
                )
            )
    return LegacyShop(
        index=sid,
        name=name,
        currency_item_id=currency_item,
        fixes_items=fixes,
        buys_items=buys,
        trades=trades,
    )


def _parse_family_b_spell(project: LegacyProject, data: bytes, spid: int) -> LegacySpell | None:
    variant = project.profile.variant
    r = VB6Reader(data)
    name = r.fixed_str_or(20)
    if not name:
        return None
    cls_req = r.long_or(0)
    lvl_req = r.long_or(0)
    mp_cost = r.long_or(0)
    snd_id = r.long_or(0)
    raw_type = r.long_or(0)
    d1 = r.long_or(0)

    elements = 0
    if variant == EngineVariant.EIGHT_DESTINIES or len(data) == 101:
        elements = sum(r.long_or(0) != 0 for _ in range(8))  # FireSTR..DarkSTR

    d2 = r.long_or(0)
    d3 = r.long_or(0)
    rng = r.byte_or(0)
    spell_anim = r.long_or(0)
    frame_ms = r.long_or(0)
    repeats = r.long_or(0)
    ae = r.long_or(0)
    big = r.long_or(0)
    element = r.long_or(0)

    spell = LegacySpell(
        index=spid,
        name=name,
        sound=f"magic{snd_id}.wav" if snd_id > 0 else "",
        kind=_classify_family_b_spell_type(raw_type),
        mp_cost=mp_cost,
        level_req=lvl_req,
        class_req=cls_req,  # 0 = any class, otherwise 1-based
        access_req=1 if lvl_req <= 0 else 0,  # Level 0 marks a spell only staff can learn
        vital_delta=d1,
        # AE is a switch: the spell then hits everything within Range of the caster
        range=0 if ae else rng,
        is_aoe=ae != 0,
        aoe_radius=rng if ae else 0,
        raw_type=raw_type,
        raw_data=(d1, d2, d3),
        lost=[ELEMENTS] if elements or element else [],
    )
    add_spell_effect(project, spell, spell_anim, frame_ms, repeats, big=big != 0)
    return spell


def parse_family_b(profile: EngineProfile) -> LegacyProject:
    """Parse any Family B project (Total Eclipse 1.0, EE 1.0/2.7/2.8, Eclipse Stable, Eight Destinies)."""
    srv = profile.server_dir or profile.root_dir
    cli = profile.client_dir
    project = LegacyProject(profile=profile)

    data_ini_p = find_child_ci(srv, "Data.ini")
    if data_ini_p is not None and data_ini_p.is_file():
        di = read_ini_file(data_ini_p)
        project.game_name = ini_str(di, "CONFIG", "GameName", "").strip()
    if not project.game_name:
        project.game_name = profile.root_dir.name

    _load_scripts(project, srv)

    # Maps: server/Maps first, then client/Maps fallback for populated client caches (e.g. TE 1.0, ES)
    map_dirs: list[tuple[str, Path]] = []
    srv_maps = find_child_ci(srv, "Maps")
    if srv_maps is not None and srv_maps.is_dir():
        map_dirs.append(("server", srv_maps))
    if cli is not None:
        cli_maps = find_child_ci(cli, "Maps")
        if cli_maps is not None and cli_maps.is_dir() and cli_maps != srv_maps:
            map_dirs.append(("client", cli_maps))

    skipped_maps: list[tuple[str, int]] = []
    for source_kind, mdir in map_dirs:
        for p in sorted(mdir.iterdir()):
            if not p.is_file() or p.suffix.lower() not in (".dat", ".map"):
                continue
            mid = extract_numeric_id(p.name)
            if mid is None:
                continue
            if source_kind == "client" and mid in project.maps:
                continue
            try:
                m = _parse_family_b_map_file(p, mid, profile.variant)
            except Exception as exc:
                project.warnings.append(f"Failed to parse {source_kind} map {p.name}: {exc}")
                continue
            if m is None:
                sz = p.stat().st_size
                if sz >= 60:
                    skipped_maps.append((p.name, sz))
            elif _is_map_populated(m):
                project.maps[mid] = m
    if skipped_maps:
        sample_name, sample_sz = skipped_maps[0]
        project.warnings.append(
            f"Skipped {len(skipped_maps)} map file(s) with unrecognized non-EE binary "
            f"layout (e.g. {sample_name}: {sample_sz}B)"
        )

    # Items
    items_dir = find_child_ci(srv, "Items")
    if items_dir is not None and items_dir.is_dir():
        if profile.variant not in OLD_ITEM_TYPE_VARIANTS and any(
            p.stat().st_size == 250 for p in items_dir.iterdir() if p.suffix.lower() == ".dat"
        ):
            project.warnings.append(
                "These item files are 250 bytes, a size both Eclipse Evolution 2.4 and 2.5 beta "
                "write, and the two number item types differently. Read as 2.5 beta. If armor "
                "comes out as two-handed weapons, run again with "
                "--family eclipse_evolution_2.4."
            )
        for p in sorted(items_dir.iterdir()):
            if not p.is_file() or p.suffix.lower() != ".dat":
                continue
            iid = extract_numeric_id(p.name)
            if iid is None:
                continue
            item = _parse_family_b_item(p.read_bytes(), iid, profile.variant)
            if item is not None:
                project.items[iid] = item

    # NPCs
    npcs_dir = find_child_ci(srv, "NPCs")
    if npcs_dir is not None and npcs_dir.is_dir():
        for p in sorted(npcs_dir.iterdir()):
            if not p.is_file() or p.suffix.lower() != ".dat":
                continue
            nid = extract_numeric_id(p.name)
            if nid is None:
                continue
            npc = _parse_family_b_npc(p.read_bytes(), nid, profile.variant)
            if npc is not None:
                project.npcs[nid] = npc
                if npc.spawn_time in (1, 2):
                    project.losses.add(
                        "Day or night monster",
                        "Intersect monsters are out around the clock.",
                        f"{npc.name} ({'day' if npc.spawn_time == 1 else 'night'} only)",
                    )
                if npc.behavior == 5:  # NPC_BEHAVIOR_SCRIPTED: SpawnSecs holds the script number
                    project.losses.add(
                        "NPC script",
                        "Server scripts (Scripts/Main) have to be rebuilt as events.",
                        f"{npc.name}: script {npc.spawn_secs}",
                    )
                    npc.spawn_secs = 0

    # Shops
    shops_dir = find_child_ci(srv, "Shops")
    if shops_dir is not None and shops_dir.is_dir():
        for p in sorted(shops_dir.iterdir()):
            if not p.is_file() or p.suffix.lower() != ".dat":
                continue
            sid = extract_numeric_id(p.name)
            if sid is None:
                continue
            shop = _parse_family_b_shop(p.read_bytes(), sid, profile.variant)
            if shop is not None:
                project.shops[sid] = shop

    # Spells
    spells_dir = find_child_ci(srv, "Spells")
    if spells_dir is not None and spells_dir.is_dir():
        for p in sorted(spells_dir.iterdir()):
            if not p.is_file() or p.suffix.lower() != ".dat":
                continue
            spid = extract_numeric_id(p.name)
            if spid is None:
                continue
            spell = _parse_family_b_spell(project, p.read_bytes(), spid)
            if spell is not None:
                project.spells[spid] = spell

    # Classes (0-based Class0.ini .. ClassN.ini)
    classes_dir = find_child_ci(srv, "Classes")
    if classes_dir is not None and classes_dir.is_dir():
        class_files: list[tuple[int, Path]] = []
        for p in sorted(classes_dir.iterdir()):
            if not p.is_file() or p.suffix.lower() != ".ini":
                continue
            if not p.name.lower().startswith("class"):
                continue
            cid = extract_numeric_id(p.name)
            if cid is not None:
                class_files.append((cid, p))
        class_files.sort(key=lambda t: t[0])
        is_zero_based = any(cid == 0 for cid, _ in class_files)
        for cid, p in class_files:
            ini = read_ini_file(p)
            cname = ini_str(ini, "CLASS", "Name", "").strip()
            if not cname:
                continue
            ms = ini_int(ini, "CLASS", "MaleSprite", ini_int(ini, "CLASS", "Sprite", 0))
            fs = ini_int(ini, "CLASS", "FemaleSprite", ms)
            out_id = cid + 1 if is_zero_based else cid
            project.classes[out_id] = LegacyClass(
                index=out_id,
                name=cname,
                description=ini_str(
                    ini, "CLASS", "Desc", ini_str(ini, "CLASS", "Description", "")
                ),
                male_sprites=[ms],
                female_sprites=[fs],
                stats={
                    "strength": ini_int(ini, "CLASS", "STR", 0),
                    "defense": ini_int(ini, "CLASS", "DEF", 0),
                    "speed": ini_int(ini, "CLASS", "SPEED", 0),
                    "magic": ini_int(ini, "CLASS", "MAGI", 0),
                },
                spawn_map=ini_int(ini, "CLASS", "MAP", 1),
                spawn_x=ini_int(ini, "CLASS", "X", 0),
                spawn_y=ini_int(ini, "CLASS", "Y", 0),
                locked=ini_int(ini, "CLASS", "Locked", 0) != 0,
            )

    return project
