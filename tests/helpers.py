"""Builds small games in memory, converts them, and reads the result back."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from collections import Counter
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from PIL import Image

from openecliptic.intersect import verify_gamedata_db, write_intersect_project
from openecliptic.intersect.lz4pickler import unpickle_string
from openecliptic.ir import (
    AssetManifest,
    EngineProfile,
    EngineVariant,
    LegacyClass,
    LegacyMap,
    LegacyProject,
    LegacyTile,
    LegacyTileAttr,
    LegacyTileLayer,
    TileAttrType,
)

TILE = LegacyTileLayer(tileset=1, tile_x=1, tile_y=0)


def make_map(index: int, name: str, width: int = 16, height: int = 12, **fields: Any) -> LegacyMap:
    """A map whose tiles all show the same picture and can be walked on."""
    m = LegacyMap(index=index, name=name, width=width, height=height, **fields)
    m.tiles = [
        LegacyTile(x=x, y=y, layers={"Ground": TILE}) for y in range(height) for x in range(width)
    ]
    return m


def put(m: LegacyMap, x: int, y: int, kind: TileAttrType, **attr: Any) -> LegacyTile:
    """Turn one tile into a special tile."""
    tile = m.tile_at(x, y)
    assert tile is not None
    tile.attr = LegacyTileAttr(kind=kind, **attr)
    return tile


def make_game(
    variant: EngineVariant = EngineVariant.MS303, maps: Iterable[LegacyMap] = (), **fields: Any
) -> LegacyProject:
    maps = list(maps) or [make_map(1, "Town")]
    game = LegacyProject(
        profile=EngineProfile(
            family=variant.family, variant=variant, root_dir=Path("/games/test"),
            map_width=maps[0].width, map_height=maps[0].height, tileset_columns=8,
        ),
        game_name="Test",
        maps={m.index: m for m in maps},
        **fields,
    )
    if not game.classes:
        start = maps[0]
        game.classes = {
            1: LegacyClass(1, "Warrior", spawn_map=start.index, spawn_x=2, spawn_y=2),
            2: LegacyClass(2, "Mage", spawn_map=start.index, spawn_x=2, spawn_y=2),
        }
    return game


def make_manifest(**fields: Any) -> AssetManifest:
    """Pictures and sounds that the tests refer to. The files themselves are not needed."""
    return AssetManifest(
        **{
            "tilesets": ["1.png"],
            "tileset_parts": {1: [("1.png", 0, 8, 8)]},
            "tileset_sheet_cols": {1: 8},
            "sprites": {1: "1.png", 2: "2.png"},
            "items": {1: "1.png"},
            "sounds": {"ding.wav": "ding.wav"},
            **fields,
        }
    )


class Converted:
    """A converted game, open for reading."""

    def __init__(self, root: Path, report: Any) -> None:
        self.root, self.report = root, report
        self.path = root / "Server" / "resources" / "gamedata.db"
        self.db = sqlite3.connect(self.path)
        self.db.row_factory = sqlite3.Row

    def rows(self, table: str) -> list[sqlite3.Row]:
        return self.db.execute(f'SELECT * FROM "{table}"').fetchall()

    def row(self, table: str, name: str) -> sqlite3.Row:
        found = [r for r in self.rows(table) if r["Name"] == name]
        assert len(found) == 1, f"{len(found)} x {name!r} in {table}"
        return found[0]

    def name(self, table: str, record_id: str) -> str:
        """The name behind an id, in either spelling."""
        return next(r["Name"] for r in self.rows(table) if r["Id"].lower() == record_id.lower())

    def config(self, file: str = "config.json") -> dict[str, Any]:
        return json.loads((self.path.parent / file).read_text(encoding="utf-8"))

    def layers(self, map_name: str) -> dict[str, list[list[dict[str, Any]]]]:
        return json.loads(unpickle_string(self.row("Maps", map_name)["TileData"]))

    def attributes(self, map_name: str) -> list[list[dict[str, Any] | None]]:
        return json.loads(unpickle_string(self.row("Maps", map_name)["Attributes"]))

    def attribute(self, map_name: str, x: int, y: int) -> str:
        """The kind of a map attribute, for example ``"Blocked"``, or an empty string."""
        cell = self.attributes(map_name)[x][y]
        return kind(cell).removeprefix("Map").removesuffix("Attribute") if cell else ""

    def events_at(self, map_name: str, x: int, y: int) -> list[Event]:
        map_id = self.row("Maps", map_name)["Id"]
        return [
            Event(r) for r in self.rows("Events")
            if r["MapId"] == map_id and (r["SpawnX"], r["SpawnY"]) == (x, y)
        ]

    def event_at(self, map_name: str, x: int, y: int) -> Event:
        found = self.events_at(map_name, x, y)
        assert len(found) == 1, f"{len(found)} events at {map_name} ({x}, {y})"
        return found[0]

    def event(self, name: str) -> Event:
        return Event(self.row("Events", name))

    def losses(self) -> Counter[str]:
        """How often each kind of thing is reported as left out."""
        counts: Counter[str] = Counter()
        for entry in self.report.not_converted:
            counts[entry["kind"]] += entry["count"]
        return counts


class Event:
    """An event whose pages are easy to compare with what they should do."""

    def __init__(self, row: sqlite3.Row) -> None:
        self.name, self.is_global = row["Name"], bool(row["Global"])
        self.pages: list[dict[str, Any]] = json.loads(row["Pages"])

    def conditions(self, page: int = 0) -> list[list[dict[str, Any]]]:
        """The alternatives of a page. One of them has to hold in full."""
        return [
            entry["Conditions"] for entry in json.loads(self.pages[page]["ConditionLists"]["Lists"])
        ]

    def commands(self, page: int = 0, branch: str | None = None) -> list[dict[str, Any]]:
        lists = self.pages[page]["CommandLists"]
        return lists[branch] if branch else next(iter(lists.values()))

    def kinds(self, page: int = 0, branch: str | None = None) -> list[str]:
        """Short names of the commands, for example ``["ShowText", "Warp"]``."""
        return [kind(c).removesuffix("Command") for c in self.commands(page, branch)]


def kind(value: dict[str, Any]) -> str:
    return value["$type"].split(",")[0].rsplit(".", 1)[-1]


class ConversionTestCase(unittest.TestCase):
    def convert(
        self,
        game: LegacyProject,
        manifest: AssetManifest | None = None,
        *,
        prepare: Callable[[Path], None] | None = None,
        **options: Any,
    ) -> Converted:
        """Convert ``game`` and check the database. ``prepare`` may add files to the output."""
        folder = tempfile.TemporaryDirectory(prefix="openecliptic_test_")
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        if prepare is not None:
            prepare(root / "Client" / "resources")
        report = write_intersect_project(
            game, manifest or make_manifest(), root, mirror_editor_resources=False, verify=False,
            **options,
        )
        result = verify_gamedata_db(root / "Server" / "resources" / "gamedata.db")
        self.assertEqual(result.errors, [])
        converted = Converted(root, report)
        self.addCleanup(converted.db.close)
        return converted


def draw_tileset(path: Path, columns: int = 8, rows: int = 8) -> None:
    """A tileset in which every tile has its own color."""
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet = Image.new("RGBA", (columns * 32, rows * 32))
    for y in range(rows):
        for x in range(columns):
            sheet.paste((x * 30, y * 30, 200, 255), (x * 32, y * 32, x * 32 + 32, y * 32 + 32))
    sheet.save(path)
