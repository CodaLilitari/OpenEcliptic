"""Family A parsers: Mirage Source 3.0.3, PlayerWorlds 1.4.2, Midgard Classic, Konfuze, & Elysium Diamond.

These parsers read files only. Values the servers compute in code (NPC health, level curves,
start positions) are filled in afterwards by ``engine_rules``.
"""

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
    Lost,
    SpellKind,
    TileAttrType,
)
from .engine_rules import add_spell_effect
from .ini_utils import extract_numeric_id, find_child_ci, ini_int, ini_str, read_ini_file
from .vb6_binary import VB6Reader, find_2d_dyn_array_descriptors

# What records of the Elysium and Eclipse line hold but no rule carries over (LegacyItem.lost)
BOW: Lost = (
    "Bow", "It shoots arrows in the original. Give it a projectile in Intersect's item editor.", ""
)
ELEMENTS: Lost = ("Elemental power", "Intersect knows no elements. Damage ignores it.", "")

# 9-layer names shared by Konfuze Debugged, Elysium Diamond, and Family B
LAYER_NAMES_9 = (
    "Ground",
    "Mask",
    "Anim",
    "Mask2",
    "M2Anim",
    "Fringe",
    "FAnim",
    "Fringe2",
    "F2Anim",
)

# 4-layer names for MS 3.0.3 / PlayerWorlds / Midgard / Konfuze Classic
LAYER_NAMES_4 = ("Ground", "Mask", "Anim", "Fringe")

# Elysium Diamond / Family B common TileType enum (0..20)
_ELYSIUM_TILE_ATTR_MAP: dict[int, TileAttrType] = {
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
    20: TileAttrType.WALKABLE,
}

# MS 3.0.3 TileType enum (modTypes.bas TILE_TYPE_*), plus the two types Midgard added.
# Midgard has no source; its map editor's options are Blocked, Warp, Item, NpcAvoid, Key,
# KeyOpen, Heal and Kill, and its server tests for types 1 to 8.
_MS3_TILE_ATTR_MAP: dict[int, TileAttrType] = {
    0: TileAttrType.WALKABLE,
    1: TileAttrType.BLOCKED,
    2: TileAttrType.WARP,
    3: TileAttrType.ITEM,
    4: TileAttrType.NPC_AVOID,
    5: TileAttrType.KEY,
    6: TileAttrType.KEY_OPEN,
    7: TileAttrType.HEAL,
    8: TileAttrType.KILL,
}

# PlayerWorlds 1.4.2, read from the tile checks in its compiled server:
#   7 plays "pain" and subtracts Data1 HP, unless the armor in Data2 is worn
#   8 plays "heal": "You feel completely rested and refreshed"
#   10 is a second warp that plays "warp"
#   11 stops movement like a wall and answers READSIGN with sign number Data1
# Type 9 is the editor's "Set Sprite", which the 1.4.2 server never tests for.
_PLAYERWORLDS_TILE_ATTR_MAP: dict[int, TileAttrType] = {
    **{k: v for k, v in _MS3_TILE_ATTR_MAP.items() if k <= 6},
    7: TileAttrType.TRAP,
    8: TileAttrType.HEAL,
    10: TileAttrType.WARP,
    11: TileAttrType.SIGN,
}


def _decode_family_a_tile_attr(
    raw_type: int,
    d1: int,
    d2: int,
    d3: int,
    s1: str = "",
    s2: str = "",
    s3: str = "",
    *,
    is_elysium: bool = False,
    variant: EngineVariant | None = None,
    signs: dict[int, list[str]] | None = None,
) -> LegacyTileAttr:
    is_playerworlds = variant == EngineVariant.PLAYERWORLDS_142
    if is_elysium:
        table = _ELYSIUM_TILE_ATTR_MAP
    elif is_playerworlds:
        table = _PLAYERWORLDS_TILE_ATTR_MAP
    else:
        table = _MS3_TILE_ATTR_MAP
    kind = table.get(raw_type, TileAttrType.OTHER)
    attr = LegacyTileAttr(
        kind=kind,
        raw_type=raw_type,
        raw_data=(d1, d2, d3),
        raw_strings=(s1, s2, s3) if (s1 or s2 or s3) else (),
    )
    if kind == TileAttrType.WARP or kind == TileAttrType.ARENA:
        attr.warp_map, attr.warp_x, attr.warp_y = d1, d2, d3
        if is_playerworlds and raw_type == 10:
            attr.sound_file = "warp.wav"
    elif kind == TileAttrType.ITEM:
        attr.item_id, attr.item_amount = d1, max(1, d2) if d1 > 0 else d2
    elif kind == TileAttrType.KEY:
        attr.item_id, attr.take_item = d1, d2 == 1
    elif kind == TileAttrType.KEY_OPEN:
        attr.target_x, attr.target_y = d1, d2
        if s1:
            attr.text_lines = [s1]
    elif kind == TileAttrType.TRAP:
        attr.damage, attr.safe_item = d1, d2
        attr.sound_file = "pain.wav"
    elif kind == TileAttrType.SHOP:
        attr.shop_id = d1
    elif kind == TileAttrType.SOUND:
        attr.sound_file = s1
    elif kind == TileAttrType.CLASS_BLOCK:
        attr.class_ids = tuple(sorted({d for d in (d1, d2, d3) if d > 0}))
    elif kind == TileAttrType.CLASS_CHANGE:
        attr.class_ids = (d1, max(0, d2))  # (new class, class required to change; 0 = any)
    elif kind == TileAttrType.SPRITE_CHANGE:
        attr.item_id, attr.item_amount = d2, d3  # Price; the new sprite is raw_data[0]
    elif kind == TileAttrType.SIGN and is_playerworlds:
        attr.text_lines = list((signs or {}).get(d1, []))
    elif kind in (TileAttrType.SIGN, TileAttrType.NOTICE):
        attr.text_lines = [line for line in (s1, s2, s3 if kind == TileAttrType.SIGN else "") if line]
        if kind == TileAttrType.NOTICE and s3:
            attr.sound_file = s3
    elif kind == TileAttrType.SCRIPTED:
        attr.script_id = d1
    return attr


