"""Writes the maps: tile layers, tile attributes, borders, monsters and everything on tiles.

Most special tiles of the old engines (doors, signs, healing springs, traps, shops) have no
tile attribute in Intersect. They become events, which is how an Intersect designer would build
them, so they can be opened and changed in the event editor afterwards.
"""

from __future__ import annotations

import sqlite3
import uuid
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from ..ir import (
    EngineFamily,
    LegacyMap,
    LegacyNpc,
    LegacyTile,
    LegacyTileLayer,
    TileAttrType as T,
    TilesetSliceRef,
)
from ..progress import Progress, Step, silent
from . import events as ev
from .animated_tiles import AUTOTILE_ANIMATED, AnimatedTiles
from .layout import DIRECTIONS, OPPOSITE, STEP, Chunk, MapLayout, is_open
from .lz4pickler import pickle_string
from .records import SHOPKEEPER, becomes_event, npc_sprite, open_shop_commands
from .schema import SQL_GUID_EMPTY, json_guid, sql_guid
from .session import BuildSession, compact_json

_ATTRIBUTES = "Intersect.Framework.Core.GameObjects.Maps.Attributes"
_MAP_LIST = "Intersect.Framework.Core.GameObjects.Maps.MapList"
_FRAMEWORK = "Intersect.Framework.Core"

# Attribute class -> MapAttributeType
ATTRIBUTE_TYPES: dict[str, int] = {
    "MapBlockedAttribute": 1,
    "MapItemAttribute": 2,
    "MapZDimensionAttribute": 3,
    "MapNpcAvoidAttribute": 4,
    "MapWarpAttribute": 5,
    "MapSoundAttribute": 6,
    "MapResourceAttribute": 7,
    "MapAnimationAttribute": 8,
    "MapGrappleStoneAttribute": 9,
    "MapSlideAttribute": 10,
    "MapCritterAttribute": 11,
}
VALID_MAP_ATTRIBUTE_TYPES: frozenset[str] = frozenset(
    f"{_ATTRIBUTES}.{name}, {_FRAMEWORK}" for name in ATTRIBUTE_TYPES
)


@dataclass(frozen=True)
class _Slot:
    """One Intersect layer and the legacy layers that belong on it."""

    layer: str
    above_player: bool
    still: tuple[str, ...]
    moving: tuple[str, ...] = ()  # The other frame of a two-frame animation


_SLOTS: tuple[_Slot, ...] = (
    _Slot("Ground", False, ("ground",)),
    _Slot("Mask 1", False, ("mask", "mask1"), ("anim", "maskanim", "mask_anim", "m1anim")),
    _Slot("Mask 2", False, ("mask2",), ("m2anim", "mask2anim")),
    _Slot("Mask 3", False, ("mask3",)),
    _Slot("Mask 4", False, ("mask4",)),
    _Slot("Mask 5", False, ("mask5",)),
    _Slot("Fringe 1", True, ("fringe", "fringe1"), ("fanim", "fringeanim", "fringe_anim")),
    _Slot("Fringe 2", True, ("fringe2",), ("f2anim", "fringe2anim")),
    _Slot("Fringe 3", True, ("fringe3",)),
    _Slot("Fringe 4", True, ("fringe4",)),
    _Slot("Fringe 5", True, ("fringe5",)),
)
_SLOT_OF = {name: slot for slot in _SLOTS for name in (*slot.still, *slot.moving)}
LAYERS_BELOW_PLAYER = tuple(slot.layer for slot in _SLOTS if not slot.above_player)
LAYERS_ABOVE_PLAYER = tuple(slot.layer for slot in _SLOTS if slot.above_player)
_DEFAULT_LAYERS = ("Ground", "Mask 1", "Mask 2", "Fringe 1", "Fringe 2")

DOOR_OPEN_MS = 5000  # Every engine closes its doors after five seconds
_DEADLY = -ev.MAX_AMOUNT
_LIGHT_COLOR = {"A": 255, "R": 255, "G": 240, "B": 200}

# Special tiles Intersect has nothing for. They stay walkable.
_LOST_TILES: dict[T, tuple[str, str]] = {
    T.ARENA: ("Arena tile", "Where the loser of a fight goes. Intersect has arena maps instead."),
    T.ROOF: ("Roof tile", "Intersect cannot hide a roof while someone stands below it."),
    T.INSTANCE: ("Instance tile", "Set up an instanced warp in Intersect's map editor."),
    T.RANDOM_DUNGEON: ("Random dungeon", "Intersect maps are fixed."),
    T.CHAT: ("Conversation tile", "Crystalshire dialogue trees have no parser yet."),
    T.OTHER: ("Unknown special tile", "The converter does not know this tile type."),
}
_EMPTY_SCRIPTS: dict[T, str] = {
    T.SCRIPTED: "Scripted tile",
    T.ONCLICK: "Scripted tile (click)",
    T.HOUSE: "House tile",
}


def _attribute(name: str, **fields: Any) -> ev.Json:
    return {
        "$type": f"{_ATTRIBUTES}.{name}, {_FRAMEWORK}", **fields, "Type": ATTRIBUTE_TYPES[name],
    }


def _blocked() -> ev.Json:
    return _attribute("MapBlockedAttribute")


def find_layer(name: str) -> tuple[str, bool] | None:
    """The Intersect layer of a legacy layer, and whether it holds the other frame of an animation."""
    key = name.strip().lower().replace(" ", "")
    slot = _SLOT_OF.get(key)
    return (slot.layer, key in slot.moving) if slot else None


