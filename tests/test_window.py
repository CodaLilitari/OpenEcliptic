"""The window, used like a person would. Skipped where there is no screen."""

from __future__ import annotations

import gc
import tempfile
import threading
import time
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest import mock

from helpers import make_game, make_map
from PIL import Image
from openecliptic import job
from openecliptic.ir import EngineVariant, LegacyProject, LegacyShop
from openecliptic.progress import Cancelled, Progress, Step

try:
    import tkinter as tk

    from openecliptic.gui import app as gui
    from openecliptic.gui.background import Background
except ImportError:
    tk = None  # type: ignore[assignment]

from openecliptic.gui.drawing import INK, SUN, UMBRA, Ecliptic, emblem, fit_map, map_sheet


def rgb(color: str) -> tuple[int, ...]:
    return tuple(int(color[i : i + 2], 16) for i in (1, 3, 5))


class TestDrawing(unittest.TestCase):
    def test_the_border_counts_the_tiles(self) -> None:
        green = Image.new("RGB", (320, 192), (0, 200, 0))
        sheet = map_sheet(green, 10, 6, 338, 210)
        self.assertEqual(sheet.size, (338, 210))  # 9 pixels of border on every side
        fields = [sheet.getpixel((9 + 32 * n + 16, 4)) == rgb(INK) for n in range(10)]
        self.assertEqual(fields, [True, False] * 5)

    def test_a_map_keeps_its_shape(self) -> None:
        self.assertEqual(fit_map(Image.new("RGB", (1000, 500)), 300, 300).size, (300, 150))
        self.assertEqual(fit_map(Image.new("RGB", (100, 50)), 900, 900).size, (200, 100))

    def test_the_sun_comes_out_on_its_way(self) -> None:
        middle = (32, 32)
        self.assertEqual(emblem(64, 0).getpixel(middle)[:3], rgb(UMBRA))
        self.assertEqual(emblem(64, 1).getpixel(middle)[:3], rgb(SUN))
        path = Ecliptic(600, 80)
        self.assertLess(path.position(0)[0], path.position(0.5)[0])
        self.assertLess(path.position(0.25)[1], path.position(0.75)[1])  # First up, then down
        for share in (-1, 0, 0.3, 1, 2):
            self.assertEqual(path.picture(share).size, (600, 80))


class WindowTestCase(unittest.TestCase):
    def setUp(self) -> None:
        if tk is None:
            self.skipTest("this Python has no Tk")
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"no screen: {error}")
        self.addCleanup(gc.collect)  # Here, and not in the thread of the next test
        folder = tempfile.TemporaryDirectory(prefix="openecliptic_window_")
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name).resolve()
        self.game = self.folder / "My Game"
        self.game.mkdir()
        self.output = self.folder / "My Game for Intersect"

    def patch(self, target: Any, name: str, **how: Any) -> mock.MagicMock:
        patcher = mock.patch.object(target, name, **how)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def wait(self, until: Callable[[], bool], seconds: float = 20) -> None:
        end = time.monotonic() + seconds
        while not until():
            self.root.update()
            time.sleep(0.005)
            self.assertLess(time.monotonic(), end, "the window takes too long")
        self.root.update()


