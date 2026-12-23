"""How each old engine turns stats into damage, expressed in Intersect's terms.

Intersect lowers damage by a percentage, ``100 / (100 + Defense)``. The old engines subtract
points instead, or roll dice, so with Intersect's own formula their monsters hit two to three
times too hard. Intersect reads its formulas from ``Server/resources/formulas.json``, which lets
a converted game keep its own rule, and its items and monsters keep their original numbers.

Two differences between the engines shape the tables below:

* Intersect has five stats and derives walking speed from the fifth one, Speed:
  ``1000 / (1 + ln(Speed))`` milliseconds per tile. The old engines walk at a fixed pace. So
  Speed starts at the value that gives that pace, and the legacy stat is added on top.
* In Intersect, stats never raise maximum health or mana. The old engines' rules for that are
  applied to each class at level 1 (``parsers/engine_rules.py``) and to item bonuses (here).

Formula notes: ``Random(a, b)`` needs two doubles, so constants are written as ``1.0``. An
attack may not return a negative number, because Intersect would treat it as healing. Spells
run through a formula even when they do no damage, hence the ``BaseDamage > 0`` tests.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field

ATTACK, ABILITY_POWER, DEFENSE, MAGIC_RESIST, SPEED = range(5)

# Speed values for a given pace: exp(1000 / ms - 1)
PACE_250_MS = 20
PACE_200_MS = 55
PACE_167_MS = 148
PACE_NPC_500_MS = 3  # Every engine moves its monsters once per 500 ms server tick

# Legacy stat names differ between engines. These are the ones without a table of their own.
_COMMON_STATS: dict[str, int] = {
    "strength": ATTACK, "str": ATTACK, "attack": ATTACK, "power": ATTACK,
    "intelligence": ABILITY_POWER, "magic": ABILITY_POWER, "ability_power": ABILITY_POWER,
    "defense": DEFENSE, "endurance": DEFENSE, "vitality": DEFENSE,
    "willpower": MAGIC_RESIST, "spirit": MAGIC_RESIST, "magic_resist": MAGIC_RESIST,
    "speed": SPEED, "agility": SPEED, "dexterity": SPEED,
}


@dataclass(frozen=True)
class CombatRules:
    """One engine's combat rule. An empty formula leaves Intersect's own in place."""

    name: str = "Intersect default"
    # Legacy stat -> Intersect stat, for classes and requirements
    stats: Mapping[str, int] = field(default_factory=lambda: dict(_COMMON_STATS))
    # The same for monsters. Stats left out had no effect on them in the old engine.
    npc_stats: Mapping[str, int] | None = None
    physical: str = ""
    magic: str = ""
    healing: str = ""
    # Points of Defense per point of armor, and per point of a monster's own defense stat
    armor_to_defense: float = 1.0
    npc_defense_factor: float = 1.0
    # Share of the attacking stat that a weapon, bare hands, a monster or a spell adds
    weapon_scaling: int = 100
    bare_hands: tuple[int, int] = (1, 100)  # (damage, scaling)
    npc_hits_with_strength: bool = False  # Mirage monsters have no damage field
    npc_scaling: int = 100
    spell_scaling: int = 0
    heal_scaling: int = 0
    spell_stat: int = ABILITY_POWER
    # Base Speed of players and Speed of monsters
    player_speed: int = PACE_250_MS
    npc_speed: int = PACE_NPC_500_MS
    # Maximum health and mana that one point of a stat on an item gives
    health_per_point: Mapping[str, float] = field(default_factory=dict)
    mana_per_point: Mapping[str, float] = field(default_factory=dict)
    # Stats whose only use was health, mana or regeneration
    vital_stats: tuple[str, ...] = ()
    death_exp_loss_percent: int = 0

    def stat_slot(self, name: str) -> int | None:
        return self.stats.get(name.strip().lower())

    def class_stats(self, stats: Mapping[str, int]) -> list[int]:
        """Base stats of a class, with the engine's walking pace in Speed."""
        out = [0, 0, 0, 0, self.player_speed]
        for name, value in stats.items():
            slot = self.stat_slot(name)
            if slot is not None:
                out[slot] += int(value)
        return out

    def required(self, name: str, value: int) -> tuple[int, int] | None:
        """``(stat, minimum)`` for a requirement, or None if Intersect has no such stat."""
        slot = self.stat_slot(name)
        if slot is None:
            return None
        return slot, value + (self.player_speed if slot == SPEED else 0)

    def item_stats(self, bonuses: Mapping[str, int], armor: int) -> list[int]:
        """Stat bonuses of a worn item. Armor points count as Defense."""
        out = [0, 0, 0, 0, 0]
        for name, value in bonuses.items():
            slot = self.stat_slot(name)
            if slot is not None and name.strip().lower() not in self.vital_stats:
                out[slot] += int(value)
        out[DEFENSE] += round(armor * self.armor_to_defense)
        return out

    def item_vitals(self, bonuses: Mapping[str, int]) -> tuple[int, int]:
        """Maximum health and mana that an item's stat bonuses are worth."""
        health = sum(self.health_per_point.get(k, 0) * v for k, v in bonuses.items())
        mana = sum(self.mana_per_point.get(k, 0) * v for k, v in bonuses.items())
        return round(health), round(mana)

    def monster_stats(self, stats: Mapping[str, int]) -> list[int]:
        out = [0, 0, 0, 0, self.npc_speed]
        slots = self.stats if self.npc_stats is None else self.npc_stats
        for name, value in stats.items():
            slot = slots.get(name.strip().lower())
            if slot == DEFENSE:
                out[slot] += round(int(value) * self.npc_defense_factor)
            elif slot is not None and slot != SPEED:
                out[slot] += int(value)
        return out

    def monster_attack(self, damage: int, stats: Mapping[str, int]) -> tuple[int, int]:
        """A monster's ``(damage, scaling)``."""
        if self.npc_hits_with_strength:
            return max(0, stats.get("strength", damage)), 0
        return max(0, damage), self.npc_scaling

    def step_ms(self) -> int:
        """How long a player takes for one tile at the engine's own pace."""
        return round(1000 / (1 + math.log(self.player_speed)))

    def formulas(self) -> dict[str, str]:
        """Contents of ``formulas.json``, or nothing if Intersect's own formulas stay."""
        if not self.physical:
            return {}
        # Intersect calls the healing formula "true damage": damage that nothing reduces
        return {
            "MagicDamage": self.magic,
            "PhysicalDamage": self.physical,
            "TrueDamage": self.healing,
        }


