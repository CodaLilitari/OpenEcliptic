"""Comprehensive parser, auto-detector, and VB6 binary probe tests across Families A, B, and C."""

from __future__ import annotations

import struct
import tempfile
import unittest
from pathlib import Path

from openecliptic import (
    EngineFamily,
    EngineVariant,
    EquipSlot,
    ItemKind,
    SpellKind,
    SpriteLayout,
    TileAttrType,
    TransparencyMode,
    detect_engine,
    parse_legacy_project,
    probe_target,
)
from openecliptic.parsers.ini_utils import extract_numeric_id, ini_int, ini_str, read_ini_file
from openecliptic.parsers.vb6_binary import VB6Reader, find_2d_dyn_array_descriptors

REPO_ROOT = Path(__file__).resolve().parents[1]
ARCHIVES_ROOT = REPO_ROOT / "archives"


def _pack_fixed(text: str, length: int) -> bytes:
    raw = text.encode("cp1252")[:length]
    return raw.ljust(length, b" ")


def _pack_var(text: str) -> bytes:
    raw = text.encode("cp1252")
    return struct.pack("<H", len(raw)) + raw


class TestVB6BinaryAndIni(unittest.TestCase):
    """Low-level VB6 serialization primitives and tolerant INI utilities."""

    def test_vb6_reader_primitives_and_eof_tolerance(self) -> None:
        buf = bytearray()
        buf += struct.pack("<Bhhid", 42, -1, -1234, 987654, 12.5)
        buf += _pack_fixed("Sword", 10)
        buf += _pack_var("music1.mid")
        buf += struct.pack("<Hiiii", 2, 20, 0, 15, 0)

        r = VB6Reader(bytes(buf))
        self.assertEqual(r.byte(), 42)
        self.assertTrue(r.boolean())
        self.assertEqual(r.integer(), -1234)
        self.assertEqual(r.long(), 987654)
        self.assertAlmostEqual(r.double(), 12.5)
        self.assertEqual(r.fixed_str(10), "Sword")
        self.assertEqual(r.var_str(), "music1.mid")
        self.assertEqual(r.dyn_array_desc(), [(20, 0), (15, 0)])
        self.assertTrue(r.eof)
        # EOF-tolerant readers return defaults without raising
        self.assertEqual(r.long_or(77), 77)
        self.assertEqual(r.byte_or(9), 9)
        self.assertEqual(r.var_str_or("fallback"), "fallback")

    def test_find_2d_dyn_array_descriptors(self) -> None:
        prefix = b"\x00" * 40
        desc = struct.pack("<Hiiii", 2, 31, 0, 31, 0)
        hits = find_2d_dyn_array_descriptors(prefix + desc + b"\x00" * 100)
        self.assertEqual(len(hits), 1)
        self.assertEqual((hits[0].offset, hits[0].width, hits[0].height), (40, 31, 31))

    def test_ini_reader_comments_spacing_and_ids(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "sample.ini"
            p.write_bytes(
                b"; comment\n// slash comment\n[INIT]\nMaxClasses = 2 \n[CLASS0]\nName= Hero \nSTR= 10\n"
            )
            ini = read_ini_file(p)
            self.assertEqual(ini_int(ini, "init", "maxclasses"), 2)
            self.assertEqual(ini_str(ini, "CLASS0", "Name"), "Hero")
            self.assertEqual(ini_int(ini, "class0", "str"), 10)
        self.assertEqual(extract_numeric_id("map142.dat"), 142)
        self.assertEqual(extract_numeric_id("spells17.dat"), 17)
        self.assertEqual(extract_numeric_id("9.dat"), 9)
        self.assertIsNone(extract_numeric_id("options.ini"))
        self.assertIsNone(extract_numeric_id("map2\N{SUPERSCRIPT THREE}.dat"))

    def test_damaged_section_names_are_skipped(self) -> None:
        """A superscript counts as a digit in Python, but not as a number."""
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "items.ini").write_bytes(
                b"[ITEM1]\nName=Sword\nType=1\n[ITEM2\xb33]\nName=Axe\nType=1\n"
            )
            game = parse_legacy_project(td, variant_override=EngineVariant.MS303)
        self.assertEqual([item.name for item in game.items.values()], ["Sword"])