def _classify_ms3_item_type(raw_type: int) -> tuple[ItemKind, EquipSlot]:
    if raw_type == 0:
        return ItemKind.NONE, EquipSlot.NONE
    if raw_type == 1:
        return ItemKind.EQUIPMENT, EquipSlot.WEAPON
    if raw_type == 2:
        return ItemKind.EQUIPMENT, EquipSlot.ARMOR
    if raw_type == 3:
        return ItemKind.EQUIPMENT, EquipSlot.HELMET
    if raw_type == 4:
        return ItemKind.EQUIPMENT, EquipSlot.SHIELD
    if 5 <= raw_type <= 10:
        return ItemKind.CONSUMABLE, EquipSlot.NONE
    if raw_type == 11:
        return ItemKind.KEY, EquipSlot.NONE
    if raw_type == 12:
        return ItemKind.CURRENCY, EquipSlot.NONE
    if raw_type == 13:
        return ItemKind.SPELL, EquipSlot.NONE
    return ItemKind.OTHER, EquipSlot.NONE


def _classify_ms3_spell_type(raw_type: int, is_elysium: bool = False) -> SpellKind:
    mapping = {
        0: SpellKind.HEAL_HP,
        1: SpellKind.HEAL_MP,
        2: SpellKind.HEAL_SP,
        3: SpellKind.DAMAGE_HP,
        4: SpellKind.DAMAGE_MP,
        5: SpellKind.DAMAGE_SP,
        6: SpellKind.PET if is_elysium else SpellKind.GIVE_ITEM,
    }
    return mapping.get(raw_type, SpellKind.OTHER)


def _normalize_legacy_drop_chance(raw_chance: int) -> float:
    """Convert a 1-in-N drop chance into a 0..100 percentage.

    Mirage, Elysium, Eclipse and Eclipse Origins 2/3 all roll
    ``n = Int(Rnd * DropChance) + 1: If n = 1 Then`` drop. ``1`` is always, ``2`` is 50%,
    ``10`` is 10%. ``0`` is also always, because ``Int(0) + 1`` is 1. A negative chance can
    only succeed when ``Rnd`` returns exactly 0, which is as good as never.
    """
    if raw_chance < 0:
        return 0.0
    if raw_chance <= 1:
        return 100.0
    return round(100.0 / float(raw_chance), 4)


def _infer_ms3_tile_start(data: bytes, variant: EngineVariant) -> tuple[int, int]:
    """Determine (tile_start_offset, tail_len) for a 16x12 MS3-lineage map file.

    Verified exact file sizes in real archives:
      - 2924B: MS3 OldMapRec (tile_start=39, tail=5)
      - 2925B: MS3 MapRec (tile_start=40, tail=5)
      - 2929B: Konfuze Classic client (tile_start=39, tail=10)
      - 2930B: Konfuze Classic server (tile_start=40, tail=10)
      - 2931B: Midgard Classic server (tile_start=43, tail=8)
      - 2934B: PlayerWorlds 1.4.2 client (tile_start=39, tail=15)
      - 2937B: PlayerWorlds 1.4.2 server (tile_start=42, tail=15)
      - 2939B: Midgard Classic client (tile_start=43, tail=16)
    """
    size = len(data)
    tile_bytes = 16 * 12 * 15  # 2880 bytes
    known_starts = {
        2924: 39,
        2925: 40,
        2929: 39,
        2930: 40,
        2931: 43,
        2934: 39,
        2937: 42,
        2939: 43,
    }
    if size in known_starts:
        ts = known_starts[size]
        return ts, size - ts - tile_bytes

    if variant == EngineVariant.MIDGARD_CLASSIC and size >= 43 + tile_bytes:
        return 43, size - 43 - tile_bytes
    if size >= 40 + tile_bytes:
        # Score candidate offsets 39..min(50, size-tile_bytes) by plausible TileRec values
        best_off = 40
        best_score = -1
        max_off = min(52, size - tile_bytes)
        for off in range(38, max_off + 1):
            score = 0
            for idx in range(0, 192, 4):
                g, m, a, f, t, d1, d2, d3 = struct.unpack_from("<hhhhBhhh", data, off + idx * 15)
                if 0 <= g <= 7000 and 0 <= m <= 7000 and 0 <= a <= 7000 and 0 <= f <= 7000 and t <= 20:
                    score += 1
            if score > best_score:
                best_score = score
                best_off = off
        return best_off, size - best_off - tile_bytes
    return 39, max(0, size - 39 - tile_bytes)


