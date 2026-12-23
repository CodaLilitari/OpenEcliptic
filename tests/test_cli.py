"""The command line protects existing work and says what a conversion left out."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from openecliptic import __version__
from openecliptic.cli import main
from openecliptic.detect import detect_engine
from openecliptic.ir import EngineFamily, EngineVariant


def run(*arguments: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(list(arguments))
    return code, out.getvalue(), err.getvalue()


class TestConvert(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(prefix="openecliptic_cli_")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.game = self.root / "mystery"
        self.game.mkdir()
        (self.game / "readme.txt").write_text("Not a game", encoding="utf-8")

    def convert(self, *arguments: str) -> tuple[int, str, str]:
        out = str(self.root / "out")
        return run("convert", str(self.game), "-o", out, "--no-editor-mirror", *arguments)

    def test_unrecognised_game_says_so(self) -> None:
        code, out, _ = self.convert()
        self.assertEqual(code, 0)
        self.assertIn("was not recognised", out)
        self.assertIn("--family", out)
        report = (self.root / "out" / "CONVERSION_REPORT.md").read_text(encoding="utf-8")
        self.assertNotIn("everything found in the source was carried over", report)
        self.assertIn(f"OpenEcliptic {__version__}", report)

    def test_second_conversion_needs_force(self) -> None:
        self.assertEqual(self.convert()[0], 0)
        database = self.root / "out" / "Server" / "resources" / "gamedata.db"
        before = database.read_bytes()
        code, _, err = self.convert()
        self.assertEqual(code, 2)
        self.assertIn("--force", err)
        self.assertEqual(database.read_bytes(), before)
        self.assertEqual(self.convert("--force")[0], 0)

    def test_staff_events_only_on_request(self) -> None:
        for arguments, expected in (([], False), (["--keep-staff-events"], True)):
            with mock.patch("openecliptic.job.write_intersect_project") as writer:
                writer.side_effect = RuntimeError("far enough")
                with self.assertRaisesRegex(RuntimeError, "far enough"):
                    self.convert(*arguments)
            self.assertIs(writer.call_args.kwargs["keep_staff_events"], expected)

    def test_failed_conversion_keeps_the_old_database(self) -> None:
        self.convert()
        folder = self.root / "out" / "Server" / "resources"
        before = (folder / "gamedata.db").read_bytes()
        broken = mock.patch(
            "openecliptic.intersect.writer.write_boot_points", side_effect=RuntimeError("broken")
        )
        with broken, self.assertRaises(RuntimeError):
            self.convert("--force")
        self.assertEqual((folder / "gamedata.db").read_bytes(), before)
        self.assertEqual([p.name for p in folder.glob("gamedata.db?*")], [])

    def test_leftovers_of_the_old_database_go_with_it(self) -> None:
        """SQLite would play an old journal back into the new file."""
        self.convert()
        folder = self.root / "out" / "Server" / "resources"
        for suffix in ("-wal", "-shm", "-journal"):
            (folder / f"gamedata.db{suffix}").write_bytes(b"old")
        # Without the check, because opening the database would remove these fake ones as well
        self.assertEqual(self.convert("--force", "--no-verify")[0], 0)
        self.assertEqual([p.name for p in folder.glob("gamedata.db?*")], [])

    def test_file_errors_are_readable(self) -> None:
        (self.root / "out").write_text("A file where the folder should go", encoding="utf-8")
        code, _, err = self.convert()
        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("Error: "), err)
        with mock.patch("openecliptic.job.convert_assets", side_effect=PermissionError("locked")):
            self.assertIn("close it first", self.convert()[2])

    def test_output_inside_the_game_is_refused(self) -> None:
        for folder in (self.game, self.game / "converted"):
            code, _, err = run("convert", str(self.game), "-o", str(folder))
            self.assertEqual(code, 2)
            self.assertIn("inside the legacy game", err)
        self.assertEqual([p.name for p in self.game.iterdir()], ["readme.txt"])


class TestEngineChoice(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(prefix="openecliptic_cli_")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def inspect(self, *arguments: str) -> dict:
        code, out, err = run("inspect", str(self.root / "game"), "--json", *arguments)
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def test_naming_an_engine_changes_the_whole_profile(self) -> None:
        (self.root / "game").mkdir()
        for name, family, size, sprites in (
            ("eclipse_evolution_2.4", "family_b", [20, 15], "mega_strip_12"),
            ("eclipse_origins_3.0", "family_c", [15, 12], "per_file_rmxp_4x4"),
            ("ew", "family_c", [26, 21], "per_file_rmxp_4x4"),
            ("pw", "family_a", [16, 12], "mega_strip_12"),
            ("b", "family_b", [20, 15], "mega_strip_12"),
        ):
            with self.subTest(name=name):
                found = self.inspect("--family", name)
                self.assertEqual(found["family"], family)
                self.assertEqual(found["map_dimensions"], size)
                self.assertEqual(found["sprite_layout"], sprites)

    def test_unknown_engine_name_lists_the_known_ones(self) -> None:
        (self.root / "game").mkdir()
        code, _, err = run("inspect", str(self.root / "game"), "--family", "quake")
        self.assertEqual(code, 2)
        self.assertIn("eclipse_origins_3.0", err)

    def test_folders_above_the_game_do_not_matter(self) -> None:
        """v0.1.0 looked for engine names in the whole path, so C:\\XtremeWorlds\\ was a match."""
        for above in ("xtremeworlds", "eight_destinies", "midgard", "eclipseworlds"):
            game = self.root / above / "game"
            game.mkdir(parents=True)
            self.assertEqual(detect_engine(game).variant, EngineVariant.UNKNOWN, above)

    def test_every_variant_has_a_family(self) -> None:
        for variant in EngineVariant:
            known = variant != EngineVariant.UNKNOWN
            self.assertEqual(variant.family != EngineFamily.UNKNOWN, known, variant)


if __name__ == "__main__":
    unittest.main()