class TestBackground(WindowTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.work = Background(self.root)
        self.addCleanup(self.root.destroy)
        self.addCleanup(self.work.close)

    def test_results_and_mistakes_arrive_in_the_window(self) -> None:
        work, seen = self.work, []
        work.run(lambda _: 42, seen.append, seen.append)
        self.assertTrue(work.busy)
        self.wait(lambda: not work.busy)
        mistake = ValueError("no")
        work.run(mock.Mock(side_effect=mistake), seen.append, seen.append)
        self.wait(lambda: not work.busy)
        self.assertEqual(seen, [42, mistake])

    def test_cancelling_reaches_the_work(self) -> None:
        work, ended = self.work, []

        def endless(progress: Progress) -> None:
            while True:
                progress(Step.MUSIC, 1, 2)
                time.sleep(0.005)

        work.run(endless, ended.append, ended.append)
        work.cancel()
        self.wait(lambda: not work.busy)
        self.assertIsInstance(ended[0], Cancelled)


class AppTestCase(WindowTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.variant = EngineVariant.ECLIPSE_ORIGINS_30
        self.patch(gui.job, "parse_legacy_project", side_effect=self.old_game)
        self.recognise = self.patch(gui.job, "recognise")
        self.browser = self.patch(gui.webbrowser, "open")
        self.opened = self.patch(gui, "_open")
        self.patch(gui.play, "can_start_games", return_value=False)
        self.app = gui.App(self.root)
        self.addCleanup(self.app.close)
        self.root.update()

    def old_game(self, *_: object, **__: object) -> LegacyProject:
        maps = [make_map(1, "Jail"), make_map(2, "Town"), make_map(3, "Forest")]
        shops = {1: LegacyShop(1, "Bakery")}
        return make_game(self.variant, maps, shops=shops)

    def open(self) -> None:
        self.app.open_game(self.game)
        self.idle()

    def idle(self) -> None:
        self.wait(lambda: not self.app.work.busy)

    @property
    def text(self) -> str:
        return self.app.notes.get("1.0", "end")

    @property
    def buttons(self) -> dict[str, Any]:
        return {b["text"]: b for b in self.app.buttons.winfo_children()}

    def press(self, name: str) -> None:
        self.buttons[name].invoke()
        self.root.update()


class TestWindow(AppTestCase):
    def test_it_begins_with_what_it_can_read(self) -> None:
        self.assertIn("PlayerWorlds", self.text)
        self.assertTrue(self.buttons["Convert"].instate(["disabled"]))
        with mock.patch.object(gui.filedialog, "askdirectory", return_value=""):
            self.app.open_button.invoke()  # Changed their mind
        self.assertIsNone(self.app.game)

    def test_a_game_shows_its_maps_and_what_is_in_it(self) -> None:
        with mock.patch.object(gui.filedialog, "askdirectory", return_value=str(self.game)):
            self.app.open_button.invoke()
        self.idle()
        self.assertIn("Test", self.text)
        self.assertIn("Eclipse Origins 3.0", self.text)
        self.assertRegex(self.text, r"3\s+maps")
        self.assertRegex(self.text, r"1\s+shop\n")
        names = []
        for _ in range(4):
            names.append(self.app.map_name["text"])
            self.app.turn_page(1)
        self.assertEqual(names, ["Jail", "Town", "Forest", "Jail"])
        self.assertEqual(self.app.output, self.output)

    def test_converting_from_start_to_end(self) -> None:
        self.open()
        self.buttons["Convert"].invoke()
        self.assertEqual(list(self.buttons), ["Cancel"])
        self.idle()
        self.assertTrue(job.database_of(self.output).is_file())
        self.assertIn("Done", self.app.status["text"])
        self.assertIn("Report", self.buttons)
        self.assertEqual(self.app._goal, 1.0)
        self.press("Open the folder")
        self.opened.assert_called_once_with(self.output)

    def test_enter_does_the_next_thing(self) -> None:
        with mock.patch.object(gui.filedialog, "askdirectory", return_value=str(self.game)):
            self.app._go_on()
        self.idle()
        self.app._go_on()
        self.assertTrue(self.app.work.busy)
        for widget in (self.app.staff_box, self.app.music_box, self.app.new_button):
            self.assertTrue(widget.instate(["disabled"]))
        self.app._go_on()  # Cancelling is nothing that should happen by accident
        self.idle()
        self.assertTrue(job.database_of(self.output).is_file())
        self.assertTrue(self.app.staff_box.instate(["!disabled"]))
        self.app._go_on()
        self.opened.assert_called_once_with(self.output)

    def test_a_converted_game_is_not_replaced_without_asking(self) -> None:
        self.open()
        self.press("Convert")
        self.idle()
        before = job.database_of(self.output).stat().st_mtime_ns
        self.app.open_game(self.game)
        self.idle()
        self.assertEqual(self.app.output, self.folder / "My Game for Intersect 2")
        self.app.output = self.output
        with mock.patch.object(gui.messagebox, "askyesno", return_value=False) as question:
            self.press("Convert")
        question.assert_called_once()
        self.assertFalse(self.app.work.busy)
        self.assertEqual(job.database_of(self.output).stat().st_mtime_ns, before)
        with mock.patch.object(gui.messagebox, "askyesno", return_value=True):
            self.press("Convert")
        self.idle()
        self.assertNotEqual(job.database_of(self.output).stat().st_mtime_ns, before)

    def test_the_old_game_is_no_place_for_the_new_one(self) -> None:
        self.open()
        self.app.output = self.game / "new"
        with mock.patch.object(gui.messagebox, "showinfo") as hint:
            self.press("Convert")
        hint.assert_called_once()
        self.assertEqual(list(self.game.iterdir()), [])

    def test_cancelling(self) -> None:
        def endless(*_: object, progress: Progress, **__: object) -> None:
            while True:
                progress(Step.MUSIC, 2, 71)
                time.sleep(0.005)

        self.open()
        with mock.patch.object(gui.job, "convert", side_effect=endless):
            self.press("Convert")
            self.wait(lambda: "track 3 of 71" in self.app.status["text"])
            self.press("Cancel")
            self.idle()
        self.assertIn("Stopped", self.app.status["text"])
        self.assertFalse(self.buttons["Convert"].instate(["disabled"]))

    def test_closing_the_window_ends_the_work(self) -> None:
        """Otherwise, FluidSynth would go on for a window that is gone."""
        ended = threading.Event()

        def endless(*_: object, progress: Progress, **__: object) -> None:
            try:
                while True:
                    progress(Step.MUSIC, 2, 71)
                    time.sleep(0.005)
            finally:
                ended.set()

        self.open()
        with mock.patch.object(gui.job, "convert", side_effect=endless):
            self.press("Convert")
            self.wait(lambda: "track 3 of 71" in self.app.status["text"])
            self.doCleanups()  # Closes the window
        self.assertTrue(ended.is_set())

    def test_an_unknown_engine_can_be_named(self) -> None:
        self.variant = EngineVariant.UNKNOWN
        self.open()
        self.assertIn("unknown", self.text)
        (choice,) = self.app.notes.winfo_children()
        choice.set("Mirage Source 3.0.3")
        self.variant = EngineVariant.MS303
        choice.event_generate("<<ComboboxSelected>>")
        self.idle()
        self.assertEqual(self.recognise.call_args.args, (self.game, "ms303"))
        self.assertIn("Mirage Source 3.0.3", self.text)

    def test_a_folder_without_a_game_changes_nothing(self) -> None:
        self.open()
        before = self.text
        here = [self.folder / name for name in "ab"]
        for engine, inside, words in (
            (EngineVariant.UNKNOWN, [], "There is no game in"),
            (EngineVariant.UNKNOWN, here, "There are 2 games in"),
            (EngineVariant.ECLIPSE_STABLE, here[:1], "This is Eclipse Stable, but without"),
        ):
            self.variant = engine
            with (
                mock.patch.object(gui.job, "is_empty", return_value=True),
                mock.patch.object(gui.job, "games_inside", return_value=inside),
            ):
                self.app.open_game(self.folder)
                self.idle()
            self.assertIn(words, self.app.status["text"])
            self.assertEqual(self.text, before)
            self.assertFalse(self.buttons["Convert"].instate(["disabled"]))
            self.assertEqual(self.app.game and self.app.game.folder, self.game)

    def test_mistakes_are_not_hidden(self) -> None:
        self.open()
        with mock.patch.object(gui.job, "convert", side_effect=KeyError("sprite 7")):
            self.press("Convert")
            self.idle()
        self.assertIn("sprite 7", self.text)
        self.press("Copy the details")
        self.assertIn("KeyError", self.root.clipboard_get())

    def test_folders_that_cannot_be_written_to(self) -> None:
        self.open()
        closed = PermissionError(13, "Permission denied", "gamedata.db")
        with mock.patch.object(gui.job, "convert", side_effect=closed):
            self.press("Convert")
            self.idle()
            self.assertIn("Choose another one", self.app.status["text"])
            self.assertIn("Convert", self.buttons)
            # With a converted game in it, it is more likely that Intersect is running
            job.database_of(self.output).parent.mkdir(parents=True)
            job.database_of(self.output).write_bytes(b"")
            with mock.patch.object(gui.messagebox, "askyesno", return_value=True):
                self.press("Convert")
            self.idle()
            self.assertIn("Close Intersect's server", self.app.status["text"])


class TestPlaying(AppTestCase):
    """What follows a conversion on Windows. Nothing is really fetched or started here."""

    def setUp(self) -> None:
        super().setUp()
        self.patch(gui.play, "can_start_games", return_value=True)
        windows = gui.play._PACKAGES["win32"]
        self.patch(gui.play, "package_for_this_computer", return_value=windows)
        self.calls, self.client = mock.Mock(), mock.Mock(**{"poll.return_value": None})
        for name, result in (
            ("find_package", None), ("is_package", True), ("has_intersect", False),
            ("download", Path("fetched.zip")), ("unpack", None), ("put_in_place", None),
            ("start_server", None), ("start_client", self.client),
        ):
            self.calls.attach_mock(self.patch(gui.play, name, return_value=result), name)
        self.open()
        self.press("Convert")
        self.idle()

    def did(self) -> list[str]:
        looking = ("find_package", "is_package", "has_intersect")
        return [call[0] for call in self.calls.mock_calls if call[0] not in looking]

    def click(self, name: str) -> None:
        self.press(name)
        self.idle()

    def test_the_first_time(self) -> None:
        self.click("Play it")
        self.assertIn("326 MB", self.text)
        self.assertEqual(self.did(), [])  # Nothing is downloaded without being asked for
        self.click("Download Intersect")
        self.assertEqual(
            self.did(), ["download", "unpack", "put_in_place", "start_server", "start_client"]
        )
        self.assertIn("running", self.text)

    def test_with_a_package_that_is_there_already(self) -> None:
        self.calls.find_package.return_value = Path("found.zip")
        self.click("Play it")
        self.assertEqual(self.did(), ["unpack", "put_in_place", "start_server", "start_client"])
        self.assertEqual(self.calls.unpack.call_args.args[:2], (Path("found.zip"), self.output))

    def test_the_next_time_it_just_starts(self) -> None:
        self.calls.has_intersect.return_value = True
        self.click("Play it")
        self.assertEqual(self.did(), ["put_in_place", "start_server", "start_client"])

    def test_choosing_a_package(self) -> None:
        self.click("Play it")
        with mock.patch.object(gui.filedialog, "askopenfilename", return_value="mine.zip"):
            self.calls.is_package.return_value = False
            self.click("I have it already…")
            self.assertIn("mine.zip is not the right file", self.app.status["text"])
            self.assertEqual(self.did(), [])
            self.click("Play it")
            self.calls.is_package.return_value = True
            self.click("I have it already…")
        self.assertEqual(self.calls.unpack.call_args.args[:2], (Path("mine.zip"), self.output))

    def test_a_client_that_gives_up(self) -> None:
        """It does so on computers without a proper driver for the graphics, and says nothing."""
        self.calls.has_intersect.return_value = True
        self.click("Play it")
        self.assertIn("Have fun", self.app.status["text"])
        self.client.poll.return_value = self.client.returncode = 1
        self.wait(lambda: "The client has stopped" in self.app.status["text"], 5)

    def test_everything_that_can_go_wrong_has_its_words(self) -> None:
        self.calls.has_intersect.return_value = True
        for error, words in (
            (gui.play.OtherServerError(), "Another game's server"),
            (gui.play.ServerStoppedError(Path("logs")), "reason is in logs"),
            (gui.play.DownloadError(), "internet connection"),
            (OSError(28, "No space left on device"), "No space left"),
            (Cancelled(), "Stopped"),
        ):
            self.calls.start_server.side_effect = error
            self.click("Play it")
            self.assertIn(words, self.app.status["text"])
            self.assertIn("Play it", self.buttons)
        self.calls.start_client.assert_not_called()


if __name__ == "__main__":
    unittest.main()
