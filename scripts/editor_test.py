#!/usr/bin/env python3
"""Open converted games in the real Intersect editor and see whether it minds.

    pip install . pywinauto
    python scripts/editor_test.py archives/engines/eclipseorigins_3.0 [--maps 10] [--pictures DIR]

Needs Windows and a screen of 1600x1000 or more. It works the editor with mouse and keyboard, so
leave both alone until it is done. Without a Windows computer, GitHub lends you one: see
.github/workflows/editor.yml.

The script converts the game, puts it together with Intersect and lets the editor open and save
every record, the maps with the most events and every event on them. A game passes if

- the editor shows no error and is still there in the end,
- everything it saved means the same as before,
- verify-db accepts what it saved, and the server starts with it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import traceback
import uuid
from collections.abc import Callable, Iterator
from contextlib import closing
from itertools import islice
from pathlib import Path
from typing import Any, NamedTuple, TypeVar

from openecliptic import job, play
from openecliptic.intersect.lz4pickler import unpickle_string
from openecliptic.intersect.verify import verify_gamedata_db

T = TypeVar("T")

NAME, PASSWORD = "tester", "throwaway123"

# What a converted game can have, and where it is in the menu "Game Editors"
EDITORS = {
    "animations": 1, "classes": 2, "common events": 3, "items": 6, "npcs": 7, "resources": 10,
    "shops": 11, "spells": 12, "variables": 13,
}
_TILE = 32
_NOBODY = "00000000-0000-0000-0000-000000000000"
# What the editor changes in every game, no matter who made it: it counts the versions of a map,
# writes down the type of commands and conditions, shows monsters without a reset radius the usual
# one, and limits the stack of whatever does not stack
_USUAL = re.compile(r"\.Type$|^Maps\.Revision$|^Npcs\.ResetRadius$|^Items\.Max\w+Stack$")

_began = time.monotonic()


def say(*words: object) -> None:
    print(f"[{time.monotonic() - _began:6.1f}]", *words, flush=True)


# The game ---------------------------------------------------------------------------------------


def put_together(old_game: Path, game: Path) -> None:
    folder = job.find_game(old_game.resolve())
    project = job.parse_legacy_project(folder, profile=job.recognise(folder))
    job.convert(project, game, skip_audio=True, editor_copy=False)
    package = play.package_for_this_computer()
    assert package is not None
    play.unpack(
        play.find_package(package) or play.download(package, play.downloads_folder()), game
    )
    play.put_in_place(game)


def add_account(game: Path) -> None:
    """An administrator, without registering in the client. The server has to be off."""
    sent = hashlib.sha256(PASSWORD.encode()).hexdigest().upper()  # By the editor
    salt = secrets.token_hex(32).upper()
    stored = hashlib.sha256((sent + salt).encode()).hexdigest().upper()
    rights = json.dumps(dict.fromkeys(("Editor", "Ban", "Kick", "Mute", "Api"), True))
    with closing(sqlite3.connect(game / "Server" / "resources" / "playerdata.db")) as db:
        db.execute(
            "INSERT INTO Users (Id, Name, Email, Password, Salt, Power, PlayTimeSeconds) "
            "VALUES (?, ?, ?, ?, ?, ?, 0)",
            (str(uuid.uuid4()).upper(), NAME, "tester@example.com", stored, salt, rights),
        )
        db.commit()


def stop(server: subprocess.Popen[bytes] | None) -> None:
    if server is not None:
        server.kill()
        server.wait()
        time.sleep(1)


class GameMap(NamedTuple):
    place: int  # In the editor's list. Several maps can have the same name
    name: str
    events: list[tuple[str, int, int]]


def busiest_maps(database: Path, limit: int) -> list[GameMap]:
    """The maps with the most events."""
    with closing(sqlite3.connect(database)) as db:
        ((listed,),) = db.execute("SELECT JsonData FROM MapFolders")
        maps = {
            entry["MapId"].upper(): GameMap(place, entry["Name"], [])
            for place, entry in enumerate(json.loads(listed)["Items"])
        }
        for key, name, x, y in db.execute(
            "SELECT MapId, Name, SpawnX, SpawnY FROM Events WHERE CommonEvent = 0 "
            "ORDER BY SpawnY, SpawnX"
        ):
            maps[key].events.append((name, x, y))
    return sorted(maps.values(), key=lambda m: -len(m.events))[:limit]


# The editor -------------------------------------------------------------------------------------


def patiently(read: Callable[[], T]) -> T:
    """Reading from another program fails now and then, and works a moment later."""
    for _ in range(10):
        try:
            return read()
        except (OSError, AttributeError, RuntimeError):  # Whatever pywinauto makes of it
            time.sleep(0.5)
    return read()


class Editor:
    """Intersect's editor, worked like a person would."""

    def __init__(self, game: Path, pictures: Path | None) -> None:
        self.pictures = pictures
        self.complaints: list[str] = []
        program = game / play.CLIENT / "Intersect Editor.exe"
        self.process = subprocess.Popen([str(program)], cwd=program.parent)
        self.main: Any = None
        self._menu: Any = None
        settings = json.loads(
            (game / "Server" / "resources" / "config.json").read_text(encoding="utf-8-sig")
        )["Map"]
        self._map_size = settings["MapWidth"] * _TILE, settings["MapHeight"] * _TILE

    def log_in(self) -> None:
        form = self._wait_for("Login", 60)
        if form is None:
            raise RuntimeError("The editor does not start")
        controls = self.controls(form)
        controls["txtUsername"].set_edit_text(NAME)
        controls["txtPassword"].set_edit_text(PASSWORD)
        for _ in range(5):  # Now and then, the server cannot read the first message of an editor
            while not controls["btnLogin"].is_enabled():  # Until it has found the server
                time.sleep(0.5)
            controls["btnLogin"].click_input()
            self.main = self._wait_for("Intersect Editor -", 25)
            if self.main is not None:
                break
        else:
            raise RuntimeError("The editor does not log in")
        time.sleep(5)  # Until it has loaded the pictures
        self.look_around("the start")

    def _wait_for(self, title: str, seconds: int) -> Any:
        for _ in range(seconds * 2):
            time.sleep(0.5)
            for window in self.windows():
                if title in window.window_text() and "Updating" not in window.window_text():
                    return window
            self.look_around(f"waiting for {title!r}")
        return None

    def windows(self) -> list[Any]:
        from pywinauto import Desktop

        found = []
        for window in patiently(Desktop(backend="win32").windows):
            try:
                if window.process_id() == self.process.pid and window.is_visible():
                    if window.window_text().strip():
                        found.append(window)
            except Exception:  # It was closed in the meantime
                continue
        return found

    @staticmethod
    def controls(window: Any) -> dict[str, Any]:
        """By the names they have in the source of the editor."""
        return {c.automation_id(): c for c in window.descendants() if c.automation_id()}

    def picture(self, name: str) -> None:
        if self.pictures is not None:
            from PIL import ImageGrab

            self.pictures.mkdir(parents=True, exist_ok=True)
            ImageGrab.grab().save(self.pictures / f"{re.sub(r'[^a-z0-9]+', '-', name.lower())}.png")

    def look_around(self, where: str) -> None:
        """Note every message box, and close it."""
        from pywinauto.keyboard import send_keys

        if self.process.poll() is not None:
            raise RuntimeError(f"The editor has ended. Last seen at {where}")
        for window in self.windows():
            if window.class_name() == "#32770":
                text = " ".join(c.window_text() for c in window.descendants() if c.window_text())
                self.complaints.append(f"{where}: {text}")
                say("ERROR", self.complaints[-1])
                self.picture(f"error {len(self.complaints)}")
                window.set_focus()
                send_keys("{ENTER}")
                time.sleep(1)

    def answer(self, button: str) -> bool:
        """Press a button in a question of the editor, if there is one."""
        for window in self.windows():
            controls = self.controls(window)
            if window.handle != self.main.handle and button in controls:
                controls[button].click_input()
                time.sleep(1)
                return True
        return False

    # Records

    def open_editor(self, kind: str) -> Any:
        from pywinauto import Application
        from pywinauto.keyboard import send_keys

        if self._menu is None:
            window = Application(backend="uia").connect(handle=self.main.handle).top_window()
            (self._menu,) = (
                item for item in window.descendants(control_type="MenuItem")
                if item.window_text() == "Game Editors"
            )
        before = {window.handle for window in self.windows()}
        for patience in (2, 3, 4, 5):
            self.main.set_focus()
            time.sleep(0.4)
            self._menu.click_input()
            time.sleep(0.6)
            send_keys(f"{{DOWN {EDITORS[kind]}}}{{ENTER}}", pause=0.08)
            time.sleep(patience)
            for window in self.windows():
                if window.handle not in before and window.class_name() != "#32770":
                    return window
            send_keys("{ESC}")
            self.look_around(f"opening {kind}")
        raise RuntimeError(f"The editor for {kind} does not open")

    def go_through(self, kind: str) -> int:
        """Open and save every record of one kind."""
        form = self.open_editor(kind)
        controls, count = self.controls(form), 0
        for node in self._nodes(controls["lstGameObjects"]):
            patiently(node.select)
            time.sleep(0.2)
            count += 1
            self.look_around(f"{kind}, {patiently(node.text)}")
        self.picture(kind)
        if count and "btnSave" in controls:
            controls["btnSave"].click_input()
        else:
            form.close()  # Without any record, there are no buttons
        time.sleep(1.5)
        self.look_around(f"saving {kind}")
        return count

    def _nodes(self, tree: Any) -> Iterator[Any]:
        waiting = list(patiently(tree.roots))
        while waiting:
            node = waiting.pop(0)
            patiently(node.expand)
            waiting = list(patiently(node.children)) + waiting
            yield node

    # Maps

    def edit_map(self, place: int, name: str, events: list[tuple[str, int, int]]) -> int:
        """Open a map, save every event on it, then the map. Returns the number of events."""
        from pywinauto.keyboard import send_keys

        def find_and_open() -> None:
            trees = (c for c in self.main.descendants() if "SysTreeView32" in c.class_name())
            tree = next(t for t in trees if t.is_visible())
            node = next(islice(self._nodes(tree), place, None))
            if node.text() != name:
                raise RuntimeError(f"The editor lists {node.text()!r} in the place of {name!r}")
            node.ensure_visible()
            node.click_input(double=True)

        # Whenever the server has saved a map, the editor makes its list anew. That is why nodes can
        # disappear, and clicks get lost
        for _ in range(5):
            patiently(find_and_open)
            time.sleep(3)
            self.answer("btnNo")  # Whether to save the map before
            self.look_around(f"opening the map {name}")
            if self.main.window_text().endswith(f" - {name}"):
                break
        else:
            raise RuntimeError(f"The map {name!r} does not open")
        self.controls(self.main)["btnEventsHeader"].click_input()
        time.sleep(0.8)
        self.picture(f"map {place} {name}")
        saved = 0
        for event, x, y in events:
            # If several share a tile, the editor opens the first of them
            here = {other for other, *tile in events if tile == [x, y]}
            controls = self._open_event(x, y, here)
            self.look_around(f"{name}, {event}")
            if not controls:
                self.complaints.append(f"{name}: the event {event!r} on {x}, {y} does not open")
                continue
            pages = [c for c in controls["pnlTabs"].children() if c.window_text().isdigit()]
            for page in reversed(pages):
                page.click_input()
                time.sleep(0.3)
                self.look_around(f"{name}, {event}, page {page.window_text()}")
            if not saved:
                self.picture(f"event {name}")
            controls["btnSave"].click_input()
            time.sleep(0.8)
            self.look_around(f"saving {name}, {event}")
            saved += 1
        self.main.set_focus()
        send_keys("^s")
        time.sleep(1.5)
        self.answer("btnYes")
        self.look_around(f"saving the map {name}")
        return saved

    def _open_event(self, x: int, y: int, names: set[str]) -> dict[str, Any]:
        for _ in range(3):
            self._double_click(x, y)
            form = next((w for w in self.windows() if w.handle != self.main.handle), None)
            controls = self.controls(form) if form else {}
            if "txtEventname" in controls:
                if controls["txtEventname"].window_text() in names:
                    return controls
                controls["btnCancel"].click_input()  # A miss, and the editor offers a new event
                time.sleep(1)
        return {}

    def _double_click(self, x: int, y: int) -> None:
        """On a tile of the map. Scrolls if it has to."""
        from pywinauto import mouse

        controls = self.controls(self.main)
        view, frame = controls["picMap"], controls["pnlMapContainer"]
        for scroll in (None, 7, 6):  # Stay, to the bottom, to the top
            if scroll is not None:
                frame.send_message(0x0115, scroll, 0)  # WM_VSCROLL
                time.sleep(0.4)
            inside, outside = view.rectangle(), frame.rectangle()
            # The editor keeps the map in the middle of its view
            left = inside.left + (inside.width() - self._map_size[0]) // 2
            top = inside.top + (inside.height() - self._map_size[1]) // 2
            place = left + x * _TILE + _TILE // 2, top + y * _TILE + _TILE // 2
            on_screen = outside.left < place[0] < outside.right - 20
            if on_screen and outside.top < place[1] < outside.bottom - 20:
                mouse.double_click(coords=place)
                time.sleep(1.3)
                return
        raise RuntimeError(f"The tile {x}, {y} is not on the screen. A larger one would help")


