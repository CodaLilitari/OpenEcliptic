"""The converted damage formulas give the amounts the old servers calculated."""

from __future__ import annotations

import re
import unittest
from collections.abc import Callable
from typing import Any

from openecliptic import combat
from openecliptic.combat import CombatRules

ALL_RULES = (
    combat.MIRAGE, combat.ELYSIUM, combat.EIGHT_DESTINIES, combat.ORIGINS,
    combat.ORIGINS_4_CLASSIC, combat.ORIGINS_4, combat.CRYSTALSHIRE, combat.SKYWYRE,
    combat.ECLIPSE_WORLDS,
)
STAT_NAMES = ("Attack", "AbilityPwr", "Defense", "MagicResist", "Speed")
# What Formulas.cs hands to a formula, and the functions it knows
PARAMETERS = {"BaseDamage", "ScalingStat", "ScaleFactor", "CritMultiplier"} | {
    f"{side}_{stat}" for side in "AV" for stat in (*STAT_NAMES, "Level")
}
FUNCTIONS: dict[str, Callable[..., float]] = {
    "Max": max, "Min": min, "Round": round, "when": lambda test, yes, no: yes if test else no,
}


def evaluate(
    formula: str, *, base: int, scaling: int, attacker: list[int], victim: list[int],
    stat: int = combat.ATTACK, level: int = 1, victim_level: int = 1, luck: float = 0.5,
) -> float:
    """Run a formula. ``luck`` places every ``Random(a, b)`` between a (0) and b (1)."""

    def random(low: float, high: float) -> float:  # Formulas.cs: whole numbers, never inverted
        low, high = round(low), round(high)
        return low if low >= high else low + (high - low) * luck

    values: dict[str, Any] = {
        "BaseDamage": base, "ScalingStat": attacker[stat], "ScaleFactor": scaling / 100,
        "CritMultiplier": 1.0, "A_Level": level, "V_Level": victim_level,
        **{f"A_{name}": v for name, v in zip(STAT_NAMES, attacker)},
        **{f"V_{name}": v for name, v in zip(STAT_NAMES, victim)},
        "Random": random,
    }
    return eval(formula.replace("if(", "when("), {"__builtins__": {}}, {**FUNCTIONS, **values})


def armored(rules: CombatRules, stats: dict[str, int], armor: int) -> list[int]:
    return [a + b for a, b in zip(rules.class_stats(stats), rules.item_stats({}, armor))]