def _is_map_populated(m: LegacyMap) -> bool:
    if m.name.strip():
        return True
    if m.up or m.down or m.left or m.right or m.boot_map or m.shop:
        return True
    if m.npc_spawns:
        return True
    for t in m.tiles:
        if t.layers or t.attr.kind != TileAttrType.WALKABLE or t.light:
            return True
    return False


def _parse_ms3_map_file(
    path: Path,
    map_id: int,
    variant: EngineVariant,
    signs: dict[int, list[str]] | None = None,
) -> LegacyMap | None:
    data = path.read_bytes()
    if len(data) < 39 + 192 * 15:
        return None
    tile_start, tail_len = _infer_ms3_tile_start(data, variant)
    r = VB6Reader(data)
    name = r.fixed_str(20)
    revision = r.long()
    moral = r.byte()
    up = r.integer()
    down = r.integer()
    left = r.integer()
    right = r.integer()

    music_id = 0
    boot_map = 0
    boot_x = 0
    boot_y = 0
    shop = 0
    indoors = False

    if variant == EngineVariant.MIDGARD_CLASSIC and tile_start >= 43:
        # Midgard Classic header @ 33..42: Music(2B or 1B), BootMap@35..36, BootX@37, BootY@38, Shop@39, Indoors@40
        music_id = r.integer()
        boot_map = r.integer()
        boot_x = r.byte()
        boot_y = r.byte()
        shop = r.byte()
        indoors = r.byte() != 0
    else:
        music_id = r.byte()
        boot_map = r.integer()
        boot_x = r.byte()
        boot_y = r.byte()
        shop = r.byte()
        if tile_start >= 40:
            indoors = r.byte() != 0

    r.seek(tile_start)
    tiles: list[LegacyTile] = []
    cols = 7
    for y in range(12):
        for x in range(16):
            ground = r.integer()
            mask = r.integer()
            anim = r.integer()
            fringe = r.integer()
            t_type = r.byte()
            d1 = r.integer()
            d2 = r.integer()
            d3 = r.integer()

            layers: dict[str, LegacyTileLayer] = {}
            for lname, val in zip(LAYER_NAMES_4, (ground, mask, anim, fringe)):
                if val > 0:
                    layers[lname] = LegacyTileLayer(
                        tileset=0,
                        tile_x=val % cols,
                        tile_y=val // cols,
                        raw_tile_index=val,
                    )
            attr = _decode_family_a_tile_attr(t_type, d1, d2, d3, variant=variant, signs=signs)
            tiles.append(LegacyTile(x=x, y=y, layers=layers, attr=attr))

    npc_spawns: list[LegacyMapNpcSpawn] = []
    if tail_len > 0 and r.remaining > 0:
        tail = data[r.pos :]
        # MS3 has 5 Byte NPCs, Konfuze Classic has 10 Byte NPCs; PW/Midgard have 8-16B tails
        npc_count = min(len(tail), 10 if variant == EngineVariant.KONFUZE_CLASSIC else 5)
        for slot in range(1, npc_count + 1):
            npc_id = tail[slot - 1]
            if npc_id > 0:
                npc_spawns.append(LegacyMapNpcSpawn(slot=slot, npc_id=npc_id))

    return LegacyMap(
        index=map_id,
        name=name,
        width=16,
        height=12,
        revision=revision,
        moral=moral,
        up=up,
        down=down,
        left=left,
        right=right,
        music=f"music{music_id}.mid" if music_id > 0 else "",
        boot_map=boot_map,
        boot_x=boot_x,
        boot_y=boot_y,
        shop=shop,
        indoors=indoors,
        tiles=tiles,
        npc_spawns=npc_spawns,
        source_file=str(path),
    )


