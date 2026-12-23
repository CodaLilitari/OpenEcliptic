"""Special tiles, doors, borders and people on converted maps."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from helpers import ConversionTestCase, Converted, draw_tileset, kind, make_game, make_manifest
from helpers import make_map, put
from openecliptic.intersect import JSON_GUID_EMPTY, SQL_GUID_EMPTY
from openecliptic.intersect.animated_tiles import AUTOTILE_ANIMATED
from openecliptic.ir import (
    EngineVariant,
    ItemKind,
    LegacyItem,
    LegacyMapNpcSpawn,
    LegacyNpc,
    LegacyShop,
    LegacyShopTrade,
    LegacyTileLayer,
    TileAttrType as T,
)

UP, DOWN, LEFT, RIGHT = range(4)  # Directions in the old engines

KEY = LegacyItem(2, "Bronze Key", kind=ItemKind.KEY)
GOLD = LegacyItem(1, "Gold", kind=ItemKind.CURRENCY, stackable=True)


class TestSpecialTiles(ConversionTestCase):
    def test_walls_slides_and_free_tiles(self) -> None:
        town = make_map(1, "Town")
        put(town, 3, 3, T.BLOCKED)
        put(town, 4, 3, T.ARROW_PASS)  # Stops players: 9,164 of these were walkable in v0.1.0
        put(town, 5, 3, T.SLIDE, slide_dir=LEFT)
        game = self.convert(make_game(maps=[town]))
        self.assertEqual(game.attribute("Town", 3, 3), "Blocked")
        self.assertEqual(game.attribute("Town", 4, 3), "Blocked")
        self.assertEqual(game.attribute("Town", 1, 1), "")
        slide = game.attributes("Town")[5][3]
        # Intersect counts 1 to 4 here, and 0 means "keep going the same way"
        self.assertEqual((kind(slide), slide["Direction"]), ("MapSlideAttribute", LEFT + 1))

    def test_a_slide_lasts_longer_than_the_step_onto_it(self) -> None:
        """Otherwise the client skips it and shows the player one tile off."""
        for variant in (EngineVariant.MS303, EngineVariant.ECLIPSE_ORIGINS_30):
            game = make_game(variant)
            step = game.combat.step_ms()
            self.assertGreater(self.convert(game).config()["Combat"]["MaxDashSpeed"], step * 1.3)

    def test_warp_keeps_its_target_and_direction(self) -> None:
        town, cave = make_map(1, "Town"), make_map(2, "Cave")
        put(town, 7, 7, T.WARP, warp_map=2, warp_x=4, warp_y=5, warp_dir=DOWN + 1)
        put(town, 8, 7, T.WARP, warp_map=99, warp_x=4, warp_y=5)
        game = self.convert(make_game(maps=[town, cave]))
        warp = game.attributes("Town")[7][7]
        self.assertEqual(game.name("Maps", warp["MapId"]), "Cave")
        self.assertEqual((warp["X"], warp["Y"], warp["Direction"]), (4, 5, DOWN + 1))
        self.assertEqual(game.attribute("Town", 8, 7), "")
        self.assertEqual(game.losses()["Warp to nowhere"], 1)

    def test_heal_trap_deadly_tile_and_notice(self) -> None:
        town = make_map(1, "Town")
        put(town, 1, 1, T.HEAL)
        put(town, 2, 1, T.TRAP, damage=20, text_lines=["Ouch!"])
        put(town, 3, 1, T.KILL)
        put(town, 4, 1, T.NOTICE, text_lines=["A cold wind blows."], sound_file="ding.wav")
        game = self.convert(make_game(maps=[town]))
        self.assertEqual(game.event_at("Town", 1, 1).kinds(), ["RestoreHp", "RestoreMp"])
        trap = game.event_at("Town", 2, 1)
        self.assertEqual(trap.kinds(), ["AddChatboxText", "RestoreHp"])
        self.assertEqual(trap.commands()[1]["Amount"], -20)
        # The editor's box for this number ends at 100,000. More would crash it
        self.assertEqual(game.event_at("Town", 3, 1).commands()[0]["Amount"], -100_000)
        self.assertEqual(game.event_at("Town", 4, 1).kinds(), ["AddChatboxText", "PlaySound"])

    def test_sign_blocks_and_can_be_read(self) -> None:
        town = make_map(1, "Town")
        put(town, 3, 2, T.SIGN, text_lines=["Welcome", "to town"])
        game = self.convert(make_game(maps=[town]))
        sign = game.event_at("Town", 3, 2)
        self.assertEqual(sign.commands()[0]["Text"], "Welcome\nto town")
        self.assertEqual(game.attribute("Town", 3, 2), "Blocked")

    def test_class_gate_lets_only_its_classes_pass(self) -> None:
        town = make_map(1, "Town")
        put(town, 5, 5, T.CLASS_BLOCK, class_ids=(2,))
        game = self.convert(make_game(maps=[town]))
        gate = game.event_at("Town", 5, 5)
        self.assertEqual([page["Passable"] for page in gate.pages], [False, True])
        ((condition,),) = gate.conditions(1)
        self.assertEqual(game.name("Classes", condition["ClassId"]), "Mage")

    def test_looks_for_a_price(self) -> None:
        town = make_map(1, "Town")
        put(town, 5, 5, T.SPRITE_CHANGE, raw_data=(2, 1, 10), item_id=1, item_amount=10)
        game = self.convert(make_game(maps=[town], items={1: GOLD}))
        event = game.event_at("Town", 5, 5)
        (question,) = event.commands()
        self.assertEqual(question["Options"][:2], ["Yes", "No"])
        (pay,) = event.commands(branch=question["BranchIds"][0])
        self.assertEqual((pay["Quantity"], pay["Add"]), (10, False))
        self.assertEqual(event.kinds(branch=pay["BranchIds"][0]), ["ChangeSprite"])
        self.assertEqual(event.kinds(branch=pay["BranchIds"][1]), ["AddChatboxText"])


class TestDoors(ConversionTestCase):
    def test_locked_door_takes_its_key_and_closes_again(self) -> None:
        town = make_map(1, "Town")
        put(town, 6, 6, T.KEY, item_id=2, take_item=True).layers["Mask"] = LegacyTileLayer(1, 3, 3)
        game = self.convert(make_game(maps=[town], items={2: KEY}))
        door = game.event_at("Town", 6, 6)
        self.assertTrue(door.is_global, "it opens for everyone")
        closed, opened = door.pages
        self.assertEqual((closed["Passable"], opened["Passable"]), (False, True))
        self.assertEqual((closed["Graphic"]["X"], closed["Graphic"]["Y"]), (3, 3))
        self.assertEqual(opened["Graphic"]["Filename"], "")

        (take,) = door.commands(0)
        self.assertEqual((kind(take), take["Add"]), ("ChangeItemsCommand", False))
        # Opening the door ends the page, so it has to come last
        self.assertEqual(
            door.kinds(0, take["BranchIds"][0]), ["AddChatboxText", "SetSelfSwitch"]
        )
        self.assertEqual(door.kinds(0, take["BranchIds"][1]), [])
        self.assertEqual(door.kinds(1), ["Wait", "SetSelfSwitch"])
        self.assertEqual(door.commands(1)[0]["Time"], 5000)

    def test_a_key_that_is_kept_is_only_looked_for(self) -> None:
        town = make_map(1, "Town")
        put(town, 6, 6, T.KEY, item_id=2, take_item=False)
        game = self.convert(make_game(maps=[town], items={2: KEY}))
        self.assertEqual(game.event_at("Town", 6, 6).kinds(), ["ConditionalBranch"])

    def test_origins_draws_the_door_while_it_is_open(self) -> None:
        town = make_map(1, "Town")
        put(town, 6, 6, T.KEY, item_id=2).layers["Mask"] = LegacyTileLayer(1, 3, 3)
        game = self.convert(
            make_game(EngineVariant.ECLIPSE_ORIGINS_30, maps=[town], items={2: KEY})
        )
        closed, opened = game.event_at("Town", 6, 6).pages
        self.assertEqual(closed["Graphic"]["Filename"], "")
        self.assertEqual(opened["Graphic"]["Filename"], "1.png")

    def test_switch_elsewhere_opens_a_door(self) -> None:
        town = make_map(1, "Town")
        put(town, 6, 6, T.KEY)
        put(town, 2, 9, T.KEY_OPEN, target_x=6, target_y=6, text_lines=["You hear a click."])
        put(town, 3, 9, T.KEY_OPEN, target_x=0, target_y=0)
        game = self.convert(make_game(maps=[town]))
        (variable,) = game.rows("ServerVariables")
        switch, door = game.event_at("Town", 2, 9), game.event_at("Town", 6, 6)
        self.assertEqual(switch.commands()[0]["Text"], "You hear a click.")
        self.assertEqual(switch.commands()[1]["VariableId"], variable["Id"].lower())
        ((condition,),) = door.conditions(1)
        self.assertEqual(condition["VariableId"], variable["Id"].lower())
        self.assertEqual(game.losses()["Door switch"], 1)  # The one that points at no door


class TestShopsOnMaps(ConversionTestCase):
    def test_shop_tile_greets_and_trade_command_opens_the_map_shop(self) -> None:
        town, cave = make_map(1, "Town", shop=1), make_map(2, "Cave")
        put(cave, 4, 4, T.SHOP, shop_id=1)
        shop = LegacyShop(1, "Smithy", join_say="Welcome!", trades=[LegacyShopTrade(2, 1, 1, 5)])
        game = self.convert(
            make_game(maps=[town, cave], items={1: GOLD, 2: KEY}, shops={1: shop})
        )
        event = game.event_at("Cave", 4, 4)
        self.assertEqual(event.kinds(), ["AddChatboxText", "OpenShop"])
        self.assertEqual(event.commands()[0]["Text"], "Smithy: Welcome!")

        trade = game.event("/trade")
        self.assertEqual({page["TriggerCommand"] for page in trade.pages}, {"trade"})
        ((here,),) = trade.conditions(1)
        self.assertEqual(game.name("Maps", here["MapId"]), "Town")
        self.assertEqual(trade.kinds(1), ["AddChatboxText", "OpenShop"])


class TestBorders(ConversionTestCase):
    def test_maps_that_link_both_ways_join_without_a_seam(self) -> None:
        game = self.convert(
            make_game(maps=[make_map(1, "West", right=2), make_map(2, "East", left=1)])
        )
        west, east = game.row("Maps", "West"), game.row("Maps", "East")
        self.assertEqual((west["Right"], east["Left"]), (east["Id"], west["Id"]))
        self.assertEqual(game.attribute("West", 15, 5), "")

    def test_one_way_border_becomes_warps(self) -> None:
        game = self.convert(make_game(maps=[make_map(1, "Cliff", right=2), make_map(2, "Shore")]))
        self.assertEqual(game.row("Maps", "Cliff")["Right"], SQL_GUID_EMPTY)
        warp = game.attributes("Cliff")[15][5]
        self.assertEqual(game.name("Maps", warp["MapId"]), "Shore")
        self.assertEqual((warp["X"], warp["Y"]), (0, 5))
        self.assertEqual(game.attribute("Shore", 0, 5), "")

    def test_rest_of_a_small_map_is_closed(self) -> None:
        big, small = make_map(1, "Big", 30, 20), make_map(2, "Hut", 10, 10)
        game = self.convert(make_game(maps=[big, small]))
        self.assertEqual(game.attribute("Hut", 9, 9), "")
        self.assertEqual(game.attribute("Hut", 10, 9), "Blocked")
        self.assertEqual(game.attribute("Hut", 29, 19), "Blocked")

    def test_big_map_falls_into_linked_pieces_with_one_name(self) -> None:
        plain = make_map(1, "Plain", 100, 12)
        put(plain, 99, 11, T.HEAL)
        game = self.convert(make_game(maps=[plain]))
        pieces = {r["Id"]: r for r in game.rows("Maps")}
        self.assertEqual({r["Name"] for r in pieces.values()}, {"Plain"})
        # Follow the links from the left end to the right end
        piece = next(r for r in pieces.values() if r["Left"] == SQL_GUID_EMPTY)
        order = [piece]
        while piece["Right"] != SQL_GUID_EMPTY:
            piece = pieces[piece["Right"]]
            order.append(piece)
        self.assertEqual(len(order), len(pieces))
        width = game.config()["Map"]["MapWidth"]
        self.assertEqual(width * len(pieces), 100)
        (healing,) = [r for r in game.rows("Events")]
        self.assertEqual(healing["MapId"], order[-1]["Id"])
        self.assertEqual((healing["SpawnX"], healing["SpawnY"]), (99 % width, 11))
        # The editor lists the pieces in a folder
        (folder,) = json.loads(game.rows("MapFolders")[0]["JsonData"])["Items"]
        self.assertEqual(len(folder["Children"]["Items"]), len(pieces))


class TestBootPoints(ConversionTestCase):
    def maps(self) -> list:
        town = make_map(1, "Town")
        dungeon = make_map(2, "Dungeon", boot_map=3, boot_x=4, boot_y=5)
        return [town, dungeon, make_map(3, "Temple")]

    def warp_target(self, game: Converted, warp: dict) -> tuple[str, int, int]:
        return game.name("Maps", warp["MapId"]), warp["X"], warp["Y"]

    def test_mirage_players_come_back_there_after_leaving_the_game(self) -> None:
        game = self.convert(make_game(EngineVariant.MS303, self.maps(), boot_after_logout=True))
        event = game.event("Boot points: back in the game")
        self.assertEqual({page["CommonTrigger"] for page in event.pages}, {1})  # Login
        self.assertEqual(self.warp_target(game, event.commands(1)[0]), ("Temple", 4, 5))
        ((played, here),) = event.conditions(1)
        self.assertEqual(game.name("Maps", here["MapId"]), "Dungeon")
        # A new character may start on such a map. It has not left the game yet
        self.assertTrue(played["Comparison"]["Value"])
        self.assertEqual(event.kinds(0), ["SetVariable"])

    def test_later_engines_respawn_players_there(self) -> None:
        game = self.convert(
            make_game(EngineVariant.ECLIPSE_ORIGINS_30, self.maps(), boot_after_death=True)
        )
        remember = game.event("Boot points: remember where to respawn")
        self.assertEqual(remember.pages[0]["CommonTrigger"], 17)  # MapChanged
        # Dying changes the map first. The variable must not change before it was read
        self.assertEqual(remember.kinds(), ["Wait", "SetVariable", "ConditionalBranch"])
        branch = remember.commands()[2]
        self.assertEqual(game.name("Maps", branch["Condition"]["MapId"]), "Dungeon")
        (choose,) = remember.commands(branch=branch["BranchIds"][0])
        respawn = game.event("Boot points: respawn")
        self.assertEqual(respawn.pages[0]["CommonTrigger"], 3)  # OnRespawn
        ((chosen,),) = respawn.conditions(0)
        self.assertEqual(chosen["Comparison"]["Value"], choose["Modification"]["Value"])
        self.assertEqual(self.warp_target(game, respawn.commands()[0]), ("Temple", 4, 5))

    def test_checkpoint_saves_a_place_but_a_boot_point_beats_it(self) -> None:
        maps = self.maps()
        put(maps[0], 9, 9, T.CHECKPOINT)  # The Final Frontier: click it to save this very tile
        put(maps[0], 8, 8, T.CHECKPOINT, warp_map=3, warp_x=1, warp_y=2)  # Eclipse Worlds
        game = self.convert(make_game(EngineVariant.FINAL_FRONTIER, maps, boot_after_death=True))
        here, elsewhere = game.event_at("Town", 9, 9), game.event_at("Town", 8, 8)
        self.assertEqual((here.pages[0]["Trigger"], elsewhere.pages[0]["Trigger"]), (0, 1))
        self.assertEqual(here.kinds(0), ["AddChatboxText", "SetVariable"])
        self.assertEqual(here.kinds(1), ["AddChatboxText"])  # "already saved here"

        respawn = game.event("Boot points: respawn")
        targets = [self.warp_target(game, respawn.commands(i)[0]) for i in range(3)]
        # The last page whose conditions hold is the one that runs
        self.assertEqual(targets, [("Temple", 1, 2), ("Town", 9, 9), ("Temple", 4, 5)])
        for page, tile in ((0, elsewhere), (1, here)):
            ((condition,),) = respawn.conditions(page)
            saved = tile.commands(0)[1]
            self.assertEqual(condition["VariableId"], saved["VariableId"])
            self.assertEqual(condition["Comparison"]["Value"], saved["Modification"]["Value"])

    def test_eclipse_can_use_a_boot_point_for_both(self) -> None:
        both = {"boot_after_logout": True, "boot_after_death": True}
        game = self.convert(
            make_game(EngineVariant.ECLIPSE_EVOLUTION_27, self.maps(), **both)
        )
        names = {row["Name"].removeprefix("Boot points: ") for row in game.rows("Events")}
        self.assertEqual(names, {"back in the game", "remember where to respawn", "respawn"})

    def test_no_events_where_a_boot_point_does_nothing(self) -> None:
        # Its script replaces the routines that would use it
        game = self.convert(make_game(EngineVariant.ECLIPSE_STABLE, self.maps()))
        self.assertEqual((game.rows("Events"), game.losses()), ([], {}))
        # Players respawn at the class start anyway
        town = make_map(1, "Town", boot_map=1, boot_x=2, boot_y=2)
        game = self.convert(
            make_game(EngineVariant.ECLIPSE_ORIGINS_30, [town], boot_after_death=True)
        )
        self.assertEqual(game.rows("Events"), [])


class TestPeople(ConversionTestCase):
    def test_peaceful_npc_with_a_line_can_be_talked_to(self) -> None:
        town = make_map(1, "Town", npc_spawns=[LegacyMapNpcSpawn(1, 1, 4, 4, DOWN)])
        guide = LegacyNpc(1, "Guide", attack_say="Go north.", sprite=1, behavior=2, max_hp=10)
        game = self.convert(make_game(maps=[town], npcs={1: guide}))
        event = game.event_at("Town", 4, 4)
        self.assertEqual(event.commands()[0]["Text"], "Guide: Go north.")
        self.assertEqual(json.loads(game.row("Maps", "Town")["NpcSpawns"]), [])

    def test_monster_spawns_where_its_tile_says(self) -> None:
        town = make_map(1, "Town", npc_spawns=[LegacyMapNpcSpawn(1, 1), LegacyMapNpcSpawn(2, 1)])
        put(town, 7, 3, T.NPC_SPAWN, npc_slot=1, npc_dir=LEFT)
        rat = LegacyNpc(1, "Rat", sprite=1, behavior=0, max_hp=10)
        game = self.convert(make_game(maps=[town], npcs={1: rat}))
        placed, anywhere = json.loads(game.row("Maps", "Town")["NpcSpawns"])
        self.assertEqual((placed["X"], placed["Y"], placed["Direction"]), (7, 3, LEFT + 1))
        self.assertEqual((anywhere["X"], anywhere["Y"]), (-1, -1))

    def test_npc_that_only_an_event_calls_is_not_there_from_the_start(self) -> None:
        town = make_map(1, "Town", npc_spawns=[LegacyMapNpcSpawn(1, 1, 4, 4, spawn_type=1)])
        boss = LegacyNpc(1, "Boss", sprite=1, behavior=0, max_hp=10)
        game = self.convert(make_game(maps=[town], npcs={1: boss}))
        self.assertEqual(json.loads(game.row("Maps", "Town")["NpcSpawns"]), [])


class TestAnimatedTiles(ConversionTestCase):
    def test_two_frames_become_an_animated_tile(self) -> None:
        town = make_map(1, "Town")
        for x in (3, 4):
            town.tile_at(x, 3).layers |= {
                "Mask": LegacyTileLayer(1, 5, 1), "Anim": LegacyTileLayer(1, 6, 1),
            }
        town.tile_at(5, 3).layers |= {"Anim": LegacyTileLayer(1, 6, 1)}  # Blinks
        game = self.convert(
            make_game(maps=[town]),
            prepare=lambda resources: draw_tileset(resources / "tilesets" / "1.png"),
        )
        mask = game.layers("Town")["Mask 1"]
        first, second, blinking = mask[3][3], mask[4][3], mask[5][3]
        self.assertEqual(first, second)
        self.assertNotEqual(first, blinking)
        self.assertEqual({first["Autotile"], blinking["Autotile"]}, {AUTOTILE_ANIMATED})
        sheet = game.name("Tilesets", first["TilesetId"])
        self.assertTrue(sheet.startswith("animated_"))
        self.assertTrue((game.root / "Client/resources/tilesets" / sheet).is_file())

    def test_without_the_picture_the_tile_stands_still(self) -> None:
        town = make_map(1, "Town")
        town.tile_at(3, 3).layers |= {
            "Mask": LegacyTileLayer(1, 5, 1), "Anim": LegacyTileLayer(1, 6, 1),
        }
        game = self.convert(make_game(maps=[town]))
        self.assertEqual(game.layers("Town")["Mask 1"][3][3]["X"], 5)
        self.assertEqual(game.losses()["Animated tile"], 1)


class TestDirectionalWalls(ConversionTestCase):
    def test_tile_sealed_from_all_sides_is_blocked(self) -> None:
        town = make_map(1, "Town")
        # Bits of DirBlock: up 1, down 2, left 4, right 8. Nobody may step onto (5, 5)
        for x, y, bit in ((5, 4, 2), (5, 6, 1), (4, 5, 8), (6, 5, 4)):
            town.tile_at(x, y).dir_block = bit
        town.tile_at(9, 9).dir_block = 0x0F
        game = self.convert(make_game(EngineVariant.ECLIPSE_ORIGINS_30, [town]))
        self.assertEqual(game.attribute("Town", 5, 5), "Blocked")
        self.assertEqual(game.attribute("Town", 9, 9), "Blocked")
        self.assertEqual(game.attribute("Town", 5, 4), "")
        self.assertEqual(game.losses()["Wall between two tiles"], 4)


class TestFog(ConversionTestCase):
    def test_fog_keeps_its_strength_and_drifts_up_left(self) -> None:
        town = make_map(1, "Town", fog=1, fog_opacity=100, fog_speed=205)
        game = self.convert(
            make_game(EngineVariant.ECLIPSE_ORIGINS_30, [town]), make_manifest(fogs={1: "1.png"})
        )
        row = game.row("Maps", "Town")
        self.assertEqual((row["Fog"], row["FogTransparency"]), ("1.png", 100))
        # One pixel every 50 ms is 20 pixels a second, and Intersect moves 2 per step
        self.assertEqual((row["FogXSpeed"], row["FogYSpeed"]), (-10, -10))


class TestOutput(ConversionTestCase):
    def test_an_existing_game_is_not_replaced_by_accident(self) -> None:
        from openecliptic.intersect import OutputExistsError, write_intersect_project

        game = self.convert(make_game())
        game.db.close()  # Windows replaces no file that is in use
        with self.assertRaises(OutputExistsError):
            write_intersect_project(make_game(), make_manifest(), game.root)
        write_intersect_project(
            make_game(), make_manifest(), game.root, overwrite=True, mirror_editor_resources=False
        )

    def test_source_path_is_irrelevant_for_ids(self) -> None:
        first, second = make_game(), make_game()
        second.profile.root_dir = Path("/somewhere/else")
        ids = [
            {row["Id"] for table in ("Maps", "Classes") for row in self.convert(game).rows(table)}
            for game in (first, second)
        ]
        self.assertEqual(ids[0], ids[1])
        self.assertNotIn(JSON_GUID_EMPTY, ids[0])


class TestLight(ConversionTestCase):
    def test_colored_light(self) -> None:
        """Skywyre: strength, red, green and blue in Data1 to Data4 (DrawLight)."""
        cave = make_map(1, "Cave")
        put(cave, 4, 5, T.LIGHT, light=(200, 91, 116, 255))
        cave.tile_at(6, 7).light = 1  # Eclipse: one kind of light
        game = self.convert(make_game(EngineVariant.SKYWYRE_3, [cave]))
        colored, plain = json.loads(game.row("Maps", "Cave")["Lights"])
        self.assertEqual((colored["TileX"], colored["TileY"], colored["Intensity"]), (4, 5, 200))
        color = colored["Color"]
        self.assertEqual((color["R"], color["G"], color["B"]), (91, 116, 255))
        self.assertEqual((plain["TileX"], plain["TileY"]), (6, 7))


if __name__ == "__main__":
    unittest.main()
