"""The checker finds faults that Intersect would only show later, or by crashing."""

from __future__ import annotations

import json
import unittest
from collections.abc import Callable

from helpers import ConversionTestCase, Converted, make_game, make_map, put
from openecliptic.intersect import pickle_string, verify_gamedata_db
from openecliptic.intersect.lz4pickler import unpickle_string
from openecliptic.ir import (
    ItemKind,
    LegacyItem,
    LegacyNpc,
    LegacyShop,
    LegacySpell,
    TileAttrType as T,
)


class TestChecker(ConversionTestCase):
    def game(self) -> Converted:
        town = make_map(1, "Town", right=2)
        put(town, 6, 6, T.KEY, item_id=1, take_item=True)
        put(town, 7, 7, T.WARP, warp_map=2, warp_x=4, warp_y=5)
        return self.convert(
            make_game(
                maps=[town, make_map(2, "Forest", left=1)],
                items={1: LegacyItem(1, "Key", kind=ItemKind.KEY)},
                npcs={1: LegacyNpc(1, "Rat", sprite=1, max_hp=10)},
                shops={1: LegacyShop(1, "Smithy")},
                spells={1: LegacySpell(1, "Fire", vital_delta=5, range=5)},
            )
        )

    def errors_after(self, game: Converted, sql: str, *values: object) -> str:
        game.db.execute(sql, values)
        game.db.commit()
        result = verify_gamedata_db(game.path)
        self.assertFalse(result.passed, "the fault went unnoticed")
        return "\n".join(result.errors)

    def with_event(self, change: Callable[[dict], None]) -> str:
        """Damage the first page of the only event."""
        game = self.game()
        (row,) = game.rows("Events")
        pages = json.loads(row["Pages"])
        change(pages[0])
        return self.errors_after(game, 'UPDATE "Events" SET "Pages" = ?', json.dumps(pages))

    def with_attribute(self, x: int, y: int, change: dict) -> str:
        game = self.game()
        attributes = game.attributes("Town")
        attributes[x][y] |= change
        blob = pickle_string(json.dumps(attributes))
        return self.errors_after(
            game, 'UPDATE "Maps" SET "Attributes" = ? WHERE "Name" = ?', blob, "Town"
        )

    def test_a_sound_database_passes(self) -> None:
        result = verify_gamedata_db(self.game().path)
        self.assertTrue(result.passed, result.errors)
        self.assertEqual(result.checked_maps, 2)

    def test_command_without_its_branches(self) -> None:
        """This one crashes the server for everybody as soon as one player touches the door."""
        def forget_branches(page: dict) -> None:
            first = next(iter(page["CommandLists"].values()))
            first[0]["BranchIds"] = ["00000000-0000-0000-0000-000000000000"] * 2

        self.assertIn("crashes the server", self.with_event(forget_branches))

    def test_page_without_commands(self) -> None:
        self.assertIn(
            "at least one list", self.with_event(lambda page: page.update(CommandLists={}))
        )

    def test_command_with_a_missing_item(self) -> None:
        def wrong_item(page: dict) -> None:
            first = next(iter(page["CommandLists"].values()))
            first[0]["ItemId"] = "11111111-1111-4111-8111-111111111111"

        self.assertIn("references missing Items", self.with_event(wrong_item))

    def test_unknown_command(self) -> None:
        def misspell(page: dict) -> None:
            first = next(iter(page["CommandLists"].values()))
            first[0]["$type"] = "ChangeItemsCommand"

        self.assertIn("invalid $type", self.with_event(misspell))

    def test_warp_that_ends_outside_the_map(self) -> None:
        self.assertIn("outside a 16x12 map", self.with_attribute(7, 7, {"X": 40}))

    def test_warp_to_nowhere(self) -> None:
        missing = "11111111-1111-4111-8111-111111111111"
        self.assertIn("references missing Maps", self.with_attribute(7, 7, {"MapId": missing}))

    def test_what_the_editor_leaves_out(self) -> None:
        """It writes down no zeros: a warp to the upper left corner has neither X nor Y."""
        game = self.game()
        attributes = game.attributes("Town")
        for coordinate in ("X", "Y"):
            del attributes[7][7][coordinate]
        blob = pickle_string(json.dumps(attributes))
        game.db.execute('UPDATE "Maps" SET "Attributes" = ? WHERE "Name" = ?', (blob, "Town"))
        game.db.commit()
        result = verify_gamedata_db(game.path)
        self.assertTrue(result.passed, result.errors)

    def test_border_that_leads_only_one_way(self) -> None:
        errors = self.errors_after(
            self.game(), 'UPDATE "Maps" SET "Left" = ? WHERE "Name" = ?',
            "00000000-0000-0000-0000-000000000000", "Forest",
        )
        self.assertIn("is not bidirectional", errors)

    def test_links_that_fit_no_flat_grid(self) -> None:
        game = self.game()
        town, forest = game.row("Maps", "Town")["Id"], game.row("Maps", "Forest")["Id"]
        # Town is east and also south of itself, seen from the forest
        game.db.execute('UPDATE "Maps" SET "Up" = ? WHERE "Id" = ?', (forest, town))
        errors = self.errors_after(
            game, 'UPDATE "Maps" SET "Down" = ? WHERE "Id" = ?', town, forest
        )
        self.assertIn("does not fit on a flat map grid", errors)

    def test_grid_of_the_wrong_size(self) -> None:
        game = self.game()
        layers = json.loads(unpickle_string(game.row("Maps", "Town")["TileData"]))
        layers["Ground"].pop()
        errors = self.errors_after(
            game, 'UPDATE "Maps" SET "TileData" = ? WHERE "Name" = ?',
            pickle_string(json.dumps(layers)), "Town",
        )
        self.assertIn("is not 16x12", errors)

    def test_layer_that_the_settings_expect(self) -> None:
        game = self.game()
        layers = json.loads(unpickle_string(game.row("Maps", "Town")["TileData"]))
        del layers["Fringe 1"]
        errors = self.errors_after(
            game, 'UPDATE "Maps" SET "TileData" = ? WHERE "Name" = ?',
            pickle_string(json.dumps(layers)), "Town",
        )
        self.assertIn("lacks the layers ['Fringe 1']", errors)

    def test_numbers_the_editor_cannot_open(self) -> None:
        for table, column, value in (
            ("Npcs", "SightRange", 255),
            ("Npcs", "Stats", "[5000,0,0,0,3]"),
            ("Spells", "Combat_CastRange", 21),
            ("Spells", "VitalDiff", "[20000,0]"),
            ("Items", "Price", 2_000_000),
            ("Classes", "BaseVitals", "[200000,10]"),
        ):
            with self.subTest(column=f"{table}.{column}"):
                errors = self.errors_after(
                    self.game(), f'UPDATE "{table}" SET "{column}" = ?', value
                )
                self.assertIn("The editor accepts", errors)

    def test_event_missing_from_its_map(self) -> None:
        errors = self.errors_after(
            self.game(), 'UPDATE "Maps" SET "Events" = ? WHERE "Name" = ?', "[]", "Town"
        )
        self.assertIn("is not in the event list of its map", errors)


if __name__ == "__main__":
    unittest.main()