def _apply_mirage_potion(item: LegacyItem, raw_type: int, amount: int) -> None:
    """Potion types 5-10: add HP/MP/SP, then subtract HP/MP/SP. All of them use Data1."""
    sign = 1 if raw_type <= 7 else -1
    item.add_hp = item.add_mp = item.add_sp = item.add_exp = 0
    if raw_type in (5, 8):
        item.add_hp = sign * amount
    elif raw_type in (6, 9):
        item.add_mp = sign * amount
    elif raw_type in (7, 10):
        item.add_sp = sign * amount


def _read_playerworlds_signs(srv: Path) -> dict[int, list[str]]:
    """PlayerWorlds ``signs.ini``: ``[SIGN1] Header= Line1= Line2= Line3=``."""
    path = find_child_ci(srv, "signs.ini")
    if path is None or not path.is_file():
        return {}
    ini = read_ini_file(path)
    out: dict[int, list[str]] = {}
    for sec, kv in ini.items():
        if sec.startswith("sign") and sec[4:].isdecimal():
            lines = [kv.get(k, "").strip() for k in ("header", "line1", "line2", "line3")]
            if any(lines):
                out[int(sec[4:])] = [line for line in lines if line]
    return out


def _parse_ms3_ini_entities(
    project: LegacyProject, ini_dir: Path, start_areas_path: Path | None
) -> None:
    # PlayerWorlds lets a new player pick a town from StartAreas.ini; Intersect has one start
    # position per class. Map 0 means "not stated": the engine's own rule applies (engine_rules.py).
    default_spawn = (0, 0, 0)
    if start_areas_path is not None and start_areas_path.is_file():
        sa = read_ini_file(start_areas_path)
        areas = [sec for sec in sa if sec.startswith("area") and sec[4:].isdecimal()]
        if "area0" in sa:
            default_spawn = (
                ini_int(sa, "area0", "map", 1),
                ini_int(sa, "area0", "x", 0),
                ini_int(sa, "area0", "y", 0),
            )
        for sec in sorted(areas, key=lambda a: int(a[4:])):
            spot = tuple(ini_int(sa, sec, k, 0) for k in ("map", "x", "y"))
            if sec != "area0" and spot != default_spawn:
                project.losses.add(
                    "Starting town",
                    "Intersect has one start position per class. Players start in the first town.",
                    f"{ini_str(sa, sec, 'name', sec)}: map {spot[0]} ({spot[1]}, {spot[2]})",
                )

    # classes.ini (0-based [CLASS0..N])
    classes_p = find_child_ci(ini_dir, "classes.ini")
    if classes_p is not None and classes_p.is_file():
        ini = read_ini_file(classes_p)
        max_cls = ini_int(ini, "INIT", "MaxClasses", -1)
        sec_ids: list[int] = []
        if max_cls >= 0:
            sec_ids = list(range(0, max_cls + 1))
        else:
            for sec in ini:
                if sec.startswith("class") and sec[5:].isdecimal():
                    sec_ids.append(int(sec[5:]))
            sec_ids.sort()
        for cid in sec_ids:
            sec = f"class{cid}"
            if sec not in ini:
                continue
            cname = ini_str(ini, sec, "name", "").strip()
            if not cname:
                continue
            base_spr = ini_int(ini, sec, "sprite", 0)
            male_spr = ini_int(ini, sec, "malesprite", base_spr)
            female_spr = ini_int(ini, sec, "femalesprite", base_spr)
            stats = {
                "strength": ini_int(ini, sec, "str", 0),
                "defense": ini_int(ini, sec, "def", 0),
                "speed": ini_int(ini, sec, "speed", 0),
                "magic": ini_int(ini, sec, "magi", 0),
            }
            spawn_map = ini_int(ini, sec, "map", default_spawn[0])
            spawn_x = ini_int(ini, sec, "x", default_spawn[1])
            spawn_y = ini_int(ini, sec, "y", default_spawn[2])
            project.classes[cid + 1] = LegacyClass(
                index=cid + 1,
                name=cname,
                male_sprites=[male_spr] if male_spr >= 0 else [],
                female_sprites=[female_spr] if female_spr >= 0 else [],
                stats=stats,
                spawn_map=spawn_map,
                spawn_x=spawn_x,
                spawn_y=spawn_y,
            )

    # items.ini ([ITEM1..N])
    items_p = find_child_ci(ini_dir, "items.ini")
    if items_p is not None and items_p.is_file():
        ini = read_ini_file(items_p)
        for sec, kv in ini.items():
            if not sec.startswith("item") or not sec[4:].isdecimal():
                continue
            iid = int(sec[4:])
            name = kv.get("name", "").strip()
            if not name:
                continue
            raw_type = ini_int(ini, sec, "type", 0)
            d1 = ini_int(ini, sec, "data1", 0)
            d2 = ini_int(ini, sec, "data2", 0)
            d3 = ini_int(ini, sec, "data3", 0)
            kind, slot = _classify_ms3_item_type(raw_type)
            item = LegacyItem(
                index=iid,
                name=name,
                description=kv.get("desc", kv.get("datatext1", "")).strip(),
                pic=ini_int(ini, sec, "pic", 0),
                kind=kind,
                equip_slot=slot,
                level_req=ini_int(ini, sec, "levelreq", ini_int(ini, sec, "lvlreq", 0)),
                class_req=ini_int(ini, sec, "classreq", 0),
                stackable=(kind == ItemKind.CURRENCY),
                raw_type=raw_type,
                raw_data=(d1, d2, d3),
            )
            if slot == EquipSlot.WEAPON:
                item.damage = d2
            elif slot in (EquipSlot.ARMOR, EquipSlot.HELMET, EquipSlot.SHIELD):
                item.defense = d2
            elif kind == ItemKind.CONSUMABLE:
                _apply_mirage_potion(item, raw_type, d1)
            elif raw_type == 13:
                item.teach_spell = d1
            if ini_int(ini, sec, "guildreq", 0) != 0:
                project.losses.add(
                    "Guild requirement", "Intersect cannot test for one particular guild.", name
                )
            project.items[iid] = item

    # npcs.ini ([NPC1..N])
    npcs_p = find_child_ci(ini_dir, "npcs.ini")
    if npcs_p is not None and npcs_p.is_file():
        ini = read_ini_file(npcs_p)
        for sec, kv in ini.items():
            if not sec.startswith("npc") or not sec[3:].isdecimal():
                continue
            nid = int(sec[3:])
            name = kv.get("name", "").strip()
            if not name:
                continue
            str_v = ini_int(ini, sec, "str", 0)
            def_v = ini_int(ini, sec, "def", 0)
            spd_v = ini_int(ini, sec, "speed", 0)
            mag_v = ini_int(ini, sec, "magi", 0)
            # Only Midgard stores these two. 0 means "computed by the server" (engine_rules.py).
            max_hp = ini_int(ini, sec, "hp", ini_int(ini, sec, "maxhp", 0))
            exp_v = ini_int(ini, sec, "exp", ini_int(ini, sec, "giveexp", 0))
            drops: list[LegacyNpcDrop] = []
            d_item = ini_int(ini, sec, "dropitem", 0)
            d_chance = ini_int(ini, sec, "dropchance", 0)
            d_val = ini_int(ini, sec, "dropitemvalue", 1)
            if d_item > 0 and d_chance >= 0:
                drops.append(
                    LegacyNpcDrop(
                        item_id=d_item,
                        quantity=max(1, d_val),
                        chance=_normalize_legacy_drop_chance(d_chance),
                    )
                )
            project.npcs[nid] = LegacyNpc(
                index=nid,
                name=name,
                attack_say=kv.get("attacksay", "").strip(),
                sprite=ini_int(ini, sec, "sprite", 0),
                spawn_secs=ini_int(ini, sec, "spawnsecs", 0),
                behavior=ini_int(ini, sec, "behavior", 0),
                range=ini_int(ini, sec, "range", 0),
                max_hp=max_hp,
                damage=str_v,
                exp=exp_v,
                stats={"strength": str_v, "defense": def_v, "speed": spd_v, "magic": mag_v},
                drops=drops,
            )

    # shops.ini ([SHOP1..N])
    shops_p = find_child_ci(ini_dir, "shops.ini")
    if shops_p is not None and shops_p.is_file():
        ini = read_ini_file(shops_p)
        for sec, kv in ini.items():
            if not sec.startswith("shop") or not sec[4:].isdecimal():
                continue
            sid = int(sec[4:])
            name = kv.get("name", "").strip()
            if not name:
                continue
            trades: list[LegacyShopTrade] = []
            for t_idx in range(1, 33):
                give_item = ini_int(ini, sec, f"giveitem{t_idx}", 0)
                give_val = ini_int(ini, sec, f"givevalue{t_idx}", 0)
                get_item = ini_int(ini, sec, f"getitem{t_idx}", 0)
                get_val = ini_int(ini, sec, f"getvalue{t_idx}", 0)
                if get_item > 0 and ini_int(ini, sec, f"give2item{t_idx}", 0) > 0:
                    project.losses.add(
                        "Second price in a shop",
                        "Intersect shops ask for one kind of item. The first price is kept.",
                        f"{name}, row {t_idx}",
                    )
                if get_item > 0 and give_item > 0:
                    trades.append(
                        LegacyShopTrade(
                            item_id=get_item,
                            item_quantity=max(1, get_val),
                            cost_item_id=give_item,
                            cost_amount=max(1, give_val),
                        )
                    )
            project.shops[sid] = LegacyShop(
                index=sid,
                name=name,
                join_say=kv.get("joinsay", "").strip(),
                leave_say=kv.get("leavesay", "").strip(),
                fixes_items=ini_int(ini, sec, "fixesitems", 0) != 0,
                buys_items=False,  # Mirage shops only sell
                trades=trades,
            )

    # spells.ini ([SPELL1..N])
    spells_p = find_child_ci(ini_dir, "spells.ini")
    if spells_p is not None and spells_p.is_file():
        ini = read_ini_file(spells_p)
        for sec, kv in ini.items():
            if not sec.startswith("spell") or not sec[5:].isdecimal():
                continue
            spid = int(sec[5:])
            name = kv.get("name", "").strip()
            if not name:
                continue
            raw_type = ini_int(ini, sec, "type", 0)
            d1 = ini_int(ini, sec, "data1", 0)
            d2 = ini_int(ini, sec, "data2", 0)
            d3 = ini_int(ini, sec, "data3", 0)
            magi_req = ini_int(ini, sec, "magireq", 0)
            project.spells[spid] = LegacySpell(
                index=spid,
                name=name,
                kind=_classify_ms3_spell_type(raw_type, is_elysium=False),
                class_req=ini_int(ini, sec, "classreq", 0),
                level_req=ini_int(ini, sec, "levelreq", 0),
                mp_cost=ini_int(ini, sec, "mpcost", ini_int(ini, sec, "mpused", 0)),
                stat_reqs={"magic": magi_req} if magi_req > 0 else {},
                vital_delta=d1,
                raw_type=raw_type,
                raw_data=(d1, d2, d3),
            )
            effect = ini_int(ini, sec, "anim", 0)
            if effect > 0:  # Midgard has a Spells.bmp like Elysium's, but no source to check
                add_spell_effect(project, project.spells[spid], effect, 0, 1)