class TestSyntheticBinarySchemas(unittest.TestCase):
    """Exact byte-layout roundtrips for formats without shipped .dat fixtures & transpose proofs."""

    def test_tile_order_transpose_family_a_vs_family_c(self) -> None:
        """Verify row-major (Family A/B) vs column-major (Family C) never transposes (x=11, y=3)."""
        with tempfile.TemporaryDirectory() as td:
            # 1. Family A (MS 3.0.3): 16x12 row-major, tile at (x=11, y=3)
            ms3_root = Path(td) / "ms3_game"
            (ms3_root / "maps").mkdir(parents=True)
            for fn in ("items.ini", "npcs.ini", "classes.ini", "shops.ini", "spells.ini"):
                (ms3_root / fn).write_text("", encoding="cp1252")
            hdr = (
                _pack_fixed("AsymMS3", 20)
                + struct.pack("<iBhhhhBhBBBB", 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)
            )
            self.assertEqual(len(hdr), 40)
            tile_bytes = bytearray()
            for y in range(12):
                for x in range(16):
                    if (x, y) == (11, 3):
                        tile_bytes += struct.pack("<hhhhBhhh", 25, 0, 0, 0, 2, 7, 4, 5)
                    else:
                        tile_bytes += b"\x00" * 15
            (ms3_root / "maps" / "map1.dat").write_bytes(hdr + bytes(tile_bytes) + b"\x00" * 5)

            proj_a = parse_legacy_project(ms3_root)
            self.assertEqual(proj_a.profile.variant, EngineVariant.MS303)
            m_a = proj_a.maps[1]
            t_hit = m_a.tile_at(11, 3)
            t_swap = m_a.tile_at(3, 11)
            self.assertIsNotNone(t_hit)
            self.assertIn("Ground", t_hit.layers)
            self.assertEqual(t_hit.layers["Ground"].raw_tile_index, 25)
            self.assertEqual((t_hit.layers["Ground"].tile_x, t_hit.layers["Ground"].tile_y), (4, 3))
            self.assertEqual(t_hit.attr.kind, TileAttrType.WARP)
            self.assertEqual((t_hit.attr.warp_map, t_hit.attr.warp_x, t_hit.attr.warp_y), (7, 4, 5))
            self.assertEqual(t_swap.layers, {})

            # 2. Family C (EO 2.0): 15x12 column-major, tile at (x=11, y=3) + DirBlock + (0,0) filter
            eo_root = Path(td) / "eo2_game"
            (eo_root / "data" / "maps").mkdir(parents=True)
            (eo_root / "data" / "classes.ini").write_text("[INIT]\nMaxClasses=0\n", encoding="cp1252")
            eo_hdr = (
                _pack_fixed("AsymEO2", 20)
                + _pack_fixed("theme.mid", 20)
                + struct.pack("<iBiiiiiBBBB", 1, 0, 0, 0, 0, 0, 0, 0, 0, 14, 11)
            )
            self.assertEqual(len(eo_hdr), 69)
            eo_tiles = bytearray()
            for x in range(15):
                for y in range(12):
                    if (x, y) == (11, 3):
                        # Layer 1 (Ground) = (tx=5, ty=2, tileset=3), others 0; DirBlock = 0x02|0x08 (Up+Left)
                        layers_raw = struct.pack("<iii", 5, 2, 3) + (b"\x00" * 48)
                        eo_tiles += layers_raw + struct.pack("<BiiiB", 1, 0, 0, 0, 0x0A)
                    elif (x, y) == (0, 0):
                        # (tx=0, ty=0, tileset=1) MUST be filtered out by EO zero-tile rule!
                        layers_raw = struct.pack("<iii", 0, 0, 1) + (b"\x00" * 48)
                        eo_tiles += layers_raw + struct.pack("<BiiiB", 0, 0, 0, 0, 0)
                    else:
                        eo_tiles += b"\x00" * 74
            (eo_root / "data" / "maps" / "map1.dat").write_bytes(eo_hdr + bytes(eo_tiles) + b"\x00" * 120)

            proj_c = parse_legacy_project(eo_root)
            self.assertEqual(proj_c.profile.variant, EngineVariant.ECLIPSE_ORIGINS_20)
            m_c = proj_c.maps[1]
            c_hit = m_c.tile_at(11, 3)
            c_swap = m_c.tile_at(3, 11)
            c_zero = m_c.tile_at(0, 0)
            self.assertIn("Ground", c_hit.layers)
            self.assertEqual(
                (c_hit.layers["Ground"].tileset, c_hit.layers["Ground"].tile_x, c_hit.layers["Ground"].tile_y),
                (3, 5, 2),
            )
            # DirBlock 0x0A (bits 1 & 3) normalized >> 1 -> 0x05 (Up=0x01 | Left=0x04)
            self.assertEqual(c_hit.dir_block, 0x05)
            self.assertEqual(c_hit.attr.kind, TileAttrType.BLOCKED)
            self.assertEqual(c_swap.layers, {})
            self.assertEqual(c_zero.layers, {})

    def test_elysium_diamond_binary_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "ed_game"
            for sub in ("maps", "items", "npcs", "shops", "spells", "Classes", "speech"):
                (root / sub).mkdir(parents=True)
            (root / "Data.ini").write_text("[CONFIG]\nGameName=ElysiumTest\nScrolling=0\n", encoding="cp1252")
            (root / "Classes" / "info.ini").write_text("[INFO]\nMaxClasses=1\n", encoding="cp1252")
            (root / "Classes" / "Class1.ini").write_text(
                "[CLASS]\nName=Knight\nMaleSprite=2\nFemaleSprite=3\nSTR=8\nDEF=6\nMAP=1\nX=5\nY=5\n",
                encoding="cp1252",
            )

            # Map (20x14, Long[9] sets)
            m_buf = bytearray()
            m_buf += _pack_fixed("Elysium Town", 40)
            m_buf += struct.pack("<iBiiii", 3, 1, 2, 0, 0, 0)
            m_buf += _pack_var("town.mid")
            m_buf += struct.pack("<iBBiB", 1, 2, 3, 0, 0)
            m_buf += struct.pack("<Hiiii", 2, 20, 0, 14, 0)
            for y in range(14):
                for x in range(20):
                    if (x, y) == (4, 2):
                        m_buf += struct.pack("<9i", 30, 0, 0, 0, 0, 0, 0, 0, 0)
                        m_buf += struct.pack("<B3i", 14, 0, 0, 0)  # SIGN
                        m_buf += _pack_var("Welcome!") + _pack_var("") + _pack_var("")
                        m_buf += struct.pack("<i", 0)
                        m_buf += struct.pack("<9i", 2, 0, 0, 0, 0, 0, 0, 0, 0)
                    else:
                        m_buf += struct.pack("<9iB3iHHH10i", *([0] * 26))
            m_buf += struct.pack("<15i", 1, *([0] * 14))
            m_buf += struct.pack("<Bii", 1, 6, 7) + (struct.pack("<Bii", 0, 0, 0) * 14)
            (root / "maps" / "map1.dat").write_bytes(bytes(m_buf))

            # Item (244B)
            it_buf = (
                _pack_fixed("Iron Blade", 20)
                + _pack_fixed("Sharp.", 150)
                + struct.pack("<iB3i5iB9i", 4, 1, 0, 18, 0, 5, 0, 0, 0, 0, 0, 0, 0, 0, 3, 0, 0, 0, 0, 1000)
            )
            self.assertEqual(len(it_buf), 244)
            (root / "items" / "item1.dat").write_bytes(it_buf)

            # NPC (286B)
            npc_buf = (
                _pack_fixed("Goblin", 20)
                + _pack_fixed("Grr!", 100)
                + struct.pack("<iiBB9i", 12, 30, 0, 6, 8, 4, 5, 2, 0, 80, 45, 0, 0)
                + struct.pack("<iii", 1, 1, 4)
                + (b"\x00" * (9 * 12))
            )
            self.assertEqual(len(npc_buf), 286)
            (root / "npcs" / "npc1.dat").write_bytes(npc_buf)

            # Shop (6,557B)
            sh_buf = (
                _pack_fixed("Armory", 20)
                + _pack_fixed("Hello", 100)
                + _pack_fixed("Bye", 100)
                + struct.pack("<B", 1)
                + struct.pack("<4i", 9, 50, 1, 1)
                + (b"\x00" * ((6 * 66 - 1) * 16))
            )
            self.assertEqual(len(sh_buf), 6557)
            (root / "shops" / "shop1.dat").write_bytes(sh_buf)

            # Spell (69B)
            sp_buf = _pack_fixed("Fireball", 20) + struct.pack("<8iB4i", 0, 2, 10, 3, 3, 25, 0, 0, 6, 5, 100, 1, 2)
            self.assertEqual(len(sp_buf), 69)
            (root / "spells" / "spells1.dat").write_bytes(sp_buf)

            proj = parse_legacy_project(root)
            self.assertEqual(proj.profile.variant, EngineVariant.ELYSIUM_DIAMOND)
            self.assertEqual(proj.game_name, "ElysiumTest")
            self.assertEqual(proj.maps[1].name, "Elysium Town")
            t = proj.maps[1].tile_at(4, 2)
            self.assertEqual((t.layers["Ground"].tileset, t.layers["Ground"].tile_x, t.layers["Ground"].tile_y), (2, 2, 2))
            self.assertEqual(t.attr.kind, TileAttrType.SIGN)
            self.assertEqual(t.attr.text_lines, ["Welcome!"])
            self.assertEqual((proj.maps[1].npc_spawns[0].npc_id, proj.maps[1].npc_spawns[0].x, proj.maps[1].npc_spawns[0].y), (1, 6, 7))
            self.assertEqual((proj.items[1].name, proj.items[1].damage), ("Iron Blade", 18))
            self.assertEqual((proj.npcs[1].name, proj.npcs[1].max_hp, proj.npcs[1].drops[0].chance), ("Goblin", 80, 25.0))
            self.assertEqual((proj.shops[1].name, len(proj.shops[1].trades), proj.shops[1].trades[0].cost_amount), ("Armory", 1, 50))
            self.assertEqual((proj.spells[1].name, proj.spells[1].kind, proj.spells[1].vital_delta), ("Fireball", SpellKind.DAMAGE_HP, 25))
            effect = proj.animations[proj.spells[1].spell_anim]
            self.assertEqual((effect.upper_sprite, effect.upper_frame_ms, effect.upper_loop_count), (5, 105, 1))
            self.assertEqual(proj.spells[1].sound, "magic3.wav")
            self.assertEqual(proj.classes[1].name, "Knight")

    def test_ee27_175b_vs_eclipse_stable_325b_shop_schema(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            # EE 2.7 175B shop
            ee_root = Path(td) / "ee27"
            (ee_root / "Shops").mkdir(parents=True)
            (ee_root / "Classes").mkdir(parents=True)
            (ee_root / "Classes" / "Class0.ini").write_text("[CLASS]\nName=Warrior\n", encoding="cp1252")
            sh_ee = (
                _pack_fixed("Potion Shop", 20)
                + struct.pack("<BBB", 0, 1, 1)
                + struct.pack("<hhh", 5, 250, 3)
                + (b"\x00" * (24 * 6))
                + struct.pack("<h", 1)
            )
            self.assertEqual(len(sh_ee), 175)
            (ee_root / "Shops" / "shop1.dat").write_bytes(sh_ee)
            p_ee = parse_legacy_project(ee_root)
            self.assertEqual(p_ee.profile.variant, EngineVariant.ECLIPSE_EVOLUTION_27)
            self.assertEqual(p_ee.shops[1].trades[0].item_id, 5)
            self.assertEqual(p_ee.shops[1].trades[0].cost_amount, 250)
            self.assertEqual(p_ee.shops[1].currency_item_id, 1)

            # Eclipse Stable 325B shop (Long fields > 32767!)
            es_root = Path(td) / "es_game"
            (es_root / "Shops").mkdir(parents=True)
            (es_root / "Data.ini").write_text("[CONFIG]\nGameVersion=1.1\nWalkFix=0\n", encoding="cp1252")
            sh_es = (
                _pack_fixed("Grand Bazaar", 20)
                + struct.pack("<BBB", 1, 1, 1)
                + struct.pack("<iii", 9, 100000, 1)
                + (b"\x00" * (24 * 12))
                + struct.pack("<h", 2)
            )
            self.assertEqual(len(sh_es), 325)
            (es_root / "Shops" / "shop1.dat").write_bytes(sh_es)
            p_es = parse_legacy_project(es_root)
            self.assertEqual(p_es.profile.variant, EngineVariant.ECLIPSE_STABLE)
            self.assertEqual(p_es.shops[1].trades[0].cost_amount, 100000)
            self.assertEqual(p_es.shops[1].currency_item_id, 2)

    def test_eo_432_item_type_shift_and_232b_npc(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "eo432"
            (root / "data" / "items").mkdir(parents=True)
            (root / "data" / "npcs").mkdir(parents=True)
            (root / "options.ini").write_text("[OPTIONS]\nGame_Name=EO432Test\nDataFolder=default\n", encoding="cp1252")

            # 232B NPC triggers EO 4.3.2 detection + Projectile field
            npc_232 = (
                _pack_fixed("Archer", 20)
                + _pack_fixed("Pew!", 100)
                + _pack_fixed("bow.wav", 20)
                + struct.pack("<iiBBiii5B5i", 7, 15, 0, 8, 50, 1, 5, 4, 3, 2, 5, 1, 120, 80, 0, 12, 5)
                + (b"\x00" * 41)
                + struct.pack("<i", 9)  # Projectile = 9
            )
            self.assertEqual(len(npc_232), 232)
            (root / "data" / "npcs" / "npc1.dat").write_bytes(npc_232)

            # EO 4.3.2 shifted item types: 5=RING, 9=CONSUME, 11=CURRENCY, 13=FURNITURE
            def make_eo4_item(name: str, raw_type: int, d2: int = 0) -> bytes:
                base = (
                    _pack_fixed(name, 20)
                    + _pack_fixed("desc", 255)
                    + _pack_fixed("None.", 20)
                    + struct.pack("<iB3i3iBi5BBiiB5B6iB", 1, raw_type, 0, d2, 0, 0, 0, 0, 0, 10, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 25, 0, 0, 0, 0)
                )
                return base + struct.pack("<Bii32i", 1, 0, 0, *([0] * 32))

            (root / "data" / "items" / "item1.dat").write_bytes(make_eo4_item("Ruby Ring", 5, 7))
            (root / "data" / "items" / "item2.dat").write_bytes(make_eo4_item("Elixir", 9))
            (root / "data" / "items" / "item3.dat").write_bytes(make_eo4_item("Gold", 11))
            (root / "data" / "items" / "item4.dat").write_bytes(make_eo4_item("Oak Table", 13))

            proj = parse_legacy_project(root)
            self.assertEqual(proj.profile.variant, EngineVariant.ECLIPSE_ORIGINS_432)
            self.assertEqual([kind for kind, *_ in proj.npcs[1].lost], ["Monster that shoots"])
            self.assertEqual((proj.items[1].kind, proj.items[1].equip_slot, proj.items[1].defense), (ItemKind.EQUIPMENT, EquipSlot.RING, 7))
            self.assertEqual(proj.items[2].kind, ItemKind.CONSUMABLE)
            self.assertEqual(proj.items[3].kind, ItemKind.CURRENCY)
            self.assertEqual(proj.items[4].kind, ItemKind.FURNITURE)

    def test_eclipse_worlds_127_numeric_binary_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "ew127"
            for sub in ("maps", "items", "npcs", "shops", "spells", "resources", "animations", "classes"):
                (root / "data" / sub).mkdir(parents=True)

            # Map 1.dat (191B hdr + 10x8 * 46B + 400B NPCs)
            w, h = 10, 8
            m_hdr = (
                _pack_fixed("EW Plains", 21)
                + _pack_fixed("plains.ogg", 50)
                + _pack_fixed("wind.ogg", 50)
                + struct.pack("<iB4iiBB10iBBB", 2, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 4, 0, 0, 0, 0, w - 1, h - 1, 1)
            )
            self.assertEqual(len(m_hdr), 191)
            tiles = bytearray()
            for x in range(w):
                for y in range(h):
                    if (x, y) == (3, 2):
                        layers = struct.pack("<hhB", 4, 5, 2) + (b"\x00" * 20)
                        tiles += layers + bytes([1, 0, 0, 0, 0]) + struct.pack("<Biii", 13, 0, 0, 0) + _pack_var("bell.wav") + b"\x04"
                    else:
                        tiles += (b"\x00" * 30) + struct.pack("<BiiiHB", 0, 0, 0, 0, 0, 0)
            npcs = struct.pack("<ii", 1, 0) + (b"\x00" * (49 * 8))
            (root / "data" / "maps" / "1.dat").write_bytes(m_hdr + bytes(tiles) + npcs)

            # Class 1.dat (471B)
            c_buf = (
                _pack_fixed("Paladin", 21)
                + struct.pack("<5hhh", 7, 8, 4, 3, 6, 1, 2)
                + struct.pack("<35i", 1, *([0] * 34))
                + struct.pack("<35i", 5, *([0] * 34))
                + struct.pack("<35i", 1, *([0] * 34))
                + struct.pack("<BhhihBBBBB", 0, 1, 2, 0, 1, 3, 4, 1, 0, 0)
            )
            self.assertEqual(len(c_buf), 471)
            (root / "data" / "classes" / "1.dat").write_bytes(c_buf)

            # Item 1.dat (417B): EQUIPMENT + EquipSlot=5 (Gloves)
            it_buf = (
                _pack_fixed("Iron Gauntlets", 21)
                + _pack_fixed("Heavy.", 256)
                + _pack_fixed("equip.wav", 50)
                + struct.pack(
                    "<hBBhhh5Bi5hBiiB5h6iBBhhBBBBBhBhB",
                    8, 1, 5, 0, 9, 0,
                    0, 0, 1, 0, 0,
                    50,
                    2, 0, 0, 0, 0,
                    1,
                    0, 0, 0,
                    0, 0, 0, 0, 0,
                    0, 12, 0, 0, 0, 0,
                    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
                )
            )
            self.assertEqual(len(it_buf), 417)
            (root / "data" / "items" / "1.dat").write_bytes(it_buf)

            # Resource 1.dat (160B)
            res_buf = (
                _pack_fixed("Oak Tree", 21)
                + _pack_fixed("Chopped!", 21)
                + _pack_fixed("Stump.", 21)
                + _pack_fixed("Missed.", 21)
                + _pack_fixed("chop.wav", 50)
                + struct.pack("<BhBBiiBBiiBBB", 1, 15, 2, 3, 1, 0, 1, 3, 30, 0, 0, 0, 1)
            )
            self.assertEqual(len(res_buf), 160)
            (root / "data" / "resources" / "1.dat").write_bytes(res_buf)

            # Animation 1.dat (103B)
            an_buf = _pack_fixed("Slash", 21) + _pack_fixed("slash.wav", 50) + struct.pack("<8i", 0, 2, 1, 5, 1, 1, 80, 60)
            self.assertEqual(len(an_buf), 103)
            (root / "data" / "animations" / "1.dat").write_bytes(an_buf)

            proj = parse_legacy_project(root)
            self.assertEqual(proj.profile.variant, EngineVariant.ECLIPSE_WORLDS_127)
            m = proj.maps[1]
            self.assertEqual((m.name, m.panorama, m.bgs), ("EW Plains", 4, "wind.ogg"))
            t = m.tile_at(3, 2)
            self.assertEqual((t.layers["Ground"].tileset, t.layers["Ground"].tile_x, t.layers["Ground"].tile_y, t.layers["Ground"].autotile), (2, 4, 5, 1))
            self.assertEqual((t.attr.kind, t.attr.sound_file), (TileAttrType.SOUND, "bell.wav"))
            self.assertEqual(t.dir_block, 0x02)  # 0x04 >> 1 = Down
            self.assertEqual((proj.classes[1].name, proj.classes[1].start_items), ("Paladin", [(1, 5)]))
            self.assertEqual((proj.items[1].name, proj.items[1].equip_slot, proj.items[1].defense), ("Iron Gauntlets", EquipSlot.GLOVES, 9))
            self.assertEqual((proj.resources[1].name, proj.resources[1].reward_max), ("Oak Tree", 3))
            self.assertEqual((proj.animations[1].name, proj.animations[1].upper_frames), ("Slash", 5))


@unittest.skipUnless(ARCHIVES_ROOT.is_dir(), "Real unpacked archives directory not present")
class TestRealArchiveFixtures(unittest.TestCase):
    """End-to-end auto-detection, binary probing, and parsing on real archived MORPGs."""

    def test_vb6_probe_on_compiled_only_releases(self) -> None:
        # PlayerWorlds 1.4.2
        pw_probe = probe_target(ARCHIVES_ROOT / "engines" / "playerworlds_1.4.2")
        self.assertTrue(any(e.is_vb6 for e in pw_probe.executables))
        self.assertTrue(any("MSVBVM60.DLL" in e.runtime_imports for e in pw_probe.executables))
        self.assertTrue(any("compiled-only" in n.lower() for n in pw_probe.modernization_notes))

        # Total Eclipse 1.0: detects VB6 .exe AND 18B 31x31 map descriptor at offset 74
        te_probe = probe_target(ARCHIVES_ROOT / "engines" / "eclipsetotal_1.0")
        self.assertTrue(any(e.is_vb6 for e in te_probe.executables))
        self.assertTrue(
            any(
                d["offset"] == 74 and d["width"] == 31 and d["height"] == 31
                for fp in te_probe.dat_fingerprints
                for d in fp.detected_2d_descriptors
            )
        )

        # Eclipse Origins 4.3.4 compiled release
        eo434_probe = probe_target(ARCHIVES_ROOT / "community" / "eclipseorigins_4.3.4_release")
        self.assertTrue(any(e.is_vb6 for e in eo434_probe.executables))
        self.assertTrue(len(eo434_probe.dat_fingerprints) >= 5)

    def test_family_a_real_archives(self) -> None:
        # PlayerWorlds 1.4.2 (recovers populated client map1.dat + StartAreas + Archangel scripts!)
        pw = parse_legacy_project(ARCHIVES_ROOT / "engines" / "playerworlds_1.4.2")
        self.assertEqual(pw.profile.family, EngineFamily.FAMILY_A)
        self.assertEqual(pw.profile.variant, EngineVariant.PLAYERWORLDS_142)
        self.assertTrue(pw.profile.compiled_only)
        self.assertEqual(pw.profile.tileset_columns, 7)
        self.assertIn(1, pw.maps)
        self.assertEqual(pw.maps[1].name, "1.3 iz da shyt!")
        self.assertEqual(sum(1 for t in pw.maps[1].tiles if t.layers), 192)
        self.assertGreaterEqual(len(pw.classes), 3)
        self.assertGreaterEqual(len(pw.scripts), 2)
        self.assertEqual(len(pw.warnings), 1)
        self.assertIn("without source code", pw.warnings[0])

        # Midgard Classic (146 real populated maps across Classic Server + Midgard Client!)
        mg = parse_legacy_project(ARCHIVES_ROOT / "games" / "midgard_classic")
        self.assertEqual(mg.profile.variant, EngineVariant.MIDGARD_CLASSIC)
        self.assertTrue(mg.profile.compiled_only)
        self.assertGreaterEqual(len(mg.maps), 140)
        self.assertEqual(mg.maps[1].name, "Creation Temple")
        self.assertEqual(mg.maps[2].name, "Ruse Field")
        self.assertGreaterEqual(len(mg.classes), 6)
        self.assertEqual(len(mg.warnings), 1)
        self.assertIn("without source code", mg.warnings[0])

        # Mirage Source 3.0.3 (full populated INI database)
        ms3 = parse_legacy_project(ARCHIVES_ROOT / "engines" / "ms303")
        self.assertEqual(ms3.profile.variant, EngineVariant.MS303)
        self.assertGreater(len(ms3.items), 150)
        self.assertGreater(len(ms3.npcs), 100)
        self.assertGreater(len(ms3.shops), 40)
        self.assertGreater(len(ms3.spells), 50)
        self.assertGreater(len(ms3.classes), 15)
        self.assertEqual(ms3.warnings, [])

        # Konfuze Classic (calls SetMaskColorFromPixel(0, 0) with #26EF0B corners)
        kf = parse_legacy_project(ARCHIVES_ROOT / "engines" / "konfuze_classic")
        self.assertEqual(kf.profile.variant, EngineVariant.KONFUZE_CLASSIC)
        self.assertEqual(kf.profile.transparency_mode, TransparencyMode.AUTO_TOP_LEFT)
        self.assertGreaterEqual(len(kf.maps), 2)
        self.assertGreaterEqual(len(kf.npcs), 1)
        self.assertEqual(kf.warnings, [])

        # Elysium Diamond 3.2.0
        ed = parse_legacy_project(ARCHIVES_ROOT / "engines" / "elysiumdiamond_3.2.0")
        self.assertEqual(ed.profile.variant, EngineVariant.ELYSIUM_DIAMOND)
        self.assertEqual((ed.profile.map_width, ed.profile.map_height), (20, 14))
        self.assertEqual(ed.profile.tileset_columns, 14)
        self.assertGreaterEqual(len(ed.classes), 3)
        self.assertEqual(ed.warnings, [])

    def test_family_b_real_archives(self) -> None:
        # Total Eclipse 1.0 (compiled-only, 31x31 EE1.0 map + 32x64 sprites)
        te = parse_legacy_project(ARCHIVES_ROOT / "engines" / "eclipsetotal_1.0")
        self.assertEqual(te.profile.family, EngineFamily.FAMILY_B)
        self.assertEqual(te.profile.variant, EngineVariant.TOTAL_ECLIPSE_10)
        self.assertTrue(te.profile.compiled_only)
        self.assertEqual((te.profile.sprite_width, te.profile.sprite_height), (32, 64))
        self.assertIn(1, te.maps)
        self.assertEqual((te.maps[1].width, te.maps[1].height), (31, 31))
        self.assertGreaterEqual(len(te.classes), 4)
        self.assertEqual(te.warnings, [])

        # Eclipse Evolution 2.7 & 2.8
        for ver, expected in (("eclipseevolution_2.7", EngineVariant.ECLIPSE_EVOLUTION_27), ("eclipseevolution_2.8", EngineVariant.ECLIPSE_EVOLUTION_28)):
            ee = parse_legacy_project(ARCHIVES_ROOT / "engines" / ver)
            self.assertEqual(ee.profile.variant, expected)
            self.assertEqual(ee.profile.tileset_columns, 14)
            self.assertGreaterEqual(len(ee.classes), 1)
            self.assertEqual(ee.warnings, [])

        # Eclipse Stable (populated 31x31 map + items + NPC + spell + 42 modular .ess scripts)
        es = parse_legacy_project(ARCHIVES_ROOT / "engines" / "eclipsestable")
        self.assertEqual(es.profile.variant, EngineVariant.ECLIPSE_STABLE)
        self.assertIn(1, es.maps)
        self.assertEqual(sum(1 for t in es.maps[1].tiles if t.layers), 961)
        self.assertGreaterEqual(len(es.items), 4)
        self.assertEqual(es.items[1].name, "Fire Sabre")
        self.assertGreaterEqual(len(es.npcs), 1)
        self.assertGreaterEqual(len(es.spells), 1)
        self.assertGreaterEqual(len(es.scripts), 40)
        self.assertEqual(es.warnings, [])

        # Eight Destinies (60 populated maps, 193 items, 34 NPCs, 8 shops, 3 spells, 8 classes)
        e8 = parse_legacy_project(ARCHIVES_ROOT / "games" / "eight_destinies")
        self.assertEqual(e8.profile.variant, EngineVariant.EIGHT_DESTINIES)
        self.assertGreaterEqual(len(e8.maps), 50)
        self.assertGreaterEqual(len(e8.items), 190)
        self.assertEqual(e8.items[1].kind, ItemKind.CURRENCY)
        self.assertEqual(e8.items[10].name, "Great Sword")
        self.assertEqual(e8.items[10].damage, 46)
        self.assertEqual(e8.items[100].equip_slot, EquipSlot.RING)
        lost = [kind for item in e8.items.values() for kind, *_ in item.lost]
        self.assertEqual((lost.count("Bow"), lost.count("Elemental power")), (6, 20))
        bolt = e8.spells[3]
        self.assertEqual((bolt.name, e8.animations[bolt.spell_anim].upper_sprite), ("Magic Bolt", 8))
        self.assertGreaterEqual(len(e8.npcs), 30)
        self.assertGreaterEqual(len(e8.shops), 8)
        self.assertEqual(len(e8.shops[1].trades), 60)
        self.assertEqual(e8.warnings, [])

    def test_family_c_real_archives(self) -> None:
        # Eclipse Origins 2.0
        eo2 = parse_legacy_project(ARCHIVES_ROOT / "engines" / "eclipseorigins_2.0")
        self.assertEqual(eo2.profile.variant, EngineVariant.ECLIPSE_ORIGINS_20)
        self.assertTrue(eo2.profile.zero_tile_transparent)
        self.assertEqual(eo2.maps[1].name, "Random Forest")
        self.assertEqual((eo2.maps[1].width, eo2.maps[1].height), (15, 12))
        self.assertEqual(len(eo2.items), 5)
        self.assertEqual(eo2.npcs[1].name, "Angel")
        self.assertEqual(eo2.warnings, [])

        # Eclipse Origins 2.3 (companion *_eventdata.dat!)
        eo23 = parse_legacy_project(ARCHIVES_ROOT / "engines" / "eclipseorigins_2.3")
        self.assertEqual(eo23.profile.variant, EngineVariant.ECLIPSE_ORIGINS_23)
        self.assertTrue(eo23.profile.zero_tile_transparent)
        self.assertEqual(eo23.maps[1].name, "Tutorial Jail")
        self.assertEqual(eo23.maps[1].event_count, 16)
        self.assertEqual(eo23.maps[2].name, "Tutorial Town")
        self.assertEqual(len(eo23.shops), 2)
        self.assertEqual(len(eo23.animations), 8)
        self.assertEqual(eo23.warnings, [])

        # Eclipse Origins 3.0 (PNG alpha + Autotiles + Data4; renders (0,0) when Tileset > 0)
        eo3 = parse_legacy_project(ARCHIVES_ROOT / "engines" / "eclipseorigins_3.0")
        self.assertEqual(eo3.profile.variant, EngineVariant.ECLIPSE_ORIGINS_30)
        self.assertFalse(eo3.profile.zero_tile_transparent)
        self.assertEqual(eo3.profile.transparency_mode, TransparencyMode.ALPHA)
        self.assertGreaterEqual(len(eo3.maps), 5)
        self.assertGreaterEqual(len(eo3.npcs), 4)
        self.assertEqual(eo3.warnings, [])

        # Eclipse Origins 4.2.2 (mixed-era 374B/511B items, 187B/228B NPCs, ExTile maps, 699 (0,0) tiles!)
        eo422 = parse_legacy_project(ARCHIVES_ROOT / "engines" / "eclipseorigins_4.2.2")
        self.assertEqual(eo422.profile.variant, EngineVariant.ECLIPSE_ORIGINS_422)
        self.assertFalse(eo422.profile.zero_tile_transparent)
        self.assertGreaterEqual(len(eo422.maps), 7)
        self.assertEqual(eo422.maps[1].name, "Tutorial Prison")
        eo422_zero_tiles = sum(
            1
            for m in eo422.maps.values()
            for t in m.tiles
            for l in t.layers.values()
            if l.tile_x == 0 and l.tile_y == 0
        )
        self.assertGreaterEqual(eo422_zero_tiles, 600)
        self.assertEqual(eo422.npcs[1].name, "Green Slime")
        self.assertEqual(eo422.npcs[1].max_hp, 25)
        self.assertEqual(eo422.warnings, [])

        # Eclipse Origins 4.3.2 (source-only detection)
        eo432_prof = detect_engine(ARCHIVES_ROOT / "engines" / "eclipseorigins_4.3.2")
        self.assertEqual(eo432_prof.variant, EngineVariant.ECLIPSE_ORIGINS_432)
        self.assertFalse(eo432_prof.zero_tile_transparent)

        # Eclipse Origins 4.3.4 compiled release (map1.dat has 500 (0,0) grass tiles on Tileset=1!)
        eo434 = parse_legacy_project(ARCHIVES_ROOT / "community" / "eclipseorigins_4.3.4_release")
        self.assertEqual(eo434.profile.variant, EngineVariant.ECLIPSE_ORIGINS_434)
        self.assertFalse(eo434.profile.zero_tile_transparent)
        self.assertTrue(eo434.profile.compiled_only)
        self.assertEqual(sum(1 for t in eo434.maps[1].tiles if t.layers), 500)
        self.assertEqual(eo434.items[1].name, "Gold Coin(s)")
        self.assertEqual(eo434.items[1].kind, ItemKind.CURRENCY)
        self.assertEqual(eo434.items[2].name, "Wooden Sword")
        self.assertEqual(eo434.items[2].equip_slot, EquipSlot.WEAPON)
        self.assertEqual(eo434.items[11].kind, ItemKind.CONSUMABLE)
        self.assertEqual(eo434.npcs[1].name, "Bat")
        self.assertEqual(eo434.npcs[1].max_hp, 100)
        self.assertEqual(eo434.warnings, [])

        # Eclipse Worlds 1.2.7 (detection + PNG alpha + 5-col square anim layout)
        ew_prof = detect_engine(ARCHIVES_ROOT / "engines" / "eclipseworlds_1.2.7")
        self.assertEqual(ew_prof.variant, EngineVariant.ECLIPSE_WORLDS_127)
        self.assertFalse(ew_prof.zero_tile_transparent)
        self.assertEqual(ew_prof.animation_layout, "grid_5col_square")

        # Crystalshire DE
        csde = parse_legacy_project(ARCHIVES_ROOT / "games" / "crystalshire_de")
        self.assertEqual(csde.profile.variant, EngineVariant.CRYSTALSHIRE_DE)
        self.assertFalse(csde.profile.zero_tile_transparent)
        self.assertEqual(csde.profile.animation_layout, "grid_5col_192")
        self.assertGreaterEqual(len(csde.classes), 3)
        self.assertEqual(csde.warnings, [])

        # Crystalshire Updated (split map.ini + 87B/tile map.dat + 394B items + 557B NPCs)
        csu = parse_legacy_project(ARCHIVES_ROOT / "community" / "crystalshire_updated")
        self.assertEqual(csu.profile.variant, EngineVariant.CRYSTALSHIRE_UPDATED)
        self.assertFalse(csu.profile.zero_tile_transparent)
        self.assertIn(1, csu.maps)
        self.assertEqual((csu.maps[1].width, csu.maps[1].height), (41, 41))
        self.assertEqual(sum(1 for t in csu.maps[1].tiles if t.layers), 1681)
        self.assertEqual(len(csu.maps[1].npc_spawns), 13)
        self.assertEqual(csu.items[1].name, "Espada de Madeira")
        self.assertEqual(csu.items[1].damage, 3)
        self.assertEqual(csu.items[2].kind, ItemKind.CURRENCY)
        self.assertEqual(csu.npcs[1].name, "ABELHA")
        self.assertEqual(csu.npcs[1].max_hp, 4)
        self.assertEqual(csu.warnings, [])

        # Skywyre 3 (3x4 RMVX sprites + 25x19 map including (0,0) tiles + 12 classes)
        sky = parse_legacy_project(ARCHIVES_ROOT / "games" / "skywyre_3")
        self.assertEqual(sky.profile.variant, EngineVariant.SKYWYRE_3)
        self.assertFalse(sky.profile.zero_tile_transparent)
        self.assertEqual(sky.profile.sprite_layout, SpriteLayout.PER_FILE_RMVX_3X4)
        self.assertEqual(sky.maps[1].name, "The Beginning")
        self.assertGreaterEqual(sum(1 for t in sky.maps[1].tiles if t.layers), 275)
        self.assertEqual(len(sky.classes), 12)
        self.assertEqual(sky.warnings, [])

        # Eclipse: The Final Frontier (6-stat items/NPCs + 45x31 map + 18 events)
        eff = parse_legacy_project(ARCHIVES_ROOT / "community" / "eclipse_the_final_frontier")
        self.assertEqual(eff.profile.variant, EngineVariant.FINAL_FRONTIER)
        self.assertFalse(eff.profile.zero_tile_transparent)
        self.assertEqual(eff.maps[2].name, "Tutorial Town")
        self.assertEqual((eff.maps[2].width, eff.maps[2].height), (45, 31))
        self.assertEqual(eff.npcs[1].name, "Chicken")
        self.assertEqual((eff.npcs[1].max_hp, eff.npcs[1].exp, eff.npcs[1].damage), (50, 70, 16))
        self.assertEqual((eff.npcs[1].drops[0].quantity, eff.npcs[1].drops[0].spread), (13, 0.2))
        self.assertEqual((eff.items[2].name, eff.items[2].damage), ("Starter Sword", 4))
        self.assertEqual(eff.items[2].lost[0][0], "Combat skill")
        self.assertEqual((eff.items[3].name, eff.items[3].add_hp), ("Onion", 14))
        self.assertEqual(eff.warnings, [])

    def test_non_standard_derivatives_reject_corrupt_maps_cleanly(self) -> None:
        """ms4dmba, robin.pokemon_origins, and deloria must not emit bogus 1x1 maps or warning spam."""
        for rel, forced_variant in (
            ("engines/ms4dmba", EngineVariant.ECLIPSE_ORIGINS_20),
            ("games/robin.pokemon_origins", EngineVariant.ECLIPSE_ORIGINS_20),
            ("games/deloria", EngineVariant.ECLIPSE_EVOLUTION_27),
        ):
            target = ARCHIVES_ROOT / rel
            if not target.is_dir():
                continue
            # Auto-detect cleanly reports UNKNOWN without false misclassification
            auto_proj = parse_legacy_project(target)
            self.assertEqual(auto_proj.profile.family, EngineFamily.UNKNOWN)
            self.assertEqual(len(auto_proj.maps), 0)
            self.assertLessEqual(len(auto_proj.warnings), 1)

            # Even under explicit variant override, reject mismatched binary maps cleanly
            forced_proj = parse_legacy_project(target, variant_override=forced_variant)
            self.assertEqual(len(forced_proj.maps), 0)
            self.assertLessEqual(len(forced_proj.warnings), 1)


if __name__ == "__main__":
    unittest.main()
