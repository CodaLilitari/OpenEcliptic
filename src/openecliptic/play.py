"""Puts a converted game and the Intersect Engine together, so that it can be played.

Intersect is a program of its own (GPL, by Ascension Game Dev) and not part of OpenEcliptic. Its
official package is fetched from its own release page, and only if the user wants that.
"""

from __future__ import annotations

import ctypes
import hashlib
import os
import platform
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
from urllib.parse import quote

from .progress import Progress, Step, silent

VERSION = "0.8.0-beta.583"
_BUILD = "6c9d8853309d54f2ab80b01e00e666a7e0d1e3d1"
_RELEASES = "https://github.com/AscensionGameDev/Intersect-Engine/releases/download"

SERVER, CLIENT = "Server", "Client and Editor"  # The folders in the package
_PIECE = 1 << 18
_PORT = 5400  # Where Intersect's server listens, unless its config.json says otherwise
_PATIENCE = 60  # Seconds. The first start creates the databases and asks whether others can join


class ServerStoppedError(Exception):
    """Intersect's server ended by itself. The argument is the folder with its logs."""


class OtherServerError(Exception):
    """The server of another game is still running, and there is only room for one."""


class DownloadError(Exception):
    """Intersect's page could not be reached, or the connection broke."""


class WrongPackageError(Exception):
    """This is not the package that converted games are made for, or it is damaged."""


@dataclass(frozen=True)
class Package:
    """Intersect for one system, with everything a client needs besides the game."""

    system: str
    size: int
    sha256: str

    @property
    def name(self) -> str:
        return f"intersect-{self.system}-x64-full-{VERSION}+build.{_BUILD}.zip"

    @property
    def address(self) -> str:
        return f"{_RELEASES}/v{VERSION}/{quote(self.name)}"

    @property
    def megabytes(self) -> int:
        return round(self.size / 1e6)


_PACKAGES = {
    "win32": Package(
        "win", 326_499_980, "4eb64d1407610bd35add519963080882a3649581adba46b93e6c03717b95cd5b"
    ),
    "linux": Package(
        "linux", 251_148_486, "c0fcf7a43b95a05d3de2b273fd7c7a262673eaf67197b7f448efedc619f43379"
    ),
}


def package_for_this_computer() -> Package | None:
    is_x64 = platform.machine().lower() in ("amd64", "x86_64")
    return _PACKAGES.get(sys.platform) if is_x64 else None


def can_start_games() -> bool:
    """Only Windows opens a console for the server by itself."""
    return sys.platform == "win32" and package_for_this_computer() is not None


def downloads_folder() -> Path:
    """Where the browser saves files, so that a package is found again, whoever fetched it."""
    if sys.platform == "win32":
        import winreg

        shell_folders = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, shell_folders) as key:
                value, _ = winreg.QueryValueEx(key, "{374DE290-123F-4565-9164-39C4925E467B}")
            return Path(os.path.expandvars(value))
        except OSError:
            pass
    return Path.home() / "Downloads"


def find_package(package: Package, *folders: Path) -> Path | None:
    """A complete copy of the package that somebody has downloaded already."""
    for folder in (*folders, downloads_folder()):
        # Browsers call a second download "name (1).zip", and some write a plus sign differently
        for path in sorted(folder.glob(f"intersect-{package.system}-x64-full-{VERSION}*.zip")):
            if is_package(package, path):
                return path
    return None


def is_package(package: Package, archive: Path) -> bool:
    """Its programs are going to run on this computer, so the name alone is not enough."""
    if archive.stat().st_size != package.size:
        return False
    fingerprint = hashlib.sha256()
    with archive.open("rb") as file:
        while piece := file.read(_PIECE):
            fingerprint.update(piece)
    return fingerprint.hexdigest() == package.sha256


def download(package: Package, folder: Path, progress: Progress = silent) -> Path:
    """Fetch the package from Intersect's release page and check it."""
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / package.name
    unfinished = target.with_name(target.name + ".part")
    done = 0
    try:
        with unfinished.open("wb") as copy:
            for piece in _fetch(package.address):
                progress(Step.DOWNLOAD, done, package.size)
                copy.write(piece)
                done += len(piece)
        if not is_package(package, unfinished):
            raise WrongPackageError("The download is damaged. Please try it again.")
        os.replace(unfinished, target)
    finally:
        unfinished.unlink(missing_ok=True)
    progress(Step.DOWNLOAD, package.size, package.size)
    return target