def _parse_elysium_map_file(
    path: Path, map_id: int, long_sets: bool = True
) -> LegacyMap | None:
    data = path.read_bytes()
    if len(data) < 92:
        return None
    r = VB6Reader(data)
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

    dims = r.dyn_array_desc()
    if len(dims) != 2:
        hits = find_2d_dyn_array_descriptors(data, min_dim=8, max_dim=128, start=40, end=220)
        if not hits:
            return None
        r.seek(hits[0].offset)
        dims = r.dyn_array_desc()
    width, height = dims[0][0], dims[1][0]
    if width <= 0 or height <= 0 or width > 256 or height > 256:
        return None

    # Auto-verify whether TileRec uses Long[9] (Elysium Diamond) or Byte[9] (Konfuze Debugged)
    est_per_tile = r.remaining / float(width * height)
    use_long_sets = long_sets if est_per_tile >= 90.0 else False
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
            attr = _decode_family_a_tile_attr(t_type, d1, d2, d3, s1, s2, s3, is_elysium=True)
            tiles.append(LegacyTile(x=x, y=y, layers=layers, attr=attr, light=light))

    npc_ids = [r.long_or(0) for _ in range(15)]
    spawn_locs: list[tuple[int, int, int]] = []
    if r.remaining >= 15 * 9:
        for _ in range(15):
            used = r.byte_or(0)
            sx = r.long_or(0)
            sy = r.long_or(0)
            spawn_locs.append((used, sx, sy))

    npc_spawns: list[LegacyMapNpcSpawn] = []
    for idx, npc_id in enumerate(npc_ids):
        if npc_id > 0:
            sx: int | None = None
            sy: int | None = None
            if idx < len(spawn_locs) and spawn_locs[idx][0] != 0:
                sx, sy = spawn_locs[idx][1], spawn_locs[idx][2]
            npc_spawns.append(LegacyMapNpcSpawn(slot=idx + 1, npc_id=npc_id, x=sx, y=sy))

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
        source_file=str(path),
    )


