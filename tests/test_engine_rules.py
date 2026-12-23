"""Values the old servers calculate in code or read from their settings.

The expected numbers were worked out by hand from the original source files, which each test names.
"""

from __future__ import annotations

import dataclasses
import tempfile
import unittest
from pathlib import Path

from helpers import Converted, ConversionTestCase, make_game
from openecliptic import combat
from openecliptic.ir import (
    EngineVariant,
    ItemKind,
    LegacyClass,
    LegacyNpc,
    LegacyProject,
    LegacySpell,
    TileAttrType as T,
)
from openecliptic.parsers import parse_legacy_project
from openecliptic.parsers.engine_rules import apply_engine_rules, regen_percent

ARCHIVES = Path(__file__).resolve().parents[1] / "archives"
needs_archives = unittest.skipUnless(ARCHIVES.is_dir(), "local archives/ corpus not present")


class TestMirageRules(unittest.TestCase):
    def test_health_experience_and_monsters(self) -> None:
        """ms303 modTypes.bas and modGameLogic.bas, with the Knight of its classes.ini."""
        knight = LegacyClass(
            1, "Knight", stats={"strength": 8, "defense": 7, "speed": 5, "magic": 0}
        )
        pirate = LegacyNpc(1, "Drunken Sea Pirate", stats={"strength": 2, "defense": 1})
        game = make_game(EngineVariant.MS303, classes={1: knight}, npcs={1: pirate})
        apply_engine_rules(game)
        # GetPlayerMaxHP: (Level + Int(STR / 2) + STR) * 2, and one more level is worth 2
        self.assertEqual((knight.base_hp, knight.hp_per_level), ((1 + 4 + 8) * 2, 2))
        # GetPlayerNextLevel: (Level + 1) * (all stats) * 25
        self.assertEqual(knight.experience_to_next[1], 2 * (8 + 7 + 5 + 0) * 25)
        # GetNpcMaxHP: STR * DEF. AttackNpc: twice that as experience
        self.assertEqual((pirate.max_hp, pirate.exp), (2, 4))
        self.assertIs(game.combat, combat.MIRAGE)
        self.assertTrue(game.regen_in_combat)

    def test_spells_reach_the_whole_map(self) -> None:
        bolt = LegacySpell(1, "Bolt", vital_delta=5, raw_data=(8, 0, 0))
        game = make_game(EngineVariant.MS303, spells={1: bolt})
        apply_engine_rules(game)
        self.assertGreaterEqual(bolt.range, 20)
        self.assertEqual(bolt.level_req, 8)

    def test_start_map(self) -> None:
        game = make_game(EngineVariant.MS303, classes={1: LegacyClass(1, "Knight", spawn_map=0)})
        apply_engine_rules(game)
        start = game.classes[1]
        self.assertEqual((start.spawn_map, start.spawn_x, start.spawn_y), (1, 8, 6))


class TestOriginsRules(unittest.TestCase):
    def test_vitals_by_class(self) -> None:
        """modCombat.bas GetPlayerMaxVital: class 2 is the mage, everyone else a fighter."""
        warrior = LegacyClass(
            1, "Warrior", stats={"endurance": 7, "intelligence": 8}, spawn_map=0
        )
        mage = LegacyClass(2, "Magician", stats={"endurance": 2, "intelligence": 3})
        game = make_game(EngineVariant.ECLIPSE_ORIGINS_30, classes={1: warrior, 2: mage})
        apply_engine_rules(game)
        # ((Level / 2) + (Endurance / 2)) * 15 + 150, and with 5 and 65 for the mage
        self.assertEqual((warrior.base_hp, mage.base_hp), (210, 72))
        # ((Level / 2) + (Intelligence / 2)) * 5 + 25, and with 30 and 85 for the mage
        self.assertEqual((warrior.base_mp, mage.base_mp), (48, 145))
        self.assertEqual((warrior.spawn_map, warrior.spawn_x, warrior.spawn_y), (1, 12, 3))

    def test_regeneration(self) -> None:
        """Intersect heals a percentage every 3 seconds."""
        self.assertEqual(regen_percent(10, 3_000, 100), 10)
        self.assertEqual(regen_percent(10, 30_000, 100), 1)
        self.assertEqual(regen_percent(1, 60_000, 1_000), 1)  # Never nothing at all
        self.assertEqual(regen_percent(0, 10_000, 100), 0)


