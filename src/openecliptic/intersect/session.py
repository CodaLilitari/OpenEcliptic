"""State shared by everything that writes into one new ``gamedata.db``."""

from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from ..ir import AssetManifest, LegacyProject, LossLog
from .events import EventContext, Json
from .layout import MapLayout
from .schema import (
    RESERVED_RESOURCE_STATE_GUIDS,
    SQL_GUID_EMPTY,
    dotnet_time_binary,
    json_guid,
    sql_guid,
)

# Fixed project-level UUIDv5 root namespace: converting the same game twice gives the same ids.
OPENECLIPTIC_UUID_NAMESPACE = uuid.UUID("8f3b21c0-6e7b-4f8d-9b34-2e819a5d7f01")

_CREATED_UNIX = 1_700_000_000.0


def compact_json(obj: Any) -> str:
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False)


class GuidAllocator:
    """Deterministic UUIDv5 allocator scoped to a single converted project."""

    def __init__(self, seed_key: str) -> None:
        self._ns = uuid.uuid5(OPENECLIPTIC_UUID_NAMESPACE, seed_key)

    def get(self, kind: str, key: int | str) -> uuid.UUID:
        u = uuid.uuid5(self._ns, f"{kind}:{key}")
        assert str(u).lower() not in RESERVED_RESOURCE_STATE_GUIDS
        assert str(u) != SQL_GUID_EMPTY
        return u


class BuildSession:
    """One conversion run: the open database, the ids of every record, and what got lost."""

    def __init__(
        self,
        project: LegacyProject,
        manifest: AssetManifest,
        conn: sqlite3.Connection,
        guids: GuidAllocator,
    ) -> None:
        self.project = project
        self.manifest = manifest
        self.conn = conn
        self.guids = guids
        self.losses: LossLog = project.losses
        self.warnings: list[str] = []
        self.event_count = 0
        self.equip_slots: list[str] = []
        self.tool_types: tuple[str, ...] = ()
        self.highest_stat = 0
        self.checkpoints: dict[tuple[int, int, int], int] = {}  # (legacy map, x, y) -> number
        self.animations_with_sound: dict[tuple[int, str], uuid.UUID] = {}
        self.spell_icons: dict[int, str] = {}  # Made by spell_icons.py, by number of the spell
        self.layout: MapLayout
        self._ticks = 0

        def ids(kind: str, records: dict[int, Any]) -> dict[int, uuid.UUID]:
            return {i: guids.get(kind, i) for i in sorted(records)}

        self.animations = ids("animation", project.animations)
        self.spells = ids("spell", project.spells)
        self.items = ids("item", project.items)
        self.npcs = ids("npc", project.npcs)
        self.shops = ids("shop", project.shops)
        self.resources = ids("resource", project.resources)
        self.classes = ids("class", project.classes)
        self.maps = ids("map", project.maps)
        self.tilesets = {
            name: guids.get("tileset", name)
            for name in sorted({t.strip().lower() for t in manifest.tilesets if t.strip()})
        }
        self.events = EventContext(
            project=project,
            manifest=manifest,
            losses=self.losses,
            new_id=guids.get,
            items=self.items,
            spells=self.spells,
            shops=self.shops,
            classes=self.classes,
            maps=self.maps,
            npcs=self.npcs,
            animations=self.animations,
        )

    # Rows --------------------------------------------------------------------------------------

    def next_time(self) -> int:
        """Creation times count up, because Intersect sorts its lists by them."""
        self._ticks += 1
        return dotnet_time_binary(_CREATED_UNIX, offset_ticks=self._ticks * 1000)

    def insert(self, table: str, **columns: Any) -> None:
        names = ", ".join(f'"{c}"' for c in columns)
        marks = ", ".join("?" for _ in columns)
        self.conn.execute(
            f'INSERT INTO "{table}" ({names}) VALUES ({marks})', tuple(columns.values())
        )

    # Events ------------------------------------------------------------------------------------

    def add_event(
        self,
        event_id: uuid.UUID,
        name: str,
        pages: list[Json],
        *,
        map_id: uuid.UUID | None = None,
        x: int = 0,
        y: int = 0,
        is_global: bool = False,
        folder: str = "",
    ) -> str:
        """Write an event. Without ``map_id`` it is a common event. Returns its JSON id."""
        self.insert(
            "Events",
            Id=sql_guid(event_id),
            Name=name,
            CanRunInParallel=0,
            CommonEvent=1 if map_id is None else 0,
            Folder=folder,
            Global=1 if is_global else 0,
            MapId=sql_guid(map_id),
            Pages=compact_json(pages),
            SpawnX=x,
            SpawnY=y,
            TimeCreated=self.next_time(),
        )
        self.event_count += 1
        return json_guid(event_id)

    def note_stats(self, stats: list[int]) -> list[int]:
        """Remember the highest stat: Intersect's editor refuses values above ``MaxStat``."""
        self.highest_stat = max(self.highest_stat, *(abs(s) for s in stats))
        return stats