def _parse_elysium_binary_entities(project: LegacyProject, srv: Path) -> None:
    # Items (244B)
    items_dir = find_child_ci(srv, "items")
    if items_dir is not None and items_dir.is_dir():
        for p in sorted(items_dir.iterdir()):
            if not p.is_file() or p.suffix.lower() != ".dat":
                continue
            iid = extract_numeric_id(p.name)
            if iid is None:
                continue
            r = VB6Reader(p.read_bytes())
            name = r.fixed_str_or(20)
            if not name:
                continue
            desc = r.fixed_str_or(150)
            pic = r.long_or(0)
            raw_type = r.byte_or(0)
            d1, d2, d3 = r.long_or(0), r.long_or(0), r.long_or(0)
            str_req, def_req, spd_req, mag_req, cls_req = (
                r.long_or(0),
                r.long_or(0),
                r.long_or(0),
                r.long_or(0),
                r.long_or(0),
            )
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

            kind, slot = _classify_ms3_item_type(raw_type)
            item = LegacyItem(
                index=iid,
                name=name,
                description=desc,
                pic=pic,
                kind=kind,
                equip_slot=slot,
                speed=atk_spd,
                stackable=(kind == ItemKind.CURRENCY),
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
                class_req=cls_req,
                access_req=acc_req,
                raw_type=raw_type,
                raw_data=(d1, d2, d3),
            )
            if slot == EquipSlot.WEAPON:
                item.damage = d2
                if d3 > 0:  # The number of an arrow (Arrows.ini)
                    item.lost.append(BOW)
            elif slot in (EquipSlot.ARMOR, EquipSlot.HELMET, EquipSlot.SHIELD):
                item.defense = d2
            elif kind == ItemKind.CONSUMABLE:
                _apply_mirage_potion(item, raw_type, d1)
            elif raw_type == 13:
                item.teach_spell = d1
            project.items[iid] = item

    # NPCs (286B)
    npcs_dir = find_child_ci(srv, "npcs")
    if npcs_dir is not None and npcs_dir.is_dir():
        for p in sorted(npcs_dir.iterdir()):
            if not p.is_file() or p.suffix.lower() != ".dat":
                continue
            nid = extract_numeric_id(p.name)
            if nid is None:
                continue
            r = VB6Reader(p.read_bytes())
            name = r.fixed_str_or(20)
            if not name:
                continue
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
            speech = r.long_or(0)
            if spawn_time in (1, 2):
                project.losses.add(
                    "Day or night monster",
                    "Intersect monsters are out around the clock.",
                    f"{name} ({'day' if spawn_time == 1 else 'night'} only)",
                )
            if speech > 0:
                project.losses.add(
                    "NPC conversation",
                    "Elysium conversations (Speech files) have no parser yet.",
                    f"{name}: speech {speech}",
                )
            drops: list[LegacyNpcDrop] = []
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
            project.npcs[nid] = LegacyNpc(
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
            )

    # Shops (6,557B)
    shops_dir = find_child_ci(srv, "shops")
    if shops_dir is not None and shops_dir.is_dir():
        for p in sorted(shops_dir.iterdir()):
            if not p.is_file() or p.suffix.lower() != ".dat":
                continue
            sid = extract_numeric_id(p.name)
            if sid is None:
                continue
            r = VB6Reader(p.read_bytes())
            name = r.fixed_str_or(20)
            if not name:
                continue
            join_say = r.fixed_str_or(100)
            leave_say = r.fixed_str_or(100)
            fixes = r.byte_or(0) != 0
            trades: list[LegacyShopTrade] = []
            for _cat in range(6):
                for _slot in range(66):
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
            project.shops[sid] = LegacyShop(
                index=sid,
                name=name,
                join_say=join_say,
                leave_say=leave_say,
                fixes_items=fixes,
                buys_items=False,  # Mirage shops only sell
                trades=trades,
            )

    # Spells (69B; files named spells<N>.dat)
    spells_dir = find_child_ci(srv, "spells")
    if spells_dir is not None and spells_dir.is_dir():
        for p in sorted(spells_dir.iterdir()):
            if not p.is_file() or p.suffix.lower() != ".dat":
                continue
            spid = extract_numeric_id(p.name)
            if spid is None:
                continue
            r = VB6Reader(p.read_bytes())
            name = r.fixed_str_or(20)
            if not name:
                continue
            cls_req = r.long_or(0)
            lvl_req = r.long_or(0)
            mp_cost = r.long_or(0)
            snd_id = r.long_or(0)
            raw_type = r.long_or(0)
            d1, d2, d3 = r.long_or(0), r.long_or(0), r.long_or(0)
            rng = r.byte_or(0)
            spell_anim = r.long_or(0)
            frame_ms, repeats = r.long_or(0), r.long_or(0)
            ae = r.long_or(0)
            # A level requirement of 0 marks a spell only staff can learn
            access_req = 1 if lvl_req <= 0 else 0
            project.spells[spid] = LegacySpell(
                index=spid,
                name=name,
                sound=f"magic{snd_id}.wav" if snd_id > 0 else "",
                kind=_classify_ms3_spell_type(raw_type, is_elysium=True),
                mp_cost=mp_cost,
                level_req=lvl_req,
                class_req=cls_req,
                access_req=access_req,
                vital_delta=d1,
                # AE is a switch: the spell then hits everything within Range of the caster
                range=0 if ae else rng,
                is_aoe=ae != 0,
                aoe_radius=rng if ae else 0,
                raw_type=raw_type,
                raw_data=(d1, d2, d3),
            )
            add_spell_effect(project, project.spells[spid], spell_anim, frame_ms, repeats)

    # Classes/Class1..N.ini (1-based)
    classes_dir = find_child_ci(srv, "Classes")
    if classes_dir is not None and classes_dir.is_dir():
        for p in sorted(classes_dir.iterdir()):
            if not p.is_file() or p.suffix.lower() != ".ini":
                continue
            low = p.name.lower()
            if not low.startswith("class"):
                continue
            cid = extract_numeric_id(p.name)
            if cid is None:
                continue
            ini = read_ini_file(p)
            cname = ini_str(ini, "CLASS", "Name", "").strip()
            if not cname:
                continue
            ms = ini_int(ini, "CLASS", "MaleSprite", 0)
            fs = ini_int(ini, "CLASS", "FemaleSprite", ms)
            project.classes[cid] = LegacyClass(
                index=cid,
                name=cname,
                description=ini_str(ini, "CLASS", "Desc", ini_str(ini, "CLASS", "Description", "")),
                male_sprites=[ms],
                female_sprites=[fs],
                stats={
                    "strength": ini_int(ini, "CLASS", "str", 0),
                    "defense": ini_int(ini, "CLASS", "def", 0),
                    "speed": ini_int(ini, "CLASS", "speed", 0),
                    "magic": ini_int(ini, "CLASS", "magi", 0),
                },
                spawn_map=ini_int(ini, "CLASS", "MAP", 1),
                spawn_x=ini_int(ini, "CLASS", "X", 0),
                spawn_y=ini_int(ini, "CLASS", "Y", 0),
                locked=ini_int(ini, "CLASS", "Locked", 0) != 0,
            )