class TestEclipseScripts(unittest.TestCase):
    """With scripting on, routines of the game's script replace parts of the server's own code."""

    LEAVE = "Sub LeftGame(Index)\n\tCall GlobalMsg(GetPlayerName(Index) & \" left\", 7)\nEnd Sub"
    DEATH = (
        "Sub OnDeath(Index)\n\tIf GetMapBootMap(Index) > 0 Then\n"
        "\t\tCall PlayerWarp(Index, GetMapBootMap(Index), 1, 1)\n\tEnd If\nEnd Sub\n"
    )
    LEVEL_UP = (
        "' Sub PlayerLevelUp(Index)\n"
        "sub playerlevelup(index)\n\tCall SetPlayerPOINTS(index, GetPlayerPOINTS(index) + 4)\n"
        "end sub\n"
    )

    def rules(
        self, variant: EngineVariant, scripts: dict[str, str] | None = None, *, scripting: int = 1
    ) -> LegacyProject:
        folder = tempfile.TemporaryDirectory(prefix="openecliptic_rules_")
        self.addCleanup(folder.cleanup)
        ini = Path(folder.name) / "Data.ini"
        ini.write_text(f"[CONFIG]\nScripting={scripting}\n", encoding="utf-8")
        game = make_game(variant, scripts=scripts or {})
        game.profile = dataclasses.replace(game.profile, server_dir=Path(folder.name))
        apply_engine_rules(game)
        return game

    def boot(self, game: LegacyProject) -> tuple[bool, bool]:
        return game.boot_after_logout, game.boot_after_death

    def test_who_goes_to_a_boot_point_without_scripts(self) -> None:
        for variant, after_logout, after_death in (
            (EngineVariant.MS303, True, False),
            (EngineVariant.ELYSIUM_DIAMOND, True, False),
            (EngineVariant.ECLIPSE_EVOLUTION_24, True, False),
            (EngineVariant.ECLIPSE_EVOLUTION_27, True, True),
            (EngineVariant.ECLIPSE_STABLE, True, True),
            (EngineVariant.ECLIPSE_ORIGINS_30, False, True),
        ):
            game = self.rules(variant, scripting=0)
            self.assertEqual(self.boot(game), (after_logout, after_death), variant)

    def test_a_script_decides_instead(self) -> None:
        # The scripts that come with Eclipse Evolution 2.7 and Eclipse Stable
        stock = {"Main.txt": self.LEAVE + "\n" + self.DEATH}
        game = self.rules(EngineVariant.ECLIPSE_EVOLUTION_27, stock)
        self.assertEqual(self.boot(game), (False, True))
        game = self.rules(EngineVariant.ECLIPSE_EVOLUTION_27, stock, scripting=0)
        self.assertEqual(self.boot(game), (True, True))
        self.assertEqual(len(game.losses), 0)  # Nobody runs this script
        # Scripting is on, but the script itself is not in the archive
        self.assertEqual(self.boot(self.rules(EngineVariant.ECLIPSE_STABLE)), (True, True))

    def test_included_files_belong_to_the_script(self) -> None:
        files = {
            "Main.ess": "#include <Events\\LeftGame.ess>\n#include <Events\\PlayerLevelUp.ess>\n",
            "Events/LeftGame.ess": self.LEAVE,
            "Events/PlayerLevelUp.ess": self.LEVEL_UP,
            "Events/Unused.ess": self.DEATH,
        }
        game = self.rules(EngineVariant.ECLIPSE_STABLE, files)
        self.assertEqual(self.boot(game), (False, False))
        self.assertEqual({c.points_per_level for c in game.classes.values()}, {4})
        (entry,) = game.losses.entries()
        self.assertEqual(entry["kind"], "Routine of the server script")
        self.assertEqual(entry["examples"], ["LeftGame", "playerlevelup"])


@needs_archives
class TestRealGames(ConversionTestCase):
    def parse(self, folder: str) -> LegacyProject:
        return parse_legacy_project(ARCHIVES / folder)

    def test_loot_odds(self) -> None:
        """``Int(Rnd * DropChance) + 1 = 1`` is one in N. Origins 4 stores a percentage."""
        pirate = self.parse("engines/ms303").npcs[1]  # DropChance=2, DropItem=1, DropItemValue=3
        self.assertEqual(
            [(d.item_id, d.quantity, d.chance) for d in pirate.drops], [(1, 3, 50.0)]
        )
        slime = self.parse("engines/eclipseorigins_4.2.2").npcs[1]
        self.assertEqual([(d.item_id, d.quantity, d.chance) for d in slime.drops], [(1, 4, 99.0)])

    def test_every_origins_event_is_there(self) -> None:
        """EventCount in the five map*_eventdata.dat files of Eclipse Origins 3.0."""
        game = self.parse("engines/eclipseorigins_3.0")
        self.assertEqual(sum(len(m.events) for m in game.maps.values()), 42)

    def test_origins_start_on_a_real_game(self) -> None:
        game = self.parse("engines/eclipseorigins_3.0")
        converted: Converted = self.convert(game)
        mage = converted.row("Classes", "Magician")
        self.assertEqual((mage["BaseVitals"], mage["SpawnX"], mage["SpawnY"]), ("[72,145]", 12, 3))
        self.assertEqual(game.menu_music, "Banquet.mid")  # client/data files/config.ini
        start = converted.name("Maps", mage["SpawnMap"])
        self.assertEqual(converted.attribute(start, 12, 3), "")

    def test_eight_destinies_walls_that_let_arrows_through(self) -> None:
        game = self.parse("games/eight_destinies")
        passes = [t for m in game.maps.values() for t in m.tiles if t.attr.kind == T.ARROW_PASS]
        self.assertEqual(len(passes), 9164)

    def test_origins_tools_and_currency(self) -> None:
        game = self.parse("engines/eclipseorigins_3.0")
        self.assertEqual(game.items[1].kind, ItemKind.CURRENCY)
        for resource in game.resources.values():
            tools = [i for i in game.items.values() if i.tool == resource.tool_required]
            self.assertTrue(resource.tool_required == 0 or tools, f"no tool for {resource.name}")


if __name__ == "__main__":
    unittest.main()