DEFAULT_RULES = CombatRules()

_HIT = "(BaseDamage + ScalingStat * ScaleFactor) * CritMultiplier"


def _spell(expression: str) -> str:
    """Spells without a damage part (stuns, mana spells) must not hurt."""
    return f"if(BaseDamage > 0, Max(0.0, {expression}), 0.0)"


_MIRAGE_STATS = {
    "strength": ATTACK, "magic": ABILITY_POWER, "defense": DEFENSE, "speed": SPEED,
}


def _mirage(name: str, spread: str = "") -> CombatRules:
    """Mirage Source 3 and its descendants up to Eclipse Stable.

    ``GetPlayerDamage``: Int(STR / 2) + weapon. ``CastSpell``: Int(MAGI / 4) + Data1.
    Protection: Int(DEF / 2) for monsters, Int(DEF / 5) + armor for players
    (``GetPlayerProtection``). A monster hits with its STR.

    One formula has to serve both, so it takes a fifth of Defense. Armor is worth 5 Defense per
    point, and monsters get 2.5 times their DEF, which gives exactly the original amounts.
    """
    hit = f"{_HIT} - V_Defense / 5.0{spread}"
    return CombatRules(
        name=name,
        stats=_MIRAGE_STATS,
        physical=f"Max(0.0, {hit})",
        magic=_spell(hit),
        healing=_spell(_HIT),
        armor_to_defense=5,
        npc_defense_factor=2.5,
        weapon_scaling=50,
        bare_hands=(0, 50),
        npc_hits_with_strength=True,
        spell_scaling=25,
        player_speed=PACE_250_MS,  # Between its walking (400 ms) and running (200 ms) pace
        death_exp_loss_percent=33,  # NpcAttackPlayer: Exp = Int(GetPlayerExp(Victim) / 3)
    )


MIRAGE = _mirage("Mirage Source")
ELYSIUM = _mirage("Elysium", " + Random(-2.0, 3.0)")  # + (Rnd * 5) - 2

