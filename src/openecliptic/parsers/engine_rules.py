"""Game rules the old servers keep in code instead of in data files.

A Mirage NPC has no HP field: the server multiplies its STR by its DEF. Eclipse Origins
hard-codes the start position and the level curve. Reading only the data files therefore
gives a project whose monsters, levels and start position are guesses.

``apply_engine_rules`` fills those values in from each engine's own formulas. Every formula
below names the VB6 routine it comes from. Engines that ship without source (PlayerWorlds,
Midgard) use the rules of the engine they were built on, and say so in the report.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from .. import combat
from ..ir import (
    BIG_SPELL_PICTURES,
    EngineVariant,
    ItemKind,
    LegacyAnimation,
    LegacyClass,
    LegacyProject,
    LegacySpell,
    TileAttrType,
)
from .ini_utils import find_child_ci, ini_int, ini_str, read_ini_file

# Intersect heals a percentage of the maximum every Options.Combat.RegenTime (3 s by default).
INTERSECT_REGEN_TICK_MS = 3000

MIRAGE_VARIANTS = frozenset(
    {
        EngineVariant.MS303,
        EngineVariant.PLAYERWORLDS_142,
        EngineVariant.MIDGARD_CLASSIC,
        EngineVariant.KONFUZE_CLASSIC,
    }
)
STATS_INI_VARIANTS = frozenset(
    {
        EngineVariant.KONFUZE_DEBUGGED,
        EngineVariant.ELYSIUM_DIAMOND,
        EngineVariant.TOTAL_ECLIPSE_10,
        EngineVariant.ECLIPSE_EVOLUTION_10,
        EngineVariant.ECLIPSE_EVOLUTION_24,
        EngineVariant.ECLIPSE_EVOLUTION_27,
        EngineVariant.ECLIPSE_EVOLUTION_28,
        EngineVariant.ECLIPSE_STABLE,
        EngineVariant.EIGHT_DESTINIES,
    }
)
# Whose server sends players who die to the map's boot point. The older ones only know START_MAP
BOOT_AFTER_DEATH_VARIANTS = frozenset(
    {
        EngineVariant.ECLIPSE_EVOLUTION_27,
        EngineVariant.ECLIPSE_EVOLUTION_28,
        EngineVariant.ECLIPSE_STABLE,
    }
)
CRYSTALSHIRE_VARIANTS = frozenset(
    {EngineVariant.CRYSTALSHIRE_DE, EngineVariant.CRYSTALSHIRE_UPDATED}
)
ORIGINS_4_VARIANTS = frozenset(
    {
        EngineVariant.ECLIPSE_ORIGINS_422,
        EngineVariant.ECLIPSE_ORIGINS_432,
        EngineVariant.ECLIPSE_ORIGINS_434,
    }
)

WHOLE_MAP = 20  # More tiles than a screen shows, and the most Intersect's editor allows

# Map items respawn on a timer once the map is empty.
MIRAGE_ITEM_RESPAWN_MS = 120_000   # ms303 modGeneral.bas CheckSpawnMapItems: 120 seconds
ORIGINS_ITEM_RESPAWN_MS = 300_000  # EO modServerLoop.bas: LastUpdateMapSpawnItems + 300000


def regen_percent(amount: float, interval_ms: int, maximum: int) -> int:
    """Convert "``amount`` points every ``interval_ms``" to Intersect's percent per tick."""
    if amount <= 0 or interval_ms <= 0 or maximum <= 0:
        return 0
    per_tick = amount * INTERSECT_REGEN_TICK_MS / interval_ms
    return max(1, min(100, round(100 * per_tick / maximum)))


