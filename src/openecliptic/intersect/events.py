"""Builds Intersect event pages, commands and conditions, and translates Eclipse Origins events.

Every dictionary built here mirrors a C# class under
``Intersect.Framework.Core/GameObjects/Events`` or ``.../Conditions``. Intersect loads them with
``DefaultValueHandling.IgnoreAndPopulate``, which replaces a missing field with the *type's*
default instead of the class's initial value, so every field is always written out.
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from ..ir import (
    AssetManifest,
    EngineVariant,
    EventCommandKind as K,
    LegacyEvent,
    LegacyEventCommand,
    LegacyEventPage,
    LegacyMap,
    LegacyMoveStep,
    LegacyProject,
    LossLog,
)
from .schema import JSON_GUID_EMPTY, json_guid

_FW = "Intersect.Framework.Core"
_EVENTS_NS = f"{_FW}.GameObjects.Events"
_COMMANDS_NS = f"{_EVENTS_NS}.Commands"
_CONDITIONS_NS = f"{_FW}.GameObjects.Conditions.ConditionMetadata"

# EventTrigger
ACTION_BUTTON, PLAYER_COLLIDE, AUTORUN, PLAYER_BUMP = 0, 1, 2, 3
# CommonEventTrigger
COMMON_NONE, COMMON_LOGIN, COMMON_ON_RESPAWN = 0, 1, 3
COMMON_SLASH_COMMAND, COMMON_MAP_CHANGED = 4, 17
# VariableComparator, in the same order as the comparisons in modEventLogic.bas
EQUAL, GREATER_OR_EQUAL, LESS_OR_EQUAL, GREATER, LESS, NOT_EQUAL = range(6)
# VariableDataType
DATA_BOOLEAN, DATA_INTEGER = 1, 2
# VariableModType
VARIABLE_SET, VARIABLE_ADD, VARIABLE_SUBTRACT, VARIABLE_RANDOM = range(4)
# Access
ACCESS_NONE, ACCESS_MODERATOR, ACCESS_ADMIN = 0, 1, 2

EVENT_COMMAND_NAMES: frozenset[str] = frozenset(
    {
        "AddChatboxTextCommand",
        "ChangeGenderCommand",
        "ChangeItemsCommand",
        "ChangeLevelCommand",
        "ChangeSpellsCommand",
        "ChangeSpriteCommand",
        "ConditionalBranchCommand",
        "ExitEventProcessingCommand",
        "FadeoutBgmCommand",
        "GiveExperienceCommand",
        "GoToLabelCommand",
        "HoldPlayerCommand",
        "LabelCommand",
        "LevelUpCommand",
        "OpenBankCommand",
        "OpenShopCommand",
        "PlayAnimationCommand",
        "PlayBgmCommand",
        "PlaySoundCommand",
        "ReleasePlayerCommand",
        "RestoreHpCommand",
        "RestoreMpCommand",
        "ScreenFadeCommand",
        "SetAccessCommand",
        "SetClassCommand",
        "SetMoveRouteCommand",
        "SetSelfSwitchCommand",
        "SetVariableCommand",
        "ShowOptionsCommand",
        "ShowTextCommand",
        "SpawnNpcCommand",
        "StopSoundsCommand",
        "WaitCommand",
        "WaitForRouteCommand",
        "WarpCommand",
    }
)
CONDITION_NAMES: frozenset[str] = frozenset(
    {
        "AccessIsCondition",
        "ClassIsCondition",
        "HasItemCondition",
        "IsItemEquippedCondition",
        "KnowsSpellCondition",
        "LevelOrStatCondition",
        "MapIsCondition",
        "SelfSwitchCondition",
        "VariableIsCondition",
    }
)

MAX_AMOUNT = 100_000  # Where the editor's number boxes for items and vitals end

Json = dict[str, Any]
Lists = dict[str, list[Json]]


def _compact(obj: Any) -> str:
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False)


# --- Conditions ---------------------------------------------------------------------------------


def _condition(name: str, *, negated: bool = False, **fields: Any) -> Json:
    assert name in CONDITION_NAMES, name
    return {
        "$type": f"{_CONDITIONS_NS}.{name}, {_FW}",
        "Negated": negated,
        "ElseEnabled": True,
        **fields,
    }


def class_is(class_id: uuid.UUID) -> Json:
    return _condition("ClassIsCondition", ClassId=json_guid(class_id))


def has_item(item_id: uuid.UUID, quantity: int = 1, *, negated: bool = False) -> Json:
    return _condition(
        "HasItemCondition",
        negated=negated,
        ItemId=json_guid(item_id),
        Quantity=max(1, min(MAX_AMOUNT, quantity)),
        UseVariable=False,
        VariableType=0,
        VariableId=JSON_GUID_EMPTY,
        CheckBank=False,
    )


def item_equipped(item_id: uuid.UUID, *, negated: bool = False) -> Json:
    return _condition("IsItemEquippedCondition", negated=negated, ItemId=json_guid(item_id))


def knows_spell(spell_id: uuid.UUID) -> Json:
    return _condition("KnowsSpellCondition", SpellId=json_guid(spell_id))


def level_is(comparator: int, level: int) -> Json:
    return _condition(
        "LevelOrStatCondition",
        ComparingLevel=True,
        Stat=0,
        Comparator=comparator,
        Value=max(0, min(MAX_AMOUNT, level)),
        IgnoreBuffs=False,
    )


def stat_at_least(stat: int, value: int) -> Json:
    """The player's own stat, without equipment, as the old servers compare it."""
    return _condition(
        "LevelOrStatCondition",
        ComparingLevel=False,
        Stat=stat,
        Comparator=GREATER_OR_EQUAL,
        Value=min(MAX_AMOUNT, value),
        IgnoreBuffs=True,
    )