EIGHT_DESTINIES = CombatRules(
    # modServerTCP.bas "attack": damage - DEF for monsters, DEF / 2 + armor for players, then
    # Int(Rnd * 20) - 10. Spells take only half of a monster's DEF.
    name="Eight Destinies",
    stats=_MIRAGE_STATS,
    physical=f"Max(0.0, Max(0.0, {_HIT} - V_Defense / 2.0) + Random(-10.0, 9.0))",
    magic=_spell(f"Max(0.0, {_HIT} - V_Defense / 4.0) + Random(-10.0, 9.0)"),
    healing=_spell(f"{_HIT} + Random(-10.0, 9.0)"),
    armor_to_defense=2,
    npc_defense_factor=2,
    weapon_scaling=50,
    bare_hands=(0, 50),
    npc_hits_with_strength=True,
    spell_scaling=50,
    heal_scaling=50,
    player_speed=PACE_250_MS,
    death_exp_loss_percent=33,
)

# GetPlayerDamage / GetNpcDamage: 0.085 * 5 * STR * weapon + Level / 5
_ORIGINS_HIT = "0.425 * ScalingStat * ScaleFactor * BaseDamage + A_Level / 5.0"
_RESISTED = " * 100.0 / (100.0 + V_MagicResist)"
_ORIGINS_VITALS = ("endurance",)

ORIGINS = CombatRules(
    # modCombat.bas TryPlayerAttackNpc / TryNpcAttackPlayer: damage - rand(1, Agility * 2), then
    # rand(1, damage). Agility is what lowers damage, so it becomes Defense. Endurance only
    # raised health: it keeps its place for requirements in Speed, the one stat left.
    # Spells do Spell.Vital, whatever the caster's Intelligence.
    name="Eclipse Origins",
    stats={
        "strength": ATTACK, "intelligence": ABILITY_POWER, "agility": DEFENSE,
        "willpower": MAGIC_RESIST, "endurance": SPEED,
    },
    npc_stats={"strength": ATTACK, "intelligence": ABILITY_POWER, "agility": DEFENSE},
    physical=(
        f"Random(0.0, {_ORIGINS_HIT} - Random(1.0, V_Defense * 2.0)) * CritMultiplier"
    ),
    magic=_spell(f"{_HIT}{_RESISTED}"),
    healing=_spell(_HIT),
    armor_to_defense=0,  # Only a weapon's Data2 is ever read
    player_speed=PACE_167_MS,  # RUN_SPEED = 6 tiles per second is the default pace
    health_per_point={"endurance": 7.5},
    mana_per_point={"intelligence": 2.5},
    vital_stats=_ORIGINS_VITALS,
)

ORIGINS_4_CLASSIC = CombatRules(
    # The same rule with [GameOptions] NewCombat = 0. Mana comes from Willpower here.
    name="Eclipse Origins 4 (old combat)",
    stats=ORIGINS.stats,
    npc_stats=ORIGINS.npc_stats,
    physical=ORIGINS.physical,
    magic=ORIGINS.magic,
    healing=ORIGINS.healing,
    armor_to_defense=0,
    player_speed=PACE_200_MS,  # RUN_SPEED = 5
    health_per_point={"endurance": 7.5},
    mana_per_point={"willpower": 2.5},
    vital_stats=_ORIGINS_VITALS,
    death_exp_loss_percent=33,
)

_NEW_COMBAT = "ScalingStat * ScaleFactor * 2.0 + BaseDamage * 2.0 + A_Level * 3.0"
_NEW_COMBAT_HIT = (
    f"({_NEW_COMBAT} + Random(0.0, 20.0) - V_Defense * 2.0 - V_Level * 3.0) * CritMultiplier"
)

ORIGINS_4 = CombatRules(
    # NewCombat = 1: STR * 2 + weapon * 2 + Level * 3 + rand(0, 20)
    #   - (Willpower * 2 + Level * 3 + armor). Willpower is what lowers damage.
    # Spells and healing use the same sum, with the caster's Strength (CastSpell).
    name="Eclipse Origins 4",
    stats={
        "strength": ATTACK, "intelligence": ABILITY_POWER, "willpower": DEFENSE,
        "endurance": MAGIC_RESIST, "agility": SPEED,
    },
    npc_stats={"strength": ATTACK, "intelligence": ABILITY_POWER, "willpower": DEFENSE},
    physical=f"Max(0.0, {_NEW_COMBAT_HIT})",
    magic=_spell(_NEW_COMBAT_HIT),
    healing=_spell(f"{_NEW_COMBAT} + Random(1.0, 20.0)"),
    armor_to_defense=0.5,
    bare_hands=(0, 100),
    spell_scaling=100,
    heal_scaling=100,
    spell_stat=ATTACK,
    player_speed=PACE_200_MS,
    health_per_point={"endurance": 10},
    mana_per_point={"intelligence": 10},
    vital_stats=_ORIGINS_VITALS,
    death_exp_loss_percent=33,
)

