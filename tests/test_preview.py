"""The preview shows old maps as the old clients drew them."""

from __future__ import annotations

import random
import tempfile
import unittest
from pathlib import Path

from helpers import make_game, make_map, put
from PIL import Image
from openecliptic.ir import (
    EngineVariant,
    LegacyEvent,
    LegacyEventPage,
    LegacyMap,
    LegacyProject,
    LegacyResource,
    LegacyTileLayer,
    SpriteLayout,
    TileAttrType,
)
from openecliptic.preview import MapPainter

Color = tuple[int, int, int]
JOINED, CLIFF, WATERFALL, FAKE = 1, 4, 5, 2

# modDirectDraw7.bas, initAutotiles: where the quarters of a joined tile are cut out, in pixels
LETTERS = {
    "a": (32, 0), "b": (48, 0), "c": (32, 16), "d": (48, 16),
    "e": (0, 32), "f": (16, 32), "g": (0, 48), "h": (16, 48),
    "i": (32, 32), "j": (48, 32), "k": (32, 48), "l": (48, 48),
    "m": (0, 64), "n": (16, 64), "o": (0, 80), "p": (16, 80),
    "q": (32, 64), "r": (48, 64), "s": (32, 80), "t": (48, 80),
}


def color_of(x: int, y: int) -> Color:
    """Every 16x16 pixels of the test tileset have a color of their own."""
    return 40 + x // 16 * 12, 40 + y // 16 * 8, 200


def original_letters(m: LegacyMap, x: int, y: int) -> str:
    """CalculateNW_Normal and its sisters, written down once more from the VB6 source."""
    here = m.tile_at(x, y).layers["Ground"]

    def match(x2: int, y2: int) -> bool:  # checkTileMatch
        if x2 < 0 or x2 > m.width - 1 or y2 < 0 or y2 > m.height - 1:
            return True
        there = m.tile_at(x2, y2).layers["Ground"]
        if there.autotile == FAKE:
            return True
        if there.autotile == 0:
            return False
        return (here.tileset, here.tile_x, here.tile_y) == (
            there.tileset, there.tile_x, there.tile_y
        )

    if here.autotile == WATERFALL:
        west, east = match(x - 1, y), match(x + 1, y)
        return ("i" if west else "e") + ("f" if east else "j") + ("k" if west else "g") + (
            "h" if east else "l"
        )

    def letter(corner: bool, upright: bool, sideways: bool, letters: str) -> str:
        inner, horizontal, vertical, outer, fill = letters
        if not upright and not sideways:
            return inner
        if not upright:
            return horizontal
        if not sideways:
            return vertical
        return fill if corner or here.autotile == CLIFF else outer

    north, south, west, east = (
        match(x, y - 1), match(x, y + 1), match(x - 1, y), match(x + 1, y)
    )
    return (
        letter(match(x - 1, y - 1), north, west, "eimaq")
        + letter(match(x + 1, y - 1), north, east, "jfrbn")
        + letter(match(x - 1, y + 1), south, west, "osgck")
        + letter(match(x + 1, y + 1), south, east, "tpldh")
    )


