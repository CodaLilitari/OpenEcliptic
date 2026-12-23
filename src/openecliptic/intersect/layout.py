"""Fits legacy maps, which come in any size, onto Intersect's grid of equally large maps.

Every map of an Intersect project has the same size, between 10x10 and 64x64 tiles, and
neighbors scroll into each other. The old engines allow a size per map (Eclipse Origins up to
255x255), links that lead only one way, and links that do not form a plane.

* A map that is too large becomes several Intersect maps, joined without a seam.
* A smaller one leaves empty tiles on the right and at the bottom, which get blocked.
* Links that fit the grid become real borders. The others become warps along the edge.
"""

from __future__ import annotations

import math
import uuid
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from ..ir import LegacyMap, LegacyTile, TileAttrType

MIN_MAP_SIZE, MAX_MAP_SIZE = 10, 64

DIRECTIONS = ("up", "down", "left", "right")
OPPOSITE = {"up": "down", "down": "up", "left": "right", "right": "left"}
STEP = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}

# Tiles no player can step on
SOLID = frozenset(
    {
        TileAttrType.BLOCKED,
        TileAttrType.KEY,
        TileAttrType.DOOR,
        TileAttrType.SIGN,
        TileAttrType.CLASS_BLOCK,
        TileAttrType.GUILD_BLOCK,
        TileAttrType.ROOF_BLOCK,
        TileAttrType.ARROW_PASS,
        TileAttrType.RESOURCE,
        TileAttrType.CHEST,
    }
)
BLOCKED_ALL_WAYS = 0x0F


def is_open(tile: LegacyTile | None) -> bool:
    return (
        tile is not None
        and tile.attr.kind not in SOLID
        and tile.dir_block != BLOCKED_ALL_WAYS
    )


@dataclass(frozen=True)
class Chunk:
    """One Intersect map: a whole legacy map, or a piece of a large one."""

    legacy: int
    column: int
    row: int
    left: int  # Position of its first tile on the legacy map
    top: int
    width: int  # Tiles in use; the rest is empty
    height: int
    guid: uuid.UUID


@dataclass(frozen=True)
class EdgeWarp:
    """A border that has to be a warp: step on ``source`` and arrive at ``target``."""

    source: tuple[int, int]  # May lie one tile outside the legacy map
    target_map: int
    target: tuple[int, int]


# A border that turns into a warp is worth avoiding even if a map falls into more pieces for it
_GAP_COST = 4


def choose_map_size(maps: Iterable[LegacyMap]) -> tuple[int, int]:
    """The size that needs the fewest maps and warps instead of borders, then the least padding."""
    maps = list(maps)

    def best(sizes: list[int], linked: list[int]) -> int:
        longest = max(MIN_MAP_SIZE, *sizes) if sizes else MIN_MAP_SIZE

        def cost(size: int) -> tuple[int, int]:
            pieces = sum(math.ceil(s / size) for s in sizes)
            gaps = sum(1 for s in linked if s % size)
            return pieces + _GAP_COST * gaps, pieces * size - sum(sizes)

        return min(range(MIN_MAP_SIZE, min(MAX_MAP_SIZE, longest) + 1), key=cost)

    width = best([m.width for m in maps], [m.width for m in maps if m.left or m.right])
    height = best([m.height for m in maps], [m.height for m in maps if m.up or m.down])
    return width, height


