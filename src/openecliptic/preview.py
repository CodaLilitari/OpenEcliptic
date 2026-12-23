"""Paints the maps of an old game, the way its own client showed them.

Works on the original files, before anything is converted. Everything moving stands still: the
first picture of an animation, closed doors, people where they start.
"""

from __future__ import annotations

import operator
from collections.abc import Iterator
from pathlib import Path

from PIL import Image

from .assets.graphics import (
    find_child_ci,
    find_tilesets,
    load_and_key_image,
    normalize_per_file_sprite,
    numbered_images,
    repack_12frame_row_to_rmxp_4x4,
    resolve_graphics_dir,
    transparency_of,
)
from .intersect.maps import LAYERS_ABOVE_PLAYER, LAYERS_BELOW_PLAYER, find_layer
from .ir import (
    EngineFamily,
    LegacyEvent,
    LegacyEventPage,
    LegacyMap,
    LegacyProject,
    LegacyTile,
    LegacyTileLayer,
    TileAttrType,
)

_NONE, _NORMAL, _FAKE, _ANIMATED, _CLIFF, _WATERFALL = range(6)

# A joined tile ("autotile") is put together from four quarters, cut out of a block of 2x3 tiles.
# Which one depends on the neighbours that are the same tile. Positions in half tiles.
#                alone   sideways upright corner  inside
_QUARTERS = {
    (-1, -1): ((0, 2), (2, 2), (0, 4), (2, 0), (2, 4)),
    (1, -1): ((3, 2), (1, 2), (3, 4), (3, 0), (1, 4)),
    (-1, 1): ((0, 5), (2, 5), (0, 3), (2, 1), (2, 3)),
    (1, 1): ((3, 5), (1, 5), (3, 3), (3, 1), (1, 3)),
}
_ALONE, _SIDEWAYS, _UPRIGHT, _CORNER, _INSIDE = range(5)

# Legacy direction (up, down, left, right) -> row of a converted sprite sheet
_SHEET_ROW = (3, 0, 1, 2)
_COMPARE = (operator.eq, operator.ge, operator.le, operator.gt, operator.lt, operator.ne)

_Layer = dict[tuple[int, int], LegacyTileLayer]


