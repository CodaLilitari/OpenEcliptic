"""Unit & integration tests for Intersect target writer, verifier, and CLI."""

from __future__ import annotations

import contextlib
import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from openecliptic.intersect.lz4pickler import unpickle_string
from openecliptic.intersect.schema import (
    RESERVED_RESOURCE_STATE_GUIDS,
    SQL_GUID_EMPTY,
)
from openecliptic.intersect import verify_gamedata_db, write_intersect_project
from openecliptic.ir import (
    AssetManifest,
    EngineFamily,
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
    SpellKind,
    TileAttrType,
)


def _make_dummy_png(path: Path, size: tuple[int, int] = (32, 32)) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGBA", size, (64, 128, 255, 255))
    img.save(path, format="PNG")


def _build_synthetic_project_and_manifest(client_res_dir: Path | None = None) -> tuple[LegacyProject, AssetManifest]:
    profile = EngineProfile(
        family=EngineFamily.FAMILY_C,
        variant=EngineVariant.ECLIPSE_ORIGINS_23,
        version_guess="2.3",
        root_dir=Path("/fake/legacy_game"),
        map_width=16,
        map_height=12,
        tile_width=32,
        tile_height=32,
        zero_tile_transparent=True,
    )

    manifest = AssetManifest(
        tilesets=["tileset_1_part0.png", "tileset_1_part1.png"],
        tileset_parts={
            1: [
                ("tileset_1_part0.png", 0, 64, 8),
                ("tileset_1_part1.png", 64, 32, 8),
            ]
        },
        tileset_sheet_cols={1: 8},
        sprites={1: "1.png", 2: "2.png"},
        items={1: "1.png", 2: "2.png", 3: "3.png"},
        paperdolls={1: "1.png"},
        animations={1: "1.png"},
        animation_grids={"1.png": (5, 2)},
        spell_icons={1: "1.png"},
        fogs={1: "1.png"},
        resources={1: "1.png", 2: "2.png"},
        music={"town": "town.ogg", "town.mid": "town.ogg"},
        sounds={"slash": "slash.wav", "slash.wav": "slash.wav", "bgs1": "bgs1.wav"},
    )

    if client_res_dir is not None:
        _make_dummy_png(client_res_dir / "tilesets" / "tileset_1_part0.png", (256, 2048))
        _make_dummy_png(client_res_dir / "tilesets" / "tileset_1_part1.png", (256, 1024))
        _make_dummy_png(client_res_dir / "entities" / "1.png", (128, 128))
        _make_dummy_png(client_res_dir / "entities" / "2.png", (128, 128))
        _make_dummy_png(client_res_dir / "items" / "1.png")
        _make_dummy_png(client_res_dir / "items" / "2.png")
        _make_dummy_png(client_res_dir / "items" / "3.png")
        _make_dummy_png(client_res_dir / "paperdolls" / "1.png", (128, 128))
        _make_dummy_png(client_res_dir / "animations" / "1.png", (160, 64))
        _make_dummy_png(client_res_dir / "spells" / "1.png")
        _make_dummy_png(client_res_dir / "fogs" / "1.png")
        _make_dummy_png(client_res_dir / "resources" / "1.png")
        _make_dummy_png(client_res_dir / "resources" / "2.png")
        (client_res_dir / "music").mkdir(parents=True, exist_ok=True)
        (client_res_dir / "music" / "town.ogg").write_bytes(b"OggSdummy")
        (client_res_dir / "sounds").mkdir(parents=True, exist_ok=True)
        (client_res_dir / "sounds" / "slash.wav").write_bytes(b"RIFFdummy")
        (client_res_dir / "sounds" / "bgs1.wav").write_bytes(b"RIFFdummy")

    # Map 1 <-> Map 2 bidirectional East/West; Map 3 has a one-way broken link to Map 1
    m1_tiles = [
        # (0,0) tile on EO should be skipped by zero_tile_transparent
        LegacyTile(
            x=0,
            y=0,
            layers={
                "Ground": LegacyTileLayer(tileset=1, tile_x=0, tile_y=0),
                "Mask": LegacyTileLayer(tileset=1, tile_x=2, tile_y=3),
            },
            attr=LegacyTileAttr(kind=TileAttrType.BLOCKED),
        ),
        # Sliced tileset part 1 (ty=70 -> part1 ty=6) + Warp to Map 2
        LegacyTile(
            x=1,
            y=1,
            layers={
                "Ground": LegacyTileLayer(tileset=1, tile_x=3, tile_y=70),
                "Fringe": LegacyTileLayer(tileset=1, tile_x=1, tile_y=2),
            },
            attr=LegacyTileAttr(
                kind=TileAttrType.WARP, warp_map=2, warp_x=4, warp_y=5, warp_dir=2
            ),
        ),
        # Shop tile -> local OpenShop Event
        LegacyTile(
            x=2,
            y=2,
            layers={"Ground": LegacyTileLayer(tileset=1, tile_x=1, tile_y=1)},
            attr=LegacyTileAttr(kind=TileAttrType.SHOP, shop_id=1),
        ),
        # Sign tile -> local ShowText Event
        LegacyTile(
            x=3,
            y=2,
            layers={"Ground": LegacyTileLayer(tileset=1, tile_x=1, tile_y=1)},
            attr=LegacyTileAttr(kind=TileAttrType.SIGN, text_lines=["Welcome to Town!"]),
        ),
        # Resource tile
        LegacyTile(
            x=4,
            y=2,
            layers={"Ground": LegacyTileLayer(tileset=1, tile_x=1, tile_y=1)},
            attr=LegacyTileAttr(kind=TileAttrType.RESOURCE, resource_id=1),
        ),
        # Item spawn tile + Sound tile + Slide tile + Heal tile + DirBlock 0x0F
        LegacyTile(
            x=5,
            y=2,
            attr=LegacyTileAttr(kind=TileAttrType.ITEM, item_id=1, item_amount=5),
        ),
        LegacyTile(
            x=6,
            y=2,
            attr=LegacyTileAttr(kind=TileAttrType.SLIDE, slide_dir=3),
        ),
        LegacyTile(
            x=7,
            y=2,
            attr=LegacyTileAttr(kind=TileAttrType.HEAL, heal_vital=0, heal_amount=50),
        ),
        LegacyTile(
            x=8,
            y=2,
            dir_block=0x0F,
        ),
        LegacyTile(
            x=9,
            y=2,
            dir_block=0x03,  # partial directional block -> warning
        ),
    ]

    map1 = LegacyMap(
        index=1,
        name="Town Square",
        width=16,
        height=12,
        moral=1,
        right=2,
        music="town.mid",
        bgs="bgs1",
        fog=1,
        fog_opacity=128,
        fog_speed=2,
        tiles=m1_tiles,
        npc_spawns=[LegacyMapNpcSpawn(slot=1, npc_id=1, x=4, y=4, dir=1)],
    )
    map2 = LegacyMap(
        index=2,
        name="East Forest",
        width=16,
        height=12,
        left=1,
        up=3,  # one-way (Map 3 has down=0) -> must be cleared cleanly
        tiles=[
            LegacyTile(
                x=4,
                y=5,
                layers={"Ground": LegacyTileLayer(tileset=1, tile_x=2, tile_y=2)},
                attr=LegacyTileAttr(kind=TileAttrType.NPC_AVOID),
            )
        ],
    )
    map3 = LegacyMap(
        index=3,
        name="Isolated Cave",
        width=16,
        height=12,
        indoors=True,
    )

    project = LegacyProject(
        profile=profile,
        game_name="Synthetic Test Realm",
        maps={1: map1, 2: map2, 3: map3},
        animations={
            1: LegacyAnimation(
                index=1,
                name="Slash",
                sound="slash.wav",
                lower_sprite=1,
                lower_frames=8,
                lower_loop_count=1,
                lower_frame_ms=80,
            )
        },
        spells={
            1: LegacySpell(
                index=1,
                name="Fireball",
                kind=SpellKind.DAMAGE_HP,
                icon=1,
                mp_cost=10,
                vital_delta=25,
                range=6,
                cast_anim=1,
                spell_anim=1,
            ),
            2: LegacySpell(
                index=2,
                name="Town Recall",
                kind=SpellKind.WARP,
                mp_cost=15,
                warp_map=1,
                warp_x=5,
                warp_y=5,
                warp_dir=1,
            ),
        },
        items={
            1: LegacyItem(
                index=1,
                name="Gold Coin",
                pic=1,
                kind=ItemKind.CURRENCY,
                stackable=True,
                price=1,
                bound=False,  # droppable -> SQLite Bound=1!
            ),
            2: LegacyItem(
                index=2,
                name="Soulbound Ring",
                pic=2,
                paperdoll=1,
                animation=1,
                kind=ItemKind.EQUIPMENT,
                equip_slot=EquipSlot.RING,  # tests dynamic extra equipment slot!
                damage=5,
                defense=2,
                stat_bonuses={"str": 3, "spd": 1},
                bound=True,  # soulbound -> SQLite Bound=0!
                price=500,
            ),
            3: LegacyItem(
                index=3,
                name="Health Potion",
                pic=3,
                kind=ItemKind.CONSUMABLE,
                add_hp=50,
                stackable=True,
                price=25,
            ),
        },
        npcs={
            1: LegacyNpc(
                index=1,
                name="Forest Slime",
                sprite=2,
                spawn_secs=10,
                behavior=0,  # aggressive
                range=5,
                level=2,
                max_hp=40,
                damage=4,
                exp=15,
                stats={"str": 5, "def": 2, "spd": 4},
                drops=[LegacyNpcDrop(item_id=1, quantity=10, chance=75.0)],
                spells=[1],
                animation=1,
            )
        },
        shops={
            1: LegacyShop(
                index=1,
                name="General Store",
                currency_item_id=1,
                buys_items=True,
                trades=[
                    LegacyShopTrade(item_id=3, item_quantity=1, cost_item_id=1, cost_amount=25)
                ],
            )
        },
        resources={
            1: LegacyResource(
                index=1,
                name="Oak Tree",
                alive_image=1,
                exhausted_image=2,
                item_reward=1,
                reward_min=1,
                reward_max=3,
                tool_required=1,
                health=5,
                respawn_ms=30000,
                animation=1,
            )
        },
        classes={
            1: LegacyClass(
                index=1,
                name="Warrior",
                male_sprites=[1],
                female_sprites=[1],
                stats={"str": 12, "def": 10, "spd": 8},
                base_hp=120,
                base_mp=20,
                spawn_map=1,
                spawn_x=5,
                spawn_y=5,
                spawn_dir=1,
                start_items=[(3, 2)],
                start_spells=[1],
            )
        },
    )
    return project, manifest