def used_layers(maps: dict[int, LegacyMap]) -> tuple[list[str], list[str], list[str]]:
    """Intersect's lower, middle and upper layers. The usual five, and more if a map needs it."""
    used = set(_DEFAULT_LAYERS)
    for m in maps.values():
        for tile in m.tiles:
            for name in tile.layers:
                layer = find_layer(name)
                if layer is not None:
                    used.add(layer[0])
    lower = [name for name in LAYERS_BELOW_PLAYER if name in used]
    upper = [name for name in LAYERS_ABOVE_PLAYER if name in used]
    return lower, upper[:1], upper[1:]


@dataclass
class _Canvas:
    """The contents of one Intersect map while it is being filled."""

    chunk: Chunk
    layers: dict[str, list[list[ev.Json]]]
    attributes: list[list[ev.Json | None]]
    lights: list[ev.Json] = field(default_factory=list)
    events: list[str] = field(default_factory=list)
    spawns: list[ev.Json] = field(default_factory=list)


@dataclass(frozen=True)
class _Spawn:
    npc_id: int
    slot: int
    x: int | None
    y: int | None
    facing: int  # Legacy direction, or -1 for any


class MapWriter:
    """Writes all maps of a session."""

    def __init__(
        self,
        session: BuildSession,
        layout: MapLayout,
        layers: list[str],
        animated: AnimatedTiles,
        *,
        compress: bool = True,
    ) -> None:
        self.session = session
        self.layout = layout
        self.layers = layers
        self.animated = animated
        self.compress = compress
        self.counts: Counter[str] = Counter()
        self._missing_sheets: Counter[int] = Counter()
        self._list_items: list[ev.Json] = []
        self._map_shops: dict[int, int] = {}
        # The map being written
        self._map: LegacyMap
        self._canvases: dict[uuid.UUID, _Canvas] = {}
        self._taken: set[tuple[int, int]] = set()  # Tiles that hold an event

    def write_all(self, progress: Progress = silent) -> None:
        maps = self.session.project.maps
        for done, (_, m) in enumerate(sorted(maps.items())):
            progress(Step.MAPS, done, len(maps))
            self._write_map(m)
        progress(Step.MAPS, len(maps), len(maps))
        self._write_trade_command()
        folder_id = self.session.guids.get("singleton", "map_folders")
        self.session.insert(
            "MapFolders",
            Id=sql_guid(folder_id),
            JsonData=compact_json({"Id": json_guid(folder_id), "Items": self._list_items}),
        )
        self._report_counts()

    # One map -----------------------------------------------------------------------------------

    def _write_map(self, m: LegacyMap) -> None:
        self._map = m
        self._taken = set()
        self._canvases = {
            chunk.guid: _Canvas(
                chunk=chunk,
                layers={
                    name: [
                        [{} for _ in range(self.layout.height)] for _ in range(self.layout.width)
                    ]
                    for name in self.layers
                },
                attributes=[
                    [
                        None if x < chunk.width and y < chunk.height else _blocked()
                        for y in range(self.layout.height)
                    ]
                    for x in range(self.layout.width)
                ],
            )
            for chunk in self.layout.chunks[m.index]
        }
        openers = {
            (t.attr.target_x, t.attr.target_y) for t in m.tiles if t.attr.kind == T.KEY_OPEN
        }
        for tile in m.tiles:
            if not (0 <= tile.x < m.width and 0 <= tile.y < m.height):
                continue
            self._place_layers(tile)
            self._place_attribute(tile, has_opener=(tile.x, tile.y) in openers)
            if tile.light > 0 or tile.attr.kind == T.LIGHT:
                self._add_light(tile)
        self._close_sealed_tiles(m)
        self._place_edge_warps(m)
        self._place_origins_events(m)
        self._place_npcs(m)
        self._note_map_losses(m)
        if m.shop in self.session.shops:
            self._map_shops[m.index] = m.shop
        entries = [self._insert_map(m, canvas) for canvas in self._canvases.values()]
        self._list_items += entries if len(entries) == 1 else [self._folder(m, entries)]

    def _folder(self, m: LegacyMap, entries: list[ev.Json]) -> ev.Json:
        """A folder in the editor's map list for the pieces of a split map."""
        folder_id = json_guid(self.session.guids.get("map_folder", m.index))
        return {
            "$type": f"{_MAP_LIST}.MapListFolder, {_FRAMEWORK}",
            "Children": {"Id": folder_id, "Items": entries},
            "FolderId": folder_id,
            "Name": f"{self.layout.name_of(m)} ({m.width}x{m.height}, {len(entries)} pieces)",
            "Type": 0,
        }

    def _canvas(self, x: int, y: int) -> tuple[_Canvas, int, int]:
        guid, local_x, local_y = self.layout.locate(self._map.index, x, y)
        return self._canvases[guid], local_x, local_y

    def _set_attribute(self, x: int, y: int, attribute: ev.Json) -> None:
        canvas, lx, ly = self._canvas(x, y)
        canvas.attributes[lx][ly] = attribute

    def _where(self, x: int | None = None, y: int | None = None) -> str:
        name = self._map.name or f"Map {self._map.index}"
        return name if x is None else f"{name} ({x}, {y})"

    # Tile layers -------------------------------------------------------------------------------

    def _place_layers(self, tile: LegacyTile) -> None:
        canvas, x, y = self._canvas(tile.x, tile.y)
        pictures: dict[str, dict[str, LegacyTileLayer]] = {}
        for name, layer in tile.layers.items():
            place = find_layer(name)
            if place is None:
                self.counts["unknown layer"] += 1
                continue
            pictures.setdefault(place[0], {})["moving" if place[1] else "still"] = layer
        if tile.attr.kind in (T.KEY, T.DOOR):
            pictures.pop("Mask 1", None)  # The door event draws it (_place_door)

        for layer_name, parts in pictures.items():
            still = self._tile_ref(parts.get("still"))
            moving = self._tile_ref(parts.get("moving"))
            cell: ev.Json | None = None
            if moving is not None and moving != still:
                placed = self.animated.place(still, moving)
                if placed is not None:
                    cell = self._cell(*placed, AUTOTILE_ANIMATED)
                    self.counts["animated"] += 1
                else:
                    self.counts["frozen"] += 1
            if cell is None and (still or moving):
                ref = still or moving
                assert ref is not None
                autotile = parts["still"].autotile if still else 0
                cell = self._cell(ref.filename, ref.tile_x, ref.tile_y, autotile)
            if cell is not None:
                canvas.layers[layer_name][x][y] = cell

    def _tile_ref(self, layer: LegacyTileLayer | None) -> TilesetSliceRef | None:
        """Where the picture is now, or None if the layer shows nothing here."""
        if layer is None:
            return None
        profile, manifest = self.session.project.profile, self.session.manifest
        if profile.zero_tile_transparent and (
            layer.tileset <= 0
            or (layer.tile_x == 0 and layer.tile_y == 0 and layer.autotile == 0)
        ):
            return None
        ref = manifest.remap_tile(layer.tileset, layer.tile_x, layer.tile_y)
        if ref is None and layer.raw_tile_index is not None:
            ref = manifest.remap_linear_tile(
                layer.tileset, layer.raw_tile_index, profile.tileset_columns
            )
        if ref is None:
            known = layer.tileset in manifest.tileset_parts or any(
                sheet == layer.tileset for sheet, _, _ in manifest.tileset_remap
            )
            if known:
                self.counts["outside picture"] += 1
            else:
                self._missing_sheets[layer.tileset] += 1
        return ref

    def _cell(self, tileset: str, x: int, y: int, autotile: int = 0) -> ev.Json:
        key = tileset.strip().lower()
        tileset_id = self.session.tilesets.setdefault(key, self.session.guids.get("tileset", key))
        cell: ev.Json = {"TilesetId": json_guid(tileset_id), "X": x, "Y": y}
        if autotile > 0:
            cell["Autotile"] = autotile
        return cell

    def _add_light(self, tile: LegacyTile) -> None:
        canvas, x, y = self._canvas(tile.x, tile.y)
        color, intensity, size = _LIGHT_COLOR, 220, 128
        if tile.attr.light is not None:  # Skywyre: DrawLight, a picture of 128x128
            intensity, red, green, blue = tile.attr.light
            color, size = {"A": 255, "R": red, "G": green, "B": blue}, 64
        canvas.lights.append(
            {
                "Color": color, "Expand": 0.0, "Intensity": intensity, "OffsetX": 0,
                "OffsetY": 0, "Size": size, "TileX": x, "TileY": y,
            }
        )

    # Events on tiles ---------------------------------------------------------------------------

    def _add_event(
        self, x: int, y: int, name: str, pages: list[ev.Json], *, is_global: bool = False,
        key: str | None = None, event_id: uuid.UUID | None = None,
    ) -> None:
        canvas, lx, ly = self._canvas(x, y)
        event_id = event_id or self.session.guids.get(
            "map_event", f"{self._map.index}:{x}:{y}:{key or name}"
        )
        canvas.events.append(
            self.session.add_event(
                event_id, name, pages,
                map_id=canvas.chunk.guid, x=lx, y=ly, is_global=is_global,
            )
        )
        self._taken.add((x, y))
        if canvas.attributes[lx][ly] is None:
            # No monster ever steps on a special tile (CanNpcMove)
            canvas.attributes[lx][ly] = _attribute("MapNpcAvoidAttribute")

    def _lists(self, x: int, y: int, key: str) -> ev.CommandLists:
        return ev.CommandLists(self.session.guids.get, f"tile:{self._map.index}:{x}:{y}:{key}")

    def _on_step(
        self, tile: LegacyTile, name: str, commands: list[ev.Json], *, conditions: str = "[]"
    ) -> None:
        """An invisible event that runs when a player steps on the tile."""
        lists = self._lists(tile.x, tile.y, name).start(commands)
        page = ev.page(lists, trigger=ev.PLAYER_COLLIDE, conditions=conditions)
        self._add_event(tile.x, tile.y, name, [page])

    # Tile attributes ---------------------------------------------------------------------------

    def _place_attribute(self, tile: LegacyTile, *, has_opener: bool) -> None:
        session, attr, kind = self.session, tile.attr, tile.attr.kind
        x, y = tile.x, tile.y

        if kind == T.WALKABLE:
            if tile.dir_block == 0x0F:
                self._set_attribute(x, y, _blocked())
        elif kind in (T.BLOCKED, T.ROOF_BLOCK, T.ARROW_PASS):
            self._set_attribute(x, y, _blocked())
        elif kind == T.GUILD_BLOCK:
            self._set_attribute(x, y, _blocked())
            session.losses.add(
                "Guild door", "Intersect cannot test for one particular guild. It is closed.",
                f"{self._where(x, y)}: {' '.join(attr.raw_strings).strip()}",
            )
        elif kind == T.CHEST:
            self._set_attribute(x, y, _blocked())
            session.losses.add("Chest", "Its contents have to be rebuilt.", self._where(x, y))
        elif kind == T.CLASS_BLOCK:
            self._place_class_block(tile)
        elif kind in (T.KEY, T.DOOR):
            self._place_door(tile, shared=has_opener)
        elif kind == T.KEY_OPEN:
            self._place_door_opener(tile)
        elif kind == T.WARP:
            self._place_warp(tile)
        elif kind == T.CHECKPOINT:
            self._place_checkpoint(tile)
        elif kind == T.ITEM:
            if attr.item_id in session.items:
                self._set_attribute(
                    x, y,
                    _attribute(
                        "MapItemAttribute",
                        ItemId=json_guid(session.items[attr.item_id]),
                        Quantity=max(1, attr.item_amount),
                        RespawnTime=session.project.item_respawn_ms or 15_000,
                    ),
                )
        elif kind == T.NPC_AVOID:
            self._set_attribute(x, y, _attribute("MapNpcAvoidAttribute"))
        elif kind == T.RESOURCE:
            if attr.resource_id in session.resources:
                self._set_attribute(
                    x, y,
                    _attribute(
                        "MapResourceAttribute",
                        ResourceId=json_guid(session.resources[attr.resource_id]),
                        SpawnLevel=0,
                    ),
                )
        elif kind == T.SLIDE:
            if 0 <= attr.slide_dir <= 3:
                # 0 would mean "keep going the same way": Intersect counts directions from 1 here
                self._set_attribute(
                    x, y, _attribute("MapSlideAttribute", Direction=attr.slide_dir + 1)
                )
        elif kind == T.HOOKSHOT:
            self._set_attribute(x, y, _attribute("MapGrappleStoneAttribute"))
        elif kind == T.SOUND:
            self._place_sound(tile)
        elif kind == T.SHOP:
            if attr.shop_id in session.shops:
                shop = session.project.shops[attr.shop_id]
                name = f"Shop: {shop.name}" if shop.name else f"Shop {attr.shop_id}"
                self._on_step(tile, name, open_shop_commands(session, attr.shop_id))
        elif kind == T.BANK:
            self._on_step(tile, "Bank", [ev.open_bank()])
        elif kind == T.SIGN:
            self._place_sign(tile)
        elif kind == T.NOTICE:
            commands = [ev.chat(line) for line in attr.text_lines if line.strip()]
            commands += self._sound_commands(attr.sound_file)
            if commands:
                self._on_step(tile, "Notice", commands)
        elif kind == T.HEAL:
            commands = []
            if attr.heal_vital in (0, 1):
                commands.append(ev.restore_hp(max(0, attr.heal_amount)))
            if attr.heal_vital in (0, 2):
                commands.append(ev.restore_mp(max(0, attr.heal_amount)))
            self._on_step(tile, "Healing tile", commands)
        elif kind in (T.TRAP, T.KILL):
            self._place_trap(tile)
        elif kind == T.SPRITE_CHANGE:
            self._place_sprite_change(tile)
        elif kind == T.CLASS_CHANGE:
            self._place_class_change(tile)
        elif kind in _EMPTY_SCRIPTS:
            self._place_script(tile)
        elif kind in _LOST_TILES:
            what, why = _LOST_TILES[kind]
            detail = f"{self._where(x, y)}" + (f": type {attr.raw_type}" if kind == T.OTHER else "")
            session.losses.add(what, why, detail)

    def _sound_commands(self, file: str) -> list[ev.Json]:
        sound = self.session.manifest.resolve_sound(file) if file else ""
        return [ev.play_sound(sound)] if sound else []

    def _place_warp(self, tile: LegacyTile) -> None:
        attr = tile.attr
        if attr.warp_map not in self.session.maps:
            self.session.losses.add(
                "Warp to nowhere", "The map it leads to does not exist.",
                f"{self._where(tile.x, tile.y)}: map {attr.warp_map}",
            )
            return
        file = attr.sound_file or self.session.project.warp_sound
        sound = self.session.manifest.resolve_sound(file) if file else ""
        self._set_attribute(
            tile.x, tile.y,
            self._warp_attribute(
                attr.warp_map, attr.warp_x, attr.warp_y,
                attr.warp_dir if 0 <= attr.warp_dir <= 4 else 0, sound,
            ),
        )

    def _warp_attribute(
        self, legacy_map: int, x: int, y: int, direction: int = 0, sound: str = ""
    ) -> ev.Json:
        map_id, local_x, local_y = self.layout.locate(legacy_map, x, y)
        return _attribute(
            "MapWarpAttribute",
            MapId=json_guid(map_id),
            X=local_x,
            Y=local_y,
            Direction=direction,  # 0 = keep facing, 1-4 = up, down, left, right
            ChangeInstance=False,
            InstanceType=0,
            WarpSound=sound or None,
        )

    def _place_checkpoint(self, tile: LegacyTile) -> None:
        """Saves where the player respawns. ``boot_points.py`` writes the event that uses it."""
        attr, session = tile.attr, self.session
        if attr.warp_map:  # Eclipse Worlds: step on it. The place to save is part of the tile
            point, trigger = (attr.warp_map, attr.warp_x, attr.warp_y), ev.PLAYER_COLLIDE
        else:  # The Final Frontier: click it from beside, and it saves its own place
            point, trigger = (self._map.index, tile.x, tile.y), ev.ACTION_BUTTON
        if point[0] not in session.maps:
            session.losses.add(
                "Checkpoint", "Its target map does not exist.", self._where(tile.x, tile.y)
            )
            return
        number = session.checkpoints.setdefault(point, len(session.checkpoints) + 1)
        variable = session.events.own_variable("checkpoint", "Checkpoint (0 = none)")
        save = [
            ev.chat("Your checkpoint has been saved.", "Green"),
            ev.change_variable(variable, ev.VARIABLE_SET, number),
        ]
        known = [ev.chat("Your checkpoint is already saved here!", "Red")]
        pages = [
            ev.page(self._lists(tile.x, tile.y, "save").start(save), trigger=trigger),
            ev.page(
                self._lists(tile.x, tile.y, "known").start(known),
                trigger=trigger,
                conditions=ev.condition_lists([ev.variable_is(variable, ev.EQUAL, number)]),
            ),
        ]
        self._add_event(tile.x, tile.y, "Checkpoint", pages, key="checkpoint")

    def _place_sound(self, tile: LegacyTile) -> None:
        sound = self.session.manifest.resolve_sound(tile.attr.sound_file)
        if not sound:
            return
        if self.session.project.profile.family == EngineFamily.FAMILY_C:
            # Eclipse Origins loops it, louder the closer you are, as Intersect does
            self._set_attribute(
                tile.x, tile.y,
                _attribute("MapSoundAttribute", File=sound, Distance=10, LoopInterval=0),
            )
        else:  # The older engines play it once, when someone steps on the tile
            self._on_step(tile, "Sound", [ev.play_sound(sound)])

    def _place_sign(self, tile: LegacyTile) -> None:
        self._set_attribute(tile.x, tile.y, _blocked())
        text = "\n".join(line for line in tile.attr.text_lines if line.strip()).strip()
        if text:
            lists = self._lists(tile.x, tile.y, "Sign").start([ev.show_text(text)])
            self._add_event(tile.x, tile.y, "Sign", [ev.page(lists, passable=False)])

    def _place_trap(self, tile: LegacyTile) -> None:
        session, attr = self.session, tile.attr
        commands = [ev.chat(line, "Red") for line in attr.text_lines if line.strip()]
        commands += self._sound_commands(attr.sound_file)
        if attr.mana_damage > 0:
            commands.append(ev.restore_mp(-attr.mana_damage))
        if attr.kind == T.KILL:
            commands.append(ev.restore_hp(_DEADLY))
        elif attr.damage > 0:
            commands.append(ev.restore_hp(-attr.damage))
        conditions = "[]"
        if attr.safe_item in session.items:
            wearing = ev.item_equipped(session.items[attr.safe_item], negated=True)
            conditions = ev.condition_lists([wearing])
        if commands:
            name = "Deadly tile" if attr.kind == T.KILL else "Trap"
            self._on_step(tile, name, commands, conditions=conditions)

    # Doors -------------------------------------------------------------------------------------

    def _place_door(self, tile: LegacyTile, *, shared: bool) -> None:
        """A door is an event with two pages: closed, and open for five seconds.

        It is a global event, so when it opens, it opens for everyone, as in the original. Its
        own self switch holds the state. If another tile on the map can open it too, the state
        has to be a server variable, because events cannot touch each other's self switches.
        """
        session, attr, x, y = self.session, tile.attr, tile.x, tile.y
        if shared:
            state = session.events.door(self._map.index, x, y)
            is_open_now = ev.switch_is(state, True, shared=True)
            open_it = ev.set_switch(state, True, shared=True)
            close_it = ev.set_switch(state, False, shared=True)
        else:
            is_open_now = ev.self_switch_is(0, True)
            open_it, close_it = ev.set_self_switch(0, True), ev.set_self_switch(0, False)

        closed = self._lists(x, y, "closed")
        if attr.kind == T.DOOR:
            commands = [*self._sound_commands(session.project.door_sound), open_it]
            name = "Door"
        elif attr.item_id in session.items:
            key = session.items[attr.item_id]
            message = ev.chat("A door has been unlocked.", channel=1)
            # Opening the door ends this page and its commands, so it comes last
            unlock = [*self._sound_commands(session.project.key_sound), message, open_it]
            if attr.take_item:
                taken = ev.change_items(
                    key, 1, add=False, worked=closed.branch(unlock), failed=closed.branch()
                )
                commands = [taken]
            else:
                commands = [
                    ev.branch(ev.has_item(key), closed.branch(unlock), closed.branch())
                ]
            name = f"Door (needs {session.project.items[attr.item_id].name})"
        else:
            commands = []  # Only a tile elsewhere on the map opens it
            name = "Door (opened from elsewhere)"

        picture = self._door_picture(tile)
        # Eclipse Origins draws the Mask layer while the door is open, the others while closed
        shown_when_open = session.project.profile.family == EngineFamily.FAMILY_C
        pages = [
            ev.page(
                closed.start(commands),
                trigger=ev.PLAYER_BUMP,
                passable=False,
                layer=0,
                graphic=None if shown_when_open else picture,
                direction_fix=True,
                walking_animation=False,
            ),
            ev.page(
                self._lists(x, y, "open").start([ev.wait(DOOR_OPEN_MS), close_it]),
                trigger=ev.AUTORUN,
                passable=True,
                layer=0,
                conditions=ev.condition_lists([is_open_now]),
                graphic=picture if shown_when_open else None,
                direction_fix=True,
                walking_animation=False,
            ),
        ]
        self._add_event(x, y, name, pages, is_global=True, key="door")
        self.counts["door"] += 1

    def _door_picture(self, tile: LegacyTile) -> ev.Json | None:
        for name, layer in tile.layers.items():
            if find_layer(name) == ("Mask 1", False):
                ref = self._tile_ref(layer)
                if ref is not None:
                    return ev.tile_graphic(ref.filename, ref.tile_x, ref.tile_y)
        return None

    def _place_door_opener(self, tile: LegacyTile) -> None:
        attr = tile.attr
        door = self._map.tile_at(attr.target_x, attr.target_y)
        if door is None or door.attr.kind not in (T.KEY, T.DOOR):
            self.session.losses.add(
                "Door switch", "There is no door where it points.",
                f"{self._where(tile.x, tile.y)}: ({attr.target_x}, {attr.target_y})",
            )
            return
        state = self.session.events.door(self._map.index, attr.target_x, attr.target_y)
        text = next((line for line in attr.text_lines if line.strip()), "A door has been unlocked!")
        closed = ev.condition_lists([ev.switch_is(state, False, shared=True)])
        self._on_step(
            tile, f"Opens the door at ({attr.target_x}, {attr.target_y})",
            [
                *self._sound_commands(self.session.project.key_sound),
                ev.chat(text, channel=1),
                ev.set_switch(state, True, shared=True),
            ],
            conditions=closed,
        )

    def _place_class_block(self, tile: LegacyTile) -> None:
        session = self.session
        allowed = [c for c in tile.attr.class_ids if c in session.classes]
        if not allowed:
            self._set_attribute(tile.x, tile.y, _blocked())
            return
        names = " or ".join(session.project.classes[c].name for c in allowed)
        pages = [
            ev.page(self._lists(tile.x, tile.y, "wall").start([]), passable=False),
            ev.page(
                self._lists(tile.x, tile.y, "pass").start([]),
                conditions=ev.condition_lists(
                    *([ev.class_is(session.classes[c])] for c in allowed)
                ),
            ),
        ]
        self._add_event(tile.x, tile.y, f"Only {names} may pass", pages, key="class")

    # Tiles that change the player ----------------------------------------------------------------

    def _place_sprite_change(self, tile: LegacyTile) -> None:
        session, attr = self.session, tile.attr
        sprite = session.manifest.sprites.get(attr.raw_data[0], "")
        if not sprite:
            session.losses.add(
                "Sprite change", "The sprite is missing.",
                f"{self._where(tile.x, tile.y)}: sprite {attr.raw_data[0]}",
            )
            return
        change = ev.command("ChangeSpriteCommand", Sprite=sprite)
        lists = self._lists(tile.x, tile.y, "sprite")
        commands = [change]
        if attr.item_id in session.items and attr.item_amount > 0:
            price = f"{attr.item_amount} {session.project.items[attr.item_id].name}"
            pay = ev.change_items(
                session.items[attr.item_id], attr.item_amount, add=False,
                worked=lists.branch([change]),
                failed=lists.branch([ev.chat(f"You need {price}.")]),
            )
            commands = [
                ev.show_options(
                    f"Change your looks for {price}?",
                    [("Yes", lists.branch([pay])), ("No", lists.branch())],
                    lists.branch,
                )
            ]
        page = ev.page(lists.start(commands), trigger=ev.PLAYER_COLLIDE)
        self._add_event(tile.x, tile.y, "Changes your looks", [page], key="sprite")

    def _place_class_change(self, tile: LegacyTile) -> None:
        session = self.session
        new_class, required = (*tile.attr.class_ids, 0, 0)[:2]
        if new_class not in session.classes:
            session.losses.add(
                "Class change", "The class does not exist.",
                f"{self._where(tile.x, tile.y)}: class {new_class}",
            )
            return
        conditions = "[]"
        if required in session.classes:
            conditions = ev.condition_lists([ev.class_is(session.classes[required])])
        name = session.project.classes[new_class].name
        become = ev.command("SetClassCommand", ClassId=json_guid(session.classes[new_class]))
        self._on_step(tile, f"Become {name}", [become], conditions=conditions)

    def _place_script(self, tile: LegacyTile) -> None:
        attr, label = tile.attr, _EMPTY_SCRIPTS[tile.attr.kind]
        name = f"{label} {attr.script_id}" if attr.script_id else label
        trigger = ev.ACTION_BUTTON if attr.kind == T.ONCLICK else ev.PLAYER_COLLIDE
        lists = self._lists(tile.x, tile.y, "script").start([])
        self._add_event(
            tile.x, tile.y, name, [ev.page(lists, trigger=trigger, description=name)], key="script"
        )
        self.session.losses.add(
            label, "An empty event marks the place. Fill it in.",
            f"{self._where(tile.x, tile.y)}"
            + (f": script {attr.script_id}" if attr.script_id else ""),
        )

    # Walls and edges ---------------------------------------------------------------------------

    def _close_sealed_tiles(self, m: LegacyMap) -> None:
        """Block tiles that directional walls make unreachable from every side.

        Eclipse Origins can forbid leaving a tile in some directions. Intersect cannot, but if
        all the tiles around one forbid stepping onto it, it may as well be a wall.
        """
        if not any(0 < t.dir_block < 0x0F for t in m.tiles):
            return
        side_bit = {"up": 1, "down": 2, "left": 4, "right": 8}
        partial = 0
        for tile in m.tiles:
            if 0 < tile.dir_block < 0x0F:
                partial += 1
            if tile.attr.kind != T.WALKABLE or tile.dir_block == 0x0F:
                continue
            reachable = False
            for direction in DIRECTIONS:
                dx, dy = STEP[direction]
                neighbor = m.tile_at(tile.x + dx, tile.y + dy) if (
                    0 <= tile.x + dx < m.width and 0 <= tile.y + dy < m.height
                ) else None
                if neighbor is None:
                    reachable |= getattr(m, direction) in self.layout.maps
                elif is_open(neighbor) and not neighbor.dir_block & side_bit[OPPOSITE[direction]]:
                    reachable = True
            if not reachable:
                self._set_attribute(tile.x, tile.y, _blocked())
                self.counts["sealed"] += 1
        self.session.losses.add(
            "Wall between two tiles",
            "Intersect blocks whole tiles, not single edges. Players can cross these.",
            self._where(), count=partial,
        )

    def _place_edge_warps(self, m: LegacyMap) -> None:
        for warp in self.layout.edge_warps(m):
            x, y = warp.source
            if (min(x, m.width - 1), min(y, m.height - 1)) in self._taken and (
                x < m.width and y < m.height
            ):
                continue
            inside_x, inside_y = min(x, m.width - 1), min(y, m.height - 1)
            canvas, lx, ly = self._canvas(inside_x, inside_y)
            lx, ly = lx + (x - inside_x), ly + (y - inside_y)
            canvas.attributes[lx][ly] = self._warp_attribute(warp.target_map, *warp.target)
            self.counts["edge warp"] += 1
        for direction in DIRECTIONS:
            if getattr(m, direction) > 0 and getattr(m, direction) not in self.layout.maps:
                self.session.losses.add(
                    "Border to nowhere", "The neighboring map does not exist.",
                    f"{self._where()}, {direction}: map {getattr(m, direction)}",
                )

    # Origins events ----------------------------------------------------------------------------

    def _place_origins_events(self, m: LegacyMap) -> None:
        translator = ev.OriginsEventTranslator(self.session.events, m)
        for event in m.events:
            if not event.pages:
                continue
            x, y = max(0, min(m.width - 1, event.x)), max(0, min(m.height - 1, event.y))
            self._add_event(
                x, y, event.name or f"Event {event.index}", translator.translate(event),
                is_global=event.is_global, event_id=translator.event_id(event.index),
            )

    # Monsters and people -----------------------------------------------------------------------

    def _place_npcs(self, m: LegacyMap) -> None:
        session = self.session
        for spawn in self._spawns(m):
            npc = session.project.npcs.get(spawn.npc_id)
            if npc is None:
                continue
            if becomes_event(session, npc):
                self._place_talker(m, spawn, npc)
                continue
            if spawn.x is None or spawn.y is None:
                # Intersect picks a random free tile of the map
                spot = self._free_tile(m, spawn.slot, roomy=False)
                canvas, _, _ = self._canvas(*(spot or (0, 0)))
                x = y = -1
            else:
                canvas, x, y = self._canvas(spawn.x, spawn.y)
            canvas.spawns.append(
                {
                    # 0 = random, 1-4 = up, down, left, right
                    "Direction": spawn.facing + 1 if x >= 0 and 0 <= spawn.facing <= 3 else 0,
                    "NpcId": json_guid(session.npcs[spawn.npc_id]),
                    "X": x,
                    "Y": y,
                }
            )

    def _spawns(self, m: LegacyMap) -> list[_Spawn]:
        """Every NPC of the map with its place. A spawn tile says where a slot's NPC appears."""
        tiles: dict[int, LegacyTile] = {}
        for tile in m.tiles:
            if tile.attr.kind == T.NPC_SPAWN and tile.attr.npc_slot:
                known = tiles.get(tile.attr.npc_slot)
                # SpawnNpc goes through all columns and keeps the last hit, the topmost in it
                if known is None or (tile.x, -tile.y) > (known.x, -known.y):
                    tiles[tile.attr.npc_slot] = tile

        found = []
        for spawn in m.npc_spawns:
            if spawn.spawn_type == 1:
                continue  # Appears only when an event calls it
            place = tiles.get(spawn.slot)
            if place is not None:
                found.append(
                    _Spawn(spawn.npc_id, spawn.slot, place.x, place.y, place.attr.npc_dir)
                )
            else:
                found.append(_Spawn(spawn.npc_id, spawn.slot, spawn.x, spawn.y, spawn.dir))

        for tile in m.tiles:  # Eight Destinies: so many of an NPC around a tile
            attr = tile.attr
            if attr.kind != T.NPC_SPAWN or not attr.spawn_npc:
                continue
            for spot in self._around(m, tile, attr.target_x)[: max(1, attr.spawn_count)]:
                found.append(_Spawn(attr.spawn_npc, 0, *spot, -1))
        return found

    @staticmethod
    def _around(m: LegacyMap, center: LegacyTile, radius: int) -> list[tuple[int, int]]:
        spots = []
        for x in range(max(0, center.x - radius), min(m.width, center.x + radius + 1)):
            for y in range(max(0, center.y - radius), min(m.height, center.y + radius + 1)):
                tile = m.tile_at(x, y)
                if tile is center or (tile is not None and tile.attr.kind == T.WALKABLE):
                    spots.append((max(abs(x - center.x), abs(y - center.y)), y, x))
        return [(x, y) for _, y, x in sorted(spots)]

    def _free_tile(self, m: LegacyMap, slot: int, *, roomy: bool) -> tuple[int, int] | None:
        """A free tile, always the same one for the same slot. ``roomy``: keep out of corridors."""
        free = {
            (t.x, t.y)
            for t in m.tiles
            if t.attr.kind == T.WALKABLE and t.dir_block == 0 and (t.x, t.y) not in self._taken
        }
        if roomy:
            wide = {
                (x, y)
                for x, y in free
                if sum((x + i, y + j) in free for i in (-1, 0, 1) for j in (-1, 0, 1)) == 9
            }
            free = wide or free
        if not free:
            return None
        spots = sorted(free)
        return spots[self.session.guids.get("spot", f"{m.index}:{slot}").int % len(spots)]

    def _place_talker(self, m: LegacyMap, spawn: _Spawn, npc: LegacyNpc) -> None:
        """A peaceful NPC with a line to say. It wanders like before, unless it keeps a shop."""
        if spawn.x is not None and spawn.y is not None:
            x, y = spawn.x, spawn.y
        else:
            spot = self._free_tile(m, spawn.slot, roomy=True)
            if spot is None:
                return
            x, y = spot
        key = f"npc:{spawn.slot}:{x}:{y}"
        lists = self._lists(x, y, key).start(
            [ev.chat(f"{npc.name}: {npc.attack_say.strip()}", bubble=True)]
        )
        facing_row = {0: 3, 1: 0, 2: 1, 3: 2}.get(spawn.facing, 0)
        movement = {
            "Type": 0 if npc.behavior == SHOPKEEPER else 1,  # 0 = stands, 1 = random
            "Frequency": 2,
            "Speed": 2,
            "Route": ev.empty_route(),
        }
        page = ev.page(
            lists,
            passable=False,
            graphic=ev.sprite_graphic(npc_sprite(self.session, npc), 0, facing_row),
            hide_name=False,
            movement=movement,
        )
        self._add_event(x, y, npc.name, [page], is_global=True, key=key)
        self.counts["talker"] += 1

    # Everything else ---------------------------------------------------------------------------

    def _write_trade_command(self) -> None:
        """Mirage maps can have a shop that opens with ``/trade`` anywhere on the map."""
        if not self._map_shops:
            return
        session = self.session

        def page(key: str, commands: list[ev.Json], conditions: str) -> ev.Json:
            lists = ev.CommandLists(session.guids.get, f"trade:{key}").start(commands)
            return ev.page(
                lists,
                conditions=conditions,
                common_trigger=ev.COMMON_SLASH_COMMAND,
                trigger_command="trade",
            )

        pages = [page("none", [ev.chat("There is no shop here.")], "[]")]
        for map_index, shop_id in sorted(self._map_shops.items()):
            here = ([ev.map_is(chunk.guid)] for chunk in self.layout.chunks[map_index])
            pages.append(
                page(
                    str(map_index), open_shop_commands(session, shop_id), ev.condition_lists(*here)
                )
            )
        session.add_event(session.guids.get("common_event", "trade"), "/trade", pages)

    def _note_map_losses(self, m: LegacyMap) -> None:
        losses, name = self.session.losses, self._where()
        if m.weather > 0:
            losses.add("Weather", "Intersect needs an animation for it. Pick one in the map.", name)
        if m.panorama > 0:
            losses.add("Panorama", "The panorama pictures are not converted yet.", name)
        if m.boss_npc > 0:
            losses.add(
                "Boss room",
                "When the boss dies, the other monsters die too and wait for its return. Build "
                "that with events.",
                name,
            )

    def _report_counts(self) -> None:
        warnings, counts = self.session.warnings, self.counts
        if counts["outside picture"]:
            warnings.append(
                f"{counts['outside picture']} tile(s) point outside their tileset picture and "
                "were left empty."
            )
        if self._missing_sheets:
            sheets = ", ".join(str(sheet) for sheet in sorted(self._missing_sheets))
            warnings.append(
                f"The source has no picture for tileset {sheets}. "
                f"{sum(self._missing_sheets.values())} tile(s) were left empty."
            )
        if counts["unknown layer"]:
            warnings.append(f"{counts['unknown layer']} tile(s) on unknown layers were left out.")
        if counts["frozen"]:
            self.session.losses.add(
                "Animated tile", "The tileset picture is missing, so it stands still.",
                count=counts["frozen"],
            )
        if counts["edge warp"]:
            warnings.append(
                f"{counts['edge warp']} edge tile(s) warp to the next map, because the border "
                "leads only one way, or the maps differ in size."
            )

    def _insert_map(self, m: LegacyMap, canvas: _Canvas) -> ev.Json:
        """Save one map and return its entry for the editor's map list."""
        session, manifest = self.session, self.session.manifest
        guid, name = canvas.chunk.guid, self.layout.name_of(m)
        neighbors = self.layout.neighbors(canvas.chunk)
        red, green, blue, alpha = m.tint_rgba
        created = session.next_time()

        def border(direction: str) -> str:
            return sql_guid(neighbors.get(direction))

        def blob(value: Any) -> sqlite3.Binary:
            return sqlite3.Binary(pickle_string(compact_json(value), compress=self.compress))

        fog_speed = _fog_speed(m.fog_speed)
        session.insert(
            "Maps",
            Id=sql_guid(guid),
            Name=name,
            AHue=alpha,
            Attributes=blob(canvas.attributes),
            BHue=blue,
            Brightness=100,
            Down=border("down"),
            Events=compact_json(canvas.events),
            Fog=(manifest.fogs.get(m.fog) or None) if m.fog > 0 else None,
            FogTransparency=max(0, min(255, m.fog_opacity)),
            FogXSpeed=fog_speed,
            FogYSpeed=fog_speed,
            GHue=green,
            HideEquipment=0,
            IsIndoors=1 if m.indoors else 0,
            Left=border("left"),
            Lights=compact_json(canvas.lights),
            Music=(manifest.resolve_music(m.music) or None) if m.music else None,
            NpcSpawns=compact_json(canvas.spawns),
            OverlayGraphic=None,
            Panorama=None,
            PlayerLightColor='{"A":255,"R":255,"G":255,"B":255}',
            PlayerLightExpand=0.0,
            PlayerLightIntensity=255,
            PlayerLightSize=300,
            RHue=red,
            Revision=max(0, m.revision),
            Right=border("right"),
            Sound=(manifest.resolve_sound(m.bgs) or None) if m.bgs else None,
            TileData=blob(canvas.layers),
            TimeCreated=created,
            Up=border("up"),
            WeatherAnimation=SQL_GUID_EMPTY,
            WeatherIntensity=0,
            WeatherXSpeed=0,
            WeatherYSpeed=0,
            ZoneType=m.moral if m.moral in (0, 1, 2) else 0,  # 0 = normal, 1 = safe, 2 = arena
        )
        return {
            "$type": f"{_MAP_LIST}.MapListMap, {_FRAMEWORK}",
            "MapId": json_guid(guid),
            "TimeCreated": created,
            "Name": name,
            "Type": 1,
        }


def _fog_speed(raw: int) -> int:
    """Origins moves fog a pixel up and left every ``255 - speed`` ms, Intersect 2 px/s per step."""
    if raw <= 0:
        return 0
    pixels_per_second = 1000 / max(16, 255 - raw)
    return -max(1, round(pixels_per_second / 2))