def access_is(access: int) -> Json:
    return _condition("AccessIsCondition", Access=access)


def map_is(map_id: uuid.UUID) -> Json:
    return _condition("MapIsCondition", MapId=json_guid(map_id))


def self_switch_is(index: int, value: bool) -> Json:
    return _condition("SelfSwitchCondition", SwitchIndex=index, Value=value)


def switch_is(variable_id: uuid.UUID, value: bool, *, shared: bool = False) -> Json:
    """``shared``: a server variable, the same for everyone, instead of a player's own."""
    return _condition(
        "VariableIsCondition",
        VariableType=1 if shared else 0,
        VariableId=json_guid(variable_id),
        Comparison={
            "$type": f"{_CONDITIONS_NS}.BooleanVariableComparison, {_FW}",
            "CompareVariableType": 0,
            "CompareVariableId": JSON_GUID_EMPTY,
            "ComparingEqual": True,
            "Value": value,
        },
    )


def variable_is(variable_id: uuid.UUID, comparator: int, value: int) -> Json:
    return _condition(
        "VariableIsCondition",
        VariableType=0,
        VariableId=json_guid(variable_id),
        Comparison={
            "$type": f"{_CONDITIONS_NS}.IntegerVariableComparison, {_FW}",
            "Comparator": comparator,
            "CompareVariableType": 0,
            "CompareVariableId": JSON_GUID_EMPTY,
            "Value": value,
            "MaxValue": 0,
            "TimeSystem": False,
        },
    )


def never() -> Json:
    """A condition no player can meet: levels start at 1."""
    return level_is(LESS, 1)


def condition_lists(*alternatives: Iterable[Json]) -> str:
    """Serialize alternatives (any one of them is enough) for a ``ConditionLists`` column."""
    lists = [
        {"Conditions": list(conditions), "Name": f"Requirement {i}"}
        for i, conditions in enumerate(alternatives, start=1)
    ]
    return _compact(lists)


# --- Commands -----------------------------------------------------------------------------------


def command(name: str, **fields: Any) -> Json:
    assert name in EVENT_COMMAND_NAMES, name
    return {"$type": f"{_COMMANDS_NS}.{name}, {_FW}", **fields}


def show_text(text: str, face: str = "") -> Json:
    return command("ShowTextCommand", Text=text, Face=face)


def chat(text: str, color: str = "White", *, channel: int = 0, bubble: bool = False) -> Json:
    """One chat line. ``bubble`` also shows it above the event."""
    return command(
        "AddChatboxTextCommand",
        Text=text,
        MessageType=40,  # ChatMessageType.Notice
        Color=color,
        Channel=channel,
        ShowChatBubble=bubble,
        ShowChatBubbleInProximity=False,
    )


def play_sound(file: str) -> Json:
    return command("PlaySoundCommand", File=file)


def restore_hp(amount: int) -> Json:
    """0 heals completely, a negative amount hurts."""
    return command("RestoreHpCommand", Amount=max(-MAX_AMOUNT, min(MAX_AMOUNT, amount)))


def restore_mp(amount: int) -> Json:
    return command("RestoreMpCommand", Amount=max(-MAX_AMOUNT, min(MAX_AMOUNT, amount)))


def open_shop(shop_id: uuid.UUID) -> Json:
    return command("OpenShopCommand", ShopId=json_guid(shop_id))


def open_bank() -> Json:
    return command("OpenBankCommand")


def wait(milliseconds: int) -> Json:
    return command("WaitCommand", Time=max(0, milliseconds))


def set_self_switch(index: int, value: bool) -> Json:
    return command("SetSelfSwitchCommand", SwitchId=index, Value=value)


def set_switch(variable_id: uuid.UUID, value: bool, *, shared: bool = False) -> Json:
    return command(
        "SetVariableCommand",
        VariableType=1 if shared else 0,
        VariableId=json_guid(variable_id),
        SyncParty=False,
        Modification={
            "$type": f"{_EVENTS_NS}.BooleanVariableMod, {_FW}",
            "Value": value,
            "DupVariableType": 0,
            "DupVariableId": JSON_GUID_EMPTY,
        },
    )


def change_variable(variable_id: uuid.UUID, mod_type: int, value: int, high: int = 0) -> Json:
    """``high`` is only for ``VARIABLE_RANDOM``: a number from ``value`` to ``high``."""
    return command(
        "SetVariableCommand",
        VariableType=0,
        VariableId=json_guid(variable_id),
        SyncParty=False,
        Modification={
            "$type": f"{_EVENTS_NS}.IntegerVariableMod, {_FW}",
            "ModType": mod_type,
            "Value": value,
            "HighValue": high,
            "DupVariableId": JSON_GUID_EMPTY,
        },
    )


# Commands that branch look their lists up without checking. An id that is not on the page takes
# the whole server down (CommandProcessing.cs), so these helpers have no default for them.