class TestFormulas(unittest.TestCase):
    def test_every_formula_uses_only_what_intersect_knows(self) -> None:
        for rules in ALL_RULES:
            for name, formula in rules.formulas().items():
                with self.subTest(rules=rules.name, formula=name):
                    words = set(re.findall(r"[A-Za-z_]+", formula))
                    self.assertLessEqual(words, PARAMETERS | {"Max", "Round", "Random", "if"})
                    # NCalc's Random takes two doubles, and fails with whole numbers
                    for first in re.findall(r"Random\(([^,]+),", formula):
                        self.assertIn(".", first)

    def test_no_attack_heals_and_no_empty_spell_hurts(self) -> None:
        """A negative result would heal the target. Stuns and mana spells do 0 health damage."""
        weak, tank = [1, 1, 1, 1, 20], [1, 1, 5000, 5000, 20]
        for rules in ALL_RULES:
            for luck in (0.0, 0.5, 1.0):
                with self.subTest(rules=rules.name, luck=luck):
                    hit = evaluate(
                        rules.physical, base=1, scaling=100, attacker=weak, victim=tank, luck=luck
                    )
                    self.assertGreaterEqual(hit, 0)
                    spell = evaluate(
                        rules.magic, base=0, scaling=rules.spell_scaling, attacker=[99] * 5,
                        victim=weak, luck=luck,
                    )
                    self.assertEqual(spell, 0)

    def test_mirage(self) -> None:
        """GetPlayerDamage, GetPlayerProtection and CastSpell of Mirage Source 3."""
        rules = combat.MIRAGE
        player = {"strength": 14, "defense": 10, "magic": 20, "speed": 5}
        attacker = rules.class_stats(player)
        monster = rules.monster_stats({"strength": 18, "defense": 12})

        sword = evaluate(
            rules.physical, base=8, scaling=rules.weapon_scaling, attacker=attacker, victim=monster
        )
        self.assertAlmostEqual(sword, 14 // 2 + 8 - 12 // 2)
        damage, scaling = rules.bare_hands
        fists = evaluate(
            rules.physical, base=damage, scaling=scaling, attacker=attacker, victim=monster
        )
        self.assertAlmostEqual(fists, 14 // 2 - 12 // 2)
        spell = evaluate(
            rules.magic, base=15, scaling=rules.spell_scaling, stat=rules.spell_stat,
            attacker=attacker, victim=monster,
        )
        self.assertAlmostEqual(spell, 20 // 4 + 15 - 12 // 2)
        damage, scaling = rules.monster_attack(0, {"strength": 18})
        bite = evaluate(
            rules.physical, base=damage, scaling=scaling, attacker=monster,
            victim=armored(rules, player, armor=9),
        )
        self.assertAlmostEqual(bite, 18 - (10 // 5 + 9))

    def test_eclipse_origins(self) -> None:
        """0.085 * 5 * STR * weapon + level / 5, less up to twice the target's Agility."""
        rules = combat.ORIGINS
        attacker = rules.class_stats({"strength": 7, "agility": 5})
        monster = rules.monster_stats({"strength": 9, "agility": 3, "endurance": 50})
        self.assertEqual(monster[combat.DEFENSE], 3)
        full = evaluate(
            rules.physical, base=10, scaling=100, attacker=attacker, victim=monster, level=4, luck=1
        )
        self.assertAlmostEqual(full, round(0.425 * 7 * 10 + 4 / 5 - 3 * 2))
        spell = evaluate(
            rules.magic, base=40, scaling=rules.spell_scaling, stat=rules.spell_stat,
            attacker=attacker, victim=monster,
        )
        self.assertAlmostEqual(spell, 40)  # Spell.Vital, whatever the caster's Intelligence

    def test_eclipse_origins_4_with_new_combat(self) -> None:
        rules = combat.ORIGINS_4
        attacker = rules.class_stats({"strength": 7, "willpower": 4})
        monster = rules.monster_stats({"strength": 9, "willpower": 6})
        hit = evaluate(
            rules.physical, base=10, scaling=100, attacker=attacker, victim=monster, level=4,
            victim_level=3, luck=0,
        )
        self.assertAlmostEqual(hit, (7 * 2 + 10 * 2 + 4 * 3) - (6 * 2 + 3 * 3))

    def test_crystalshire(self) -> None:
        """Weapon + 5% per point of Strength, plus or minus 10%, less a third of the armor."""
        rules = combat.CRYSTALSHIRE
        attacker = rules.class_stats({"strength": 7})
        victim = armored(rules, {}, armor=30)
        for luck, spread in ((0.0, 0.9), (0.5, 1.0), (1.0, 1.1)):
            hit = evaluate(
                rules.physical, base=20, scaling=100, attacker=attacker, victim=victim, luck=luck
            )
            self.assertAlmostEqual(hit, 20 * (1 + 0.05 * 7) * spread - 30 / 3)


class TestPace(unittest.TestCase):
    def test_players_walk_as_fast_as_before(self) -> None:
        """Intersect: 1000 / (1 + ln(Speed)) ms per tile. A class with no speed stat keeps it."""
        for rules, expected in (
            (combat.MIRAGE, 250), (combat.ORIGINS, 1000 // 6), (combat.ORIGINS_4, 200),
            (combat.CRYSTALSHIRE, 250), (combat.ECLIPSE_WORLDS, 250),
        ):
            with self.subTest(rules=rules.name):
                self.assertEqual(rules.class_stats({})[combat.SPEED], rules.player_speed)
                self.assertAlmostEqual(rules.step_ms(), expected, delta=3)

    def test_a_speed_requirement_counts_from_the_base_pace(self) -> None:
        stat, value = combat.MIRAGE.required("speed", 12) or (0, 0)
        self.assertEqual((stat, value), (combat.SPEED, 12 + combat.MIRAGE.player_speed))
        self.assertIsNone(combat.MIRAGE.required("luck", 5))


if __name__ == "__main__":
    unittest.main()
