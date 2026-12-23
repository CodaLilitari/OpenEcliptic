"""Writes everything that is not a map: animations, spells, items, monsters, shops, classes."""

from __future__ import annotations

import uuid
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from ..combat import ATTACK, SPEED
from ..ir import (
    EngineFamily,
    EquipSlot,
    ItemKind,
    LegacyAnimation,
    LegacyClass,
    LegacyItem,
    LegacyNpc,
    LegacyProject,
    LegacyShop,
    LegacySpell,
    Lost,
    SpellKind,
)
from . import events as ev
from .schema import JSON_GUID_EMPTY, SQL_GUID_EMPTY, json_guid, sql_guid
from .session import BuildSession, compact_json

EQUIP_SLOT_NAMES: dict[EquipSlot, str] = {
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
DEFAULT_EQUIP_SLOTS: tuple[str, ...] = ("Helmet", "Armor", "Weapon", "Shield", "Boots")
DEFAULT_TOOL_TYPES: tuple[str, ...] = ("Axe", "Pickaxe", "Shovel", "Fishing Rod")

# The largest numbers Intersect's editor accepts. Opening a record beyond them fails.
MAX_PRICE = 1_000_000
MAX_DAMAGE = 10_000
MAX_VITAL_CHANGE = 10_000
MAX_RANGE = 20
MAX_NPC_HEALTH = 1_000_000
MAX_CLASS_HEALTH = 100_000
MAX_CLASS_GROWTH = 10_000
MAX_ATTACK_MS = 10_000
MAX_TICK_MS = 60_000

DEFAULT_ATTACK_MS = 1000  # Every old engine waits one second between attacks (AttackTimer)

ZERO_STATS = "[0,0,0,0,0]"
ZERO_VITALS = "[0,0]"
WHITE = '{"A":255,"R":255,"G":255,"B":255}'

_ITEM_NONE, _ITEM_EQUIPMENT, _ITEM_CONSUMABLE, _ITEM_CURRENCY, _ITEM_SPELL, _ITEM_EVENT = range(6)
_SPELL_COMBAT, _SPELL_WARP, _SPELL_EVENT = 0, 1, 4
_TARGET_SELF, _TARGET_SINGLE, _TARGET_AOE = 0, 1, 2
_DAMAGE_PHYSICAL, _DAMAGE_MAGIC, _DAMAGE_TRUE = 0, 1, 2
_ATTACK_SPEED_STATIC = 1
_STUN = 2

# Legacy NPC behaviors
AGGRESSIVE, DEFENSIVE, FRIENDLY, SHOPKEEPER, GUARD, SCRIPTED = range(6)

REBUILD_FOLDER = "To rebuild"


def clamp(value: float, low: int, high: int) -> int:
    return max(low, min(high, int(value)))


def equipment_slots(items: Iterable[LegacyItem]) -> list[str]:
    slots = list(DEFAULT_EQUIP_SLOTS)
    for item in items:
        name = EQUIP_SLOT_NAMES.get(item.equip_slot)
        if item.kind == ItemKind.EQUIPMENT and name and name not in slots:
            slots.append(name)
    return slots


def placeholder_event(session: BuildSession, key: str, name: str) -> uuid.UUID:
    """An empty common event with a telling name, for a script the designer has to rebuild."""
    event_id = session.guids.get("placeholder", key)
    lists: ev.Lists = {json_guid(session.guids.get("event_list", f"placeholder:{key}")): []}
    session.add_event(event_id, name, [ev.page(lists)], folder=REBUILD_FOLDER)
    return event_id


# --- Requirements -------------------------------------------------------------------------------


@dataclass
class _Requirement:
    level: int = 0
    stats: Mapping[str, int] = field(default_factory=dict)
    classes: tuple[int, ...] = ()
    access: int = 0


def _requirements(
    session: BuildSession, name: str, requirements: Iterable[_Requirement]
) -> tuple[str, str]:
    """``(conditions, message)``: everything in every requirement must hold."""
    common: list[ev.Json] = []
    class_choices: list[set[int]] = []
    words: list[str] = []

    level = max((r.level for r in requirements), default=0)
    if level > 1:
        common.append(ev.level_is(ev.GREATER_OR_EQUAL, level))
        words.append(f"level {level}")

    stats: dict[str, int] = {}
    for r in requirements:
        for stat, value in r.stats.items():
            stats[stat] = max(stats.get(stat, 0), value)
    for stat, value in stats.items():
        if value <= 0:
            continue
        wanted = session.project.combat.required(stat, value)
        if wanted is None:
            session.losses.add("Stat requirement", f"Intersect has no {stat} stat.", name)
            continue
        common.append(ev.stat_at_least(*wanted))
        words.append(f"{value} {stat.replace('_', ' ').title()}")

    for r in requirements:
        wanted_classes = [c for c in r.classes if c > 0]
        if not wanted_classes:
            continue
        known = {c for c in wanted_classes if c in session.classes}
        if not known:
            session.losses.add(
                "Class requirement", "The class is not in the source files.", name
            )
            continue
        class_choices.append(known)

    access = max((r.access for r in requirements), default=0)
    if access > 0:
        common.append(ev.access_is(ev.ACCESS_NONE if access == 1 else ev.ACCESS_ADMIN))
        words.append("staff rights")

    alternatives: list[list[ev.Json]] = [common] if common else []
    if class_choices:
        allowed = set.intersection(*class_choices)
        if not allowed:
            return ev.condition_lists([ev.never()]), "Nobody can use this."
        names = sorted(session.project.classes[c].name for c in allowed)
        words.append(f"the class {' or '.join(names)}")
        alternatives = [
            [*common, ev.class_is(session.classes[c])] for c in sorted(allowed)
        ]
    if not alternatives:
        return "[]", ""
    return ev.condition_lists(*alternatives), f"You need {', '.join(words)}."


# --- Animations and spells ----------------------------------------------------------------------


def write_animations(session: BuildSession) -> None:
    for idx, anim in sorted(session.project.animations.items()):
        _write_animation(
            session, session.animations[idx], anim.name or f"Animation {idx}", anim,
            _sound_of(session, anim),
        )


def _sound_of(session: BuildSession, anim: LegacyAnimation | None) -> str:
    return session.manifest.resolve_sound(anim.sound) if anim and anim.sound else ""


def _write_animation(
    session: BuildSession, animation_id: uuid.UUID, name: str, anim: LegacyAnimation, sound: str,
    folder: str = "",
) -> None:
    manifest = session.manifest
    layers: dict[str, Any] = {}
    lower = anim.lower_sprite, anim.lower_frames, anim.lower_loop_count, anim.lower_frame_ms
    upper = anim.upper_sprite, anim.upper_frames, anim.upper_loop_count, anim.upper_frame_ms
    for side, half in (("Lower", lower), ("Upper", upper)):
        sprite_id, frames, loops, frame_ms = half
        sprite = manifest.animations.get(sprite_id, "") if sprite_id >= 0 else ""
        columns, rows = 1, 1
        if sprite:
            columns, rows = manifest.animation_grids.get(sprite, (max(1, frames), 1))
        cells = columns * rows
        count = max(1, min(frames or cells, cells)) if sprite else 1
        light = {
            "Color": {"A": 255, "R": 255, "G": 255, "B": 255}, "Expand": 0.0,
            "Intensity": 255, "OffsetX": 0, "OffsetY": 0, "Size": 0, "TileX": -1, "TileY": -1,
        }
        layers |= {
            f"{side}_AlternateRenderLayer": 0,
            f"{side}_DisableRotations": 0,
            f"{side}_FrameCount": count,
            f"{side}_FrameSpeed": max(1, frame_ms or 100),
            f"{side}_Light": compact_json([light] * count),
            f"{side}_LoopCount": max(0, (loops or 1) - 1),
            f"{side}_Sprite": sprite,
            f"{side}_XFrames": max(1, columns),
            f"{side}_YFrames": max(1, rows),
        }
    session.insert(
        "Animations",
        Id=sql_guid(animation_id),
        Name=name,
        CompleteSound=1,  # Otherwise the sound stops with the last picture
        Folder=folder,
        Sound=sound,
        TimeCreated=session.next_time(),
        **layers,
    )


def _animation(session: BuildSession, number: int, sound_file: str = "", owner: str = "") -> str:
    """The id of animation ``number``, with the sound of the record that shows it.

    The old servers send picture and sound apart. In Intersect most sounds need an animation that
    brings them along, so this makes a copy with the sound, or one that is nothing but a sound.
    """
    own = session.animations.get(number)
    anim = session.project.animations.get(number)
    present = _sound_of(session, anim)
    sound = session.manifest.resolve_sound(sound_file) if sound_file else ""
    if not sound or sound == present:
        return sql_guid(own)
    if present:
        session.losses.add(
            "Second sound", "Intersect plays one sound with an animation. This is the other one.",
            f"{owner}: {sound}",
        )
        return sql_guid(own)
    key = (number if anim else 0, sound)
    if key not in session.animations_with_sound:
        copy = session.guids.get("animation_with_sound", f"{key[0]}:{sound}")
        session.animations_with_sound[key] = copy
        title = f"{anim.name or f'Animation {number}'} + {sound}" if anim else f"Sound: {sound}"
        picture = anim or LegacyAnimation(0, "", lower_sprite=-1, upper_sprite=-1)
        _write_animation(session, copy, title, picture, sound, folder="With sound")
    return sql_guid(session.animations_with_sound[key])


def _note_lost(session: BuildSession, name: str, lost: Iterable[Lost]) -> None:
    for kind, reason, detail in lost:
        session.losses.add(kind, reason, f"{name} ({detail})" if detail else name)


_HEALING = frozenset({SpellKind.HEAL_HP, SpellKind.HEAL_MP})
_NO_COUNTERPART: dict[SpellKind, tuple[str, str]] = {
    SpellKind.DAMAGE_SP: ("Stamina spell", "Intersect has no stamina."),
    SpellKind.HEAL_SP: ("Stamina spell", "Intersect has no stamina."),
    SpellKind.PET: ("Pet spell", "Intersect has no pets."),
    SpellKind.PROJECTILE: (
        "Projectile spell",
        "Projectiles are not converted yet. Build one in Intersect's projectile editor.",
    ),
    SpellKind.SCRIPTED: ("Scripted spell", "Fill in its event in the folder 'To rebuild'."),
    SpellKind.OTHER: ("Spell of an unknown kind", "Fill in its event in the folder 'To rebuild'."),
}


def write_spells(session: BuildSession) -> None:
    for idx, spell in sorted(session.project.spells.items()):
        _write_spell(session, idx, spell)


def _write_spell(session: BuildSession, idx: int, spell: LegacySpell) -> None:
    manifest, rules = session.manifest, session.project.combat
    name = spell.name or f"Spell {idx}"
    spell_type, event_id = _SPELL_COMBAT, SQL_GUID_EMPTY
    healing = spell.kind in _HEALING

    # Positive takes health or mana away, negative gives it (Entity.Attack)
    vital_diff = [0, 0]
    amount = clamp(abs(spell.vital_delta), 0, MAX_VITAL_CHANGE)
    if spell.kind == SpellKind.DAMAGE_HP:
        vital_diff[0] = amount
    elif spell.kind == SpellKind.HEAL_HP:
        vital_diff[0] = -amount
    elif spell.kind == SpellKind.DAMAGE_MP:
        vital_diff[1] = amount
    elif spell.kind == SpellKind.HEAL_MP:
        vital_diff[1] = -amount
    elif spell.kind == SpellKind.WARP:
        spell_type = _SPELL_WARP
        if spell.warp_map not in session.maps:
            session.losses.add(
                "Warp spell", "Its map does not exist.", f"{name}: map {spell.warp_map}"
            )
    elif spell.kind == SpellKind.GIVE_ITEM and spell.raw_data[0] in session.items:
        spell_type = _SPELL_EVENT
        lists = ev.CommandLists(session.guids.get, f"spell:{idx}")
        give = ev.change_items(
            session.items[spell.raw_data[0]], max(1, spell.raw_data[1]), add=True,
            worked=lists.branch(), failed=lists.branch(),
        )
        gift = session.guids.get("spell_event", idx)
        session.add_event(gift, f"Spell: {name}", [ev.page(lists.start([give]))], folder="Spells")
        event_id = sql_guid(gift)
    else:
        spell_type = _SPELL_EVENT
        event_id = sql_guid(placeholder_event(session, f"spell:{idx}", f"Spell: {name}"))
        kind, reason = _NO_COUNTERPART.get(
            spell.kind, ("Spell that gives an item", "The item does not exist.")
        )
        session.losses.add(kind, reason, name)

    # EO: range 0 = around or on the caster, above 0 = needs a target; IsAoE spreads from there
    cast_range = clamp(spell.range, 0, MAX_RANGE)
    radius = clamp(spell.aoe_radius, 0, 100)
    if spell_type != _SPELL_COMBAT:
        target_type, radius = _TARGET_SELF, 0
    elif spell.is_aoe or radius > 0:
        target_type = _TARGET_SINGLE if cast_range > 0 else _TARGET_AOE
    elif healing and cast_range <= 0:
        target_type = _TARGET_SELF
    else:
        target_type = _TARGET_SINGLE

    # The Origins line plays a spell's sound where it hits, the older engines when it is cast
    if session.project.profile.family == EngineFamily.FAMILY_C:
        cast = _animation(session, spell.cast_anim)
        hit = _animation(session, spell.spell_anim, spell.sound, name)
    else:
        cast = _animation(session, spell.cast_anim, spell.sound, name)
        hit = _animation(session, spell.spell_anim)
    if spell_type == _SPELL_WARP and cast == SQL_GUID_EMPTY:
        cast = hit  # Intersect shows no hit animation for these. The original does, before it warps
    _note_lost(session, name, spell.lost)

    requirements, message = _requirements(
        session, name,
        [_Requirement(spell.level_req, spell.stat_reqs, (spell.class_req,), spell.access_req)],
    )
    warp_map, warp_x, warp_y = SQL_GUID_EMPTY, 0, 0
    if spell_type == _SPELL_WARP and spell.warp_map in session.maps:
        guid, warp_x, warp_y = session.layout.locate(spell.warp_map, spell.warp_x, spell.warp_y)
        warp_map = sql_guid(guid)

    scaling = rules.heal_scaling if healing else rules.spell_scaling
    session.insert(
        "Spells",
        Id=sql_guid(session.spells[idx]),
        Name=name,
        Bound=0,
        CannotCastMessage=message,
        CastAnimation=cast,
        CastDuration=max(0, spell.cast_time_ms),
        CastSpriteOverride=None,
        CooldownDuration=max(0, spell.cooldown_ms),
        CooldownGroup="",
        Description=spell.description or "",
        Event=event_id,
        Folder="",
        HitAnimation=hit,
        Icon=manifest.spell_icons.get(spell.icon) or session.spell_icons.get(idx, ""),
        IgnoreCooldownReduction=0,
        IgnoreGlobalCooldown=0,
        CastRequirements=requirements,
        SpellType=spell_type,
        TickAnimation=SQL_GUID_EMPTY,
        TimeCreated=session.next_time(),
        VitalCost=compact_json([0, clamp(spell.mp_cost, 0, MAX_VITAL_CHANGE)]),
        Combat_CastRange=cast_range,
        Combat_CritChance=0,
        Combat_CritMultiplier=1.5,
        # Healing runs through a damage formula too. Only "true damage" ignores magic resistance.
        Combat_DamageType=_DAMAGE_TRUE if healing else _DAMAGE_MAGIC,
        Combat_Duration=max(0, spell.duration_ms, spell.stun_ms),
        Combat_Effect=_STUN if spell.stun_ms > 0 else 0,
        Combat_Friendly=1 if healing else 0,
        Combat_HitRadius=radius,
        Combat_HoTDoT=1 if spell.duration_ms > 0 and spell.interval_ms > 0 else 0,
        Combat_HotDotInterval=clamp(spell.interval_ms, 0, MAX_TICK_MS),
        OnHit=0,
        PercentageStatDiff=ZERO_STATS,
        Projectile=SQL_GUID_EMPTY,
        Combat_Scaling=scaling if any(vital_diff) else 0,
        Combat_ScalingStat=rules.spell_stat,
        StatDiff=ZERO_STATS,
        Combat_TargetType=target_type,
        Combat_TransformSprite="",
        Trap=0,
        VitalDiff=compact_json(vital_diff),
        Dash_IgnoreActiveResources=0,
        Dash_IgnoreInactiveResources=0,
        Dash_IgnoreMapBlocks=0,
        Dash_IgnoreZDimensionAttributes=0,
        # 0 = keep facing, 1-4 = up, down, left, right
        Warp_Dir=spell.warp_dir if 0 <= spell.warp_dir <= 4 else 0,
        Warp_MapId=warp_map,
        Warp_X=warp_x,
        Warp_Y=warp_y,
    )


# --- Items --------------------------------------------------------------------------------------


def write_items(session: BuildSession) -> None:
    project = session.project
    price_factor = _shared_buy_rate(project.shops.values())
    money = money_item(project)
    wanted = {i for shop in project.shops.values() for i in bought_by_barter(project, shop, money)}
    for idx, item in sorted(project.items.items()):
        _write_item(session, idx, item, price_factor, wanted_by_shop=idx in wanted)


def _shared_buy_rate(shops: Iterable[LegacyShop]) -> float:
    """What shops pay, as a share of the item price, if they all agree. Otherwise 1.

    An Intersect item's price is what shops pay for it, so one common rate fits in there.
    Different rates need a price list per shop (``write_shops``).
    """
    rates = {shop.buy_rate for shop in shops if shop.buys_items}
    return rates.pop() / 100 if len(rates) == 1 else 1.0


def _write_item(
    session: BuildSession, idx: int, item: LegacyItem, price_factor: float, *,
    wanted_by_shop: bool,
) -> None:
    manifest, rules = session.manifest, session.project.combat
    name = item.name or f"Item {idx}"
    is_weapon = item.kind == ItemKind.EQUIPMENT and item.equip_slot == EquipSlot.WEAPON

    item_type = _ITEM_NONE
    spell_id, event_id, quick_cast = SQL_GUID_EMPTY, SQL_GUID_EMPTY, 0
    consumable_type, consumable_value = 0, 0
    on_use: list[ev.Json] = []  # Runs after the item was used up
    requirements = [
        _Requirement(
            item.level_req, item.stat_reqs, item.class_any or (item.class_req,), item.access_req
        )
    ]

    if item.kind == ItemKind.EQUIPMENT:
        item_type = _ITEM_EQUIPMENT
    elif item.kind == ItemKind.CURRENCY:
        item_type = _ITEM_CURRENCY
    elif item.kind == ItemKind.SPELL:
        taught = session.project.spells.get(item.teach_spell)
        if taught is None:
            session.losses.add("Spell book", "Its spell does not exist.", name)
        else:
            item_type, spell_id = _ITEM_SPELL, sql_guid(session.spells[item.teach_spell])
            # The old engines check the spell's own requirements before teaching it
            requirements.append(
                _Requirement(
                    taught.level_req, taught.stat_reqs, (taught.class_req,), taught.access_req
                )
            )
    elif item.kind == ItemKind.CONSUMABLE:
        vitals = [
            (kind, value)
            for kind, value in enumerate((item.add_hp, item.add_mp, item.add_exp))
            if value
        ]
        if item.cast_spell in session.spells:
            item_type, quick_cast = _ITEM_SPELL, 1
            spell_id = sql_guid(session.spells[item.cast_spell])
        elif vitals:
            item_type = _ITEM_CONSUMABLE
            consumable_type, consumable_value = vitals.pop(0)
            consumable_value = clamp(consumable_value, -MAX_VITAL_CHANGE, MAX_VITAL_CHANGE)
        for kind, value in vitals:  # Intersect consumables do one thing. The rest is an event
            on_use.append((ev.restore_hp, ev.restore_mp, ev.give_experience)[kind](value))
        if item.add_sp:
            session.losses.add("Stamina item", "Intersect has no stamina.", name)
        elif item_type == _ITEM_NONE:
            session.losses.add("Potion without effect", "It has no amount set.", name)
    elif item.kind == ItemKind.SCRIPTED:
        item_type = _ITEM_EVENT
        event_id = sql_guid(placeholder_event(session, f"item:{idx}", f"Item: {name}"))
        session.losses.add(
            "Scripted item", "Fill in its event in the folder 'To rebuild'.",
            f"{name}: script {item.raw_data[0]}",
        )
    elif item.kind in (ItemKind.FURNITURE, ItemKind.OTHER):
        session.losses.add(
            "Item of a kind Intersect lacks", "It was kept as an item that does nothing.",
            f"{name} (type {item.raw_type})",
        )

    sound = manifest.resolve_sound(item.sound) if item.sound else ""
    if sound and item_type in (_ITEM_CONSUMABLE, _ITEM_SPELL):
        on_use.insert(0, ev.play_sound(sound))
    triggers: dict[str, str] = {}
    if on_use and item_type != _ITEM_NONE:
        use_id = session.guids.get("item_use", idx)
        lists = {json_guid(session.guids.get("event_list", f"item:{idx}")): on_use}
        session.add_event(use_id, f"Used: {name}", [ev.page(lists)], folder="Items")
        triggers["OnUse"] = json_guid(use_id)
    if sound and item_type == _ITEM_EQUIPMENT:  # UseItem and PlayerUnequipItem
        worn = session.guids.get("item_worn", idx)
        lists = {json_guid(session.guids.get("event_list", f"worn:{idx}")): [ev.play_sound(sound)]}
        session.add_event(worn, f"Put on or off: {name}", [ev.page(lists)], folder="Items")
        triggers |= {"OnEquip": json_guid(worn), "OnUnequip": json_guid(worn)}
    _note_lost(session, name, item.lost)

    stats, vitals_given = [0, 0, 0, 0, 0], [0, 0]
    if item_type == _ITEM_EQUIPMENT:
        stats = session.note_stats(rules.item_stats(item.stat_bonuses, item.defense))
        extra_health, extra_mana = rules.item_vitals(item.stat_bonuses)
        vitals_given = [item.add_hp + extra_health, item.add_mp + extra_mana]
    damage = scaling = attack_ms = 0
    if is_weapon:
        damage, scaling = clamp(item.damage, 0, MAX_DAMAGE), rules.weapon_scaling
        attack_ms = clamp(item.speed, 0, MAX_ATTACK_MS) or DEFAULT_ATTACK_MS

    price = round(max(0, item.price) * price_factor)
    if price > MAX_PRICE:
        session.warnings.append(
            f"The price of '{name}' ({price}) is above Intersect's limit. It is {MAX_PRICE} now."
        )
        price = MAX_PRICE
    conditions, message = _requirements(session, name, requirements)
    project = session.project
    hit_sound = item.sound if project.weapon_sound_on_hit else project.hit_sound
    animation = _animation(session, item.animation, hit_sound if is_weapon else "", name)
    paperdoll = manifest.paperdolls.get(item.paperdoll, "") if item.paperdoll > 0 else ""
    slot_name = EQUIP_SLOT_NAMES.get(item.equip_slot) if item_type == _ITEM_EQUIPMENT else None

    session.insert(
        "Items",
        Id=sql_guid(session.items[idx]),
        Name=name,
        Animation=SQL_GUID_EMPTY if is_weapon else animation,  # Shown when it is used
        AttackAnimation=animation if is_weapon else SQL_GUID_EMPTY,
        AttackSpeedModifier=_ATTACK_SPEED_STATIC if is_weapon else 0,
        AttackSpeedValue=attack_ms,
        BlockAbsorption=0,
        BlockAmount=0,
        BlockChance=0,
        CanBag=1,
        CanBank=1,
        Bound=0 if item.bound else 1,  # The column is named after its opposite: 1 = can be dropped
        CanGuildBank=1,
        CanSell=1 if wanted_by_shop or (price > 0 and item_type != _ITEM_CURRENCY) else 0,
        CanTrade=1,
        CannotUseMessage=message,
        Cooldown=0,
        CooldownGroup="",
        CritChance=0,
        CritMultiplier=1.5,
        Damage=damage,
        DamageType=_DAMAGE_PHYSICAL,
        Description=item.description or "",
        DespawnTime=0,
        DropChanceOnDeath=0,
        Effects="[]",
        EquipmentAnimation=SQL_GUID_EMPTY,
        EquipmentSlot=session.equip_slots.index(slot_name) if slot_name else -1,
        Event=event_id,
        EventTriggers=compact_json(triggers),
        FemalePaperdoll=paperdoll,
        Folder="",
        Icon=manifest.items.get(item.pic, "") if item.pic >= 0 else "",
        IgnoreCooldownReduction=0,
        IgnoreGlobalCooldown=0,
        ItemType=item_type,
        Color=WHITE,
        UsageRequirements=conditions,
        MalePaperdoll=paperdoll,
        MaxBankStack=1_000_000,
        MaxInventoryStack=1_000_000,
        PercentageStatsGiven=ZERO_STATS,
        PercentageVitalsGiven=ZERO_VITALS,
        Price=price,
        Projectile=SQL_GUID_EMPTY,
        QuickCast=quick_cast,
        Rarity=max(0, item.rarity),
        Scaling=scaling,
        ScalingStat=ATTACK,
        DestroySpell=1,  # ItemDescriptor.SingleUse
        SlotCount=0,
        Speed=0,  # Not read by the engine
        Spell=spell_id,
        Stackable=1 if (item.stackable or item_type == _ITEM_CURRENCY)
        and item_type != _ITEM_EQUIPMENT else 0,
        StatsGiven=compact_json(stats),
        TimeCreated=session.next_time(),
        Tool=item.tool - 1 if is_weapon and 0 < item.tool <= len(session.tool_types) else -1,
        TwoHanded=1 if item.two_handed else 0,
        VitalsGiven=compact_json(vitals_given),
        VitalsRegen=ZERO_VITALS,
        WeaponSpriteOverride=None,
        Consumable_Percentage=0,
        Consumable_Type=consumable_type,
        Consumable_Value=consumable_value,
    )


# --- Monsters and other NPCs --------------------------------------------------------------------


def can_be_attacked(npc: LegacyNpc) -> bool:
    """The old engines never let players hit these, nor anything without health."""
    return npc.behavior not in (FRIENDLY, SHOPKEEPER, SCRIPTED) and npc.max_hp > 0


def npc_sprite(session: BuildSession, npc: LegacyNpc) -> str:
    if npc.sprite < 0:
        return ""
    if npc.big_sprite and npc.sprite in session.manifest.big_sprites:
        return session.manifest.big_sprites[npc.sprite]
    return session.manifest.sprites.get(npc.sprite, "")


def becomes_event(session: BuildSession, npc: LegacyNpc) -> bool:
    """Peaceful NPCs with something to say. Only events can talk in Intersect."""
    return bool(
        npc.behavior in (FRIENDLY, SHOPKEEPER)
        and npc.attack_say.strip()
        and npc_sprite(session, npc)
    )


def write_npcs(session: BuildSession) -> None:
    rules, losses = session.project.combat, session.losses
    for idx, npc in sorted(session.project.npcs.items()):
        name = npc.name or f"NPC {idx}"
        if npc.behavior == GUARD:
            losses.add(
                "Guard", "Intersect has no player killers to chase. It only fights back.", name
            )
        if npc.attack_say.strip() and not becomes_event(session, npc):
            losses.add("Monster speech", "Intersect monsters cannot talk.", name)
        _note_lost(session, name, npc.lost)

        drops = [
            {
                "Chance": round(min(100.0, max(0.0, float(d.chance))), 4),
                "ItemId": json_guid(session.items[d.item_id]),
                "MinQuantity": max(1, round(d.quantity * (1 - d.spread))),
                "MaxQuantity": max(1, round(d.quantity * (1 + d.spread))),
            }
            for d in npc.drops
            if d.item_id in session.items and d.chance > 0
        ]
        damage, scaling = rules.monster_attack(npc.damage, npc.stats)
        if npc.max_hp > MAX_NPC_HEALTH:
            session.warnings.append(
                f"'{name}' has {npc.max_hp} health, above Intersect's limit of {MAX_NPC_HEALTH}."
            )
        attackable = can_be_attacked(npc)
        session.insert(
            "Npcs",
            Id=sql_guid(session.npcs[idx]),
            Name=name,
            Aggressive=1 if npc.behavior == AGGRESSIVE else 0,
            AttackAllies=0,
            AttackAnimation=_animation(
                session, npc.animation, npc.sound or session.project.hurt_sound, name
            ),
            AttackOnSightConditions="[]",
            AttackSpeedModifier=_ATTACK_SPEED_STATIC,
            AttackSpeedValue=DEFAULT_ATTACK_MS,
            Spells=compact_json(
                [json_guid(session.spells[s]) for s in npc.spells if s in session.spells]
            ),
            CritChance=0,
            CritMultiplier=1.5,
            Damage=clamp(damage, 0, MAX_DAMAGE),
            DamageType=_DAMAGE_PHYSICAL,
            Experience=max(0, npc.exp),
            FleeHealthPercentage=0,
            FocusHighestDamageDealer=1,
            Folder="",
            Immunities="[]",
            IndividualizedLoot=0,
            AggroList="[]",
            Color=WHITE,
            Drops=compact_json(drops),
            MaxVital=compact_json(
                [clamp(npc.max_hp, 1, MAX_NPC_HEALTH), clamp(npc.max_mp, 0, MAX_NPC_HEALTH)]
            ),
            Stats=compact_json(
                session.note_stats([max(0, s) for s in rules.monster_stats(npc.stats)])
            ),
            Level=max(1, npc.level),
            Movement=2 if npc.behavior == SHOPKEEPER else 0,  # 0 = wander, 2 = stand still
            NpcVsNpcEnabled=0,
            OnDeathEvent=SQL_GUID_EMPTY,
            OnDeathPartyEvent=SQL_GUID_EMPTY,
            PlayerCanAttackConditions="[]" if attackable else ev.condition_lists([ev.never()]),
            PlayerFriendConditions="[]",
            VitalRegen=compact_json([clamp(npc.hp_regen_percent, 0, 100), 0]),
            ResetRadius=0,
            Scaling=scaling,
            ScalingStat=ATTACK,
            SightRange=clamp(npc.range, 0, MAX_RANGE),
            SpawnDuration=max(0, npc.spawn_secs) * 1000,
            SpellFrequency=2,
            Sprite=npc_sprite(session, npc),
            Swarm=0,
            Tenacity=0.0,
            TimeCreated=session.next_time(),
        )


# --- Shops --------------------------------------------------------------------------------------


def money_item(project: LegacyProject) -> int:
    """The item most things are paid with, or the first currency if there are no shops."""
    prices = Counter(
        trade.cost_item_id
        for shop in project.shops.values()
        for trade in shop.trades
        if trade.cost_item_id in project.items
        and project.items[trade.cost_item_id].kind == ItemKind.CURRENCY
    )
    if prices:
        return min(prices, key=lambda i: (-prices[i], i))
    return next(
        (i for i, item in sorted(project.items.items()) if item.kind == ItemKind.CURRENCY), 0
    )


def bought_by_barter(project: LegacyProject, shop: LegacyShop, money: int) -> dict[int, int]:
    """What the shop pays for items, from rows like "give 1 Sword, get 28 Gold".

    Mirage shops are lists of swaps. A row that hands out money is the shop buying something.
    """
    paid: dict[int, int] = {}
    for trade in shop.trades:
        if trade.item_id != money or trade.cost_item_id in (0, money):
            continue
        if trade.cost_item_id in project.items:
            paid.setdefault(trade.cost_item_id, trade.item_quantity // max(1, trade.cost_amount))
    return paid


def write_shops(session: BuildSession) -> None:
    project = session.project
    money = money_item(project)
    shared_rate = _shared_buy_rate(project.shops.values()) != 1.0
    for idx, shop in sorted(project.shops.items()):
        name = shop.name or f"Shop {idx}"
        currency = shop.currency_item_id if shop.currency_item_id in session.items else money

        def swap(item: int, cost_item: int, cost: int) -> ev.Json:
            return {
                "CostItemId": json_guid(session.items[cost_item]),
                "CostItemQuantity": cost,
                "ItemId": json_guid(session.items[item]),
            }

        barter = bought_by_barter(project, shop, money)
        selling, buying = [], []
        for item_id, paid in barter.items():
            if paid > 0:
                buying.append(swap(item_id, money, paid))
            else:
                session.losses.add(
                    "Shop that buys by the dozen", "Intersect shops buy single items.",
                    f"{name}: {project.items[item_id].name}",
                )
        for trade in shop.trades:
            cost_item = trade.cost_item_id if trade.cost_item_id in session.items else currency
            if trade.item_id not in session.items:
                continue
            if trade.item_id == money and cost_item != money:
                continue  # A purchase, handled above
            if cost_item not in session.items:
                session.losses.add("Shop offer", "The game has no currency to pay with.", name)
                continue
            cost = max(0, trade.cost_amount)
            if trade.item_quantity > 1:
                # Intersect sells single items. Round up, so that nobody can profit from it.
                cost = -(-cost // trade.item_quantity)
                session.losses.add(
                    "Bundle in a shop", "Intersect sells single items. The price is per piece.",
                    f"{name}: {trade.item_quantity} x {project.items[trade.item_id].name}",
                )
            selling.append(swap(trade.item_id, cost_item, cost))
        if shop.buys_items and not shared_rate and shop.buy_rate != 100:
            for item_id, item in sorted(project.items.items()):
                paid = round(item.price * shop.buy_rate / 100)
                if paid > 0 and item.kind != ItemKind.CURRENCY and currency in session.items:
                    buying.append(swap(item_id, currency, paid))
        if shop.fixes_items:
            session.losses.add("Repair shop", "Intersect items do not wear out.", name)
        if shop.leave_say.strip():
            session.losses.add(
                "Goodbye line of a shop", "Intersect has no event for leaving.", name
            )
        session.insert(
            "Shops",
            Id=sql_guid(session.shops[idx]),
            Name=name,
            BuySound=None,
            # 0 = buys everything except the list, 1 = buys only the list
            BuyingWhitelist=1 if buying or not shop.buys_items else 0,
            DefaultCurrency=sql_guid(session.items.get(currency)),
            Folder="",
            BuyingItems=compact_json(buying),
            SellingItems=compact_json(selling),
            SellSound=None,
            TimeCreated=session.next_time(),
        )


def open_shop_commands(session: BuildSession, shop_id: int) -> list[ev.Json]:
    """What visiting a shop does: the shopkeeper's greeting, then the shop itself."""
    shop = session.project.shops[shop_id]
    greeting = shop.join_say.strip()
    commands = [ev.chat(f"{shop.name}: {greeting}")] if greeting else []
    return [*commands, ev.open_shop(session.shops[shop_id])]


# --- Resources ----------------------------------------------------------------------------------


def write_resources(session: BuildSession) -> None:
    for idx, res in sorted(session.project.resources.items()):
        name = res.name or f"Resource {idx}"
        images = session.manifest.resources
        states = {}
        for state, image, below, low, high in (
            ("Exhausted", res.exhausted_image, True, 0, 0),
            ("Initial", res.alive_image, False, 1, 100),
        ):
            state_id = json_guid(session.guids.get(f"resource_state_{state.lower()}", idx))
            states[state_id] = {
                "Id": state_id,
                "Name": state,
                "TextureName": images.get(image, "") if image > 0 else "",
                "TextureType": 0,  # A file from the resources folder
                "RenderBelowEntities": below,
                "AnimationId": JSON_GUID_EMPTY,
                "MinimumHealth": low,
                "MaximumHealth": high,
                "X": 0,
                "Y": 0,
                "Width": 0,
                "Height": 0,
            }
        drops = []
        if res.item_reward in session.items:
            least = max(1, res.reward_min)
            drops.append(
                {
                    "Chance": 100.0,
                    "ItemId": json_guid(session.items[res.item_reward]),
                    "MinQuantity": least,
                    "MaxQuantity": max(least, res.reward_max),
                }
            )
        tool = res.tool_required - 1
        if tool >= len(session.tool_types):
            session.losses.add("Tool", "The engine has no tool with that number.", name)
            tool = -1
        event_id = SQL_GUID_EMPTY
        if res.success_message.strip(" ."):
            harvested = session.guids.get("resource_event", idx)
            say = [ev.chat(res.success_message.strip(), "Green")]
            lists = {json_guid(session.guids.get("event_list", f"resource:{idx}")): say}
            session.add_event(harvested, f"Harvested: {name}", [ev.page(lists)], folder="Resources")
            event_id = sql_guid(harvested)
        if res.empty_message.strip(" ."):
            session.losses.add(
                "Message of a resource that is used up",
                "In Intersect, players cannot hit it until it is back.",
                f"{name}: {res.empty_message.strip()}",
            )
        _note_lost(session, name, res.lost)
        health = clamp(res.health, 1, MAX_NPC_HEALTH)
        session.insert(
            "Resources",
            Id=sql_guid(session.resources[idx]),
            Name=name,
            CannotHarvestMessage="",
            DeathAnimation=_animation(session, res.animation, res.sound, name),
            Event=event_id,
            Folder="",
            Drops=compact_json(drops),
            HarvestingRequirements="[]",
            States=compact_json(states),
            MaxHp=health,
            MinHp=health,
            SpawnDuration=max(0, res.respawn_ms),
            TimeCreated=session.next_time(),
            Tool=max(-1, tool),
            UseExplicitMaxHealthForResourceStates=0,
            VitalRegen=0,
            # Players cannot step on a resource tile, standing or cut down (PlayerMove). The
            # editor's "Walkthrough" box is never read.
            WalkableAfter=0,
            WalkableBefore=0,
        )


# --- Classes ------------------------------------------------------------------------------------


def write_classes(session: BuildSession, classes: dict[int, LegacyClass]) -> None:
    rules, manifest = session.project.combat, session.manifest
    first_sprite = next(iter(manifest.sprites.values()), "")
    for idx, cls in sorted(classes.items()):
        sprites = [
            {"Face": "", "Gender": gender, "Sprite": manifest.sprites[sprite]}
            for gender, group in enumerate((cls.male_sprites, cls.female_sprites))
            for sprite in group
            if manifest.sprites.get(sprite)
        ]
        if not sprites and first_sprite:
            sprites = [{"Face": "", "Gender": g, "Sprite": first_sprite} for g in (0, 1)]

        stats = session.note_stats([max(0, s) for s in rules.class_stats(cls.stats)])
        spawn_map, spawn_x, spawn_y = session.layout.locate(
            cls.spawn_map, cls.spawn_x, cls.spawn_y
        )
        if cls.description.strip():
            session.losses.add(
                "Class description", "Intersect shows no text when players choose a class.",
                cls.name,
            )
        damage, scaling = rules.bare_hands
        first_level = cls.experience_to_next.get(1, 100)
        session.insert(
            "Classes",
            Id=sql_guid(session.classes[idx]),
            Name=cls.name or f"Class {idx}",
            AttackAnimation=_animation(session, 0, session.project.hit_sound),
            AttackSpeedModifier=_ATTACK_SPEED_STATIC,
            AttackSpeedValue=DEFAULT_ATTACK_MS,
            AttackSpriteOverride=None,
            BaseExp=clamp(first_level, 1, 100_000),
            BasePoints=0,
            CritChance=0,
            CritMultiplier=1.5,
            Damage=damage,
            DamageType=_DAMAGE_PHYSICAL,
            ExpIncrease=50,
            ExperienceOverrides=compact_json(
                {str(level): xp for level, xp in sorted(cls.experience_to_next.items())}
            ),
            Folder="",
            IncreasePercentage=0,
            BaseStats=compact_json(stats),
            BaseVitals=compact_json(
                [clamp(cls.base_hp, 1, MAX_CLASS_HEALTH), clamp(cls.base_mp, 0, MAX_CLASS_HEALTH)]
            ),
            Items=compact_json(
                [
                    {"Id": json_guid(session.items[item]), "Quantity": max(1, quantity)}
                    for item, quantity in cls.start_items
                    if item in session.items
                ]
            ),
            Spells=compact_json(
                [
                    {"Id": json_guid(session.spells[spell]), "Level": 1}
                    for spell in cls.start_spells
                    if spell in session.spells
                ]
            ),
            Sprites=compact_json(sprites),
            Locked=1 if cls.locked else 0,
            PointIncrease=clamp(cls.points_per_level, 0, 255),
            VitalRegen=compact_json(
                [clamp(cls.hp_regen_percent, 0, 100), clamp(cls.mp_regen_percent, 0, 100)]
            ),
            Scaling=scaling,
            ScalingStat=ATTACK,
            SpawnDir=cls.spawn_dir if 0 <= cls.spawn_dir <= 3 else 1,
            SpawnMap=sql_guid(spawn_map),
            SpawnX=spawn_x,
            SpawnY=spawn_y,
            StatIncreases=ZERO_STATS,
            TimeCreated=session.next_time(),
            VitalIncreases=compact_json(
                [
                    clamp(cls.hp_per_level, 0, MAX_CLASS_GROWTH),
                    clamp(cls.mp_per_level, 0, MAX_CLASS_GROWTH),
                ]
            ),
        )


# --- Variables ----------------------------------------------------------------------------------


def write_variables(session: BuildSession) -> None:
    """The switches, variables and door states that events ended up using. Written last."""
    context = session.events
    for number, name in sorted(context.used_switches.items()):
        session.insert(
            "PlayerVariables",
            Id=sql_guid(context.switch(number)),
            Name=name,
            DataType=ev.DATA_BOOLEAN,
            Folder="",
            TextId=f"switch{number}",
            TimeCreated=session.next_time(),
        )
    for number, name in sorted(context.used_variables.items()):
        session.insert(
            "PlayerVariables",
            Id=sql_guid(context.variable(number)),
            Name=name,
            DataType=ev.DATA_INTEGER,
            Folder="",
            TextId=ev.variable_text_id(number),
            TimeCreated=session.next_time(),
        )
    for key, (name, data_type) in sorted(context.used_own.items()):
        session.insert(
            "PlayerVariables",
            Id=sql_guid(session.guids.get("player_variable", key)),
            Name=name,
            DataType=data_type,
            Folder="",
            TextId=key,
            TimeCreated=session.next_time(),
        )
    for (legacy_map, x, y), name in sorted(context.used_doors.items()):
        session.insert(
            "ServerVariables",
            Id=sql_guid(context.door(legacy_map, x, y)),
            Name=name,
            DataType=ev.DATA_BOOLEAN,
            Folder="",
            Value=compact_json({"Type": 1, "Value": False}),
            TextId=f"door{legacy_map}_{x}_{y}",
            TimeCreated=session.next_time(),
        )


def note_dead_stats(session: BuildSession) -> None:
    """Say it once if points in some stat stop paying off after the conversion."""
    rules = session.project.combat
    if not rules.health_per_point and not rules.mana_per_point:
        return
    raised = {s: "health" for s in rules.health_per_point}
    raised |= {s: "mana" for s in rules.mana_per_point}
    for stat, what in raised.items():
        slot = rules.stat_slot(stat)
        label = ("Attack", "Ability Power", "Defense", "Magic Resist", "Speed")[slot or 0]
        extra = " Speed also sets the walking pace." if slot == SPEED else ""
        session.losses.add(
            "Stat that raises a maximum",
            "In Intersect only class, level and items raise health and mana.",
            f"{stat.title()} (now {label}) gave maximum {what}.{extra}",
        )