def _fetch(address: str) -> Iterator[bytes]:
    request = urllib.request.Request(address, headers={"User-Agent": "OpenEcliptic"})
    try:
        with urllib.request.urlopen(request, timeout=30) as source:
            while piece := source.read(_PIECE):
                yield piece
    except (OSError, HTTPException) as error:
        raise DownloadError from error


def has_intersect(game: Path) -> bool:
    return _program(game, SERVER).is_file() and _program(game, CLIENT).is_file()


def unpack(archive: Path, game: Path, progress: Progress = silent) -> None:
    """Unpack Intersect into the folder of a converted game."""
    try:
        with zipfile.ZipFile(archive) as package:
            members = package.infolist()
            for done, member in enumerate(members):
                progress(Step.UNPACK, done, len(members))
                unpacked = Path(package.extract(member, game))
                mode = member.external_attr >> 16
                if mode and not member.is_dir():
                    unpacked.chmod(mode & 0o777)
    except BaseException:  # Half of it must not look like all of it, see has_intersect
        _program(game, SERVER).unlink(missing_ok=True)
        raise
    progress(Step.UNPACK, len(members), len(members))


def put_in_place(game: Path) -> None:
    """Move the pictures and sounds of a converted game to where Intersect's client looks for them.

    The server's files are in the right place already. If the game was converted once more, its new
    files replace the old ones, and what players have done stays.
    """
    converted = game / "Client" / "resources"
    for source in sorted(p for p in converted.rglob("*") if p.is_file()):
        target = game / CLIENT / "resources" / source.relative_to(converted)
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(source, target)
    # Client and editor share one folder now, so their two old ones have no use any more
    for leftover in ("Client", "Editor"):
        shutil.rmtree(game / leftover, ignore_errors=True)


def start_server(game: Path, progress: Progress = silent) -> subprocess.Popen[bytes] | None:
    """Start the server and wait until it answers. It opens a console window of its own.

    Returns nothing if it was running already. Raises OtherServerError or ServerStoppedError.
    """
    program, server = _program(game, SERVER), None
    if not _is_running(program):
        if _answers():
            raise OtherServerError
        # On its own, it would ask the router to let the whole internet in. Whoever wants that
        # starts it without us. ("--no-port-check" must not be added: it undoes "--no-upnp")
        server = _launch(program, "--no-upnp")
    for waited in range(_PATIENCE * 2):
        progress(Step.START, waited, _PATIENCE * 2)
        if _answers():
            break
        if server is not None and server.poll() is not None:
            raise ServerStoppedError(program.parent / "logs")
        time.sleep(0.5)
    # Otherwise it is just slow. The client keeps trying to reach it
    return server


def _is_running(program: Path) -> bool:
    """Neither Windows nor Linux lets anybody write to a program that is running."""
    try:
        program.open("r+b").close()
    except OSError:
        return True
    return False


def _answers() -> bool:
    try:
        with socket.create_connection(("127.0.0.1", _PORT), timeout=0.5):
            return True
    except OSError:
        return False


def start_client(game: Path) -> subprocess.Popen[bytes]:
    return _launch(_program(game, CLIENT))


def _launch(program: Path, *words: str) -> subprocess.Popen[bytes]:
    """Start one of Intersect's programs in its folder. If it writes to a console, it gets one."""
    own_libraries = getattr(sys, "_MEIPASS", None)  # Only in the Windows program
    if own_libraries:  # Otherwise, Intersect would look for its libraries there, too
        ctypes.windll.kernel32.SetDllDirectoryW(None)  # type: ignore[attr-defined]
    try:
        return subprocess.Popen(
            [str(program), *words], cwd=program.parent,
            creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
        )
    finally:
        if own_libraries:
            ctypes.windll.kernel32.SetDllDirectoryW(own_libraries)  # type: ignore[attr-defined]


def _program(game: Path, folder: str) -> Path:
    name = "Intersect Server" if folder == SERVER else "Intersect Client"
    return game / folder / (f"{name}.exe" if sys.platform == "win32" else name)
