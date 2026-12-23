"""Eclipse Origins map events: ``data/maps/map<N>_eventdata.dat``.

Despite the ``.dat`` extension these are INI text. Each event page is one section, and every
command of that page sits inside it under keys such as ``CommandList2Command1Index``::

    [Events]              EventCount=2
    [Event1]              Name, Global, x, y, PageCount
    [Event1Page1]         chkSwitch, GraphicType, Trigger, CommandListCount,
                          CommandList1CommandCount, CommandList1Command1Index,
                          CommandList1Command1Text1, CommandList1Command1Data1, ...

Field meanings follow ``modEventLogic.bas`` and ``modDatabase.bas`` of Eclipse Origins 2.3-4.2.2.
"""

from __future__ import annotations

from pathlib import Path

from ..ir import (
    EventCommandKind as K,
    LegacyEvent,
    LegacyEventCommand,
    LegacyEventPage,
    LegacyMoveStep,
)
from .ini_utils import ini_int, ini_str, read_ini_file

# Public Enum EventType (modEnumerations.bas). Entries from 42 on arrived with Origins 4.
_COMMAND_KINDS: dict[int, K] = {
    1: K.ADD_TEXT,
    2: K.SHOW_TEXT,
    3: K.SHOW_CHOICES,
    4: K.PLAYER_VAR,
    5: K.PLAYER_SWITCH,
    6: K.SELF_SWITCH,
    7: K.CONDITION,
    8: K.EXIT_PROCESS,
    9: K.CHANGE_ITEMS,
    10: K.RESTORE_HP,
    11: K.RESTORE_MP,
    12: K.LEVEL_UP,
    13: K.CHANGE_LEVEL,
    14: K.CHANGE_SKILLS,
    15: K.CHANGE_CLASS,
    16: K.CHANGE_SPRITE,
    17: K.CHANGE_SEX,
    18: K.CHANGE_PK,
    19: K.WARP_PLAYER,
    20: K.SET_MOVE_ROUTE,
    21: K.PLAY_ANIMATION,
    22: K.PLAY_BGM,
    23: K.FADEOUT_BGM,
    24: K.PLAY_SOUND,
    25: K.STOP_SOUND,
    26: K.CUSTOM_SCRIPT,
    27: K.SET_ACCESS,
    28: K.OPEN_BANK,
    29: K.OPEN_SHOP,
    30: K.GIVE_EXP,
    31: K.SHOW_CHAT_BUBBLE,
    32: K.LABEL,
    33: K.GOTO_LABEL,
    34: K.SPAWN_NPC,
    35: K.FADE_IN,
    36: K.FADE_OUT,
    37: K.FLASH_WHITE,
    38: K.SET_FOG,
    39: K.SET_WEATHER,
    40: K.SET_TINT,
    41: K.WAIT,
    42: K.OPEN_MAIL,
    43: K.BEGIN_QUEST,
    44: K.END_QUEST,
    45: K.QUEST_TASK,
    46: K.SHOW_PICTURE,
    47: K.HIDE_PICTURE,
    48: K.WAIT_MOVEMENT,
    49: K.HOLD_PLAYER,
    50: K.RELEASE_PLAYER,
}

# Guards against a corrupt count turning one bad file into millions of lookups
_MAX_ITEMS = 10_000


def _count(ini: dict, section: str, key: str) -> int:
    return max(0, min(_MAX_ITEMS, ini_int(ini, section, key, 0)))


def _parse_route(ini: dict, section: str, prefix: str) -> list[LegacyMoveStep]:
    steps = []
    for i in range(1, _count(ini, section, f"{prefix}MoveRouteCount") + 1):
        key = f"{prefix}MoveRoute{i}"
        data = tuple(ini_int(ini, section, f"{key}Data{n}", 0) for n in range(1, 7))
        steps.append(LegacyMoveStep(index=ini_int(ini, section, f"{key}Index", 0), data=data))  # type: ignore[arg-type]
    return steps


