"""What players see and hear when something happens: spell effects, hits, doors, warps."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from helpers import ConversionTestCase, Converted, make_game, make_manifest, make_map, put
from openecliptic.assets import convert_assets
from openecliptic.detect import detect_engine
from openecliptic.intersect import SQL_GUID_EMPTY
from openecliptic.ir import (
    EngineVariant,
    EquipSlot,
    ItemKind,
    LegacyAnimation,
    LegacyClass,
    LegacyItem,
    LegacyNpc,
    LegacyProject,
    LegacyResource,
    LegacySpell,
    SpellKind,
    TileAttrType as T,
)
from openecliptic.parsers.engine_rules import add_spell_effect, apply_engine_rules

SOUNDS = ("ding", "boom", "sword", "pain", "key", "warp")
MANIFEST = {
    "sounds": {f"{name}.wav": f"{name}.wav" for name in SOUNDS},
    "animations": {1: "1.png", 2: "2.png"},
}
FLASH = LegacyAnimation(1, "Flash", lower_sprite=1)
BLAST = LegacyAnimation(2, "Blast", sound="Boom.wav", lower_sprite=2)


def weapon(index: int, name: str, **fields: object) -> LegacyItem:
    return LegacyItem(
        index, name, kind=ItemKind.EQUIPMENT, equip_slot=EquipSlot.WEAPON, damage=5, **fields
    )


class EffectTestCase(ConversionTestCase):
    def convert_with_sounds(self, game: LegacyProject) -> Converted:
        game.animations = game.animations or {1: FLASH, 2: BLAST}
        return self.convert(game, make_manifest(**MANIFEST))

    def shown(self, game: Converted, table: str, name: str, column: str) -> str:
        """The name of the animation in a column, or an empty string."""
        value = game.row(table, name)[column]
        return "" if value == SQL_GUID_EMPTY else game.name("Animations", value)


class TestSoundsOfRecords(EffectTestCase):
    def test_picture_and_sound_come_together(self) -> None:
        """The old servers send them apart, Intersect plays a sound with its animation."""
        npcs = {
            1: LegacyNpc(1, "Bee", sound="Ding.wav"),
            2: LegacyNpc(2, "Wasp", sound="Ding.wav", animation=1),
            3: LegacyNpc(3, "Bomber", sound="boom.wav", animation=2),
            4: LegacyNpc(4, "Singer", sound="Ding.wav", animation=2),
            5: LegacyNpc(5, "Hornet", sound="ding.wav", animation=1),
            6: LegacyNpc(6, "Mime", animation=1),
        }
        game = self.convert_with_sounds(make_game(EngineVariant.ECLIPSE_ORIGINS_30, npcs=npcs))
        self.assertEqual(
            [self.shown(game, "Npcs", npc.name, "AttackAnimation") for npc in npcs.values()],
            ["Sound: ding.wav", "Flash + ding.wav", "Blast", "Blast", "Flash + ding.wav", "Flash"],
        )
        copy, silent = (game.row("Animations", n) for n in ("Flash + ding.wav", "Sound: ding.wav"))
        self.assertEqual((copy["Lower_Sprite"], copy["Sound"]), ("1.png", "ding.wav"))
        self.assertEqual((silent["Lower_Sprite"], silent["Upper_Sprite"]), ("", ""))
        self.assertEqual(game.row("Animations", "Flash")["Sound"], "")
        self.assertEqual(game.losses()["Second sound"], 1)  # The singer has two
        # Otherwise the client stops the sound together with the last picture
        self.assertEqual({row["CompleteSound"] for row in game.rows("Animations")}, {1})

    def test_spell_sounds(self) -> None:
        """Origins plays them where the spell hits, the older engines when it is cast."""
        for variant, cast, hit in (
            (EngineVariant.ECLIPSE_ORIGINS_30, "", "Flash + ding.wav"),
            (EngineVariant.ECLIPSE_STABLE, "Sound: ding.wav", "Flash"),
        ):
            bolt = LegacySpell(1, "Bolt", sound="ding.wav", spell_anim=1)
            game = self.convert_with_sounds(make_game(variant, spells={1: bolt}))
            self.assertEqual(self.shown(game, "Spells", "Bolt", "CastAnimation"), cast)
            self.assertEqual(self.shown(game, "Spells", "Bolt", "HitAnimation"), hit)

    def test_warp_spell_shows_its_effect(self) -> None:
        """Intersect shows no hit animation for warps."""
        home = LegacySpell(1, "Home", kind=SpellKind.WARP, warp_map=1, spell_anim=1)
        game = self.convert_with_sounds(
            make_game(EngineVariant.ECLIPSE_ORIGINS_30, spells={1: home})
        )
        self.assertEqual(self.shown(game, "Spells", "Home", "CastAnimation"), "Flash")

    def test_equipment(self) -> None:
        for variant, on_hit in (
            (EngineVariant.ECLIPSE_ORIGINS_30, "Flash"),
            (EngineVariant.ECLIPSE_ORIGINS_422, "Flash + ding.wav"),
        ):
            sword = weapon(1, "Sword", sound="ding.wav", animation=1)
            source = make_game(variant, items={1: sword})
            apply_engine_rules(source)
            game = self.convert_with_sounds(source)
            self.assertEqual(self.shown(game, "Items", "Sword", "AttackAnimation"), on_hit)
            triggers = json.loads(game.row("Items", "Sword")["EventTriggers"])
            self.assertEqual(sorted(triggers), ["OnEquip", "OnUnequip"])
            for event_id in triggers.values():
                (play,) = game.event(game.name("Events", event_id)).commands()
                self.assertEqual(play["File"], "ding.wav")

    def test_tree(self) -> None:
        tree = LegacyResource(1, "Tree", alive_image=1, sound="boom.wav")
        game = self.convert_with_sounds(
            make_game(EngineVariant.ECLIPSE_ORIGINS_30, resources={1: tree})
        )
        self.assertEqual(
            self.shown(game, "Resources", "Tree", "DeathAnimation"), "Sound: boom.wav"
        )


class TestSoundsOfTheEngine(EffectTestCase):
    def test_hits_doors_and_warps(self) -> None:
        """The "sound" packets of the Eclipse servers."""
        town = make_map(1, "Town")
        put(town, 3, 3, T.KEY, item_id=2)
        put(town, 4, 4, T.WARP, warp_map=1, warp_x=1, warp_y=1)
        key = LegacyItem(2, "Rusty Key", kind=ItemKind.KEY)
        source = make_game(
            EngineVariant.ECLIPSE_STABLE, [town], items={1: weapon(1, "Sword"), 2: key},
            npcs={1: LegacyNpc(1, "Rat", max_hp=5)},
        )
        apply_engine_rules(source)
        game = self.convert_with_sounds(source)
        self.assertEqual(self.shown(game, "Items", "Sword", "AttackAnimation"), "Sound: sword.wav")
        self.assertEqual(
            self.shown(game, "Classes", "Warrior", "AttackAnimation"), "Sound: sword.wav"
        )
        self.assertEqual(self.shown(game, "Npcs", "Rat", "AttackAnimation"), "Sound: pain.wav")
        self.assertEqual(game.attributes("Town")[4][4]["WarpSound"], "warp.wav")
        door = game.event_at("Town", 3, 3)
        (test,) = door.commands()
        unlock = door.commands(branch=test["BranchIds"][0])
        self.assertEqual(unlock[0]["File"], "key.wav")

    def test_silence_without_the_files(self) -> None:
        source = make_game(EngineVariant.ECLIPSE_STABLE, npcs={1: LegacyNpc(1, "Rat", max_hp=5)})
        apply_engine_rules(source)
        game = self.convert(source, make_manifest(sounds={}))
        self.assertEqual(game.rows("Animations"), [])
        self.assertFalse(any("sounds" in warning for warning in game.report.warnings))


class TestSpellEffects(EffectTestCase):
    def test_one_row_of_the_picture_for_each_spell(self) -> None:
        """BltSpell in modDirectX.bas: twelve pictures, repeated, with the clock of the client."""
        game = make_game(EngineVariant.ECLIPSE_STABLE)
        names = enumerate(("Bolt", "Storm", "Curse"), start=1)
        bolt, storm, curse = (LegacySpell(index, name) for index, name in names)
        add_spell_effect(game, bolt, 8, 40, 1)
        add_spell_effect(game, storm, 0, 0, 3, big=True)
        add_spell_effect(game, curse, 5, 40, 0)
        self.assertEqual((bolt.spell_anim, storm.spell_anim, curse.spell_anim), (1, 2, 0))
        first, second = game.animations[1], game.animations[2]
        self.assertEqual((first.name, first.lower_sprite, first.upper_sprite), ("Bolt", -1, 8))
        # The screen is drawn every 31 ms, so 40 ms are over with the second drawing
        self.assertEqual((first.upper_frame_ms, first.upper_loop_count), (62, 1))
        self.assertEqual((second.upper_sprite, second.upper_frame_ms), (1000, 31))
        self.assertEqual((second.upper_frames, second.upper_loop_count), (12, 3))

    def test_pictures(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            gfx = Path(folder) / "game" / "Client" / "GFX"
            gfx.mkdir(parents=True)
            for name, size, row in (("Spells", 32, 2), ("BigSpells", 96, 1)):
                sheet = Image.new("RGB", (12 * size, 3 * size))
                sheet.paste((250, 80, 10), (size, row * size, 2 * size, (row + 1) * size))
                sheet.save(gfx / f"{name}.bmp")
            Image.new("RGB", (384, 32)).save(gfx / "Sprites.bmp")
            manifest = convert_assets(
                detect_engine(Path(folder) / "game", EngineVariant.ECLIPSE_STABLE),
                Path(folder) / "out", skip_audio=True, color_key="black",
            )
            self.assertEqual(manifest.animations, {2: "2.png", 1001: "1001.png"})
            self.assertEqual(manifest.animation_grids["1001.png"], (12, 1))
            with Image.open(Path(folder) / "out" / "animations" / "1001.png") as strip:
                self.assertEqual(strip.size, (12 * 96, 96))
                self.assertEqual(strip.convert("RGBA").getpixel((100, 50)), (250, 80, 10, 255))


class TestSpellIcons(EffectTestCase):
    def test_every_spell_can_be_seen(self) -> None:
        """Intersect shows spells as icons only. The older engines list them by name."""
        red, green = (200, 0, 0, 255), (0, 200, 0, 255)

        def draw(resources: Path) -> None:
            for folder in ("animations", "items"):
                (resources / folder).mkdir(parents=True)
            strip = Image.new("RGBA", (96, 32))  # Three pictures, the second one is the fullest
            strip.paste(red, (0, 0, 5, 5))
            strip.paste(green, (32, 0, 60, 30))
            strip.save(resources / "animations" / "1.png")
            Image.new("RGBA", (32, 32), red).save(resources / "items" / "3.png")
            Image.new("RGBA", (32, 32), green).save(resources / "items" / "4.png")

        spells = {
            1: LegacySpell(1, "Bolt", spell_anim=1),
            2: LegacySpell(2, "Heal"),
            3: LegacySpell(3, "Fire Storm"),
            4: LegacySpell(4, "Ice Storm"),
            5: LegacySpell(5, "Light", icon=9),
        }
        scrolls = {
            n: LegacyItem(n, f"Scroll {n}", kind=ItemKind.SPELL, teach_spell=n, pic=pic)
            for n, pic in ((2, 3), (3, 4), (4, 4))
        }
        source = make_game(EngineVariant.ECLIPSE_STABLE, spells=spells, items=scrolls)
        source.animations = {1: FLASH}
        manifest = make_manifest(
            animations={1: "1.png"}, animation_grids={"1.png": (3, 1)}, spell_icons={9: "9.png"},
            items={3: "3.png", 4: "4.png"},
        )
        game = self.convert(source, manifest, prepare=draw)
        icons = {row["Name"]: row["Icon"] for row in game.rows("Spells")}
        self.assertEqual(icons["Light"], "9.png")

        def color(name: str) -> tuple[int, ...]:
            path = game.root / "Client" / "resources" / "spells" / icons[name]
            with Image.open(path) as icon:
                self.assertEqual(icon.size, (32, 32))
                return icon.convert("RGBA").getpixel((1, 1))

        self.assertEqual((color("Bolt"), color("Heal")), (green, red))
        # Two scrolls share a picture, so these two get their initials instead
        self.assertNotIn(color("Fire Storm"), (red, green))
        self.assertTrue(any("2 show only their initials" in w for w in game.report.warnings))


class TestMissingFiles(EffectTestCase):
    def test_what_the_game_refers_to_but_does_not_contain(self) -> None:
        source = make_game(
            EngineVariant.ECLIPSE_ORIGINS_30,
            items={1: LegacyItem(1, "Ring", pic=7), 2: LegacyItem(2, "Apple", pic=1)},
            npcs={1: LegacyNpc(1, "Ghost", sprite=88, sound="Hoo.wav")},
            classes={1: LegacyClass(1, "Hero", male_sprites=[1], spawn_map=1)},
        )
        source.maps[1].music = "Lost.mid"
        warnings = self.convert_with_sounds(source).report.warnings
        text = "The game uses {} that are not in its folders (1): {}"
        for what, name in (
            ("pictures of characters", "88"), ("pictures of items", "7"),
            ("sounds", "hoo.wav"), ("music", "lost.mid"),
        ):
            self.assertIn(text.format(what, name), warnings)
        self.assertEqual(sum("not in its folders" in warning for warning in warnings), 4)


if __name__ == "__main__":
    unittest.main()