def _load_scripts(project: LegacyProject, srv: Path) -> None:
    scripts_dir = find_child_ci(srv, "Scripts")
    if scripts_dir is None or not scripts_dir.is_dir():
        return
    for p in sorted(scripts_dir.rglob("*")):
        if p.is_file() and p.suffix.lower() in (".as", ".txt", ".ess"):
            try:
                rel = str(p.relative_to(scripts_dir))
                project.scripts[rel] = p.read_text(encoding="cp1252", errors="replace")
            except OSError:
                continue


def parse_family_a(profile: EngineProfile) -> LegacyProject:
    """Parse any Family A project (MS 3.0.3, PlayerWorlds, Midgard, Konfuze, Elysium Diamond)."""
    srv = profile.server_dir or profile.root_dir
    cli = profile.client_dir
    project = LegacyProject(profile=profile)

    # Game name from Data.ini / motd.ini / root folder
    data_ini_p = find_child_ci(srv, "Data.ini")
    if data_ini_p is not None and data_ini_p.is_file():
        di = read_ini_file(data_ini_p)
        project.game_name = ini_str(di, "CONFIG", "GameName", "").strip()
    if not project.game_name:
        project.game_name = profile.root_dir.name

    _load_scripts(project, srv)

    if profile.variant in (EngineVariant.ELYSIUM_DIAMOND, EngineVariant.KONFUZE_DEBUGGED):
        long_sets = profile.variant == EngineVariant.ELYSIUM_DIAMOND
        maps_dir = find_child_ci(srv, "maps")
        if maps_dir is not None and maps_dir.is_dir():
            for p in sorted(maps_dir.iterdir()):
                if not p.is_file() or p.suffix.lower() not in (".dat", ".map"):
                    continue
                mid = extract_numeric_id(p.name)
                if mid is None:
                    continue
                try:
                    m = _parse_elysium_map_file(p, mid, long_sets=long_sets)
                except Exception as exc:
                    project.warnings.append(f"Failed to parse {p.name}: {exc}")
                    continue
                if m is not None and _is_map_populated(m):
                    project.maps[mid] = m
        _parse_elysium_binary_entities(project, srv)
        return project

    # MS 3.0.3 / PlayerWorlds 1.4.2 / Midgard Classic / Konfuze Classic
    ini_dir = find_child_ci(srv, "Core Files") if profile.variant == EngineVariant.KONFUZE_CLASSIC else None
    ini_dir = ini_dir or srv
    start_areas_p = find_child_ci(srv, "StartAreas.ini")
    _parse_ms3_ini_entities(project, ini_dir, start_areas_p)
    signs = _read_playerworlds_signs(srv)

    # Parse server maps first, then fill in any populated client maps (recovers PW & Midgard client maps!)
    map_dirs: list[tuple[str, Path]] = []
    srv_maps = find_child_ci(srv, "maps")
    if srv_maps is not None and srv_maps.is_dir():
        map_dirs.append(("server", srv_maps))
    if cli is not None:
        cli_maps = find_child_ci(cli, "maps")
        if cli_maps is not None and cli_maps.is_dir() and cli_maps != srv_maps:
            map_dirs.append(("client", cli_maps))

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
                m = _parse_ms3_map_file(p, mid, profile.variant, signs)
            except Exception as exc:
                project.warnings.append(f"Failed to parse {source_kind} map {p.name}: {exc}")
                continue
            if m is not None and _is_map_populated(m):
                project.maps[mid] = m

    return project
