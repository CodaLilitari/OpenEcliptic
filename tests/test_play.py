"""Putting a converted game and Intersect together."""

from __future__ import annotations

import hashlib
import io
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from openecliptic import play
from openecliptic.progress import Cancelled, Step

SERVER = play._program(Path(), play.SERVER).as_posix()
CLIENT = play._program(Path(), play.CLIENT).as_posix()


def make_package() -> tuple[play.Package, bytes]:
    """A tiny Intersect with the folders of the real one."""
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        for name, content in {
            SERVER: b"server", CLIENT: b"client",
            f"{play.CLIENT}/resources/fonts/plain.xnb": b"font",
            f"{play.CLIENT}/resources/entities/1.png": b"Intersect's own",
        }.items():
            info = zipfile.ZipInfo(name)
            info.external_attr = 0o755 << 16
            archive.writestr(info, content)
    content = data.getvalue()
    return play.Package("win", len(content), hashlib.sha256(content).hexdigest()), content


class TestPlay(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(prefix="openecliptic_play_")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.game, self.downloads = self.root / "My Game for Intersect", self.root / "Downloads"
        self.downloads.mkdir()
        self.package, self.content = make_package()

    def write(self, name: str, content: bytes) -> None:
        path = self.game / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    def convert(self, hero: bytes = b"hero") -> None:
        for name in ("Client", "Editor"):
            self.write(f"{name}/resources/entities/1.png", hero)
        self.write("Server/resources/gamedata.db", b"database")

    def files(self) -> dict[str, bytes]:
        return {
            p.relative_to(self.game).as_posix(): p.read_bytes()
            for p in self.game.rglob("*") if p.is_file()
        }

    def download(self, content: bytes, **options: object) -> Path:
        with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(content)):
            return play.download(self.package, self.downloads, **options)

    def test_the_games_files_win(self) -> None:
        self.convert()
        self.assertFalse(play.has_intersect(self.game))
        play.unpack(self.download(self.content), self.game)
        play.put_in_place(self.game)
        self.assertTrue(play.has_intersect(self.game))
        self.assertEqual(self.files(), {
            SERVER: b"server",
            CLIENT: b"client",
            "Server/resources/gamedata.db": b"database",
            f"{play.CLIENT}/resources/fonts/plain.xnb": b"font",
            f"{play.CLIENT}/resources/entities/1.png": b"hero",
        })

    def test_converting_again_keeps_what_players_did(self) -> None:
        self.convert()
        play.unpack(self.download(self.content), self.game)
        play.put_in_place(self.game)
        self.write("Server/resources/playerdata.db", b"level 7")
        self.convert(hero=b"better hero")
        play.put_in_place(self.game)
        files = self.files()
        self.assertEqual(files[f"{play.CLIENT}/resources/entities/1.png"], b"better hero")
        self.assertEqual(files["Server/resources/playerdata.db"], b"level 7")
        self.assertFalse((self.game / "Client").exists() or (self.game / "Editor").exists())

    def test_a_damaged_download_is_thrown_away(self) -> None:
        with self.assertRaisesRegex(play.WrongPackageError, "damaged"):
            self.download(self.content[:-1] + b"?")
        self.assertEqual(list(self.downloads.iterdir()), [])

    def test_a_cancelled_download_leaves_nothing_behind(self) -> None:
        def cancel(step: Step, done: int, total: int) -> None:
            raise Cancelled

        with self.assertRaises(Cancelled):
            self.download(self.content, progress=cancel)
        self.assertEqual(list(self.downloads.iterdir()), [])

    def test_a_broken_connection_leaves_nothing_behind(self) -> None:
        source = mock.MagicMock()
        source.__enter__.return_value.read.side_effect = [b"the first piece", ConnectionResetError]
        with mock.patch("urllib.request.urlopen", return_value=source):
            with self.assertRaises(play.DownloadError):
                play.download(self.package, self.downloads)
        self.assertEqual(list(self.downloads.iterdir()), [])

    def test_a_full_disk_is_not_blamed_on_the_internet(self) -> None:
        def full(step: Step, done: int, total: int) -> None:
            raise OSError(28, "No space left on device")

        with self.assertRaisesRegex(OSError, "No space left"):
            self.download(self.content, progress=full)

    def test_half_of_intersect_is_not_enough(self) -> None:
        """Whoever cancels while it is unpacked gets the rest the next time."""
        def cancel_at_the_end(step: Step, done: int, total: int) -> None:
            if done == total - 1:
                raise Cancelled

        archive = self.download(self.content)
        with self.assertRaises(Cancelled):
            play.unpack(archive, self.game, cancel_at_the_end)
        self.assertFalse(play.has_intersect(self.game))
        play.unpack(archive, self.game)
        self.assertTrue(play.has_intersect(self.game))

    def test_a_finished_download_is_found_again(self) -> None:
        with mock.patch.object(play, "downloads_folder", return_value=self.downloads):
            self.assertIsNone(play.find_package(self.package))
            unfinished = self.downloads / f"intersect-win-x64-full-{play.VERSION}.zip"
            unfinished.write_bytes(b"half of it")
            self.assertIsNone(play.find_package(self.package))
            found = self.download(self.content)
            self.assertEqual(play.find_package(self.package), found)
            again = found.with_name(found.stem + " (1).zip")
            found.rename(again)
            self.assertEqual(play.find_package(self.package), again)

    def test_a_package_is_known_by_its_content(self) -> None:
        archive = self.download(self.content)
        self.assertTrue(play.is_package(self.package, archive))
        archive.write_bytes(self.content[:-1] + b"?")  # Same name, same size
        self.assertFalse(play.is_package(self.package, archive))
        with mock.patch.object(play, "downloads_folder", return_value=self.downloads):
            self.assertIsNone(play.find_package(self.package))

    def test_addresses_have_no_bare_plus(self) -> None:
        """GitHub's file names contain one, and in an address it could mean a space."""
        for package in play._PACKAGES.values():
            self.assertIn("%2Bbuild.", package.address)
            self.assertTrue(package.address.startswith("https://github.com/AscensionGameDev/"))