def _parse_command(ini: dict, section: str, prefix: str) -> LegacyEventCommand:
    raw = ini_int(ini, section, f"{prefix}Index", 0)
    branch = f"{prefix}ConditionalBranch"
    return LegacyEventCommand(
        kind=_COMMAND_KINDS.get(raw, K.UNKNOWN),
        raw_index=raw,
        text=tuple(ini_str(ini, section, f"{prefix}Text{n}", "") for n in range(1, 6)),  # type: ignore[arg-type]
        data=tuple(ini_int(ini, section, f"{prefix}Data{n}", 0) for n in range(1, 7)),  # type: ignore[arg-type]
        condition=ini_int(ini, section, f"{branch}Condition", 0),
        condition_data=tuple(ini_int(ini, section, f"{branch}Data{n}", 0) for n in range(1, 4)),  # type: ignore[arg-type]
        then_list=ini_int(ini, section, f"{branch}CommandList", 0),
        else_list=ini_int(ini, section, f"{branch}ElseCommandList", 0),
        route=_parse_route(ini, section, prefix),
    )


def _parse_page(ini: dict, section: str) -> LegacyEventPage:
    def num(key: str) -> int:
        return ini_int(ini, section, key, 0)

    page = LegacyEventPage(
        graphic_type=num("GraphicType"),
        graphic=num("Graphic"),
        graphic_x=num("GraphicX"),
        graphic_y=num("GraphicY"),
        graphic_x2=num("GraphicX2"),
        graphic_y2=num("GraphicY2"),
        move_type=num("MoveType"),
        move_speed=num("MoveSpeed"),
        move_freq=num("MoveFreq"),
        ignore_if_blocked=num("IgnoreMoveRoute") != 0,
        repeat_route=num("RepeatMoveRoute") != 0,
        route=_parse_route(ini, section, ""),
        walk_anim_off=num("WalkAnim") != 0,
        dir_fix=num("DirFix") != 0,
        walk_through=num("WalkThrough") != 0,
        show_name=num("ShowName") != 0,
        trigger=num("Trigger"),
        position=num("Position"),
    )
    if num("chkVariable") == 1:
        # Confusingly, VariableCondition is the value and VariableCompare the comparison
        page.variable = (num("VariableIndex"), num("VariableCompare"), num("VariableCondition"))
    if num("chkSwitch") == 1:
        page.switch = (num("SwitchIndex"), num("SwitchCompare") == 0)
    if num("chkHasItem") == 1:
        page.has_item = (num("HasItemIndex"), max(1, num("HasItemAmount")))
    if num("chkSelfSwitch") == 1 and num("SelfSwitchIndex") > 0:
        # The page editor's list starts with "None", so self switch A is 1 here
        page.self_switch = (num("SelfSwitchIndex") - 1, num("SelfSwitchCompare") == 0)

    for lst in range(1, _count(ini, section, "CommandListCount") + 1):
        count = _count(ini, section, f"CommandList{lst}CommandCount")
        page.lists[lst] = [
            _parse_command(ini, section, f"CommandList{lst}Command{c}")
            for c in range(1, count + 1)
        ]
    return page


def parse_event_file(path: Path) -> list[LegacyEvent]:
    """Read every event of one map. Returns an empty list when the file is missing or empty."""
    if not path.is_file():
        return []
    ini = read_ini_file(path)
    events = []
    for i in range(1, _count(ini, "Events", "EventCount") + 1):
        section = f"Event{i}"
        if section.lower() not in ini:
            continue
        event = LegacyEvent(
            index=i,
            name=ini_str(ini, section, "Name", "").strip(),
            x=ini_int(ini, section, "x", 0),
            y=ini_int(ini, section, "y", 0),
            is_global=ini_int(ini, section, "Global", 0) != 0,
        )
        for p in range(1, _count(ini, section, "PageCount") + 1):
            event.pages.append(_parse_page(ini, f"{section}Page{p}"))
        events.append(event)
    return events


def parse_names_file(path: Path | None, section: str, prefix: str) -> dict[int, str]:
    """Read ``switches.ini`` / ``variables.ini``: ``[Switches] Switch3Name=Cell door open``."""
    if path is None or not path.is_file():
        return {}
    values = read_ini_file(path).get(section.lower(), {})
    out: dict[int, str] = {}
    head, tail = prefix.lower(), "name"
    for key, value in values.items():
        number = key[len(head) : -len(tail)]
        if key.startswith(head) and key.endswith(tail) and number.isdecimal() and value.strip():
            out[int(number)] = value.strip()
    return out