_TEN_PERCENT_SPREAD = " * Random(90.0, 110.0) / 100.0"

CRYSTALSHIRE = CombatRules(
    # modCombat.bas: weapon + 5% per point of Strength, plus or minus 10%.
    # GetPlayerDefence: a third of all armor. Monsters have none to speak of (GetNpcDefence
    # is about 2, and only a tenth of that counts), so they get no Defense.
    name="Crystalshire",
    stats={
        "strength": ATTACK, "intelligence": ABILITY_POWER, "endurance": DEFENSE,
        "willpower": MAGIC_RESIST, "agility": SPEED,
    },
    npc_stats={"strength": ATTACK, "intelligence": ABILITY_POWER},
    physical=(
        "Max(1.0, BaseDamage * (1.0 + 0.05 * ScalingStat * ScaleFactor) * CritMultiplier"
        f"{_TEN_PERCENT_SPREAD} - V_Defense / 3.0)"
    ),
    magic=_spell(f"{_HIT}{_TEN_PERCENT_SPREAD}{_RESISTED}"),
    healing=_spell(f"{_HIT}{_TEN_PERCENT_SPREAD}"),
    player_speed=PACE_250_MS,
    health_per_point={"endurance": 7.5},
    mana_per_point={"intelligence": 2.5},
    vital_stats=_ORIGINS_VITALS,
)

SKYWYRE = CombatRules(
    # As Eclipse Origins, but armor is subtracted afterwards (GetPlayerDef). Agility's average
    # is folded into the same subtraction. CastSpell multiplies the spell by the caster's level.
    name="Skywyre",
    stats=ORIGINS.stats,
    npc_stats=ORIGINS.npc_stats,
    physical=f"Max(0.0, Random(0.0, {_ORIGINS_HIT}) * CritMultiplier - V_Defense / 2.0)",
    magic=_spell(
        "Round(BaseDamage * 0.6, 0) * Round(A_Level * 1.14, 0) * 4.0 * CritMultiplier"
        f"{_RESISTED}"
    ),
    healing=_spell("Round(BaseDamage * 0.6, 0) * Round(A_Level * 1.14, 0) * 4.0"),
    armor_to_defense=2,
    player_speed=PACE_167_MS,
    health_per_point={"endurance": 7.5},
    mana_per_point={"intelligence": 2.5},
    vital_stats=_ORIGINS_VITALS,
)

_WORLDS_HIT = (
    "(0.425 * ScalingStat * ScaleFactor * BaseDamage + A_Level * 0.2) * CritMultiplier"
    " - V_Defense / 4.0"
)

ECLIPSE_WORLDS = CombatRules(
    # modCombat.bas TryPlayerAttackNPC: hit - Endurance / 4 - armor, then Random(half, all).
    # Spells: Vital + Intelligence / 3, Random(half, all), minus the target's Spirit.
    name="Eclipse Worlds",
    stats={
        "strength": ATTACK, "intelligence": ABILITY_POWER, "endurance": DEFENSE,
        "willpower": MAGIC_RESIST, "spirit": MAGIC_RESIST, "agility": SPEED,
    },
    physical=f"Max(0.0, Random(0.5 * ({_WORLDS_HIT}), {_WORLDS_HIT}))",
    magic=_spell(f"Random(0.5 * {_HIT}, 1.0 * {_HIT}) - V_MagicResist"),
    healing=_spell(f"Random(0.5 * {_HIT}, 1.0 * {_HIT})"),
    armor_to_defense=4,
    spell_scaling=33,
    heal_scaling=33,
    player_speed=PACE_250_MS,
    health_per_point={"endurance": 5},
    mana_per_point={"intelligence": 1.7},
)