def points_from_speed(speed: int) -> int:
    """Mirage/Eclipse ``CheckPlayerLevelUp``: ``Int(SPEED / 10)``, at least 1, at most 3."""
    return max(1, min(3, speed // 10))


def apply_engine_rules(project: LegacyProject) -> None:
    """Fill in values that the legacy server computes in code. Safe to call once per parse."""
    variant = project.profile.variant
    if variant in MIRAGE_VARIANTS:
        _apply_mirage(project)
    elif variant in STATS_INI_VARIANTS:
        _apply_stats_ini_engines(project)
    elif variant != EngineVariant.UNKNOWN:
        _apply_origins(project)
    _place_unset_spawns(project)
    _single_out_unstackable(project)


# --- Mirage Source 3 (ms303, PlayerWorlds, Midgard, Konfuze Classic) ----------------------------


def _apply_mirage(project: LegacyProject) -> None:
    project.item_respawn_ms = MIRAGE_ITEM_RESPAWN_MS
    project.combat = combat.MIRAGE
    project.regen_in_combat = True
    project.boot_after_logout = True  # modGameLogic.bas LeftGame
    if project.profile.variant == EngineVariant.PLAYERWORLDS_142:
        _note_script(project, _script_routines(project.scripts, "main.as", "commands.as"))

    for cls in project.classes.values():
        strength, defense, speed, magic = _mirage_stats(cls)
        # modTypes.bas GetPlayerMaxHP / GetPlayerMaxMP:
        #   (Level + Int(STR / 2) + Class.STR) * 2, and the same with MAGI
        cls.base_hp = (1 + strength // 2 + strength) * 2
        cls.base_mp = (1 + magic // 2 + magic) * 2
        cls.hp_per_level = cls.mp_per_level = 2
        # modGameLogic.bas GetPlayerHPRegen: Int(DEF / 2), at least 2, every 10 seconds
        cls.hp_regen_percent = regen_percent(max(2, defense // 2), 10_000, cls.base_hp)
        cls.mp_regen_percent = regen_percent(max(2, magic // 2), 10_000, cls.base_mp)
        cls.points_per_level = points_from_speed(speed)
        # modTypes.bas GetPlayerNextLevel: (Level + 1) * (all stats + unspent points) * 25.
        # Every point a level grants stays in that sum, spent or not.
        total = strength + defense + speed + magic
        cls.experience_to_next = {
            level: (level + 1) * (total + cls.points_per_level * (level - 1)) * 25
            for level in range(1, project.max_level)
        }
        if cls.spawn_map <= 0:
            # modDatabase.bas: START_MAP = 1, START_X = MAX_MAPX / 2, START_Y = MAX_MAPY / 2
            cls.spawn_map, cls.spawn_x, cls.spawn_y = 1, 8, 6

    for npc in project.npcs.values():
        strength = npc.stats.get("strength", 0)
        defense = npc.stats.get("defense", 0)
        # modGameLogic.bas GetNpcMaxHP: STR * DEF. AttackNpc: Exp = STR * DEF * 2.
        # Zero is a real result: a Mirage NPC with no HP cannot be hit at all.
        if npc.max_hp <= 0:
            npc.max_hp = strength * defense
        if npc.exp <= 0:
            npc.exp = strength * defense * 2
        npc.max_mp = npc.stats.get("magic", 0) * 2
        # GetNpcHPRegen: Int(DEF / 3), at least 1, every 10 seconds
        npc.hp_regen_percent = regen_percent(max(1, defense // 3), 10_000, npc.max_hp)

    for spell in project.spells.values():
        # modGameLogic.bas GetSpellReqLevel: Data1 - Int(ClassMAGI / 4), and
        # CastSpell: cost = that level + Data1 + Data2 + Data3. Spells open to every class have
        # no single answer, so they use the strictest one (a class without magic).
        owner = project.classes.get(spell.class_req)
        class_magic = owner.stats.get("magic", 0) if owner else 0
        required = max(0, spell.raw_data[0] - class_magic // 4)
        if spell.level_req <= 0:
            spell.level_req = required
        if spell.mp_cost <= 0:
            spell.mp_cost = max(0, required + sum(spell.raw_data))
        spell.cooldown_ms = spell.cooldown_ms or 1000  # Shares the 1-second AttackTimer
        spell.range = spell.range or WHOLE_MAP  # A target anywhere on the map will do

    if project.profile.variant in (EngineVariant.PLAYERWORLDS_142, EngineVariant.MIDGARD_CLASSIC):
        project.warnings.append(
            "This engine ships without source code. Health, damage, experience and level "
            "requirements use the rules of Mirage Source 3.0.3, which it was built on."
        )


def _mirage_stats(cls: LegacyClass) -> tuple[int, int, int, int]:
    s = cls.stats
    return s.get("strength", 0), s.get("defense", 0), s.get("speed", 0), s.get("magic", 0)


# --- Elysium, Eclipse Evolution, Eclipse Stable, Eight Destinies --------------------------------


_EFFECT_PICTURES = 12  # Pictures in a row of Spells.bmp


def add_spell_effect(
    project: LegacyProject, spell: LegacySpell, row: int, frame_ms: int, repeats: int, *,
    big: bool = False,
) -> None:
    """What a spell shows on its target: a row of Spells.bmp (client, modDirectX.bas BltSpell)."""
    if repeats <= 0:
        return  # The client draws nothing then
    # "Lock fps": the client draws every 31 or 35 ms. The next picture comes with the first
    # drawing after ``frame_ms``
    variant = project.profile.variant
    clock = 31 if variant in BOOT_AFTER_DEATH_VARIANTS else 35
    number = max(project.animations, default=0) + 1
    project.animations[number] = LegacyAnimation(
        number,
        spell.name,
        lower_sprite=-1,
        upper_sprite=row + (BIG_SPELL_PICTURES if big else 0),
        upper_frames=_EFFECT_PICTURES,
        upper_loop_count=repeats,
        upper_frame_ms=clock * (max(0, frame_ms) // clock + 1),
    )
    spell.spell_anim = number


def _apply_stats_ini_engines(project: LegacyProject) -> None:
    srv = project.profile.server_dir or project.profile.root_dir
    variant = project.profile.variant
    is_eight_destinies = variant == EngineVariant.EIGHT_DESTINIES
    project.item_respawn_ms = MIRAGE_ITEM_RESPAWN_MS
    project.regen_in_combat = True
    project.combat = {
        EngineVariant.EIGHT_DESTINIES: combat.EIGHT_DESTINIES,
        EngineVariant.ELYSIUM_DIAMOND: combat.ELYSIUM,
    }.get(variant, combat.MIRAGE)

    # The "sound" packets of the server, and the files the client plays for them
    is_elysium = variant == EngineVariant.ELYSIUM_DIAMOND
    project.hit_sound = "attack1.wav" if is_elysium else "sword.wav"
    project.door_sound = "key.wav" if is_elysium else "door.wav"
    project.hurt_sound, project.key_sound, project.warp_sound = "pain.wav", "key.wav", "warp.wav"

    data_ini = _read_child_ini(srv, "Data.ini")
    stats_ini = _read_child_ini(srv, "Stats.ini")
    project.max_level = max(1, ini_int(data_ini, "MAX", "MAX_LEVEL", 100))

    # modDatabase.bas / modTypes.bas GetPlayerMaxHP: level and each stat times its Stats.ini rate
    def rates(section: str, defaults: tuple[int, int, int, int, int]) -> tuple[int, ...]:
        keys = ("AddPerLevel", "AddPerStr", "AddPerDef", "AddPerMagi", "AddPerSpeed")
        return tuple(ini_int(stats_ini, section, k, d) for k, d in zip(keys, defaults, strict=True))

    hp_rates = rates("HP", (10, 10, 0, 0, 0))
    mp_rates = rates("MP", (10, 0, 0, 10, 0))

    experience = _read_experience_ini(srv, project.max_level)
    if not experience:
        project.warnings.append(
            "No Experience.ini found: levels use Intersect's own experience curve."
        )

    # With scripting on, routines in the game's script replace parts of the server's own code
    script: dict[str, _Routine] = {}
    if ini_int(data_ini, "CONFIG", "Scripting", 0) == 1:
        main_file = "main.ess" if variant == EngineVariant.ECLIPSE_STABLE else "main.txt"
        script = _script_routines(project.scripts, main_file)
        _note_script(project, script)
    scripted_points = _scripted_points_per_level(script)

    def boot_point_used(routine: str, by_the_server: bool) -> bool:
        if not script:
            return by_the_server
        return routine in script and "bootmap" in script[routine].code.lower()

    project.boot_after_logout = boot_point_used("leftgame", True)
    project.boot_after_death = boot_point_used("ondeath", variant in BOOT_AFTER_DEATH_VARIANTS)

    regen_on = ini_int(data_ini, "CONFIG", "HPRegen", 1) == 1
    mana_regen_on = ini_int(data_ini, "CONFIG", "MPRegen", 1) == 1
    # Elysium heals every 10 s, Eclipse every HPTimer ms, Eight Destinies every second
    default_timer = 1000 if is_eight_destinies else 10_000
    hp_timer = ini_int(data_ini, "CONFIG", "HPTimer", default_timer) or default_timer
    mp_timer = ini_int(data_ini, "CONFIG", "MPTimer", default_timer) or default_timer
    divisor = 10 if is_eight_destinies else 2

    for cls in project.classes.values():
        strength, defense, speed, magic = _mirage_stats(cls)
        ordered = (1, strength, defense, magic, speed)
        cls.base_hp = max(1, sum(a * b for a, b in zip(hp_rates, ordered, strict=True)))
        cls.base_mp = max(0, sum(a * b for a, b in zip(mp_rates, ordered, strict=True)))
        cls.hp_per_level, cls.mp_per_level = max(0, hp_rates[0]), max(0, mp_rates[0])
        if regen_on:
            cls.hp_regen_percent = regen_percent(max(2, defense // divisor), hp_timer, cls.base_hp)
        if mana_regen_on:
            cls.mp_regen_percent = regen_percent(max(2, magic // divisor), mp_timer, cls.base_mp)
        cls.points_per_level = scripted_points or points_from_speed(speed)
        cls.experience_to_next = dict(experience)

    npc_regen_on = ini_int(data_ini, "CONFIG", "NPCRegen", 1) == 1
    for npc in project.npcs.values():
        defense = npc.stats.get("defense", 0)
        npc.max_mp = npc.stats.get("magic", 0) * 2
        if npc_regen_on:
            amount = max(2, defense // 5) if is_eight_destinies else max(1, defense // 3)
            timer = 5000 if is_eight_destinies else 10_000
            npc.hp_regen_percent = regen_percent(amount, timer, npc.max_hp)

    for spell in project.spells.values():
        spell.cooldown_ms = spell.cooldown_ms or 1000


def _read_child_ini(folder, name: str) -> dict[str, dict[str, str]]:
    path = find_child_ci(folder, name)
    return read_ini_file(path) if path is not None and path.is_file() else {}


def _read_experience_ini(srv, max_level: int) -> dict[int, int]:
    """``GetPlayerNextLevel = Experience(Level)``, loaded from ``[EXPERIENCE] ExpN``."""
    table = _read_child_ini(srv, "Experience.ini")
    out: dict[int, int] = {}
    for level in range(1, max_level):
        value = ini_int(table, "EXPERIENCE", f"Exp{level}", 0)
        if value > 0:
            out[level] = value
    return out


@dataclass(frozen=True)
class _Routine:
    name: str
    code: str


_INCLUDE_RE = re.compile(r"^\s*#include\s*<([^>]+)>", re.IGNORECASE | re.MULTILINE)
_ROUTINE_RE = re.compile(
    r"^[ \t]*(?:Sub|Function)[ \t]+(\w+)(.*?)^[ \t]*End[ \t]+(?:Sub|Function)\b",
    re.IGNORECASE | re.MULTILINE | re.DOTALL,
)


def _script_routines(files: dict[str, str], *entries: str) -> dict[str, _Routine]:
    """The routines that the server can run: those of its main script and the files it includes."""
    texts = {name.replace("/", "\\").lower(): text for name, text in files.items()}
    routines: dict[str, _Routine] = {}
    todo = list(entries)
    for file in todo:  # Grows while it runs
        text = texts.pop(file, "")
        for name, code in _ROUTINE_RE.findall(text):
            routines.setdefault(name.lower(), _Routine(name, code))
        todo += [included.strip().lower() for included in _INCLUDE_RE.findall(text)]
    return routines


def _note_script(project: LegacyProject, routines: dict[str, _Routine]) -> None:
    for routine in routines.values():
        project.losses.add(
            "Routine of the server script",
            "The game's own rules, chat commands and timers. Rebuild what it needs as events.",
            routine.name,
        )


_POINTS_RE = re.compile(
    r"SetPlayerPOINTS\s*\(\s*index\s*,\s*GetPlayerPOINTS\s*\(\s*index\s*\)\s*\+\s*(\d+)\s*\)",
    re.IGNORECASE,
)


def _scripted_points_per_level(script: dict[str, _Routine]) -> int:
    """Points per level if the script's ``PlayerLevelUp`` gives a fixed number, otherwise 0."""
    routine = script.get("playerlevelup")
    points = _POINTS_RE.search(routine.code) if routine else None
    return int(points.group(1)) if points else 0


# --- Eclipse Origins, Crystalshire, Skywyre, Final Frontier, Eclipse Worlds ---------------------


@dataclass(frozen=True)
class _VitalRule:
    """``((Level / 2) + (Stat / 2)) * factor + base`` from ``GetPlayerMaxVital``."""

    factor: float
    base: float

    def at_level_one(self, stat: int) -> int:
        return round((0.5 + stat / 2) * self.factor + self.base)

    @property
    def per_level(self) -> int:
        return max(1, round(self.factor / 2))


_ORIGINS_HP = {2: _VitalRule(5, 65), 0: _VitalRule(15, 150)}  # class 2 = Mage, 0 = everyone else
_ORIGINS_MP = {2: _VitalRule(30, 85), 0: _VitalRule(5, 25)}
_CRYSTALSHIRE_HP = {**_ORIGINS_HP, 3: _VitalRule(5, 65)}
_CRYSTALSHIRE_MP = {**_ORIGINS_MP, 3: _VitalRule(30, 85)}
_SKYWYRE_HP = {
    1: _VitalRule(15, 100), 2: _VitalRule(7, 88), 3: _VitalRule(10, 92), 0: _VitalRule(15, 150),
}
_SKYWYRE_MP = {
    1: _VitalRule(5, 37), 2: _VitalRule(10, 100), 3: _VitalRule(6, 40), 0: _VitalRule(5, 25),
}

# modConstants.bas START_MAP / START_X / START_Y
_ORIGINS_START: dict[EngineVariant, tuple[int, int, int]] = {
    EngineVariant.ECLIPSE_ORIGINS_20: (1, 5, 5),
    EngineVariant.ECLIPSE_ORIGINS_23: (1, 12, 3),
    EngineVariant.ECLIPSE_ORIGINS_30: (1, 12, 3),
    EngineVariant.FINAL_FRONTIER: (1, 12, 3),
    EngineVariant.SKYWYRE_3: (1, 12, 7),
    EngineVariant.CRYSTALSHIRE_DE: (1, 30, 10),
    EngineVariant.CRYSTALSHIRE_UPDATED: (1, 30, 10),
}
# modConstants.bas MAX_LEVELS
_ORIGINS_MAX_LEVEL: dict[EngineVariant, int] = {
    EngineVariant.CRYSTALSHIRE_DE: 15,
    EngineVariant.CRYSTALSHIRE_UPDATED: 20,
}


def origins_experience(level: int, variant: EngineVariant) -> int:
    """``GetPlayerNextLevel`` for the Eclipse Origins line."""
    if variant in CRYSTALSHIRE_VARIANTS:
        return 100 + level * level * 20
    n = level + 1
    if variant in (EngineVariant.ECLIPSE_ORIGINS_432, EngineVariant.ECLIPSE_ORIGINS_434):
        return round((50 / 3) * n**3)
    return round((50 / 3) * (n**3 - 6 * n**2 + 17 * n - 12))


def _apply_origins(project: LegacyProject) -> None:
    variant = project.profile.variant
    srv = project.profile.server_dir or project.profile.root_dir
    data_dir = find_child_ci(srv, "data") or srv
    project.item_respawn_ms = ORIGINS_ITEM_RESPAWN_MS
    project.boot_after_death = True  # modPlayer.bas OnDeath

    options: dict[str, dict[str, str]] = {}
    for folder in (data_dir, srv):
        options.update(_read_child_ini(folder, "options.ini"))
    client = project.profile.client_dir
    client_data = find_child_ci(client, "data files") if client else None
    config = _read_child_ini(client_data, "config.ini") if client_data else {}
    project.menu_music = ini_str(config, "Options", "MenuMusic") or ini_str(
        options, "GameOptions", "MainMenuMusic"
    )
    # Eclipse Origins 4: [GameOptions] NewCombat (on unless switched off) and MaxLevel
    is_v4 = variant in ORIGINS_4_VARIANTS
    project.weapon_sound_on_hit = is_v4 or variant == EngineVariant.SKYWYRE_3
    new_combat = is_v4 and ini_int(options, "GameOptions", "NewCombat", 1) == 1
    project.max_level = _ORIGINS_MAX_LEVEL.get(variant, 100)
    if is_v4:
        project.max_level = max(1, ini_int(options, "GameOptions", "MaxLevel", 100) or 100)

    start = _ORIGINS_START.get(variant)
    spawn_ini = _read_child_ini(data_dir, "spawn.ini")
    if ini_int(spawn_ini, "Spawn", "Map", 0) > 0:
        spawn = spawn_ini, "Spawn"
        start = ini_int(*spawn, "Map", 0), ini_int(*spawn, "X", 0), ini_int(*spawn, "Y", 0)

    project.combat = combat.ORIGINS
    hp_rules, mp_rules = _ORIGINS_HP, _ORIGINS_MP
    if variant in CRYSTALSHIRE_VARIANTS:
        project.combat = combat.CRYSTALSHIRE
        hp_rules, mp_rules = _CRYSTALSHIRE_HP, _CRYSTALSHIRE_MP
    elif variant == EngineVariant.SKYWYRE_3:
        project.combat = combat.SKYWYRE
        hp_rules, mp_rules = _SKYWYRE_HP, _SKYWYRE_MP
    elif variant == EngineVariant.ECLIPSE_WORLDS_127:
        project.combat = combat.ECLIPSE_WORLDS
    elif is_v4:
        project.combat = combat.ORIGINS_4 if new_combat else combat.ORIGINS_4_CLASSIC
        # [GameOptions] ExpLoss: 0 = a third of the experience is lost, 1 = none (PlayerDeath)
        if ini_int(options, "GameOptions", "ExpLoss", 0) != 0:
            project.combat = replace(project.combat, death_exp_loss_percent=0)

    for cls in project.classes.values():
        endurance = cls.stats.get("endurance", 0)
        intelligence = cls.stats.get("intelligence", 0)
        willpower = cls.stats.get("willpower", 0)
        hp_regen, mp_regen = willpower * 0.8 + 6, willpower / 4 + 12.5
        if new_combat:
            cls.base_hp, cls.hp_per_level = 4 + endurance * 10 + 150, 4
            cls.base_mp, cls.mp_per_level = 4 + intelligence * 10 + 150, 4
            hp_regen, mp_regen = endurance / 2, intelligence / 2
        elif is_v4:
            hp_rule, mp_rule = _VitalRule(15, 100), _VitalRule(5, 50)
            cls.base_hp, cls.hp_per_level = hp_rule.at_level_one(endurance), hp_rule.per_level
            cls.base_mp, cls.mp_per_level = mp_rule.at_level_one(willpower), mp_rule.per_level
        elif variant == EngineVariant.ECLIPSE_WORLDS_127:
            # CombatTree 1 (melee): ((Level / 2) + (Endurance / 3)) * 15 + 135
            cls.base_hp, cls.hp_per_level = round((0.5 + endurance / 3) * 15 + 135), 8
            cls.base_mp, cls.mp_per_level = round((0.5 + intelligence / 3) * 5 + 75), 2
        else:
            hp_rule = hp_rules.get(cls.index, hp_rules[0])
            mp_rule = mp_rules.get(cls.index, mp_rules[0])
            cls.base_hp, cls.hp_per_level = hp_rule.at_level_one(endurance), hp_rule.per_level
            cls.base_mp, cls.mp_per_level = mp_rule.at_level_one(intelligence), mp_rule.per_level
        if variant == EngineVariant.CRYSTALSHIRE_UPDATED:
            hp_regen = mp_regen = 10
        # modServerLoop.bas: LastUpdatePlayerVitals + 5000; at least 2 points each time
        cls.hp_regen_percent = regen_percent(max(2, hp_regen), 5000, cls.base_hp)
        cls.mp_regen_percent = regen_percent(max(2, mp_regen), 5000, cls.base_mp)
        cls.points_per_level = 3
        cls.experience_to_next = {
            level: origins_experience(level, variant) for level in range(1, project.max_level)
        }
        if cls.spawn_map <= 0 and start is not None:
            cls.spawn_map, cls.spawn_x, cls.spawn_y = start

    for npc in project.npcs.values():
        npc.max_mp = npc.max_mp or 32 + npc.stats.get("intelligence", 0) * 10
        regen = npc.stats.get("willpower", 0) * 0.8 + 6
        npc.hp_regen_percent = regen_percent(regen, 10_000, npc.max_hp)


# --- Shared clean-up ----------------------------------------------------------------------------


def _place_unset_spawns(project: LegacyProject) -> None:
    """Give classes without a known start position a free tile near the middle of the first map."""
    unset = [c for c in project.classes.values() if c.spawn_map <= 0]
    if not unset:
        return
    if not project.maps:
        for cls in unset:
            cls.spawn_map = 1
        return
    first = project.maps[min(project.maps)]
    cx, cy = first.width // 2, first.height // 2
    free = [
        t for t in first.tiles if t.attr.kind == TileAttrType.WALKABLE and t.dir_block == 0
    ]
    if free:
        spot = min(free, key=lambda t: (abs(t.x - cx) + abs(t.y - cy), t.y, t.x))
        cx, cy = spot.x, spot.y
    for cls in unset:
        cls.spawn_map, cls.spawn_x, cls.spawn_y = first.index, cx, cy
    project.warnings.append(
        f"No start position found for {len(unset)} class(es): placed at ({cx}, {cy}) on "
        f"'{first.name or f'Map {first.index}'}'. Check it in the class editor."
    )


def _single_out_unstackable(project: LegacyProject) -> None:
    """The old engines ignore the amount for items that do not stack (``GiveItem``)."""

    def quantity(item_id: int, amount: int) -> int:
        item = project.items.get(item_id)
        if item is not None and not (item.stackable or item.kind == ItemKind.CURRENCY):
            return 1
        return max(1, amount)

    for npc in project.npcs.values():
        for drop in npc.drops:
            drop.quantity = quantity(drop.item_id, drop.quantity)
    for legacy_map in project.maps.values():
        for tile in legacy_map.tiles:
            if tile.attr.kind == TileAttrType.ITEM:
                tile.attr.item_amount = quantity(tile.attr.item_id, tile.attr.item_amount)