# Before and after -------------------------------------------------------------------------------


def meaning(value: Any) -> Any:
    """Without everything that is only the default. Only the converter writes that down."""
    if isinstance(value, bytes):
        value = unpickle_string(value)
    if isinstance(value, str):
        if value[:1] in ("[", "{"):
            try:
                return meaning(json.loads(value))
            except ValueError:
                return value
        return None if value in ("", _NOBODY) else value.lower() if len(value) == 36 else value
    if isinstance(value, list):
        return [meaning(entry) for entry in value]
    if isinstance(value, dict):
        found = {key: meaning(entry) for key, entry in value.items()}
        return {key: entry for key, entry in found.items() if entry not in (None, 0, [], {})}
    return value


def differences(before: Any, after: Any, where: str) -> Iterator[tuple[str, Any, Any]]:
    if isinstance(before, dict) and isinstance(after, dict):
        for key in before.keys() | after.keys():
            name = "*" if len(key) == 36 else key
            yield from differences(before.get(key), after.get(key), f"{where}.{name}")
    elif isinstance(before, list) and isinstance(after, list):
        if len(before) != len(after):
            yield f"the number of {where}", len(before), len(after)
        for one, other in zip(before, after):
            yield from differences(one, other, where)
    elif before != after:
        yield where, before, after


