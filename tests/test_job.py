"""What the command line and the window share: finding the game, and where the new one goes."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import make_game, make_map
from openecliptic import detect, job
from openecliptic.ir import (
    EngineVariant,
    EventCommandKind,
    LegacyEvent,
    LegacyEventCommand,
    LegacyEventPage,
)


class TestFolders(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(prefix="openecliptic_job_")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()

    def make_playerworlds(self, *parts: str) -> Path:
        """Just enough for the engine to be recognised."""
        game = self.root.joinpath(*parts)
        (game / "Client" / "GFX").mkdir(parents=True)
        (game / "Server" / "maps").mkdir(parents=True)
        (game / "Server" / "StartAreas.ini").write_text("[START]\n", encoding="utf-8")
        return game

    def test_the_folder_next_to_the_right_one_will_do(self) -> None:
        game = self.make_playerworlds("Old stuff", "My Game")
        (self.root / "Old stuff" / "Photos").mkdir()
        self.assertEqual(job.recognise(game).variant, EngineVariant.PLAYERWORLDS_142)
        for picked in (game, game / "Client", game / "Server", game / "Server" / "maps",
                       game.parent):
            self.assertEqual(job.find_game(picked), game, picked)

    def test_two_games_in_a_folder_are_no_answer(self) -> None:
        self.make_playerworlds("Old stuff", "One")
        self.make_playerworlds("Old stuff", "Two")
        self.assertEqual(job.find_game(self.root / "Old stuff"), self.root / "Old stuff")
        games = job.games_inside(self.root / "Old stuff")
        self.assertEqual([game.name for game in games], ["One", "Two"])

    def test_unknown_games_stay_what_they_are(self) -> None:
        (self.root / "Mystery").mkdir()
        self.assertEqual(job.find_game(self.root / "Mystery"), self.root / "Mystery")

    def test_a_folder_without_a_game(self) -> None:
        photos = self.root / "Photos"
        photos.mkdir()
        (photos / "beach.png").write_bytes(b"")

        def is_empty(folder: Path) -> bool:
            profile = job.recognise(folder)
            return job.is_empty(job.parse_legacy_project(folder, profile=profile))

        self.assertTrue(is_empty(photos))
        self.assertFalse(is_empty(self.make_playerworlds("One")))
        (self.root / "Unknown" / "Client" / "gfx").mkdir(parents=True)  # Its pictures still count
        self.assertFalse(is_empty(self.root / "Unknown"))

    def test_a_huge_folder_does_not_take_forever(self) -> None:
        """Somebody will pick C: one day."""
        deep = self.root
        for _ in range(detect._MAX_DEPTH + 3):
            deep = deep / "x"
        deep.mkdir(parents=True)
        (deep / "Game.exe").write_bytes(b"")
        (self.root / "x" / "Near.EXE").write_bytes(b"")
        self.assertEqual(
            [p.name for p in detect._program_files(self.root)[".exe"]], ["Near.EXE"]
        )

    def test_the_new_game_never_goes_into_the_old_one(self) -> None:
        game = self.root / "My Game"
        self.assertTrue(job.is_inside(game, game))
        self.assertTrue(job.is_inside(game / "new", game))
        self.assertFalse(job.is_inside(self.root / "My Game for Intersect", game))

    def test_a_suggested_folder_holds_no_converted_game(self) -> None:
        game = self.root / "My Game"
        first = job.suggest_output(game)
        self.assertEqual(first, self.root / "My Game for Intersect")
        job.database_of(first).parent.mkdir(parents=True)
        self.assertEqual(job.suggest_output(game), first)  # An empty folder is no reason
        job.database_of(first).write_bytes(b"")
        self.assertEqual(job.suggest_output(game), self.root / "My Game for Intersect 2")

    def test_games_in_folders_nobody_may_write_to(self) -> None:
        game = self.root / "Program Files" / "My Game"
        game.mkdir(parents=True)
        self.assertEqual(job.suggest_output(game).parent, game.parent)
        self.assertEqual([p.name for p in game.parent.iterdir()], ["My Game"])  # Only tried
        with mock.patch.object(job, "_is_writable", return_value=False):
            self.assertEqual(job.suggest_output(game), Path.home() / "My Game for Intersect")
        self.assertFalse(job._is_writable(self.root / "not there"))

    def test_a_full_folder_is_not_filled_further(self) -> None:
        game, desktop = self.root / "My Game", self.root / "Desktop"
        desktop.mkdir()
        self.assertEqual(job.output_in(desktop, game), desktop)
        self.assertEqual(job.output_in(self.root / "new", game), self.root / "new")
        (desktop / "letter.txt").write_bytes(b"")
        inside = desktop / "My Game for Intersect"
        self.assertEqual(job.output_in(desktop, game), inside)
        job.database_of(inside).parent.mkdir(parents=True)
        job.database_of(inside).write_bytes(b"")
        self.assertEqual(job.output_in(inside, game), inside)  # Converting it again is meant


class TestProject(unittest.TestCase):
    def test_staff_events_are_counted(self) -> None:
        def rank(level: int) -> LegacyEventCommand:
            return LegacyEventCommand(
                EventCommandKind.SET_ACCESS, data=(level, 0, 0, 0, 0, 0), text=("",) * 5
            )

        town = make_map(1, "Town")
        page = LegacyEventPage(lists={1: [rank(4), rank(0)], 2: [rank(1)]})
        town.events = [LegacyEvent(1, "Baker", 5, 5, pages=[page])]
        self.assertEqual(
            job.count_staff_events(make_game(EngineVariant.ECLIPSE_ORIGINS_30, [town])), 2
        )

    def test_engines_have_names_that_people_know(self) -> None:
        labels = [variant.label for variant in EngineVariant]
        self.assertEqual(len(set(labels)), len(labels))
        self.assertEqual(EngineVariant.ECLIPSE_ORIGINS_422.label, "Eclipse Origins 4.2.2")
        self.assertFalse([label for label in labels if "_" in label])


if __name__ == "__main__":
    unittest.main()