def change_items(
    item_id: uuid.UUID, quantity: int, *, add: bool, worked: str, failed: str
) -> Json:
    """Give or take items, then run the list ``worked`` or ``failed``."""
    return command(
        "ChangeItemsCommand",
        ItemId=json_guid(item_id),
        Add=add,
        ItemHandling=0,
        UseVariable=False,
        VariableType=0,
        VariableId=JSON_GUID_EMPTY,
        Quantity=max(1, min(MAX_AMOUNT, quantity)),
        BranchIds=[worked, failed],
    )


def change_spells(spell_id: uuid.UUID, *, add: bool, worked: str, failed: str) -> Json:
    return command(
        "ChangeSpellsCommand",
        SpellId=json_guid(spell_id),
        Add=add,
        RemoveBoundSpell=False,
        BranchIds=[worked, failed],
    )


def show_options(
    text: str, answers: list[tuple[str, str]], unused: Callable[[], str], face: str = ""
) -> Json:
    """A question with one to four ``(answer, list id)``. ``unused`` makes an empty list."""
    assert 1 <= len(answers) <= 4
    padded = answers + [("", unused()) for _ in range(4 - len(answers))]
    return command(
        "ShowOptionsCommand",
        Text=text,
        Options=[answer for answer, _ in padded],
        BranchIds=[list_id for _, list_id in padded],
        Face=face,
    )


def give_experience(amount: int) -> Json:
    return command(
        "GiveExperienceCommand",
        Exp=amount,
        UseVariable=False,
        VariableType=0,
        VariableId=JSON_GUID_EMPTY,
        EnableLosingLevels=False,
    )


def branch(condition: Json, then_id: str, else_id: str) -> Json:
    return command("ConditionalBranchCommand", Condition=condition, BranchIds=[then_id, else_id])


def warp(map_id: uuid.UUID, x: int, y: int, direction: int = 0) -> Json:
    """``direction``: 0 keeps the player's own, 1-4 = up, down, left, right."""
    return command(
        "WarpCommand",
        MapId=json_guid(map_id),
        X=x,
        Y=y,
        Direction=direction,
        ChangeInstance=False,
        InstanceType=0,
    )


# --- Pages --------------------------------------------------------------------------------------


def no_graphic() -> Json:
    return {"Filename": "", "Height": -1, "Type": 0, "Width": -1, "X": -1, "Y": -1}


def sprite_graphic(filename: str, frame: int = 0, facing_row: int = 0) -> Json:
    """``facing_row``: 0-3 = down, left, right, up, the order of the sheet's rows."""
    return {
        "Filename": filename, "Height": 0, "Type": 1, "Width": 0, "X": frame, "Y": facing_row,
    }


def tile_graphic(filename: str, x: int, y: int, columns: int = 1, rows: int = 1) -> Json:
    """A cut-out of a tileset. Intersect counts the *extra* tiles: 1x1 is stored as 0, 0."""
    return {
        "Filename": filename, "Height": rows - 1, "Type": 2, "Width": columns - 1, "X": x, "Y": y,
    }


def empty_route() -> Json:
    return {
        "Actions": [], "IgnoreIfBlocked": False, "RepeatRoute": False, "Target": JSON_GUID_EMPTY,
    }


def page(
    lists: Lists,
    *,
    trigger: int = ACTION_BUTTON,
    passable: bool = True,
    conditions: str = "[]",
    graphic: Json | None = None,
    layer: int = 1,
    hide_name: bool = True,
    freeze: bool | None = None,
    animation_id: str = JSON_GUID_EMPTY,
    movement: Json | None = None,
    walking_animation: bool = True,
    direction_fix: bool = False,
    common_trigger: int = COMMON_NONE,
    trigger_command: str | None = None,
    description: str = "",
) -> Json:
    """One ``EventPage``. The first entry of ``lists`` is where the page starts."""
    return {
        "AnimationId": animation_id,
        "CommandLists": lists,
        # ConditionListsSerializer wraps the list as a JSON *string*
        "ConditionLists": {"Lists": conditions},
        "Description": description,
        "DirectionFix": direction_fix,
        "DisablePreview": True,
        "FaceGraphic": "",
        "Graphic": graphic or no_graphic(),
        "HideName": hide_name,
        "InteractionFreeze": (trigger == ACTION_BUTTON) if freeze is None else freeze,
        "Layer": layer,
        "Movement": movement or {"Type": 0, "Frequency": 2, "Speed": 2, "Route": empty_route()},
        "Passable": passable,
        "Trigger": trigger,
        "CommonTrigger": common_trigger,
        "TriggerCommand": trigger_command,
        "TriggerId": JSON_GUID_EMPTY,
        "TriggerVal": JSON_GUID_EMPTY,
        "WalkingAnimation": walking_animation,
        "IgnoreNpcAvoids": False,
    }


class CommandLists:
    """The command lists of one page. Intersect starts with the first one it finds."""

    def __init__(self, new_id: Callable[[str, str], uuid.UUID], key: str) -> None:
        self._new_id = new_id
        self._key = key
        self._branches: Lists = {}

    def branch(self, commands: list[Json] | None = None) -> str:
        """Add a list for one side of a choice or test, and return its id."""
        list_id = json_guid(self._new_id("event_list", f"{self._key}:{len(self._branches) + 1}"))
        self._branches[list_id] = commands or []
        return list_id

    def start(self, commands: list[Json]) -> Lists:
        return {json_guid(self._new_id("event_list", self._key)): commands, **self._branches}