class PreviewTestCase(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(prefix="openecliptic_preview_")
        self.addCleanup(folder.cleanup)
        self.graphics = Path(folder.name) / "graphics"
        (self.graphics / "tilesets").mkdir(parents=True)
        sheet = Image.new("RGB", (256, 256))
        for y in range(0, 256, 16):
            for x in range(0, 256, 16):
                sheet.paste(color_of(x, y), (x, y, x + 16, y + 16))
        sheet.save(self.graphics / "tilesets" / "1.png")

    def painter(self, game: LegacyProject) -> MapPainter:
        game.profile.graphics_dir = self.graphics
        game.profile.tileset_columns = None
        game.profile.zero_tile_transparent = True
        game.profile.sprite_layout = SpriteLayout.PER_FILE_RMXP_4X4
        return MapPainter(game)

    def paint(self, m: LegacyMap, **fields: object) -> Image.Image:
        game = make_game(EngineVariant.ECLIPSE_ORIGINS_30, [m], **fields)
        return self.painter(game).paint(m)

    def save(self, name: str, color: Color, size: tuple[int, int]) -> None:
        path = self.graphics / name
        path.parent.mkdir(exist_ok=True)
        Image.new("RGBA", size, (*color, 255)).save(path)


class TestTiles(PreviewTestCase):
    def test_layers_cover_each_other(self) -> None:
        m = make_map(1, "Town", 4, 3)
        ground = LegacyTileLayer(1, 2, 1)
        for tile in m.tiles:
            tile.layers = {"Ground": ground}
        m.tile_at(1, 1).layers |= {
            "Fringe": LegacyTileLayer(1, 4, 0), "Mask": LegacyTileLayer(1, 3, 0)
        }
        m.tile_at(2, 1).layers = {"Ground": ground, "Mask": LegacyTileLayer(1, 0, 0)}
        picture = self.paint(m)
        self.assertEqual(picture.size, (128, 96))
        self.assertEqual(picture.getpixel((0, 0)), color_of(64, 32))
        self.assertEqual(picture.getpixel((40, 40)), color_of(128, 0))  # Fringe is on top
        self.assertEqual(picture.getpixel((72, 40)), color_of(64, 32))  # Tile 0, 0 is empty

    def test_joined_tiles_follow_the_original_rules(self) -> None:
        """Random paths, compared quarter by quarter with the rules of the VB6 client."""
        dice = random.Random(7)
        for kind in (JOINED, CLIFF, WATERFALL):
            m = make_map(1, "Paths", 9, 7)
            for tile in m.tiles:
                path = LegacyTileLayer(1, 1, 1, autotile=kind)
                other = LegacyTileLayer(1, 4, 1, autotile=kind)
                fake = LegacyTileLayer(1, 7, 7, autotile=FAKE)
                plain = LegacyTileLayer(1, 7, 6)
                tile.layers = {"Ground": dice.choice([path, path, path, other, fake, plain])}
            picture = self.paint(m)
            up = 32 if kind in (CLIFF, WATERFALL) else 0  # DrawAutoTile, yOffset
            for tile in m.tiles:
                layer = tile.layers["Ground"]
                if layer.autotile != kind:
                    continue
                for number, letter in enumerate(original_letters(m, tile.x, tile.y)):
                    x, y = LETTERS[letter]
                    corner = tile.x * 32 + 16 * (number % 2), tile.y * 32 + 16 * (number // 2)
                    self.assertEqual(
                        picture.getpixel((corner[0] + 5, corner[1] + 5)),
                        color_of(layer.tile_x * 32 + x, layer.tile_y * 32 + y - up),
                        f"kind {kind}, tile {tile.x}, {tile.y}, quarter {number}: {letter}",
                    )

    def test_a_missing_tileset_leaves_a_mark(self) -> None:
        m, empty = make_map(1, "Town", 4, 3), make_map(2, "Empty", 4, 3)
        m.tile_at(2, 1).layers = {"Ground": LegacyTileLayer(9, 1, 1)}
        for tile in empty.tiles:
            tile.layers = {"Ground": LegacyTileLayer(0, 0, 0)}
        painter = self.painter(make_game(EngineVariant.ECLIPSE_ORIGINS_30, [m, empty]))
        self.assertEqual(painter.missing_tilesets(m), [9])
        self.assertNotEqual(painter.paint(m).getpixel((72, 40)), (0, 0, 0))
        self.assertEqual((painter.is_blank(m), painter.is_blank(empty)), (False, True))
        self.assertEqual(painter.paint(empty).getpixel((72, 40)), (0, 0, 0))

    def test_a_damaged_picture_does_not_stop_it(self) -> None:
        (self.graphics / "tilesets" / "1.png").write_bytes(b"not a picture")
        m = make_map(1, "Town", 4, 3)
        self.assertEqual(self.paint(m).size, (128, 96))

    def test_doors_of_eclipse_origins_look_closed(self) -> None:
        """The Mask layer holds the open door there, in all other engines the closed one."""
        m = make_map(1, "Town", 4, 3)
        put(m, 1, 1, TileAttrType.KEY).layers = {
            "Ground": LegacyTileLayer(1, 1, 0), "Mask": LegacyTileLayer(1, 3, 0),
        }
        self.assertEqual(self.paint(m).getpixel((40, 40)), color_of(32, 0))
        older = self.painter(make_game(EngineVariant.ECLIPSE_STABLE, [m]))
        self.assertEqual(older.paint(m).getpixel((40, 40)), color_of(96, 0))


class TestTreesAndPeople(PreviewTestCase):
    RED, BLUE = (200, 0, 0), (0, 0, 200)

    def test_a_tree_stands_on_its_tile_and_hides_what_is_behind(self) -> None:
        self.save("resources/3.png", self.RED, (64, 96))
        m = make_map(1, "Forest", 5, 5)
        put(m, 2, 3, TileAttrType.RESOURCE, resource_id=1)
        picture = self.paint(m, resources={1: LegacyResource(1, "Tree", alive_image=3)})
        # 64 wide and centered on x 64-95, its foot at the lower edge of row 3
        box = [(48, 32), (111, 32), (48, 127), (111, 127)]
        self.assertEqual({picture.getpixel(p) for p in box}, {self.RED})
        around = [(47, 60), (112, 60), (80, 31), (80, 128)]
        self.assertNotIn(self.RED, {picture.getpixel(p) for p in around})

    def test_people_are_where_a_new_player_meets_them(self) -> None:
        self.save("characters/1.png", self.RED, (128, 128))
        self.save("characters/2.png", self.BLUE, (128, 128))

        def person(sprite: int, **conditions: object) -> LegacyEventPage:
            return LegacyEventPage(graphic_type=1, graphic=sprite, **conditions)

        m = make_map(1, "Town", 6, 3)
        m.events = [
            LegacyEvent(1, "Guard", 1, 1, pages=[person(1), person(2, switch=(4, True))]),
            LegacyEvent(2, "Wizard", 2, 1, pages=[person(1, switch=(4, True))]),
            LegacyEvent(3, "Child", 3, 1, pages=[person(1), person(2, variable=(1, 2, 5))]),
            LegacyEvent(4, "Thief", 4, 1, pages=[person(1), person(2, self_switch=(0, False))]),
        ]
        picture = self.paint(m)
        ground = color_of(32, 0)
        self.assertEqual(
            [picture.getpixel((x * 32 + 8, 40)) for x in range(1, 5)],
            [self.RED, ground, self.BLUE, self.BLUE],
        )

    def test_people_look_the_way_they_should(self) -> None:
        sheet = Image.new("RGBA", (128, 128))
        for row, color in enumerate([(10, 0, 0), (20, 0, 0), (30, 0, 0), (40, 0, 0)]):
            sheet.paste((*color, 255), (0, row * 32, 128, row * 32 + 32))
        (self.graphics / "characters").mkdir()
        sheet.save(self.graphics / "characters" / "1.png")
        m = make_map(1, "Town", 4, 3)
        page = LegacyEventPage(graphic_type=1, graphic=1, graphic_y=2)
        m.events = [LegacyEvent(1, "Guard", 1, 1, pages=[page])]
        self.assertEqual(self.paint(m).getpixel((40, 40)), (30, 0, 0))


if __name__ == "__main__":
    unittest.main()
