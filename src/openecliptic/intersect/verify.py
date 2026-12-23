"""Checks a ``gamedata.db`` the way Intersect's server, client and editor are going to read it.

It looks for three kinds of fault: a structure the server refuses to load, references and
positions that crash it later or lead nowhere, and numbers the editor's forms do not accept.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections import deque
from collections.abc import Iterator
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .lz4pickler import inspect_header, unpickle_string
from .maps import VALID_MAP_ATTRIBUTE_TYPES
from .schema import (
    EF_PRODUCT_VERSION,
    GAME_MIGRATION_IDS,
    GAME_TABLES,
    GUID_COLUMNS_BY_TABLE,
    JSON_GUID_EMPTY,
    OWNED_NON_NULL_COLUMNS,
    RESERVED_RESOURCE_STATE_GUIDS,
)

_FW_ASM = "Intersect.Framework.Core"
_CMD_NS = "Intersect.Framework.Core.GameObjects.Events.Commands"
_COND_NS = "Intersect.Framework.Core.GameObjects.Conditions.ConditionMetadata"

_UPPER_UUID_RE = re.compile(
    r"^[0-9A-F]{8}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{12}$"
)

# Columns that hold the id of a record in another table. All of them may be empty.
_REFERENCES: dict[str, dict[str, str]] = {
    "Classes": {"AttackAnimation": "Animations", "SpawnMap": "Maps"},
    "Items": {
        "Animation": "Animations", "AttackAnimation": "Animations",
        "EquipmentAnimation": "Animations", "Event": "Events", "Projectile": "Projectiles",
        "Spell": "Spells",
    },
    "Maps": {"WeatherAnimation": "Animations"},
    "Npcs": {
        "AttackAnimation": "Animations", "OnDeathEvent": "Events", "OnDeathPartyEvent": "Events",
    },
    "Resources": {"DeathAnimation": "Animations", "Event": "Events"},
    "Shops": {"DefaultCurrency": "Items"},
    "Spells": {
        "CastAnimation": "Animations", "HitAnimation": "Animations",
        "TickAnimation": "Animations", "Event": "Events", "Projectile": "Projectiles",
        "Warp_MapId": "Maps",
    },
}
# The same inside columns that hold a JSON list of objects
_LIST_REFERENCES: dict[str, dict[str, dict[str, str]]] = {
    "Classes": {"Items": {"Id": "Items"}, "Spells": {"Id": "Spells"}},
    "Maps": {"NpcSpawns": {"NpcId": "Npcs"}},
    "Npcs": {"Drops": {"ItemId": "Items"}},
    "Resources": {"Drops": {"ItemId": "Items"}},
    "Shops": {
        "BuyingItems": {"ItemId": "Items", "CostItemId": "Items"},
        "SellingItems": {"ItemId": "Items", "CostItemId": "Items"},
    },
}
_REQUIREMENTS: dict[str, tuple[str, ...]] = {
    "Items": ("UsageRequirements",),
    "Npcs": ("AttackOnSightConditions", "PlayerCanAttackConditions", "PlayerFriendConditions"),
    "Resources": ("HarvestingRequirements",),
    "Spells": ("CastRequirements",),
}

_MAX_STAT = float("nan")  # Stands for the MaxStat of config.json
_Limits = dict[str, tuple[float, float]]
# What the number boxes in Intersect.Editor/Forms/Editors accept. Opening a record with any other
# number throws an exception there. For columns that hold a list, each entry has to fit.
_EDITOR_LIMITS: dict[str, _Limits] = {
    "Animations": {
        "Lower_FrameCount": (1, 65_536), "Lower_XFrames": (1, 256), "Lower_YFrames": (1, 256),
        "Upper_FrameCount": (1, 65_536), "Upper_XFrames": (1, 256), "Upper_YFrames": (1, 256),
    },
    "Classes": {
        "AttackSpeedValue": (0, 10_000), "BaseExp": (1, 100_000), "BasePoints": (0, 255),
        "BaseStats": (0, _MAX_STAT), "BaseVitals": (0, 100_000), "CritChance": (0, 100),
        "Damage": (0, 10_000), "ExpIncrease": (0, 100), "PointIncrease": (0, 255),
        "Scaling": (0, 100), "StatIncreases": (0, _MAX_STAT), "VitalIncreases": (0, 10_000),
        "VitalRegen": (0, 100),
    },
    "Items": {
        "AttackSpeedValue": (0, 10_000), "Consumable_Value": (-10_000, 10_000),
        "Cooldown": (0, 1_000_000), "CritChance": (0, 100), "Damage": (0, 10_000),
        "Price": (0, 1_000_000), "Scaling": (0, 10_000), "StatsGiven": (-_MAX_STAT, _MAX_STAT),
        "VitalsRegen": (0, 100),
    },
    "Npcs": {
        "AttackSpeedValue": (0, 10_000), "CritChance": (0, 255), "Damage": (0, 10_000),
        "Experience": (0, 10**10), "FleeHealthPercentage": (0, 100), "MaxVital": (0, 1_000_000),
        "ResetRadius": (0, 9_999), "Scaling": (0, 255), "SightRange": (0, 20),
        "Stats": (0, _MAX_STAT), "VitalRegen": (0, 100),
    },
    "Resources": {"MaxHp": (0, 1_000_000), "MinHp": (0, 1_000_000), "VitalRegen": (0, 100)},
    "Spells": {
        "Combat_CastRange": (0, 20), "Combat_CritChance": (0, 100), "Combat_HitRadius": (0, 100),
        "Combat_HotDotInterval": (0, 60_000), "Combat_Scaling": (0, 10_000),
        "StatDiff": (-_MAX_STAT, _MAX_STAT), "VitalCost": (-10_000, 10_000),
        "VitalDiff": (-10_000, 10_000),
    },
}
_COMMAND_LIMITS: dict[str, _Limits] = {
    "ChangeItemsCommand": {"Quantity": (1, 100_000)},
    "RestoreHpCommand": {"Amount": (-100_000, 100_000)},
    "RestoreMpCommand": {"Amount": (-100_000, 100_000)},
    "ScreenFadeCommand": {"DurationMs": (1, 100_000)},
    "WaitCommand": {"Time": (0, 2**31 - 1)},
}
_CONDITION_LIMITS: dict[str, _Limits] = {
    "HasItemCondition": {"Quantity": (0, 100_000)},
    "LevelOrStatCondition": {"Value": (0, 100_000)},
}

# Fields of commands and conditions that must name an existing record
_NAMED_RECORDS: dict[str, str] = {
    "ClassId": "Classes", "ItemId": "Items", "NpcId": "Npcs", "ShopId": "Shops",
    "SpellId": "Spells",
}
_VARIABLE_TABLES = ("PlayerVariables", "ServerVariables", "GuildVariables", "UserVariables")
# Commands that go on with one of several lists of their page. The server does not check whether
# the list is there: without it, the first player to run the command takes the server down.
_BRANCHES: dict[str, int] = {
    "ChangeItemsCommand": 2, "ChangeNameCommand": 2, "ChangeSpellsCommand": 2,
    "ConditionalBranchCommand": 2, "CreateGuildCommand": 2, "DisbandGuildCommand": 2,
    "InputVariableCommand": 2, "ShowOptionsCommand": 4, "StartQuestCommand": 2,
}
_OPPOSITE = {"Up": "Down", "Down": "Up", "Left": "Right", "Right": "Left"}
_STEP = {"Up": (0, -1), "Down": (0, 1), "Left": (-1, 0), "Right": (1, 0)}


@dataclass
class VerificationResult:
    """Structured result of `verify_gamedata_db()`."""

    db_path: str
    passed: bool
    table_counts: dict[str, int] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    checked_maps: int = 0
    checked_assets: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def verify_gamedata_db(
    db_path: Path | str,
    client_resources_dir: Path | str | None = None,
    *,
    check_assets_exist: bool = True,
) -> VerificationResult:
    """Check a database, the ``config.json`` next to it and, optionally, the files it names."""
    path = Path(db_path)
    result = VerificationResult(db_path=str(path), passed=False)
    if not path.is_file():
        result.errors.append(f"Database file does not exist: {path}")
        return result

    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    try:
        audit = _Audit(conn, path.with_name("config.json"), result)
        if audit.check_structure():
            audit.check_records()
            audit.check_maps()
            audit.check_events()
            if client_resources_dir is not None and check_assets_exist:
                audit.check_files(Path(client_resources_dir))
    finally:
        conn.close()
    result.passed = not result.errors
    return result


class _Audit:
    """The checks. Each one notes what is wrong and goes on, so a run shows every fault.

    Intersect's editor leaves out of its JSON whatever is zero or empty, so a missing number is 0.
    """

    def __init__(self, conn: sqlite3.Connection, config: Path, result: VerificationResult) -> None:
        self.conn = conn
        self.result = result
        self.ids: dict[str, set[str]] = {}
        self.width = self.height = 0  # Of every map
        self.layers: set[str] = set()
        self.max_stat = 255
        self._read_config(config)

    def error(self, message: str) -> None:
        self.result.errors.append(message)

    def _read_config(self, path: Path) -> None:
        if not path.is_file():
            return
        try:
            config = json.loads(path.read_text(encoding="utf-8-sig"))
            game_map = config.get("Map", {})
            self.width, self.height = game_map.get("MapWidth", 32), game_map.get("MapHeight", 26)
            self.max_stat = config.get("Player", {}).get("MaxStat", 255)
            groups = game_map.get("Layers", {})
            for group in ("LowerLayers", "MiddleLayers", "UpperLayers"):
                self.layers.update(groups.get(group, []))
        except (ValueError, AttributeError) as exc:
            self.error(f"config.json is not readable: {exc}")

    # The database itself ------------------------------------------------------------------------

    def check_structure(self) -> bool:
        """Tables, migrations and column formats. False if there is no point in going on."""
        intact = self.conn.execute("PRAGMA integrity_check;").fetchone()
        if not intact or intact[0] != "ok":
            self.error(f"SQLite PRAGMA integrity_check failed: {intact}")
        violations = self.conn.execute("PRAGMA foreign_key_check;").fetchall()
        if violations:
            self.error(f"SQLite foreign key violations: {len(violations)}")

        tables = {
            r[0] for r in self.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        missing = sorted((GAME_TABLES | {"__EFMigrationsHistory"}) - tables)
        if missing:
            self.error(f"Missing required tables: {missing}")
            return False
        for table in sorted(GAME_TABLES):
            count = self.conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
            self.result.table_counts[table] = count
            if "Id" in GUID_COLUMNS_BY_TABLE.get(table, ()):
                rows = self.conn.execute(f'SELECT "Id" FROM "{table}"')
                self.ids[table] = {str(r[0]).lower() for r in rows}

        self._check_migrations()
        for table, columns in GUID_COLUMNS_BY_TABLE.items():
            for row in self._rows(table, columns):
                for column in columns:
                    value = row[column]
                    if value is None:
                        self.error(f"{table}.{column} has NULL GUID")
                    elif not isinstance(value, str) or not _UPPER_UUID_RE.match(value):
                        self.error(
                            f"{table}.{column} invalid/non-uppercase SQLite GUID: {value!r}"
                        )
        for table, columns in OWNED_NON_NULL_COLUMNS.items():
            for row in self._rows(table, columns):
                for column in columns:
                    if row[column] is None:
                        self.error(
                            f"{table}.{column} is NULL "
                            "(violates EF Core [Owned] non-nullable CLR property)"
                        )
        return True

    def _check_migrations(self) -> None:
        versions = {
            r["MigrationId"]: r["ProductVersion"]
            for r in self.conn.execute(
                'SELECT "MigrationId", "ProductVersion" FROM "__EFMigrationsHistory"'
            )
        }
        missing = [m for m in GAME_MIGRATION_IDS if m not in versions]
        if missing:
            self.error(
                f"Missing {len(missing)} __EFMigrationsHistory entries (e.g. {missing[:3]})"
            )
        other = [m for m, version in versions.items() if version != EF_PRODUCT_VERSION]
        if other:
            self.result.warnings.append(
                f"{len(other)} migrations have ProductVersion != {EF_PRODUCT_VERSION}"
            )

    # Records ------------------------------------------------------------------------------------

    def check_records(self) -> None:
        """References, requirements and number ranges, table by table."""
        for table, columns in _REFERENCES.items():
            for owner, row in self._records(table):
                for column, target in columns.items():
                    self._refer(owner, column, row[column], target)
        for table, lists in _LIST_REFERENCES.items():
            for owner, row in self._records(table):
                for column, fields in lists.items():
                    for entry in self._list(owner, column, row[column]):
                        for name, target in fields.items():
                            self._refer(owner, f"{column}.{name}", entry.get(name), target)
        for table, requirement_columns in _REQUIREMENTS.items():
            for owner, row in self._records(table):
                for column in requirement_columns:
                    self._check_conditions(f"{owner}.{column}", row[column])
        for table, limits in _EDITOR_LIMITS.items():
            for owner, row in self._records(table):
                for column, (low, high) in limits.items():
                    self._within(owner, column, row[column], low, high)

        for owner, row in self._records("Npcs"):
            for spell in self._list(owner, "Spells", row["Spells"]):
                self._refer(owner, "Spells", spell, "Spells", required=True)
        for owner, row in self._records("Items"):
            for trigger, event in json.loads(row["EventTriggers"] or "{}").items():
                self._refer(owner, f"EventTriggers.{trigger}", event, "Events", required=True)
        for owner, row in self._records("Classes"):
            self._inside_map(f"{owner} spawn", row["SpawnX"], row["SpawnY"])
        for owner, row in self._records("Spells"):
            if row["Warp_MapId"].lower() != JSON_GUID_EMPTY:
                self._inside_map(f"{owner} warp", row["Warp_X"], row["Warp_Y"])
        self._check_resource_states()
        self._check_animation_lights()
        for owner, row in self._records("MapFolders"):
            self._check_map_list(owner, json.loads(row["JsonData"] or "{}"))

    def _check_resource_states(self) -> None:
        for owner, row in self._records("Resources"):
            states = json.loads(row["States"] or "{}")
            if not isinstance(states, dict) or not states:
                self.error(f"{owner}.States must be a non-empty JSON object")
                continue
            for key in states:
                if key.lower() in RESERVED_RESOURCE_STATE_GUIDS:
                    self.error(f"{owner}.States uses reserved GUID {key}")

    def _check_animation_lights(self) -> None:
        for owner, row in self._records("Animations"):
            for half in ("Lower", "Upper"):
                frames = row[f"{half}_FrameCount"]
                lights = json.loads(row[f"{half}_Light"] or "[]")
                if not isinstance(lights, list) or len(lights) < frames:
                    self.error(
                        f"{owner}.{half}_Light length ({len(lights)}) < FrameCount ({frames})"
                    )

    def _check_map_list(self, owner: str, map_list: dict[str, Any]) -> None:
        for item in map_list.get("Items", []):
            if item.get("Type") == 1:
                self._refer(owner, "MapId", item.get("MapId"), "Maps", required=True)
            else:
                self._check_map_list(owner, item.get("Children", {}))

    # Maps ---------------------------------------------------------------------------------------

    def check_maps(self) -> None:
        homes = {
            r["Id"].lower(): r["MapId"].lower()
            for r in self.conn.execute('SELECT "Id", "MapId" FROM "Events" WHERE "CommonEvent" = 0')
        }
        links: dict[str, dict[str, str]] = {}
        listed: set[str] = set()
        for owner, row in self._records("Maps"):
            self.result.checked_maps += 1
            map_id = row["Id"].lower()
            links[map_id] = {side: row[side].lower() for side in _OPPOSITE}
            tiles = self._unpack(owner, "TileData", row["TileData"], dict)
            if tiles is not None:
                self._check_tiles(owner, tiles)
            attributes = self._unpack(owner, "Attributes", row["Attributes"], list)
            if attributes is not None:
                self._check_grid(f"{owner}.Attributes", attributes)
                for column in attributes:
                    for cell in column:
                        if cell is not None:
                            self._check_attribute(owner, cell)
            for spawn in self._list(owner, "NpcSpawns", row["NpcSpawns"]):
                x, y = spawn.get("X", 0), spawn.get("Y", 0)
                if (x, y) != (-1, -1):  # -1, -1 is a random place
                    self._inside_map(f"{owner} NpcSpawn", x, y)
            for event in map(str.lower, self._list(owner, "Events", row["Events"])):
                listed.add(event)
                if event not in self.ids["Events"]:
                    self.error(f"{owner} Events references missing EventId {event}")
                elif homes.get(event, map_id) != map_id:
                    self.error(f"{owner} local Event[{event}] has mismatched MapId={homes[event]}")
        for event in sorted(homes.keys() - listed):
            self.error(f"Events[{event}] is not in the event list of its map")
        self._check_links(links)

    def _check_tiles(self, owner: str, tiles: dict[str, Any]) -> None:
        if self.layers - tiles.keys():
            self.error(f"{owner}.TileData lacks the layers {sorted(self.layers - tiles.keys())}")
        for layer, grid in tiles.items():
            self._check_grid(f"{owner}.TileData[{layer}]", grid)
            for column in grid:
                for cell in column:
                    if isinstance(cell, dict) and cell.get("TilesetId"):
                        self._refer(owner, f"{layer} tile", cell["TilesetId"], "Tilesets")

    def _check_grid(self, what: str, grid: Any) -> None:
        if not isinstance(grid, list) or not grid:
            self.error(f"{what} is empty")
            return
        if not self.width:  # No config.json: the first map sets the size
            self.width, self.height = len(grid), len(grid[0])
        if len(grid) != self.width or any(len(column) != self.height for column in grid):
            self.error(f"{what} is not {self.width}x{self.height}")

    def _check_attribute(self, owner: str, cell: dict[str, Any]) -> None:
        full_name = cell.get("$type")
        if full_name not in VALID_MAP_ATTRIBUTE_TYPES:
            self.error(f"{owner} attribute has invalid $type: {full_name!r}")
            return
        name = _short_name(full_name)
        if name == "MapWarpAttribute":
            self._refer(owner, "warp", cell.get("MapId"), "Maps", required=True)
            self._inside_map(f"{owner} warp target", cell.get("X", 0), cell.get("Y", 0))
        elif name == "MapItemAttribute":
            self._refer(owner, "item tile", cell.get("ItemId"), "Items", required=True)
        elif name == "MapResourceAttribute":
            self._refer(owner, "resource tile", cell.get("ResourceId"), "Resources", required=True)
        elif name == "MapAnimationAttribute":
            animation = cell.get("AnimationId")
            self._refer(owner, "animation tile", animation, "Animations", required=True)

    def _check_links(self, links: dict[str, dict[str, str]]) -> None:
        """Links work both ways, and following them never puts two maps in one place."""
        for map_id, sides in links.items():
            for side, target in sides.items():
                if target == JSON_GUID_EMPTY:
                    continue
                if target not in links:
                    self.error(f"Maps[{map_id}].{side} points to non-existent MapId {target}")
                elif links[target][_OPPOSITE[side]] != map_id:
                    back = links[target][_OPPOSITE[side]]
                    self.error(
                        f"Maps[{map_id}].{side}={target} is not bidirectional "
                        f"({target}.{_OPPOSITE[side]}={back})"
                    )
        place: dict[str, tuple[int, int]] = {}
        for start in links:
            if start in place:
                continue
            place[start] = (0, 0)
            taken = {(0, 0): start}
            queue = deque([start])
            while queue:
                map_id = queue.popleft()
                for side, target in links[map_id].items():
                    if target not in links:
                        continue
                    cell = (place[map_id][0] + _STEP[side][0], place[map_id][1] + _STEP[side][1])
                    if target not in place and cell not in taken:
                        place[target], taken[cell] = cell, target
                        queue.append(target)
                    elif taken.get(cell) != target:
                        self.error(
                            f"Maps[{map_id}].{side}={target} does not fit on a flat map grid"
                        )

    # Events -------------------------------------------------------------------------------------

    def check_events(self) -> None:
        for owner, row in self._records("Events"):
            try:
                pages = json.loads(row["Pages"] or "[]")
            except ValueError as exc:
                self.error(f"{owner}.Pages invalid JSON: {exc}")
                continue
            if not isinstance(pages, list) or not pages:
                self.error(f"{owner}.Pages must be a JSON list with at least one page")
                continue
            if not row["CommonEvent"]:
                self._refer(owner, "MapId", row["MapId"], "Maps", required=True)
                self._inside_map(owner, row["SpawnX"], row["SpawnY"])
            for number, page in enumerate(pages):
                if isinstance(page, dict):
                    self._check_page(f"{owner}.Pages[{number}]", page)
                else:
                    self.error(f"{owner}.Pages[{number}] is not a JSON object")

    def _check_page(self, owner: str, page: dict[str, Any]) -> None:
        conditions = page.get("ConditionLists")
        inner = conditions.get("Lists") if isinstance(conditions, dict) else conditions
        if isinstance(inner, str):
            self._check_conditions(f"{owner}.ConditionLists.Lists", inner)
        else:
            self.error(
                f"{owner}.ConditionLists.Lists must be a JSON string "
                f"(ConditionListsSerializer), got {type(inner).__name__}"
            )
        lists = page.get("CommandLists")
        if not isinstance(lists, dict) or not lists:
            self.error(f"{owner}.CommandLists must be an object with at least one list")
            return
        for list_id, commands in lists.items():
            if not isinstance(commands, list):
                self.error(f"{owner}.CommandLists[{list_id}] must be a list")
                continue
            for number, command in enumerate(commands):
                self._check_command(f"{owner}.CommandLists[{list_id}][{number}]", command, lists)

    def _check_command(self, owner: str, command: Any, lists: dict[str, Any]) -> None:
        full_name = command.get("$type") if isinstance(command, dict) else None
        if (
            not isinstance(full_name, str)
            or not full_name.startswith(f"{_CMD_NS}.")
            or not full_name.endswith(f", {_FW_ASM}")
        ):
            self.error(f"{owner} invalid $type: {full_name!r}")
            return
        name = _short_name(full_name)
        owner = f"{owner} {name}"
        self._check_fields(owner, command, _COMMAND_LIMITS.get(name, {}))
        if name in _BRANCHES:
            branches = command.get("BranchIds", [])
            if len(branches) != _BRANCHES[name] or any(b not in lists for b in branches):
                self.error(
                    f"{owner} branches to a list its page does not have. This crashes the server"
                )
        if name == "ConditionalBranchCommand":
            self._check_condition(owner, command.get("Condition"))
        elif name == "PlayAnimationCommand":
            animation = command.get("AnimationId")
            self._refer(owner, "AnimationId", animation, "Animations", required=True)
        elif name == "StartCommmonEventCommand":  # Three m, as in the engine
            self._refer(owner, "EventId", command.get("EventId"), "Events", required=True)
        elif name == "WarpCommand":
            self._refer(owner, "MapId", command.get("MapId"), "Maps", required=True)
        if command.get("MapId", JSON_GUID_EMPTY) != JSON_GUID_EMPTY:
            self._refer(owner, "MapId", command["MapId"], "Maps")
            self._inside_map(owner, command.get("X", 0), command.get("Y", 0))

    def _check_conditions(self, owner: str, text: Any) -> None:
        """A column of requirement lists. Any of the lists is enough, all of its entries count."""
        try:
            requirement_lists = json.loads(text or "[]")
        except (TypeError, ValueError) as exc:
            self.error(f"{owner} invalid inner JSON: {exc}")
            return
        if not isinstance(requirement_lists, list):
            self.error(f"{owner} JSON does not decode to a list")
            return
        for requirement_list in requirement_lists:
            for condition in requirement_list.get("Conditions", []):
                self._check_condition(owner, condition)

    def _check_condition(self, owner: str, condition: Any) -> None:
        full_name = condition.get("$type") if isinstance(condition, dict) else None
        if (
            not isinstance(full_name, str)
            or not full_name.startswith(f"{_COND_NS}.")
            or not full_name.endswith(f", {_FW_ASM}")
        ):
            self.error(f"{owner} invalid condition $type: {full_name!r}")
            return
        name = _short_name(full_name)
        self._check_fields(f"{owner} {name}", condition, _CONDITION_LIMITS.get(name, {}))
        if name == "MapIsCondition":
            self._refer(owner, "MapId", condition.get("MapId"), "Maps", required=True)

    def _check_fields(self, owner: str, fields: dict[str, Any], limits: _Limits) -> None:
        for name, table in _NAMED_RECORDS.items():
            if name in fields:
                self._refer(owner, name, fields[name], table, required=True)
        variable = fields.get("VariableId", JSON_GUID_EMPTY)
        if variable != JSON_GUID_EMPTY:
            table = _VARIABLE_TABLES[fields.get("VariableType", 0)]
            self._refer(owner, "VariableId", variable, table)
        for name, (low, high) in limits.items():
            self._within(owner, name, fields.get(name, low), low, high)

    # Files --------------------------------------------------------------------------------------

    def check_files(self, root: Path) -> None:
        """Every picture and sound that a record names is there. Upper and lower case may differ."""
        present: dict[str, set[str]] = {}
        seen: set[tuple[str, str]] = set()
        # Music that is still MIDI. The maps already have its later name, and the client is silent
        # until the file is there
        midi = root / "music_midi_unconverted"
        waiting = {f"{p.stem.lower()}.ogg" for p in midi.iterdir()} if midi.is_dir() else set()
        for folder, file, owner in self._named_files():
            name = (file or "").strip()
            if not name or (folder, name.lower()) in seen:
                continue
            seen.add((folder, name.lower()))
            self.result.checked_assets += 1
            if folder not in present:
                directory = root / folder
                files = directory.iterdir() if directory.is_dir() else ()
                present[folder] = {p.name.lower() for p in files}
            if name.lower() not in present[folder] | (waiting if folder == "music" else set()):
                self.error(f"Missing asset file '{folder}/{name}' referenced by {owner}")

    def _named_files(self) -> Iterator[tuple[str, str | None, str]]:
        """``(folder, file, record)`` for every file name in the database."""
        columns: dict[str, dict[str, str]] = {
            "Animations": {
                "Sound": "sounds", "Lower_Sprite": "animations", "Upper_Sprite": "animations",
            },
            "Items": {
                "Icon": "items", "MalePaperdoll": "paperdolls", "FemalePaperdoll": "paperdolls",
            },
            "Maps": {"Music": "music", "Sound": "sounds", "Fog": "fogs"},
            "Npcs": {"Sprite": "entities"},
            "Shops": {"BuySound": "sounds", "SellSound": "sounds"},
            "Spells": {"Icon": "spells"},
            "Tilesets": {"Name": "tilesets"},
        }
        for table, folders in columns.items():
            for row in self._rows(table, ("Name", *folders)):
                for column, folder in folders.items():
                    # Intersect writes "None" where the editor's list is on its first entry
                    file = row[column] if row[column] != "None" else None
                    yield folder, file, f"{table[:-1]}({row['Name']})"
        for row in self._rows("Classes", ("Name", "Sprites")):
            for sprite in json.loads(row["Sprites"] or "[]"):
                yield "entities", sprite.get("Sprite"), f"Class({row['Name']})"
                yield "faces", sprite.get("Face"), f"Class({row['Name']})"
        for row in self._rows("Resources", ("Name", "States")):
            for state in json.loads(row["States"] or "{}").values():
                folder = "tilesets" if state.get("TextureType") == 1 else "resources"
                yield folder, state.get("TextureName"), f"Resource({row['Name']})"
        for row in self._rows("Events", ("Name", "Pages")):
            for page in json.loads(row["Pages"] or "[]"):
                graphic = page.get("Graphic") or {}
                graphic_folder = {1: "entities", 2: "tilesets"}.get(graphic.get("Type", 0))
                if graphic_folder:
                    yield graphic_folder, graphic.get("Filename"), f"Event({row['Name']})"
                yield "faces", page.get("FaceGraphic"), f"Event({row['Name']})"
                for commands in page.get("CommandLists", {}).values():
                    for command in commands:
                        name = _short_name(command.get("$type", ""))
                        if name == "PlaySoundCommand":
                            yield "sounds", command.get("File"), f"Event({row['Name']})"
                        elif name == "PlayBgmCommand":
                            yield "music", command.get("File"), f"Event({row['Name']})"
                        elif name == "ChangeSpriteCommand":
                            yield "entities", command.get("Sprite"), f"Event({row['Name']})"
                        elif name in ("ShowTextCommand", "ShowOptionsCommand"):
                            yield "faces", command.get("Face"), f"Event({row['Name']})"

    # Helpers ------------------------------------------------------------------------------------

    def _rows(self, table: str, columns: tuple[str, ...]) -> sqlite3.Cursor:
        names = ", ".join(f'"{column}"' for column in columns)
        return self.conn.execute(f'SELECT {names} FROM "{table}"')

    def _records(self, table: str) -> Iterator[tuple[str, sqlite3.Row]]:
        """Every row with a name for messages: table, id and the record's own name."""
        for row in self.conn.execute(f'SELECT * FROM "{table}"'):
            owner = f"{table}[{str(row['Id']).lower()}]"
            if "Name" in row.keys() and row["Name"]:
                owner += f" {row['Name']!r}"
            yield owner, row

    def _refer(
        self, owner: str, column: str, value: Any, table: str, *, required: bool = False
    ) -> None:
        record = str(value or JSON_GUID_EMPTY).lower()
        if record == JSON_GUID_EMPTY:
            if required:
                self.error(f"{owner}.{column} is empty, but must name one of the {table}")
        elif record not in self.ids[table]:
            self.error(f"{owner}.{column} references missing {table}[{record}]")

    def _within(self, owner: str, column: str, value: Any, low: float, high: float) -> None:
        if high != high:  # _MAX_STAT
            low, high = (-self.max_stat if low != low else low), self.max_stat
        numbers = json.loads(value) if isinstance(value, str) else [value]
        for number in numbers if isinstance(numbers, list) else [numbers]:
            if not isinstance(number, int | float) or not low <= number <= high:
                self.error(f"{owner}.{column} is {number}. The editor accepts {low} to {high}")

    def _inside_map(self, what: str, x: Any, y: Any) -> None:
        if self.width and not (0 <= x < self.width and 0 <= y < self.height):
            self.error(f"{what} is at ({x},{y}), outside a {self.width}x{self.height} map")

    def _list(self, owner: str, column: str, value: str | None) -> list[Any]:
        try:
            entries = json.loads(value or "[]")
        except ValueError as exc:
            self.error(f"{owner}.{column} invalid JSON: {exc}")
            return []
        if not isinstance(entries, list):
            self.error(f"{owner}.{column} must be a JSON list")
            return []
        return entries

    def _unpack(self, owner: str, column: str, blob: Any, kind: type) -> Any:
        if not isinstance(blob, bytes | bytearray) or not blob:
            self.error(f"{owner}.{column} is missing or empty")
            return None
        try:
            inspect_header(blob)
            value = json.loads(unpickle_string(blob))
        except Exception as exc:  # Damaged data can fail anywhere in the decoder
            self.error(f"{owner}.{column} failed LZ4/JSON decode: {exc}")
            return None
        if not isinstance(value, kind) or not value:
            self.error(f"{owner}.{column} decoded to an empty value or the wrong type")
            return None
        return value


def _short_name(full_name: str) -> str:
    """``Name`` from ``Namespace.Name, Assembly``."""
    return full_name.split(",", 1)[0].rsplit(".", 1)[-1]