# --- Eclipse Origins events -> Intersect ---------------------------------------------------------

# QBColor-style numbers from modConstants.bas -> the names Intersect's Color.FromName knows
ORIGINS_COLORS: tuple[str, ...] = (
    "Black", "Blue", "Green", "Cyan", "Red", "Purple", "Orange", "Gray", "Gray",
    "Blue", "Green", "Cyan", "Red", "Pink", "Yellow", "White", "Orange", "Orange",
)

# Origins move-route opcodes -> MoveRouteEnum. The two lists hold the same steps in another order.
_ROUTE_STEPS: dict[int, int] = {
    **{n: n for n in range(1, 10)},          # Move, random, toward, away, forward, back
    10: 41, 11: 42, 12: 43,                  # Wait 100 / 500 / 1000 ms
    **{n: n - 3 for n in range(13, 23)},     # Face, turn
    23: 20, 24: 21, 25: 22, 26: 23, 27: 24, 28: 24,  # Speed. Origins has a sixth, faster one
    **{n: n - 4 for n in range(29, 34)},     # Frequency
    34: 30, 35: 31, 36: 32, 37: 33, 38: 34, 39: 35,  # Walk animation, fixed facing, walk-through
    40: 38, 41: 39, 42: 40,                  # Below, level with, above the player
}
_SET_GRAPHIC_STEP, _SET_GRAPHIC = 43, 44

# After one of these the original waits for the player, and only then notices that a switch
# changed which page the event should show
_BLOCKING = frozenset(
    {K.SHOW_TEXT, K.SHOW_CHOICES, K.OPEN_SHOP, K.OPEN_BANK, K.WAIT, K.WAIT_MOVEMENT}
)

_MAX_LIST_DEPTH = 40


@dataclass
class EventContext:
    """Everything an event can refer to, as Intersect ids."""

    project: LegacyProject
    manifest: AssetManifest
    losses: LossLog
    new_id: Callable[[str, str], uuid.UUID]
    items: dict[int, uuid.UUID]
    spells: dict[int, uuid.UUID]
    shops: dict[int, uuid.UUID]
    classes: dict[int, uuid.UUID]
    maps: dict[int, uuid.UUID]
    npcs: dict[int, uuid.UUID]
    animations: dict[int, uuid.UUID]
    # (legacy map, x, y) -> (Intersect map, x, y), set once the map layout is known
    locate: Callable[[int, int, int], tuple[uuid.UUID, int, int]] | None = None
    keep_staff_events: bool = False  # Whether events may make players staff
    staff_events: list[str] = field(default_factory=list)  # Where they do
    # Filled while converting, and written at the end: number -> name
    used_switches: dict[int, str] = field(default_factory=dict)
    used_variables: dict[int, str] = field(default_factory=dict)
    # Variables for rules that Intersect lacks: key -> (name, data type)
    used_own: dict[str, tuple[str, int]] = field(default_factory=dict)
    # Server variables that hold "this door is open": (map, x, y) -> name
    used_doors: dict[tuple[int, int, int], str] = field(default_factory=dict)

    def switch(self, number: int) -> uuid.UUID:
        self.used_switches[number] = self.project.switch_names.get(number) or f"Switch {number}"
        return self.new_id("player_variable", f"switch:{number}")

    def variable(self, number: int) -> uuid.UUID:
        self.used_variables[number] = (
            self.project.variable_names.get(number) or f"Variable {number}"
        )
        return self.new_id("player_variable", f"variable:{number}")

    def own_switch(self, key: str, name: str) -> uuid.UUID:
        return self._own(key, name, DATA_BOOLEAN)

    def own_variable(self, key: str, name: str) -> uuid.UUID:
        return self._own(key, name, DATA_INTEGER)

    def _own(self, key: str, name: str, data_type: int) -> uuid.UUID:
        self.used_own[key] = (name, data_type)
        return self.new_id("player_variable", key)

    def place(self, map_index: int, x: int, y: int) -> tuple[uuid.UUID, int, int]:
        if self.locate is None:
            return self.maps[map_index], max(0, x), max(0, y)
        return self.locate(map_index, x, y)

    def door(self, map_index: int, x: int, y: int) -> uuid.UUID:
        legacy_map = self.project.maps.get(map_index)
        label = (legacy_map.name if legacy_map else "") or f"Map {map_index}"
        self.used_doors[(map_index, x, y)] = f"Door open: {label} ({x}, {y})"
        return self.new_id("server_variable", f"door:{map_index}:{x}:{y}")


def variable_text_id(number: int) -> str:
    """The id that text codes use: ``\\pv{var3}`` prints Origins variable 3."""
    return f"var{number}"