def compare(before: Path, after: Path) -> list[str]:
    """What the editor changed, apart from the usual."""
    found: list[str] = []
    with closing(sqlite3.connect(before)) as old, closing(sqlite3.connect(after)) as new:
        old.row_factory = new.row_factory = sqlite3.Row
        for (table,) in old.execute("SELECT name FROM sqlite_master WHERE type = 'table'"):
            if table.startswith("__"):
                continue
            rows = {row["Id"]: row for row in new.execute(f'SELECT * FROM "{table}"')}
            for row in old.execute(f'SELECT * FROM "{table}"'):
                owner = f"{table} {row['Name'] if 'Name' in row.keys() else row['Id']}"
                if row["Id"] not in rows:
                    found.append(f"{owner} is gone")
                    continue
                for column in row.keys():
                    one, other = row[column], rows[row["Id"]][column]
                    if one == other:
                        continue
                    for where, x, y in differences(
                        meaning(one), meaning(other), f"{table}.{column}"
                    ):
                        if not _USUAL.search(where):
                            found.append(f"{owner}: {where} was {x!r:.80}, is {y!r:.80}")
    return found


# All of it --------------------------------------------------------------------------------------


def test_game(old_game: Path, folder: Path, limit: int, pictures: Path | None) -> list[str]:
    """Returns what is wrong."""
    game = folder / f"{old_game.name} for Intersect"
    put_together(old_game, game)
    say("converted and put together with Intersect")
    database, before = job.database_of(game), folder / "before.db"
    shutil.copy(database, before)
    stop(play.start_server(game))  # So that there is a database for the account
    add_account(game)
    server = play.start_server(game)
    editor = Editor(game, pictures)
    problems: list[str] = []
    try:
        editor.log_in()
        editor.picture("start")
        records = {kind: editor.go_through(kind) for kind in EDITORS}
        say("records:", ", ".join(f"{count} {kind}" for kind, count in records.items() if count))
        for game_map in busiest_maps(database, limit):
            saved = editor.edit_map(*game_map)
            say(f"map {game_map.name!r}: {saved} of {len(game_map.events)} events")
    except (OSError, RuntimeError, StopIteration) as error:
        traceback.print_exc()
        problems.append(f"The test did not get to the end: {error!r}")
        editor.picture("failed")
    finally:
        editor.process.kill()
        time.sleep(3)  # The server may still be saving
        stop(server)
    problems += editor.complaints
    problems += compare(before, database)
    problems += verify_gamedata_db(
        database, client_resources_dir=game / play.CLIENT / "resources"
    ).errors
    stop(play.start_server(game))
    return problems