class TestServer(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory(prefix="openecliptic_server_")
        self.addCleanup(folder.cleanup)
        self.game = Path(folder.name)
        self.program = play._program(self.game, play.SERVER)
        self.program.parent.mkdir()
        self.program.write_bytes(b"")

    def start(self, *answers: bool, stopped: int | None = None) -> mock.MagicMock:
        """Start a server that gives these answers. Returns what was called to start it."""
        with (
            mock.patch.object(play, "_answers", side_effect=answers),
            mock.patch.object(play.subprocess, "Popen") as popen,
            mock.patch.object(play.time, "sleep"),
        ):
            popen.return_value.poll.return_value = stopped
            play.start_server(self.game)
        return popen

    def test_it_waits_for_an_answer(self) -> None:
        popen = self.start(False, False, False, True)
        popen.assert_called_once()
        self.assertEqual(popen.call_args.kwargs["cwd"], self.program.parent)

    def test_the_router_stays_closed(self) -> None:
        """Intersect forgets about --no-upnp if --no-port-check is there as well."""
        (command,) = self.start(False, True).call_args.args
        self.assertEqual(command, [str(self.program), "--no-upnp"])

    def test_a_server_that_gives_up(self) -> None:
        with self.assertRaises(play.ServerStoppedError) as caught:
            self.start(False, False, stopped=1)
        self.assertEqual(caught.exception.args, (self.program.parent / "logs",))

    def test_the_server_of_another_game(self) -> None:
        with self.assertRaises(play.OtherServerError):
            self.start(True)

    def test_a_server_that_is_running_already(self) -> None:
        with mock.patch.object(play, "_is_running", return_value=True):
            self.start(False, True).assert_not_called()

    @unittest.skipUnless(sys.platform in ("win32", "linux"), "macOS lets everybody write")
    def test_running_programs_are_recognised(self) -> None:
        patient = ["sleep", "20"] if sys.platform == "linux" else ["ping", "-n", "20", "127.0.0.1"]
        shutil.copy(shutil.which(patient[0]) or "", self.program)
        self.assertFalse(play._is_running(self.program))
        running = subprocess.Popen(
            [str(self.program), *patient[1:]], stdout=subprocess.DEVNULL
        )
        try:
            self.assertTrue(play._is_running(self.program))
        finally:
            running.kill()
            running.wait()
        self.assertFalse(play._is_running(self.program))


if __name__ == "__main__":
    unittest.main()