class OriginsEventTranslator:
    """Translates the events of one Eclipse Origins map."""

    def __init__(self, ctx: EventContext, legacy_map: LegacyMap) -> None:
        self.ctx = ctx
        self.map = legacy_map
        self._event: LegacyEvent | None = None
        self._page_number = 0
        self._list_serial = 0

    # Public ------------------------------------------------------------------------------------

    def event_id(self, index: int) -> uuid.UUID:
        return self.ctx.new_id("map_event", f"{self.map.index}:origins:{index}")

    def translate(self, event: LegacyEvent) -> list[Json]:
        """All pages of one event. Pages keep their order: in both engines the last match wins."""
        self._event = event
        pages = []
        for number, legacy_page in enumerate(event.pages, start=1):
            self._page_number = number
            pages.append(self._page(event, legacy_page))
        return pages

    # Pages -------------------------------------------------------------------------------------

    def _page(self, event: LegacyEvent, p: LegacyEventPage) -> Json:
        lists: Lists = {}
        self._command_list(p, 1, lists, depth=0)

        if p.trigger == 1:
            # "Player touch" needs the player on the tile. If the event is solid that can never
            # happen, so bumping into it is the only touch left.
            trigger = PLAYER_COLLIDE if p.walk_through else PLAYER_BUMP
        else:
            trigger = AUTORUN if p.trigger == 2 else ACTION_BUTTON

        return page(
            lists,
            trigger=trigger,
            passable=p.walk_through,
            conditions=self._page_conditions(p),
            graphic=self._graphic(
                p.graphic_type, p.graphic, p.graphic_x, p.graphic_y, p.graphic_x2, p.graphic_y2
            ),
            layer=p.position if p.position in (0, 1, 2) else 1,
            hide_name=not p.show_name,
            movement={
                "Type": p.move_type if p.move_type in (0, 1, 2) else 0,
                "Frequency": max(0, min(4, p.move_freq)),
                "Speed": max(0, min(4, p.move_speed)),
                "Route": self._route(p.route, p.ignore_if_blocked, p.repeat_route),
            },
            walking_animation=not p.walk_anim_off,
            direction_fix=p.dir_fix,
        )

    def _page_conditions(self, p: LegacyEventPage) -> str:
        found: list[Json] = []
        if p.variable is not None:
            number, comparator, value = p.variable
            found.append(
                variable_is(self.ctx.variable(number), max(0, min(5, comparator)), value)
            )
        if p.switch is not None:
            found.append(switch_is(self.ctx.switch(p.switch[0]), p.switch[1]))
        if p.has_item is not None:
            item = self.ctx.items.get(p.has_item[0])
            found.append(has_item(item, p.has_item[1]) if item else never())
        if p.self_switch is not None:
            found.append(self_switch_is(max(0, min(3, p.self_switch[0])), p.self_switch[1]))
        return condition_lists(found) if found else "[]"

    def _graphic(self, kind: int, number: int, x: int, y: int, x2: int, y2: int) -> Json:
        if kind == 1:
            filename = self.ctx.manifest.sprites.get(number, "")
            if filename:
                return sprite_graphic(filename, max(0, min(3, x)), max(0, min(3, y)))
            self._lose("Event picture", "The sprite file is missing.", f"sprite {number}")
        elif kind == 2:
            ref = self.ctx.manifest.remap_tile(number, x, y)
            if ref is not None:
                columns = x2 - x if x2 > x else 1
                rows = y2 - y if y2 > y else 1
                return tile_graphic(ref.filename, ref.tile_x, ref.tile_y, columns, rows)
            self._lose("Event picture", "The tileset file is missing.", f"tileset {number}")
        return no_graphic()

    def _route(self, steps: list[LegacyMoveStep], ignore: bool, repeat: bool) -> Json:
        route = empty_route()
        route["IgnoreIfBlocked"] = ignore
        route["RepeatRoute"] = repeat
        for step in steps:
            if step.index == _SET_GRAPHIC_STEP:
                kind, number, x, x2, y, y2 = step.data
                graphic = self._graphic(kind, number, x, y, x2, y2)
                route["Actions"].append(
                    {"AnimationId": JSON_GUID_EMPTY, "Graphic": graphic, "Type": _SET_GRAPHIC}
                )
            elif step.index in _ROUTE_STEPS:
                route["Actions"].append(
                    {
                        "AnimationId": JSON_GUID_EMPTY,
                        "Graphic": None,
                        "Type": _ROUTE_STEPS[step.index],
                    }
                )
            else:
                self._lose("Move route step", "Unknown step number.", f"step {step.index}")
        return route

    # Command lists -----------------------------------------------------------------------------

    def _command_list(self, p: LegacyEventPage, number: int, lists: Lists, *, depth: int) -> str:
        """Translate list ``number`` and everything below it. Returns its new id."""
        self._list_serial += 1
        assert self._event is not None
        list_id = json_guid(
            self.ctx.new_id(
                "event_list",
                f"{self.map.index}:{self._event.index}:{self._page_number}:{self._list_serial}",
            )
        )
        out: list[Json] = []
        lists[list_id] = out
        if depth > _MAX_LIST_DEPTH:
            self._lose("Event commands", "Branches nested too deeply, or in a loop.", "")
            return list_id
        for cmd in self._in_working_order(p.lists.get(number, [])):
            translated = self._command(p, cmd, lists, depth)
            if translated is not None:
                out.extend(translated if isinstance(translated, list) else [translated])
        return list_id

    def _in_working_order(self, commands: list[LegacyEventCommand]) -> list[LegacyEventCommand]:
        """Move a command that switches the event to another page behind the ones that still run.

        Intersect stops an event the moment its page no longer applies. Origins only checks
        between ticks, so everything up to and including the next command that waits for the
        player still happened. Without this, "set switch, then warp" would never warp.
        """
        out = list(commands)
        i = 0
        while i < len(out):
            if not self._changes_own_page(out[i]):
                i += 1
                continue
            end = i + 1
            while end < len(out):
                if self._changes_own_page(out[end]) or self._depends_on(out[end], out[i]):
                    break
                end += 1
                if out[end - 1].kind in _BLOCKING:
                    break
            if end > i + 1:
                out.insert(end - 1, out.pop(i))
            i = end
        return out

    def _changes_own_page(self, cmd: LegacyEventCommand) -> bool:
        assert self._event is not None
        pages = self._event.pages
        if cmd.kind == K.PLAYER_SWITCH:
            return any(pg.switch and pg.switch[0] == cmd.data[0] for pg in pages)
        if cmd.kind == K.SELF_SWITCH:
            return any(pg.self_switch and pg.self_switch[0] == cmd.data[0] for pg in pages)
        if cmd.kind == K.PLAYER_VAR:
            return any(pg.variable and pg.variable[0] == cmd.data[0] for pg in pages)
        if cmd.kind == K.CHANGE_ITEMS:
            return any(pg.has_item and pg.has_item[0] == cmd.data[0] for pg in pages)
        return False

    @staticmethod
    def _depends_on(later: LegacyEventCommand, change: LegacyEventCommand) -> bool:
        """True when ``later`` tests the value ``change`` sets, or jumps around in the list."""
        if later.kind in (K.LABEL, K.GOTO_LABEL, K.EXIT_PROCESS):
            return True
        tested = {K.PLAYER_VAR: 0, K.PLAYER_SWITCH: 1, K.CHANGE_ITEMS: 2, K.SELF_SWITCH: 6}
        return (
            later.kind == K.CONDITION
            and later.condition == tested.get(change.kind)
            and later.condition_data[0] == change.data[0]
        )

    # Commands ----------------------------------------------------------------------------------

    def _command(
        self, p: LegacyEventPage, cmd: LegacyEventCommand, lists: Lists, depth: int
    ) -> Json | list[Json] | None:
        ctx, k, d = self.ctx, cmd.kind, cmd.data

        def sub(number: int) -> str:
            if number <= 0 or number not in p.lists:
                return self._empty_list(lists)
            return self._command_list(p, number, lists, depth=depth + 1)

        if k == K.ADD_TEXT:
            color = ORIGINS_COLORS[d[0]] if 0 <= d[0] < len(ORIGINS_COLORS) else "White"
            return chat(self._text(cmd.text[0]), color, channel=d[1] if d[1] in (0, 1, 2) else 0)
        if k == K.SHOW_TEXT:
            return show_text(self._text(cmd.text[0]), ctx.manifest.faces.get(d[0], ""))
        if k == K.SHOW_CHOICES:
            options: list[str] = []
            for option in cmd.text[1:]:
                if not option.strip():
                    break  # The engine stops at the first empty answer
                options.append(self._text(option.strip()))
            question, face = self._text(cmd.text[0]), ctx.manifest.faces.get(d[4], "")
            if not options:
                return show_text(question, face)
            answers = [(option, sub(d[i])) for i, option in enumerate(options)]
            return show_options(question, answers, lambda: self._empty_list(lists), face)
        if k == K.PLAYER_VAR:
            variable = ctx.variable(d[0])
            if d[1] == 3:
                return change_variable(
                    variable, VARIABLE_RANDOM, min(d[2], d[3]), max(d[2], d[3])
                )
            if d[1] in (0, 1, 2):
                return change_variable(variable, d[1], d[2])
        if k == K.PLAYER_SWITCH and d[1] in (0, 1):
            return set_switch(ctx.switch(d[0]), d[1] == 0)
        if k == K.SELF_SWITCH and d[1] in (0, 1) and 0 <= d[0] <= 3:
            return set_self_switch(d[0], d[1] == 0)
        if k == K.CONDITION:
            condition = self._branch_condition(cmd)
            if condition is None:
                condition = never()  # Reported by _branch_condition; the "else" side runs
            return branch(condition, sub(cmd.then_list), sub(cmd.else_list))
        if k == K.EXIT_PROCESS:
            return command("ExitEventProcessingCommand")
        if k == K.CHANGE_ITEMS:
            item = ctx.items.get(d[0])
            if item is None:
                return self._lose("Event command", "The item does not exist.", f"item {d[0]}")
            if d[1] in (1, 2):
                return change_items(
                    item, self._quantity(d[0], d[2]), add=d[1] == 1,
                    worked=self._empty_list(lists), failed=self._empty_list(lists),
                )
            return self._lose(
                "Event command",
                "Intersect can give or take items, but not set how many the player has.",
                f"set item {d[0]} to {d[2]}",
            )
        if k == K.RESTORE_HP:
            return restore_hp(0)
        if k == K.RESTORE_MP:
            return restore_mp(0)
        if k == K.LEVEL_UP:
            return command("LevelUpCommand")
        if k == K.CHANGE_LEVEL:
            return command("ChangeLevelCommand", Level=max(1, min(ctx.project.max_level, d[0])))
        if k == K.CHANGE_SKILLS:
            spell = ctx.spells.get(d[0])
            if spell is None:
                return self._lose("Event command", "The spell does not exist.", f"spell {d[0]}")
            return change_spells(
                spell, add=d[1] == 0,
                worked=self._empty_list(lists), failed=self._empty_list(lists),
            )
        if k == K.CHANGE_CLASS:
            cls = ctx.classes.get(d[0])
            if cls is None:
                return self._lose("Event command", "The class does not exist.", f"class {d[0]}")
            return command("SetClassCommand", ClassId=json_guid(cls))
        if k == K.CHANGE_SPRITE:
            sprite = ctx.manifest.sprites.get(d[0], "")
            if not sprite:
                return self._lose("Event command", "The sprite is missing.", f"sprite {d[0]}")
            return command("ChangeSpriteCommand", Sprite=sprite)
        if k == K.CHANGE_SEX:
            return command("ChangeGenderCommand", Gender=1 if d[0] == 1 else 0)
        if k == K.WARP_PLAYER:
            if d[0] not in ctx.maps:
                reason = "Warps to a map that does not exist."
                return self._lose("Event command", reason, f"map {d[0]}")
            return warp(*ctx.place(d[0], d[1], d[2]), d[3] if 0 <= d[3] <= 4 else 0)
        if k == K.SET_MOVE_ROUTE:
            if not self._event_exists(d[0]):
                reason = "Moves an event that does not exist."
                return self._lose("Event command", reason, f"event {d[0]}")
            route = self._route(cmd.route, d[1] != 0, d[2] != 0)
            route["Target"] = json_guid(self.event_id(d[0]))
            return command("SetMoveRouteCommand", Route=route)
        if k == K.WAIT_MOVEMENT:
            if not self._event_exists(d[0]):
                return None
            return command("WaitForRouteCommand", TargetId=json_guid(self.event_id(d[0])))
        if k == K.PLAY_ANIMATION:
            return self._play_animation(d)
        if k == K.PLAY_BGM:
            music = ctx.manifest.resolve_music(cmd.text[0])
            if not music:
                return self._lose("Event command", "No such music file was converted.", cmd.text[0])
            return command("PlayBgmCommand", File=music)
        if k == K.FADEOUT_BGM:
            return command("FadeoutBgmCommand")
        if k == K.PLAY_SOUND:
            sound = ctx.manifest.resolve_sound(cmd.text[0])
            if not sound:
                return self._lose("Event command", "No such sound file was converted.", cmd.text[0])
            return play_sound(sound)
        if k == K.STOP_SOUND:
            return command("StopSoundsCommand")
        if k == K.SET_ACCESS:
            return self._set_access(d[0])
        if k == K.OPEN_BANK:
            return open_bank()
        if k == K.OPEN_SHOP:
            shop = ctx.shops.get(d[0])
            if shop is None:
                return self._lose("Event command", "The shop does not exist.", f"shop {d[0]}")
            return open_shop(shop)
        if k == K.GIVE_EXP:
            return give_experience(d[0])
        if k == K.SHOW_CHAT_BUBBLE:
            # TARGET_TYPE_EVENT = 3. A bubble over the player or an NPC becomes a chat line.
            assert self._event is not None
            own = d[0] == 3 and d[1] == self._event.index
            return chat(self._text(cmd.text[0]), bubble=own)
        if k == K.LABEL:
            return command("LabelCommand", Label=cmd.text[0].strip())
        if k == K.GOTO_LABEL:
            return command("GoToLabelCommand", Label=cmd.text[0].strip())
        if k == K.SPAWN_NPC:
            return self._spawn_npc(d[0])
        if k in (K.FADE_IN, K.FADE_OUT):
            return command(
                "ScreenFadeCommand",
                FadeType=1 if k == K.FADE_IN else 2,
                WaitForCompletion=False,
                DurationMs=1000,
            )
        if k == K.WAIT:
            return wait(d[0])
        if k == K.HOLD_PLAYER:
            return command("HoldPlayerCommand")
        if k == K.RELEASE_PLAYER:
            return command("ReleasePlayerCommand")

        reason = {
            K.CUSTOM_SCRIPT: "It runs VB6 server code (modCustomScripts).",
            K.CHANGE_PK: "Intersect has no player-killer flag.",
            K.FLASH_WHITE: "Intersect has no screen flash.",
            K.SET_FOG: "Fog belongs to the map in Intersect and cannot change during play.",
            K.SET_WEATHER: "Weather belongs to the map in Intersect and cannot change during play.",
            K.SET_TINT: "The tint belongs to the map in Intersect and cannot change during play.",
            K.OPEN_MAIL: "Intersect has no mailbox.",
            K.BEGIN_QUEST: "Quests are not converted yet.",
            K.END_QUEST: "Quests are not converted yet.",
            K.QUEST_TASK: "Quests are not converted yet.",
            K.SHOW_PICTURE: "The pictures folder is not converted yet.",
            K.HIDE_PICTURE: "The pictures folder is not converted yet.",
        }.get(k, "Its settings do not match anything the engine does.")
        return self._lose("Event command", reason, k.value.replace("_", " "))

    def _branch_condition(self, cmd: LegacyEventCommand) -> Json | None:
        ctx, (d1, d2, d3) = self.ctx, cmd.condition_data
        kind = cmd.condition
        if kind == 0 and 0 <= d2 <= 5:
            return variable_is(ctx.variable(d1), d2, d3)
        if kind == 1:
            return switch_is(ctx.switch(d1), d2 == 0)
        if kind == 2:
            item = ctx.items.get(d1)
            # Origins 4 added the amount in Data2. Before that, one was enough.
            return has_item(item, max(1, d2)) if item else never()
        if kind == 3:
            cls = ctx.classes.get(d1)
            return class_is(cls) if cls else never()
        if kind == 4:
            spell = ctx.spells.get(d1)
            return knows_spell(spell) if spell else never()
        if kind == 5 and 0 <= d2 <= 5:
            return level_is(d2, d1)
        if kind == 6 and 0 <= d1 <= 3:
            return self_switch_is(d1, d2 == 0)
        reason = (
            "Quests are not converted yet. The 'otherwise' side always runs."
            if kind == 7
            else "Unknown kind of test. The 'otherwise' side always runs."
        )
        self._lose("Event condition", reason, f"kind {kind}")
        return None

    def _play_animation(self, d: tuple[int, ...]) -> Json | None:
        animation = self.ctx.animations.get(d[0])
        if animation is None:
            self._lose("Event command", "The animation does not exist.", f"animation {d[0]}")
            return None
        assert self._event is not None
        map_id = entity = JSON_GUID_EMPTY
        x = y = 0
        tile = (d[2], d[3]) if d[1] == 2 else None
        if d[1] == 1:
            target = next((e for e in self.map.events if e.index == d[2]), None)
            if target is None:
                reason = "Plays an animation on an event that does not exist."
                self._lose("Event command", reason, f"event {d[2]}")
                return None
            if target is self._event or any(page.always for page in target.pages):
                entity = json_guid(self.event_id(target.index))
            else:
                # It may not be there yet: the flash in which someone appears. Intersect would
                # play nothing then. The original uses the event's tile
                tile = (target.x, target.y)
        if tile is not None:
            place, x, y = self.ctx.place(self.map.index, *tile)
            map_id = json_guid(place)
        # SendAnimation got its "OnlyTo" with Origins 3.0
        variant = self.ctx.project.profile.variant
        only_player = not self._event.is_global and variant != EngineVariant.ECLIPSE_ORIGINS_23
        return command(
            "PlayAnimationCommand",
            AnimationId=json_guid(animation),
            Dir=0,
            MapId=map_id,
            EntityId=entity,
            X=x,
            Y=y,
            InstanceToPlayer=only_player,
        )

    def _spawn_npc(self, slot: int) -> Json | None:
        spawn = next((s for s in self.map.npc_spawns if s.slot == slot), None)
        npc = self.ctx.npcs.get(spawn.npc_id) if spawn else None
        if spawn is None or npc is None:
            self._lose("Event command", "Spawns a monster slot that is empty.", f"slot {slot}")
            return None
        assert self._event is not None
        x, y, facing = spawn.x, spawn.y, spawn.dir
        if x is None or y is None:
            # The original picks a random free tile. The event's own tile is the nearest fixed one.
            x, y, facing = self._event.x, self._event.y, 1
        place, x, y = self.ctx.place(self.map.index, x, y)
        return command(
            "SpawnNpcCommand",
            NpcId=json_guid(npc),
            Dir=facing if 0 <= facing <= 3 else 1,
            MapId=json_guid(place),
            EntityId=JSON_GUID_EMPTY,
            X=x,
            Y=y,
        )

    # Helpers -----------------------------------------------------------------------------------

    def _event_exists(self, index: int) -> bool:
        return any(e.index == index for e in self.map.events)

    def _quantity(self, item: int, amount: int) -> int:
        record = self.ctx.project.items.get(item)
        if record is None or not record.stackable:
            return 1
        if amount > MAX_AMOUNT:
            reason = f"One command can give or take {MAX_AMOUNT:,} at most, so it does that."
            self._lose("Amount", reason, f"{amount:,} of item {item}")
        return max(1, amount)

    def _empty_list(self, lists: Lists) -> str:
        self._list_serial += 1
        assert self._event is not None
        list_id = json_guid(
            self.ctx.new_id(
                "event_list",
                f"{self.map.index}:{self._event.index}:{self._page_number}:{self._list_serial}",
            )
        )
        lists[list_id] = []
        return list_id

    def _text(self, text: str) -> str:
        """``/name`` and ``/p`` stand for the player, ``/vN`` for a variable (ParseEventText)."""
        text = text.replace("/name", r"\pn")
        text = re.sub(r"/p(?![A-Za-z])", lambda _: r"\pn", text)

        def variable(match: re.Match[str]) -> str:
            number = int(match.group(1))
            self.ctx.variable(number)
            return rf"\pv{{{variable_text_id(number)}}}"

        return re.sub(r"/v(\d+)", variable, text)

    def _set_access(self, level: int) -> Json | None:
        if level <= 0:
            return command("SetAccessCommand", Access=ACCESS_NONE)
        if not self.ctx.keep_staff_events:
            return self._lose(
                "Event that makes players staff",
                "Left out on purpose: on a live server it would give strangers admin rights. "
                "There is an option that keeps it (command line: --keep-staff-events).",
                f"access level {level}",
            )
        self.ctx.staff_events.append(self._where())
        # Level 1 (monitor) looks after players. Everyone above may edit the game as well, which in
        # Intersect only admins can
        return command("SetAccessCommand", Access=ACCESS_MODERATOR if level == 1 else ACCESS_ADMIN)

    def _where(self) -> str:
        assert self._event is not None
        where = f"{self.map.name or f'Map {self.map.index}'}, event {self._event.index}"
        return f"{where} ({self._event.name})" if self._event.name else where

    def _lose(self, kind: str, reason: str, detail: str) -> Json | None:
        """Report something that is left out. Returns None, the command that takes its place."""
        where = self._where()
        self.ctx.losses.add(kind, reason, f"{where}: {detail}" if detail else where)
        return None
