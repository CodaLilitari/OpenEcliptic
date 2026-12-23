"""Keeps the old engines' two-frame map animations.

Mirage and Eclipse maps have an "Anim" layer next to each "Mask" and "Fringe" layer. Four times
a second the client draws the one tile instead of the other: water, torches, waterfalls.
Intersect animates tiles through autotiles, which step through three frames that lie side by
side in the tileset. So each pair of tiles becomes a small animated autotile in a new tileset.

An autotile picks four quarters out of a block of 2x3 tiles, depending on its neighbors, but
the upper left quarter of the result always comes from the upper left quarter of one of the six
tiles, and so on. A block that repeats one tile six times therefore always gives that tile.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

from ..ir import TilesetSliceRef

AUTOTILE_ANIMATED = 3  # MapAutotiles.AUTOTILE_ANIM
_FRAME_COLUMNS, _FRAME_ROWS, _FRAMES = 2, 3, 3
_BLOCKS_PER_ROW = 8
_MAX_BLOCK_ROWS = 40  # Keeps the picture under 4096 pixels, which every graphics card can load

Pair = tuple[TilesetSliceRef | None, TilesetSliceRef]


@dataclass
class AnimatedTiles:
    """Collects pairs of tiles and draws them into ``animated_N.png``."""

    tileset_dir: Path
    tile_width: int = 32
    tile_height: int = 32
    _positions: dict[Pair, int] = field(default_factory=dict)
    _sheets: dict[str, Image.Image | None] = field(default_factory=dict)

    def place(
        self, still: TilesetSliceRef | None, moving: TilesetSliceRef
    ) -> tuple[str, int, int] | None:
        """``(tileset, x, y)`` of the animated tile, or None if a picture is missing."""
        pair = (still, moving)
        if pair not in self._positions:
            if self._crop(moving) is None or (still is not None and self._crop(still) is None):
                return None
            self._positions[pair] = len(self._positions)
        sheet, slot = divmod(self._positions[pair], _BLOCKS_PER_ROW * _MAX_BLOCK_ROWS)
        row, column = divmod(slot, _BLOCKS_PER_ROW)
        return (
            f"animated_{sheet + 1}.png",
            column * _FRAME_COLUMNS * _FRAMES,
            row * _FRAME_ROWS,
        )

    def __len__(self) -> int:
        return len(self._positions)

    def save(self) -> list[str]:
        """Draw the tilesets. Returns their file names."""
        per_sheet = _BLOCKS_PER_ROW * _MAX_BLOCK_ROWS
        pairs = list(self._positions)
        names = []
        for number, start in enumerate(range(0, len(pairs), per_sheet), start=1):
            part = pairs[start : start + per_sheet]
            block_width = _FRAME_COLUMNS * _FRAMES * self.tile_width
            block_height = _FRAME_ROWS * self.tile_height
            rows = -(-len(part) // _BLOCKS_PER_ROW)
            sheet = Image.new("RGBA", (_BLOCKS_PER_ROW * block_width, rows * block_height))
            for slot, (still, moving) in enumerate(part):
                row, column = divmod(slot, _BLOCKS_PER_ROW)
                # The still tile gets two of the three frames: it is the tile's normal look
                for frame, ref in enumerate((still, moving, still)):
                    tile = self._crop(ref) if ref is not None else None
                    if tile is None:
                        continue
                    left = column * block_width + frame * _FRAME_COLUMNS * self.tile_width
                    for x in range(_FRAME_COLUMNS):
                        for y in range(_FRAME_ROWS):
                            at = (
                                left + x * self.tile_width,
                                row * block_height + y * self.tile_height,
                            )
                            sheet.paste(tile, at)
            name = f"animated_{number}.png"
            sheet.save(self.tileset_dir / name)
            names.append(name)
        return names

    def _crop(self, ref: TilesetSliceRef) -> Image.Image | None:
        sheet = self._open(ref.filename)
        if sheet is None:
            return None
        left, top = ref.tile_x * self.tile_width, ref.tile_y * self.tile_height
        if left + self.tile_width > sheet.width or top + self.tile_height > sheet.height:
            return None
        return sheet.crop((left, top, left + self.tile_width, top + self.tile_height))

    def _open(self, filename: str) -> Image.Image | None:
        if filename not in self._sheets:
            path = self.tileset_dir / filename
            sheet = None
            if path.is_file():
                with Image.open(path) as image:
                    sheet = image.convert("RGBA")
            self._sheets[filename] = sheet
        return self._sheets[filename]