def set_screen(size: str) -> None:
    import win32api
    import win32con

    mode = win32api.EnumDisplaySettings(None, win32con.ENUM_CURRENT_SETTINGS)
    mode.PelsWidth, mode.PelsHeight = map(int, size.split("x"))
    mode.Fields = win32con.DM_PELSWIDTH | win32con.DM_PELSHEIGHT
    if win32api.ChangeDisplaySettings(mode, 0) != win32con.DISP_CHANGE_SUCCESSFUL:
        raise SystemExit(f"This screen cannot do {size}.")
    time.sleep(2)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("games", nargs="+", type=Path, help="Folders of old games.")
    parser.add_argument("--maps", type=int, default=10, help="How many maps of each (default: 10).")
    parser.add_argument("--pictures", type=Path, help="Folder for pictures of the screen.")
    parser.add_argument("--screen", help="Change the resolution first, for example 1920x1080.")
    args = parser.parse_args()
    if sys.platform != "win32":
        print("The Intersect editor only runs on Windows.", file=sys.stderr)
        return 2
    if args.screen:
        set_screen(args.screen)
    failed = False
    for old_game in args.games:
        say(f"=== {old_game.name}")
        with tempfile.TemporaryDirectory(prefix="editor_test_", ignore_cleanup_errors=True) as tmp:
            pictures = args.pictures / old_game.name if args.pictures else None
            problems = test_game(old_game, Path(tmp), args.maps, pictures)
        for problem in problems[:40]:
            say("   ", problem)
        failed = failed or bool(problems)
        print(f"{'FAILED' if problems else 'ok':6} {old_game.name}", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