class MapPainter:
    """Paints the maps of one game. Pictures are read when a map needs them, and kept."""

    def __init__(self, project: LegacyProject) -> None:
        self._project = project
        profile = project.profile
        self._width = profile.tile_width or 32
        self._height = profile.tile_height or 32
        self._transparency = transparency_of(profile)
        self._folder = resolve_graphics_dir(profile)
        self._tilesets = dict(find_tilesets(self._folder)) if self._folder else {}
        self._files: dict[str, dict[int, Path]] = {}
        self._images: dict[Path, Image.Image | None] = {}
        self._tiles: dict[tuple[int, int, int, int, int], Image.Image | None] = {}

    def paint(self, m: LegacyMap) -> Image.Image:
        """The whole map in its original size."""
        picture = Image.new(
            "RGBA", (max(1, m.width) * self._width, max(1, m.height) * self._height), (0, 0, 0, 255)
        )
        cells = {(t.x, t.y): t for t in m.tiles if 0 <= t.x < m.width and 0 <= t.y < m.height}
        self._mark_missing(picture, cells)
        for name in LAYERS_BELOW_PLAYER:
            self._paint_layer(picture, m, cells, name)
        for image, x, y in sorted(self._standing(m, cells), key=lambda thing: thing[2]):
            # Feet on the tile, centered: how all these engines draw trees and people
            left = x * self._width + (self._width - image.width) // 2
            _paste(picture, image, left, (y + 1) * self._height - image.height)
        for name in LAYERS_ABOVE_PLAYER:
            self._paint_layer(picture, m, cells, name)
        return picture.convert("RGB")

    def is_blank(self, m: LegacyMap) -> bool:
        """Nobody has drawn anything on this map yet."""
        return not self._used_tilesets(m)

    def missing_tilesets(self, m: LegacyMap) -> list[int]:
        """Tilesets this map uses, but the game does not contain."""
        return [n for n in sorted(self._used_tilesets(m)) if self._sheet(n) is None]

    def _used_tilesets(self, m: LegacyMap) -> set[int]:
        parts = (part for tile in m.tiles for part in tile.layers.values())
        return {part.tileset for part in parts if self._shows(part)}

    def _sheet(self, number: int) -> Image.Image | None:
        return self._image(self._tilesets.get(number))

    def _mark_missing(
        self, picture: Image.Image, cells: dict[tuple[int, int], LegacyTile]
    ) -> None:
        """Tiles whose tileset is not in the archive show where something belongs."""
        tile = Image.new("RGBA", (self._width, self._height), (58, 63, 92, 255))
        tile.paste((74, 80, 114, 255), (1, 1, self._width, self._height))
        for (x, y), cell in cells.items():
            for part in cell.layers.values():
                if self._shows(part) and self._sheet(part.tileset) is None:
                    picture.paste(tile, (x * self._width, y * self._height))
                    break

    # Tiles -------------------------------------------------------------------------------------

    def _paint_layer(
        self,
        picture: Image.Image,
        m: LegacyMap,
        cells: dict[tuple[int, int], LegacyTile],
        wanted: str,
    ) -> None:
        layer: _Layer = {}
        for place, tile in cells.items():
            if wanted == "Mask 1" and self._is_open_door(tile):
                continue
            for name, part in tile.layers.items():
                found = find_layer(name)
                # The other frame of an animation only counts where there is no first one
                if found and found[0] == wanted and self._shows(part):
                    if place not in layer or not found[1]:
                        layer[place] = part
        for x, y in layer:
            for image, dx, dy in self._pieces(layer, m, x, y):
                _paste(picture, image, x * self._width + dx, y * self._height + dy)

    def _is_open_door(self, tile: LegacyTile) -> bool:
        """Eclipse Origins keeps the picture of the open door on this layer."""
        return (
            tile.attr.kind in (TileAttrType.KEY, TileAttrType.DOOR)
            and self._project.profile.family == EngineFamily.FAMILY_C
        )

    def _shows(self, layer: LegacyTileLayer) -> bool:
        if not self._project.profile.zero_tile_transparent:
            return True
        return layer.tileset > 0 and bool(layer.tile_x or layer.tile_y or layer.autotile)

    def _pieces(
        self, layer: _Layer, m: LegacyMap, x: int, y: int
    ) -> Iterator[tuple[Image.Image, int, int]]:
        """What to paste for one tile, and how far from its corner."""
        part = layer[(x, y)]
        if part.autotile in (_NONE, _FAKE):
            tile = self._tile(part)
            if tile is not None:
                yield tile, 0, 0
            return
        half_x, half_y = self._width // 2, self._height // 2
        for (dx, dy), quarters in _QUARTERS.items():
            column, row = quarters[_meeting(layer, m, x, y, dx, dy)]
            if part.autotile in (_CLIFF, _WATERFALL):
                row -= 2  # Their block has no first row
            quarter = self._cut(
                part.tileset,
                part.tile_x * self._width + column * half_x,
                part.tile_y * self._height + row * half_y,
                half_x,
                half_y,
            )
            if quarter is not None:
                yield quarter, half_x * (dx > 0), half_y * (dy > 0)

    def _tile(self, part: LegacyTileLayer) -> Image.Image | None:
        sheet = self._sheet(part.tileset)
        if sheet is None:
            return None
        x, y, columns = part.tile_x, part.tile_y, sheet.width // self._width
        if x >= columns and part.raw_tile_index is not None:
            y, x = divmod(part.raw_tile_index, self._project.profile.tileset_columns or columns)
        return self._cut(
            part.tileset, x * self._width, y * self._height, self._width, self._height
        )

    def _cut(self, tileset: int, x: int, y: int, width: int, height: int) -> Image.Image | None:
        key = (tileset, x, y, width, height)
        if key not in self._tiles:
            sheet = self._sheet(tileset)
            inside = sheet is not None and 0 <= x < sheet.width and 0 <= y < sheet.height
            self._tiles[key] = (
                sheet.crop((x, y, x + width, y + height)) if sheet and inside else None
            )
        return self._tiles[key]

    # Trees and people --------------------------------------------------------------------------

    def _standing(
        self, m: LegacyMap, cells: dict[tuple[int, int], LegacyTile]
    ) -> Iterator[tuple[Image.Image, int, int]]:
        """Everything that stands on the ground: picture, x, y."""
        slots: dict[int, tuple[int, int, int]] = {}
        for (x, y), tile in cells.items():
            attr = tile.attr
            if attr.kind == TileAttrType.RESOURCE:
                resource = self._project.resources.get(attr.resource_id)
                tree = resource and self._picture("resources", resource.alive_image)
                if tree:
                    yield tree, x, y
            elif attr.kind == TileAttrType.NPC_SPAWN:
                slots[attr.npc_slot] = (x, y, attr.npc_dir)
        for spawn in m.npc_spawns:
            npc = self._project.npcs.get(spawn.npc_id)
            place = slots.get(spawn.slot) or (spawn.x, spawn.y, spawn.dir)
            if npc is None or place[0] is None or place[1] is None or spawn.spawn_type == 1:
                continue  # Appears somewhere, or only later
            person = self._person(npc.sprite, _SHEET_ROW[place[2] if 0 <= place[2] < 4 else 1])
            if person:
                yield person, place[0], place[1]
        for event in m.events:
            page = _page_at_start(event)
            image = self._event_picture(page) if page else None
            if image:
                yield image, event.x, event.y

    def _event_picture(self, page: LegacyEventPage) -> Image.Image | None:
        if page.graphic_type == 1:
            return self._person(page.graphic, page.graphic_y, page.graphic_x)
        if page.graphic_type == 2:
            columns = max(1, page.graphic_x2 - page.graphic_x)
            rows = max(1, page.graphic_y2 - page.graphic_y)
            return self._cut(
                page.graphic,
                page.graphic_x * self._width,
                page.graphic_y * self._height,
                columns * self._width,
                rows * self._height,
            )
        return None

    def _person(self, number: int, row: int, column: int = 0) -> Image.Image | None:
        """One picture out of a sprite: ``row`` 0-3 = facing down, left, right, up."""
        profile = self._project.profile
        image = self._picture("characters", number) or self._picture("sprites", number)
        if image is not None:
            sheet = normalize_per_file_sprite(image, sprite_layout=profile.sprite_layout)
        else:
            strip = self._strip(number, profile.sprite_width or 32, profile.sprite_height or 32)
            if strip is None:
                return None
            sheet = repack_12frame_row_to_rmxp_4x4(strip, strip.width // 12, strip.height)
        width, height = sheet.width // 4, sheet.height // 4
        left, top = width * (column % 4), height * (row % 4)
        return sheet.crop((left, top, left + width, top + height))

    def _strip(self, number: int, width: int, height: int) -> Image.Image | None:
        """A row of ``Sprites.bmp``, in which the older engines keep everybody."""
        sheet = self._image(find_child_ci(self._folder, "sprites.bmp", "sprites.png"))
        if sheet is None or sheet.width < width * 12 or (number + 1) * height > sheet.height:
            return None
        return sheet.crop((0, number * height, width * 12, (number + 1) * height))

    # Files -------------------------------------------------------------------------------------

    def _picture(self, folder: str, number: int) -> Image.Image | None:
        if folder not in self._files:
            path = find_child_ci(self._folder, folder)
            is_folder = path is not None and path.is_dir()
            self._files[folder] = dict(numbered_images(path)) if path and is_folder else {}
        return self._image(self._files[folder].get(number))

    def _image(self, path: Path | None) -> Image.Image | None:
        if path is None:
            return None
        if path not in self._images:
            try:
                self._images[path] = load_and_key_image(path, self._transparency)
            except (OSError, ValueError):  # Damaged pictures must not cost the preview
                self._images[path] = None
        return self._images[path]


def _meeting(layer: _Layer, m: LegacyMap, x: int, y: int, dx: int, dy: int) -> int:
    """How the quarter of a joined tile that points to ``dx, dy`` meets its neighbours."""
    part = layer[(x, y)]

    def joins(nx: int, ny: int) -> bool:
        if not (0 <= nx < m.width and 0 <= ny < m.height):
            return True
        other = layer.get((nx, ny))
        if other is None or other.autotile == _NONE:
            return False
        same = (other.tileset, other.tile_x, other.tile_y)
        return other.autotile == _FAKE or same == (part.tileset, part.tile_x, part.tile_y)

    beside = joins(x + dx, y)
    if part.autotile == _WATERFALL:  # Falls straight down and only widens
        up = dy < 0
        return (_SIDEWAYS if up else _INSIDE) if beside else (_ALONE if up else _UPRIGHT)
    above = joins(x, y + dy)
    if beside and above:
        return _INSIDE if part.autotile == _CLIFF or joins(x + dx, y + dy) else _CORNER
    return _SIDEWAYS if beside else _UPRIGHT if above else _ALONE


def _page_at_start(event: LegacyEvent) -> LegacyEventPage | None:
    """The page a new player sees: the last one whose conditions hold with nothing done yet."""
    for page in reversed(event.pages):
        if page.has_item or any(flag and flag[1] for flag in (page.switch, page.self_switch)):
            continue
        if page.variable:
            _, how, value = page.variable
            if not (0 <= how < len(_COMPARE) and _COMPARE[how](0, value)):
                continue
        return page
    return None


def _paste(picture: Image.Image, image: Image.Image, x: int, y: int) -> None:
    """Like ``alpha_composite``, for pictures that may stick out over the edge."""
    left, top = max(0, -x), max(0, -y)
    if left < image.width and top < image.height and x < picture.width and y < picture.height:
        picture.alpha_composite(image, (max(0, x), max(0, y)), (left, top))
