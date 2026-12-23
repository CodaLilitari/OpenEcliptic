"""Common events for the places where players come back: boot points and checkpoints.

A boot point belongs to a map. In the Mirage line, players who left the game on that map come back
there. In the Origins line, players who died on it respawn there. Eclipse in between does the one,
the other or both (``engine_rules.py``). A checkpoint is a tile that saves a place for one player.
It counts on maps that have no boot point.

Intersect knows neither: players come back to where they left, and respawn where their class starts.
"""

from __future__ import annotations

import uuid

from . import events as ev
from .session import BuildSession

_Point = tuple[int, int, int]  # Legacy map, x, y

# Long enough for the respawn event to read the variable, short enough to be done before a player
# who respawned gets anywhere
_REMEMBER_DELAY_MS = 500


def write_boot_points(session: BuildSession) -> None:
    project = session.project
    points: dict[_Point, list[int]] = {}
    if not (project.boot_after_logout or project.boot_after_death or session.checkpoints):
        return
    for index, m in sorted(project.maps.items()):
        if m.boot_map <= 0:
            continue
        if m.boot_map not in project.maps:
            session.losses.add(
                "Boot point", "Its target map is missing.", f"{m.name or f'Map {index}'}"
            )
            continue
        points.setdefault((m.boot_map, m.boot_x, m.boot_y), []).append(index)
    if project.boot_after_logout:
        _write_login_event(session, points)
    starts = {(c.spawn_map, c.spawn_x, c.spawn_y) for c in project.classes.values()}
    if len(starts) == 1 and not session.checkpoints:
        points.pop(starts.pop(), None)  # Players respawn there anyway
    _write_respawn_events(session, points if project.boot_after_death else {})


def _write_login_event(session: BuildSession, points: dict[_Point, list[int]]) -> None:
    if not points:
        return
    played = session.events.own_switch("played_before", "Has played before")

    def page(key: str, command: ev.Json, conditions: str) -> ev.Json:
        lists = ev.CommandLists(session.guids.get, f"boot_login:{key}").start([command])
        return ev.page(lists, conditions=conditions, common_trigger=ev.COMMON_LOGIN)

    # The last page whose conditions hold is the one that runs
    pages = [page("first", ev.set_switch(played, True), "[]")]
    for number, (point, maps) in enumerate(points.items(), 1):
        here = [[ev.switch_is(played, True), ev.map_is(guid)] for guid in _chunks(session, maps)]
        pages.append(page(str(number), _warp(session, point), ev.condition_lists(*here)))
    event_id = session.guids.get("common_event", "boot_login")
    session.add_event(event_id, "Boot points: back in the game", pages)


def _write_respawn_events(session: BuildSession, points: dict[_Point, list[int]]) -> None:
    def page(key: str, variable: uuid.UUID, number: int, point: _Point) -> ev.Json:
        lists = ev.CommandLists(session.guids.get, f"boot_respawn:{key}:{number}")
        return ev.page(
            lists.start([_warp(session, point)]),
            conditions=ev.condition_lists([ev.variable_is(variable, ev.EQUAL, number)]),
            common_trigger=ev.COMMON_ON_RESPAWN,
        )

    pages = []
    if session.checkpoints:
        saved = session.events.own_variable("checkpoint", "Checkpoint (0 = none)")
        pages += [page("saved", saved, n, point) for point, n in session.checkpoints.items()]
    if points:
        # Of all pages whose conditions hold, the last one runs. A boot point beats a checkpoint
        chosen = _remember_boot_points(session, points)
        pages += [page("map", chosen, n, point) for n, point in enumerate(points, 1)]
    if pages:
        session.add_event(
            session.guids.get("common_event", "boot_respawn"), "Boot points: respawn", pages
        )


def _remember_boot_points(session: BuildSession, points: dict[_Point, list[int]]) -> uuid.UUID:
    """An event that keeps the number of the current map's boot point in a variable."""
    chosen = session.events.own_variable("respawn_point", "Respawn point (0 = class start)")
    lists = ev.CommandLists(session.guids.get, "boot_remember")
    # A player who dies is on the class's start map first, and that counts as a change of map.
    # Without the pause, the variable could change before the respawn event has read it.
    remember = [ev.wait(_REMEMBER_DELAY_MS), ev.change_variable(chosen, ev.VARIABLE_SET, 0)]
    for number, maps in enumerate(points.values(), 1):
        for guid in _chunks(session, maps):
            then = lists.branch([ev.change_variable(chosen, ev.VARIABLE_SET, number)])
            remember.append(ev.branch(ev.map_is(guid), then, lists.branch()))
    session.add_event(
        session.guids.get("common_event", "boot_remember"),
        "Boot points: remember where to respawn",
        [ev.page(lists.start(remember), common_trigger=ev.COMMON_MAP_CHANGED)],
    )
    return chosen


def _chunks(session: BuildSession, maps: list[int]) -> list[uuid.UUID]:
    return [chunk.guid for index in maps for chunk in session.layout.chunks[index]]


def _warp(session: BuildSession, point: _Point) -> ev.Json:
    return ev.warp(*session.layout.locate(*point))