class TestIntersectWriter(unittest.TestCase):
    def test_full_synthetic_project_write_and_verify(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "out_project"
            client_res = out_dir / "Client" / "resources"
            project, manifest = _build_synthetic_project_and_manifest(client_res)

            report = write_intersect_project(project, manifest, out_dir, verify=True)
            self.assertTrue(report.verification_passed, f"Errors: {report.errors}")
            self.assertEqual(report.errors, [])
            self.assertEqual(report.counts["maps"], 3)
            self.assertEqual(report.counts["tilesets"], 2)
            self.assertEqual(report.counts["items"], 3)
            self.assertEqual(report.counts["npcs"], 1)
            self.assertEqual(report.counts["shops"], 1)
            self.assertEqual(report.counts["spells"], 2)
            self.assertEqual(report.counts["resources"], 1)
            self.assertEqual(report.counts["animations"], 1)
            self.assertEqual(report.counts["classes"], 1)
            self.assertEqual(report.counts["events"], 3)  # shop + sign + heal

            db_path = out_dir / "Server" / "resources" / "gamedata.db"
            self.assertTrue(db_path.is_file())
            self.assertTrue((out_dir / "Server" / "resources" / "config.json").is_file())
            self.assertTrue((out_dir / "Client" / "resources" / "config.json").is_file())
            self.assertTrue((out_dir / "Editor" / "resources" / "tilesets" / "tileset_1_part0.png").is_file())
            self.assertTrue((out_dir / "conversion_report.json").is_file())
            self.assertTrue((out_dir / "CONVERSION_REPORT.md").is_file())

            # Check server config.json dynamic Ring slot & dimensions
            srv_cfg = json.loads((out_dir / "Server" / "resources" / "config.json").read_text())
            self.assertEqual(srv_cfg["Map"]["MapWidth"], 16)
            self.assertEqual(srv_cfg["Map"]["MapHeight"], 12)
            self.assertIn("Ring", srv_cfg["Equipment"]["Slots"])
            for d in ("Up", "Down", "Left", "Right"):
                self.assertIn("Player", srv_cfg["Equipment"]["Paperdoll"][d])
                self.assertIn("Ring", srv_cfg["Equipment"]["Paperdoll"][d])

            # Deep SQLite checks
            conn = sqlite3.connect(str(db_path))
            conn.row_factory = sqlite3.Row
            try:
                # Items.Bound inversion check: Gold Coin (bound=False -> Bound=1), Soulbound Ring (bound=True -> Bound=0)
                items_by_name = {
                    r["Name"]: r for r in conn.execute('SELECT * FROM "Items"')
                }
                self.assertEqual(items_by_name["Gold Coin"]["Bound"], 1)
                self.assertEqual(items_by_name["Soulbound Ring"]["Bound"], 0)
                self.assertEqual(items_by_name["Health Potion"]["Consumable_Type"], 0)
                self.assertEqual(items_by_name["Health Potion"]["Consumable_Value"], 50)

                # ResourceStates check: fresh non-reserved GUIDs
                res_row = conn.execute('SELECT * FROM "Resources"').fetchone()
                states = json.loads(res_row["States"])
                self.assertEqual(len(states), 2)
                for sid in states:
                    self.assertNotIn(sid.lower(), RESERVED_RESOURCE_STATE_GUIDS)

                # Animation grid & Light array length check
                anim_row = conn.execute('SELECT * FROM "Animations"').fetchone()
                self.assertEqual(anim_row["Lower_XFrames"], 5)
                self.assertEqual(anim_row["Lower_YFrames"], 2)
                self.assertEqual(anim_row["Lower_FrameCount"], 8)
                self.assertEqual(len(json.loads(anim_row["Lower_Light"])), 8)

                # Map 1 TileData & Attributes decode check
                m1 = conn.execute('SELECT * FROM "Maps" WHERE "Name" = ?', ("Town Square",)).fetchone()
                m2 = conn.execute('SELECT * FROM "Maps" WHERE "Name" = ?', ("East Forest",)).fetchone()
                self.assertEqual(m1["Right"], m2["Id"])
                self.assertEqual(m2["Left"], m1["Id"])
                self.assertEqual(m2["Up"], SQL_GUID_EMPTY)  # one-way link was cleared!

                tile_data = json.loads(unpickle_string(m1["TileData"]))
                # (0,0) Ground tile was zero_tile_transparent -> empty {}
                self.assertEqual(tile_data["Ground"][0][0], {})
                # (0,0) Mask tile (2,3) preserved
                self.assertEqual(tile_data["Mask 1"][0][0]["X"], 2)
                self.assertEqual(tile_data["Mask 1"][0][0]["Y"], 3)
                # (1,1) Ground tile (3,70) remapped to part1 (3, 6)
                self.assertEqual(tile_data["Ground"][1][1]["X"], 3)
                self.assertEqual(tile_data["Ground"][1][1]["Y"], 6)

                attr_data = json.loads(unpickle_string(m1["Attributes"]))
                self.assertIn("MapBlockedAttribute", attr_data[0][0]["$type"])
                self.assertIn("MapWarpAttribute", attr_data[1][1]["$type"])
                self.assertEqual(attr_data[1][1]["MapId"], m2["Id"].lower())
                self.assertIn("MapResourceAttribute", attr_data[4][2]["$type"])
                self.assertIn("MapBlockedAttribute", attr_data[8][2]["$type"])  # dir_block 0x0F
            finally:
                conn.close()

            # Explicit standalone verify_gamedata_db with full on-disk asset audit
            vres = verify_gamedata_db(db_path, client_resources_dir=client_res)
            self.assertTrue(vres.passed, f"Verification errors: {vres.errors}")
            self.assertEqual(vres.checked_maps, 3)
            self.assertGreaterEqual(vres.checked_assets, 14)

    def test_verify_catches_lowercase_guid_and_null_owned_and_missing_asset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "bad_project"
            client_res = out_dir / "Client" / "resources"
            project, manifest = _build_synthetic_project_and_manifest(client_res)
            write_intersect_project(project, manifest, out_dir, verify=False)
            db_path = out_dir / "Server" / "resources" / "gamedata.db"

            # Delete one referenced asset and inject a lowercase GUID + NULL owned column
            (client_res / "items" / "1.png").unlink()
            conn = sqlite3.connect(str(db_path))
            conn.execute('UPDATE "Tilesets" SET "Id" = LOWER("Id")')
            conn.execute('UPDATE "Items" SET "Consumable_Type" = NULL')
            conn.commit()
            conn.close()

            vres = verify_gamedata_db(db_path, client_resources_dir=client_res)
            self.assertFalse(vres.passed)
            joined = "\n".join(vres.errors)
            self.assertIn("non-uppercase SQLite GUID", joined)
            self.assertIn("Consumable_Type is NULL", joined)
            self.assertIn("items/1.png", joined)

    def test_deterministic_guids_across_runs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p1, m1 = _build_synthetic_project_and_manifest()
            p2, m2 = _build_synthetic_project_and_manifest()
            d1 = Path(tmp) / "run1"
            d2 = Path(tmp) / "run2"
            write_intersect_project(p1, m1, d1, verify=False, mirror_editor_resources=False)
            write_intersect_project(p2, m2, d2, verify=False, mirror_editor_resources=False)

            c1 = sqlite3.connect(str(d1 / "Server" / "resources" / "gamedata.db"))
            c2 = sqlite3.connect(str(d2 / "Server" / "resources" / "gamedata.db"))
            try:
                for tbl in ("Maps", "Items", "Npcs", "Shops", "Spells", "Tilesets", "Resources"):
                    ids1 = [r[0] for r in c1.execute(f'SELECT "Id" FROM "{tbl}" ORDER BY "Id"')]
                    ids2 = [r[0] for r in c2.execute(f'SELECT "Id" FROM "{tbl}" ORDER BY "Id"')]
                    self.assertEqual(ids1, ids2, f"Non-deterministic GUIDs in {tbl}")
            finally:
                c1.close()
                c2.close()

    def test_links_that_fit_no_flat_grid_become_edge_warps(self) -> None:
        # A cycle of 3 maps: 1 -> right -> 2 -> down -> 3 -> right -> 1. Intersect lays its maps
        # out on a flat grid, so one of the links has to become a row of warps.
        profile = EngineProfile(
            family=EngineFamily.FAMILY_A,
            variant=EngineVariant.PLAYERWORLDS_142,
            map_width=15,
            map_height=12,
        )
        m1 = LegacyMap(index=1, name="M1", width=15, height=12, right=2, left=3)
        m2 = LegacyMap(index=2, name="M2", width=15, height=12, left=1, down=3)
        m3 = LegacyMap(index=3, name="M3", width=15, height=12, up=2, right=1)
        for m in (m1, m2, m3):
            m.tiles = [LegacyTile(x=x, y=y) for y in range(m.height) for x in range(m.width)]
        proj = LegacyProject(profile=profile, maps={1: m1, 2: m2, 3: m3})
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "planar"
            report = write_intersect_project(proj, AssetManifest(), out, verify=True)
            self.assertTrue(report.verification_passed, f"Errors: {report.errors}")
            self.assertTrue(any("edge tile(s) warp" in w for w in report.warnings))

            conn = sqlite3.connect(str(out / "Server" / "resources" / "gamedata.db"))
            try:
                links, warps = 0, set()
                names = dict(conn.execute('SELECT LOWER("Id"), "Name" FROM "Maps"'))
                for name, blob, *sides in conn.execute(
                    'SELECT "Name", "Attributes", "Up", "Down", "Left", "Right" FROM "Maps"'
                ):
                    links += sum(side != SQL_GUID_EMPTY for side in sides)
                    for column in json.loads(unpickle_string(blob)):
                        for cell in filter(None, column):
                            if "MapWarpAttribute" in cell["$type"]:
                                warps.add((name, names[cell["MapId"]]))
            finally:
                conn.close()
            # Every one of the 3 connections works in both directions, one way or the other
            self.assertEqual(links + len(warps), 6)
            self.assertEqual(warps, {(b, a) for a, b in warps})
            self.assertEqual(len(warps), 2)

    def test_big_map_is_cut_into_pieces_and_zero_based_assets(self) -> None:
        # Intersect maps have 64 tiles a side at most. Families A and B count pictures from 0.
        profile = EngineProfile(
            family=EngineFamily.FAMILY_A,
            variant=EngineVariant.MS303,
            map_width=80,
            map_height=70,
            tileset_columns=7,
        )
        manifest = AssetManifest(
            tilesets=["tileset_0.png"],
            tileset_parts={0: [("tileset_0.png", 0, 10, 7)]},
            tileset_sheet_cols={0: 7},
            sprites={0: "0.png"},
            items={0: "0.png"},
        )
        big_map = LegacyMap(
            index=1,
            name="Huge World",
            width=80,
            height=70,
            tiles=[
                LegacyTile(
                    x=5,
                    y=5,
                    layers={"Ground": LegacyTileLayer(tileset=0, tile_x=1, tile_y=0, raw_tile_index=1)},
                ),
                LegacyTile(
                    x=75,
                    y=65,
                    layers={"Ground": LegacyTileLayer(tileset=0, tile_x=2, tile_y=0, raw_tile_index=2)},
                ),
            ],
        )
        proj = LegacyProject(
            profile=profile,
            maps={1: big_map},
            items={1: LegacyItem(index=1, name="ZeroPicItem", pic=0, kind=ItemKind.CURRENCY)},
            npcs={1: LegacyNpc(index=1, name="ZeroSpriteNpc", sprite=0, max_hp=20)},
        )
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "clamped"
            report = write_intersect_project(
                proj, manifest, out, compress_maps=False, verify=True
            )
            self.assertTrue(report.verification_passed, f"Errors: {report.errors}")
            width = report.metadata["intersect_map_width"]
            height = report.metadata["intersect_map_height"]
            self.assertLessEqual(max(width, height), 64)
            self.assertEqual((80 % width, 70 % height), (0, 0), "no piece should have a gap")
            self.assertTrue(any("cut into pieces" in w for w in report.warnings))

            conn = sqlite3.connect(str(out / "Server" / "resources" / "gamedata.db"))
            conn.row_factory = sqlite3.Row
            try:
                self.assertEqual(conn.execute('SELECT "Icon" FROM "Items"').fetchone()["Icon"], "0.png")
                self.assertEqual(conn.execute('SELECT "Sprite" FROM "Npcs"').fetchone()["Sprite"], "0.png")
                # Uncompressed K4os header 0x00 check
                pieces = conn.execute('SELECT "Name", "TileData" FROM "Maps"').fetchall()
                self.assertEqual({r["Name"] for r in pieces}, {"Huge World"})
                self.assertEqual({r["TileData"][0] for r in pieces}, {0x00})
                # Both tiles are still there, at their place within a piece
                found = set()
                for row in pieces:
                    ground = json.loads(unpickle_string(row["TileData"]))["Ground"]
                    for x, column in enumerate(ground):
                        for y, cell in enumerate(column):
                            if cell:
                                found.add((x, y, cell["X"]))
                self.assertEqual(found, {(5, 5, 1), (75 % width, 65 % height, 2)})
            finally:
                conn.close()

    def test_cli_verify_db_and_probe_exe(self) -> None:
        from openecliptic.cli import main as cli_main

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "cli_out"
            client_res = out_dir / "Client" / "resources"
            project, manifest = _build_synthetic_project_and_manifest(client_res)
            write_intersect_project(project, manifest, out_dir, verify=True)
            db_path = out_dir / "Server" / "resources" / "gamedata.db"

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cli_main(["verify-db", str(db_path), "--resources", str(client_res), "--json"])
            self.assertEqual(rc, 0)
            vjson = json.loads(buf.getvalue())
            self.assertTrue(vjson["passed"])
            self.assertEqual(vjson["checked_maps"], 3)

            pw_dir = Path(__file__).resolve().parent.parent / "archives" / "engines" / "playerworlds_1.4.2"
            if pw_dir.is_dir():
                pbuf = io.StringIO()
                with contextlib.redirect_stdout(pbuf):
                    rc_probe = cli_main(["probe-exe", str(pw_dir), "--json"])
                self.assertEqual(rc_probe, 0)
                pjson = json.loads(pbuf.getvalue())
                self.assertGreaterEqual(len(pjson["executables"]), 1)

    def test_real_archives_end_to_end_cli_convert_and_verify(self) -> None:
        from openecliptic.cli import main as cli_main

        repo_root = Path(__file__).resolve().parent.parent
        cases = [
            (
                "pw_142",
                repo_root / "archives" / "engines" / "playerworlds_1.4.2",
                ["--skip-audio"],
                {"maps": 1, "tilesets": 16, "classes": 3},
            ),
            (
                "eclipsestable",
                repo_root / "archives" / "engines" / "eclipsestable",
                ["--skip-audio", "--max-assets", "100"],
                {"maps": 1, "items": 4, "npcs": 1, "spells": 1},
            ),
            (
                "eo30",
                repo_root / "archives" / "engines" / "eclipseorigins_3.0",
                ["--keep-midi"],  # includes real audio conversion & verification
                {"maps": 5, "items": 9, "npcs": 4, "shops": 2, "spells": 3, "resources": 2, "animations": 8},
            ),
            (
                "crystalshire_updated",
                repo_root / "archives" / "community" / "crystalshire_updated",
                ["--skip-audio"],
                {"maps": 1, "items": 8, "npcs": 4, "shops": 1, "spells": 4, "resources": 1},
            ),
        ]

        ran = 0
        with tempfile.TemporaryDirectory(prefix="oe_e2e_test_") as tmp:
            for tag, src, extra_args, min_counts in cases:
                if not src.is_dir():
                    continue
                ran += 1
                out_dir = Path(tmp) / tag
                report_copy = Path(tmp) / f"{tag}_report.json"

                ibuf = io.StringIO()
                with contextlib.redirect_stdout(ibuf):
                    rc_insp = cli_main(["inspect", str(src), "--json"])
                self.assertEqual(rc_insp, 0, f"inspect failed for {tag}")
                self.assertIn("counts", json.loads(ibuf.getvalue()))

                with contextlib.redirect_stdout(io.StringIO()):
                    rc_conv = cli_main(
                        ["convert", str(src), "-o", str(out_dir), "--report-json", str(report_copy), *extra_args]
                    )
                self.assertEqual(rc_conv, 0, f"convert failed for {tag}")
                self.assertTrue(report_copy.is_file())

                rep = json.loads(report_copy.read_text(encoding="utf-8"))
                self.assertTrue(rep["verification_passed"], f"{tag} errors: {rep['errors']}")
                self.assertEqual(rep["errors"], [])
                for k, expected_min in min_counts.items():
                    self.assertGreaterEqual(
                        rep["counts"].get(k, 0),
                        expected_min,
                        f"{tag}: count[{k}]={rep['counts'].get(k)} < {expected_min}",
                    )

                db_path = out_dir / "Server" / "resources" / "gamedata.db"
                client_res = out_dir / "Client" / "resources"
                with contextlib.redirect_stdout(io.StringIO()):
                    rc_ver = cli_main(["verify-db", str(db_path), "--resources", str(client_res)])
                self.assertEqual(rc_ver, 0, f"verify-db failed for {tag}")

                # Confirm non-empty decoded tiles actually landed on at least one map
                conn = sqlite3.connect(str(db_path))
                try:
                    non_empty_tiles = 0
                    for (blob,) in conn.execute('SELECT "TileData" FROM "Maps"'):
                        layers = json.loads(unpickle_string(blob))
                        for grid in layers.values():
                            for col in grid:
                                for cell in col:
                                    if cell:
                                        non_empty_tiles += 1
                    self.assertGreater(non_empty_tiles, 0, f"{tag} wrote 0 non-empty tiles")
                finally:
                    conn.close()

        if ran == 0:
            self.skipTest("No unpacked archives present")

    def test_verifier_regression_fixes(self) -> None:
        """Regression checks for all 4 bugs caught by @verifier (#22):
        1. Events.Pages ConditionLists.Lists must be JSON string "[]" (ConditionListsSerializer),
           and verify_gamedata_db must reject a JSON array [].
        2. Heal spells must emit negative VitalDiff; damage spells positive VitalDiff.
        3. Family B / Elysium M2Anim / FAnim / F2Anim layers must route without truncation.
        4. SpellWarpDescriptor.Dir=4 (Right) preserved, and invalid CLI --family/--color-key
           return exit code 2 without raw tracebacks.
        """
        from openecliptic.cli import main as cli_main

        profile = EngineProfile(
            family=EngineFamily.FAMILY_B,
            variant=EngineVariant.ECLIPSE_STABLE,
            map_width=15,
            map_height=12,
        )
        manifest = AssetManifest(
            tilesets=["tileset_0.png"],
            tileset_parts={0: [("tileset_0.png", 0, 10, 14)]},
            tileset_sheet_cols={0: 14},
        )
        m1 = LegacyMap(
            index=1,
            name="AnimLayers",
            width=15,
            height=12,
            tiles=[
                LegacyTile(
                    x=1,
                    y=1,
                    layers={
                        "Ground": LegacyTileLayer(tileset=0, tile_x=1, tile_y=0),
                        "M2Anim": LegacyTileLayer(tileset=0, tile_x=2, tile_y=0),
                        "FAnim": LegacyTileLayer(tileset=0, tile_x=3, tile_y=0),
                    },
                    attr=LegacyTileAttr(kind=TileAttrType.BANK),
                ),
                LegacyTile(
                    x=2,
                    y=1,
                    layers={
                        "F2Anim": LegacyTileLayer(tileset=0, tile_x=4, tile_y=0),
                    },
                ),
            ],
        )
        proj = LegacyProject(
            profile=profile,
            maps={1: m1},
            spells={
                1: LegacySpell(index=1, name="Fire Bolt", kind=SpellKind.DAMAGE_HP, vital_delta=30),
                2: LegacySpell(index=2, name="Cure", kind=SpellKind.HEAL_HP, vital_delta=45),
                3: LegacySpell(index=3, name="Mana Drain", kind=SpellKind.DAMAGE_MP, vital_delta=15),
                4: LegacySpell(index=4, name="Mana Restore", kind=SpellKind.HEAL_MP, vital_delta=25),
                5: LegacySpell(
                    index=5, name="Warp East", kind=SpellKind.WARP,
                    warp_map=1, warp_x=3, warp_y=4, warp_dir=4,
                ),
            },
        )
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "reg"
            report = write_intersect_project(proj, manifest, out, verify=True)
            self.assertTrue(report.verification_passed, f"Errors: {report.errors}")
            self.assertFalse(any("Truncated" in w for w in report.warnings), f"Warnings: {report.warnings}")

            db_path = out / "Server" / "resources" / "gamedata.db"
            conn = sqlite3.connect(str(db_path))
            conn.row_factory = sqlite3.Row
            try:
                # 1. ConditionLists.Lists must be a JSON string "[]"
                ev = conn.execute('SELECT "Pages" FROM "Events"').fetchone()
                pages = json.loads(ev["Pages"])
                self.assertIsInstance(pages[0]["ConditionLists"]["Lists"], str)
                self.assertEqual(pages[0]["ConditionLists"]["Lists"], "[]")

                # 2. VitalDiff signs & Warp_Dir=4
                sp_map = {r["Name"]: r for r in conn.execute('SELECT * FROM "Spells"')}
                self.assertEqual(json.loads(sp_map["Fire Bolt"]["VitalDiff"]), [30, 0])
                self.assertEqual(json.loads(sp_map["Cure"]["VitalDiff"]), [-45, 0])
                self.assertEqual(json.loads(sp_map["Mana Drain"]["VitalDiff"]), [0, 15])
                self.assertEqual(json.loads(sp_map["Mana Restore"]["VitalDiff"]), [0, -25])
                self.assertEqual(sp_map["Warp East"]["Warp_Dir"], 4)

                # 3. A second frame lands on the layer of the first one: M2Anim belongs to Mask 2,
                #    FAnim to Fringe and F2Anim to Fringe 2
                td = json.loads(unpickle_string(conn.execute('SELECT "TileData" FROM "Maps"').fetchone()["TileData"]))
                self.assertEqual(td["Mask 2"][1][1]["X"], 2)
                self.assertEqual(td["Fringe 1"][1][1]["X"], 3)
                self.assertEqual(td["Fringe 2"][2][1]["X"], 4)

                # Corrupt ConditionLists.Lists to raw array [] -> verify_gamedata_db MUST fail!
                pages[0]["ConditionLists"]["Lists"] = []
                conn.execute('UPDATE "Events" SET "Pages" = ?', (json.dumps(pages),))
                conn.commit()
            finally:
                conn.close()

            bad_res = verify_gamedata_db(db_path)
            self.assertFalse(bad_res.passed)
            self.assertTrue(any("ConditionListsSerializer" in e for e in bad_res.errors))

            # 4. Invalid CLI --family / --color-key return clean exit code 2 on stderr
            pw_dir = Path(__file__).resolve().parent.parent / "archives" / "engines" / "playerworlds_1.4.2"
            if pw_dir.is_dir():
                ebuf = io.StringIO()
                with contextlib.redirect_stderr(ebuf):
                    rc_bad_fam = cli_main(["inspect", str(pw_dir), "--family", "not_a_real_family"])
                self.assertEqual(rc_bad_fam, 2)
                self.assertIn("Error:", ebuf.getvalue())

                ebuf2 = io.StringIO()
                with contextlib.redirect_stderr(ebuf2):
                    rc_bad_ck = cli_main(["convert", str(pw_dir), "-o", str(Path(tmp) / "bad_ck"), "--color-key", "not_a_color"])
                self.assertEqual(rc_bad_ck, 2)
                self.assertIn("Error:", ebuf2.getvalue())


if __name__ == "__main__":
    unittest.main()