class MapLayout:
    """Where every legacy tile ends up."""

    def __init__(
        self,
        maps: dict[int, LegacyMap],
        size: tuple[int, int],
        new_id: Callable[[str, int | str], uuid.UUID],
    ) -> None:
        self.maps = maps
        self.width, self.height = size
        self.chunks: dict[int, list[Chunk]] = {
            idx: self._cut(m, new_id) for idx, m in sorted(maps.items())
        }
        self._seams: set[tuple[int, str]] = set()  # (map, direction) that scroll seamlessly
        self._place_on_grids()

    def _cut(self, m: LegacyMap, new_id: Callable[[str, int | str], uuid.UUID]) -> list[Chunk]:
        columns, rows = self._extent(m)
        chunks = []
        for row in range(rows):
            for column in range(columns):
                left, top = column * self.width, row * self.height
                key: int | str = m.index if (column, row) == (0, 0) else f"{m.index}:{column}:{row}"
                chunks.append(
                    Chunk(
                        legacy=m.index,
                        column=column,
                        row=row,
                        left=left,
                        top=top,
                        width=min(self.width, m.width - left),
                        height=min(self.height, m.height - top),
                        guid=new_id("map", key),
                    )
                )
        return chunks

    def _extent(self, m: LegacyMap) -> tuple[int, int]:
        return (
            max(1, math.ceil(m.width / self.width)),
            max(1, math.ceil(m.height / self.height)),
        )

    # Positions ---------------------------------------------------------------------------------

    def chunk_at(self, legacy_map: int, x: int, y: int) -> Chunk:
        columns, rows = self._extent(self.maps[legacy_map])
        column = max(0, min(columns - 1, x // self.width))
        row = max(0, min(rows - 1, y // self.height))
        return self.chunks[legacy_map][row * columns + column]

    def locate(self, legacy_map: int, x: int, y: int) -> tuple[uuid.UUID, int, int]:
        """``(map id, x, y)`` in Intersect. Positions outside the map move to its edge."""
        m = self.maps.get(legacy_map)
        if m is None:
            m = self.maps[min(self.maps)]
        x, y = max(0, min(m.width - 1, x)), max(0, min(m.height - 1, y))
        chunk = self.chunk_at(m.index, x, y)
        return chunk.guid, x - chunk.left, y - chunk.top

    def neighbors(self, chunk: Chunk) -> dict[str, uuid.UUID]:
        """The maps that this one scrolls into."""
        m = self.maps[chunk.legacy]
        columns, rows = self._extent(m)
        found = {}
        for direction in DIRECTIONS:
            dx, dy = STEP[direction]
            column, row = chunk.column + dx, chunk.row + dy
            if 0 <= column < columns and 0 <= row < rows:
                found[direction] = self.chunks[m.index][row * columns + column].guid
            elif (m.index, direction) in self._seams:
                target = self.maps[getattr(m, direction)]
                t_columns, t_rows = self._extent(target)
                if dx:
                    column = 0 if dx > 0 else t_columns - 1
                else:
                    row = 0 if dy > 0 else t_rows - 1
                if column < t_columns and row < t_rows:
                    found[direction] = self.chunks[target.index][row * t_columns + column].guid
        return found

    @staticmethod
    def name_of(m: LegacyMap) -> str:
        """Players see this name, so the pieces of a split map all carry the same one."""
        return m.name or f"Map {m.index}"

    # Grids -------------------------------------------------------------------------------------

    def _seamless_target(self, m: LegacyMap, direction: str) -> LegacyMap | None:
        """The neighbor, if it links back and the two edges touch."""
        target = self.maps.get(getattr(m, direction))
        if target is None or target is m or getattr(target, OPPOSITE[direction]) != m.index:
            return None
        # Only the map on the left (or above) can have empty tiles in between
        first = m if direction in ("right", "down") else target
        size = first.width % self.width if direction in ("left", "right") else (
            first.height % self.height
        )
        return target if size == 0 else None

    def _place_on_grids(self) -> None:
        """Walk along the links and give each map its cells, as Intersect's ``MapGrid`` does."""
        origin: dict[int, tuple[int, int, int]] = {}  # map -> (grid, column, row)
        for grid, start in enumerate(sorted(self.maps)):
            if start in origin:
                continue
            cells: dict[tuple[int, int], Chunk] = {}
            self._occupy(cells, start, 0, 0)
            origin[start] = (grid, 0, 0)
            queue = deque([start])
            while queue:
                m = self.maps[queue.popleft()]
                _, column, row = origin[m.index]
                columns, rows = self._extent(m)
                for direction in DIRECTIONS:
                    target = self._seamless_target(m, direction)
                    if target is None:
                        continue
                    t_columns, t_rows = self._extent(target)
                    place = {
                        "right": (column + columns, row),
                        "left": (column - t_columns, row),
                        "down": (column, row + rows),
                        "up": (column, row - t_rows),
                    }[direction]
                    if target.index not in origin:
                        if not self._fits(cells, target, *place):
                            continue
                        self._occupy(cells, target.index, *place)
                        origin[target.index] = (grid, *place)
                        queue.append(target.index)
                    if origin[target.index] == (grid, *place):
                        self._seams |= {
                            (m.index, direction), (target.index, OPPOSITE[direction])
                        }

    def _occupy(
        self, cells: dict[tuple[int, int], Chunk], legacy_map: int, column: int, row: int
    ) -> None:
        for chunk in self.chunks[legacy_map]:
            cells[(column + chunk.column, row + chunk.row)] = chunk

    def _fits(
        self, cells: dict[tuple[int, int], Chunk], m: LegacyMap, column: int, row: int
    ) -> bool:
        """False if a cell is taken, or if players could walk where the original has an edge.

        Intersect lets players cross between any two maps that lie side by side on the grid,
        linked or not.
        """
        for chunk in self.chunks[m.index]:
            cell = (column + chunk.column, row + chunk.row)
            if cell in cells:
                return False
            for direction in DIRECTIONS:
                dx, dy = STEP[direction]
                other = cells.get((cell[0] + dx, cell[1] + dy))
                if other is None:
                    continue
                neighbor = self.maps[other.legacy]
                linked = (
                    getattr(m, direction) == neighbor.index
                    and getattr(neighbor, OPPOSITE[direction]) == m.index
                )
                if not linked and self._can_cross(chunk, other, direction):
                    return False
        return True

    def _can_cross(self, chunk: Chunk, other: Chunk, direction: str) -> bool:
        a, b = self.maps[chunk.legacy], self.maps[other.legacy]
        if direction in ("up", "left"):
            chunk, other, a, b = other, chunk, b, a
        # ``chunk`` now lies left of, or above, ``other``
        if direction in ("left", "right"):
            x = chunk.left + self.width - 1
            return any(
                is_open(a.tile_at(x, chunk.top + i))
                and is_open(b.tile_at(other.left, other.top + i))
                for i in range(min(chunk.height, other.height))
                if x < a.width
            )
        y = chunk.top + self.height - 1
        return any(
            is_open(a.tile_at(chunk.left + i, y)) and is_open(b.tile_at(other.left + i, other.top))
            for i in range(min(chunk.width, other.width))
            if y < a.height
        )

    # Edges that become warps -------------------------------------------------------------------

    def edge_warps(self, m: LegacyMap) -> list[EdgeWarp]:
        """Warps for every link of ``m`` that is not a seamless border."""
        warps: list[EdgeWarp] = []
        for direction in DIRECTIONS:
            target = self.maps.get(getattr(m, direction))
            if target is None or (m.index, direction) in self._seams:
                continue
            horizontal = direction in ("left", "right")
            length = m.height if horizontal else m.width
            for i in range(length):
                edge = self._edge_tile(m, direction, i)
                if not is_open(m.tile_at(*edge)):
                    continue
                source = edge
                if self._has_gap(m, direction):
                    # There is an empty tile behind the edge: walking off it is the warp
                    dx, dy = STEP[direction]
                    source = (edge[0] + dx, edge[1] + dy)
                elif not self._may_become_warp(m.tile_at(*edge)):
                    continue
                limit = (target.height if horizontal else target.width) - 1
                warps.append(
                    EdgeWarp(source, target.index, self._landing(target, direction, min(i, limit)))
                )
        return warps

    def _has_gap(self, m: LegacyMap, direction: str) -> bool:
        return (direction == "right" and m.width % self.width != 0) or (
            direction == "down" and m.height % self.height != 0
        )

    @staticmethod
    def _edge_tile(m: LegacyMap, direction: str, i: int) -> tuple[int, int]:
        return {
            "up": (i, 0),
            "down": (i, m.height - 1),
            "left": (0, i),
            "right": (m.width - 1, i),
        }[direction]

    @staticmethod
    def _may_become_warp(tile: LegacyTile | None) -> bool:
        return tile is not None and tile.attr.kind in (
            TileAttrType.WALKABLE, TileAttrType.NPC_AVOID, TileAttrType.NPC_SPAWN,
        )

    def _landing(self, target: LegacyMap, direction: str, i: int) -> tuple[int, int]:
        """Arrive at the opposite edge, or one tile further in if that edge leads back."""
        back = OPPOSITE[direction]
        edge = self._edge_tile(target, back, i)
        leads_back = (
            getattr(target, back) in self.maps
            and (target.index, back) not in self._seams
            and not self._has_gap(target, back)
        )
        if leads_back:
            dx, dy = STEP[direction]
            inside = (edge[0] + dx, edge[1] + dy)
            if is_open(target.tile_at(*inside)):
                return inside
        return edge
