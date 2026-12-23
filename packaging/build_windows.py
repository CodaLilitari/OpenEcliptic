"""Builds the Windows program: a folder with OpenEcliptic.exe, zipped into dist/.

    pip install . pyinstaller==6.22.3
    python packaging/build_windows.py

Needs Windows. GitHub does it for every push, see .github/workflows/tests.yml.
"""

from __future__ import annotations

import ctypes
import hashlib
import io
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

from openecliptic import __version__
from openecliptic.gui.drawing import emblem

ROOT = Path(__file__).resolve().parents[1]
BUILD, DIST = ROOT / "build", ROOT / "dist"
NAME = "OpenEcliptic"

# What the music needs. Fetched when building, so that nothing of it is in the repository.
_FLUIDSYNTH = "fluidsynth-v2.6.4-win10-x64-cpp11"
_GENERAL_USER = (
    "https://raw.githubusercontent.com/mrbumpy409/GeneralUser-GS/"
    "684543d5e5efaef08d02be50dcda8d552478fa60"
)
FLUIDSYNTH = (
    f"https://github.com/FluidSynth/fluidsynth/releases/download/v2.6.4/{_FLUIDSYNTH}.zip",
    "c61d0a5df1228b67efed6d7265ca51075153f6d7edb5d38bbb5fc4b806282ac4",
)
MUSIC_FILES = {  # Name in the program: address, SHA-256
    "GeneralUser-GS.sf2": (
        f"{_GENERAL_USER}/GeneralUser-GS.sf2",
        "9575028c7a1f589f5770fccc8cff2734566af40cd26ed836944e9a5152688cfe",
    ),
    "LICENSE-GeneralUser-GS.txt": (
        f"{_GENERAL_USER}/documentation/LICENSE.txt",
        "7b32efefdf95ce38a043799f0659853ddc00fbaa14d8c50f0aca16b9b8b405be",
    ),
    "LICENSE-FluidSynth.txt": (
        "https://raw.githubusercontent.com/FluidSynth/fluidsynth/v2.6.4/LICENSE",
        "20e50fe7aae3e56378ebf0417d9de904f55a0e61e4df315333e632a4d3555d95",
    ),
}

START = "import sys\n\nfrom openecliptic.gui.app import start\n\nsys.exit(start())\n"

# What Windows shows under Properties, Details
VERSION_INFO = """VSVersionInfo(
  ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}),
  kids=[
    StringFileInfo([StringTable("040904B0", [
      StringStruct("CompanyName", "OpenEcliptic"),
      StringStruct("FileDescription", "OpenEcliptic"),
      StringStruct("FileVersion", "{version}"),
      StringStruct("InternalName", "OpenEcliptic"),
      StringStruct("LegalCopyright", "Copyright 2026 Andrei Kiralv (Richard Andrei Pemberton)"),
      StringStruct("OriginalFilename", "OpenEcliptic.exe"),
      StringStruct("ProductName", "OpenEcliptic"),
      StringStruct("ProductVersion", "{version}")])]),
    VarFileInfo([VarStruct("Translation", [1033, 1200])])
  ]
)
"""


def version_numbers(version: str) -> tuple[int, int, int, int]:
    """Windows wants four numbers: 0.3.0.dev0 -> (0, 3, 0, 0)."""
    numbers = [int(part) for part in version.split(".")[:3] if part.isdecimal()]
    major, minor, patch = (*numbers, 0, 0, 0)[:3]
    return major, minor, patch, 0


def fetch(address: str, sha256: str) -> bytes:
    with urllib.request.urlopen(address, timeout=60) as source:
        data: bytes = source.read()
    found = hashlib.sha256(data).hexdigest()
    print(f"{found}  {address}")
    if found != sha256:
        raise SystemExit(f"{address} is not the file it was.")
    return data


def fetch_music_tools(folder: Path) -> None:
    """FluidSynth, the instruments and their licenses."""
    folder.mkdir()
    for name, (address, sha256) in MUSIC_FILES.items():
        (folder / name).write_bytes(fetch(address, sha256))
    with zipfile.ZipFile(io.BytesIO(fetch(*FLUIDSYNTH))) as archive:
        for name in archive.namelist():
            if name.startswith(f"{_FLUIDSYNTH}/bin/") and not name.endswith("/"):
                (folder / Path(name).name).write_bytes(archive.read(name))


def try_it(program: Path) -> None:
    """Start the program and wait for its window, because missing parts only show then."""
    def there_is(title: str) -> bool:
        return bool(ctypes.windll.user32.FindWindowW(None, title))

    running = subprocess.Popen([str(program)])
    try:
        for _ in range(300):
            time.sleep(0.1)
            if there_is("Unhandled exception in script") or running.poll() is not None:
                raise SystemExit("The program does not start.")
            if there_is(NAME):
                break
        else:
            raise SystemExit("The program shows no window.")
        time.sleep(3)  # Until it has drawn everything
        if there_is("Unhandled exception in script") or not there_is(NAME):
            raise SystemExit("The program does not stay open.")
    finally:
        running.kill()
        running.wait()


def main() -> int:
    if sys.platform != "win32":
        print("A Windows program can only be built on Windows.", file=sys.stderr)
        return 2
    for folder in (BUILD, DIST):
        shutil.rmtree(folder, ignore_errors=True)
    BUILD.mkdir()

    script = BUILD / "start.py"
    script.write_text(START, encoding="utf-8")
    icon = BUILD / f"{NAME}.ico"
    sizes = (16, 20, 24, 32, 40, 48, 64, 128, 256)
    largest, *others = (emblem(size) for size in reversed(sizes))
    largest.save(icon, append_images=others, sizes=[(size, size) for size in sizes])
    info = BUILD / "version.txt"
    info.write_text(
        VERSION_INFO.format(version=__version__, numbers=version_numbers(__version__)),
        encoding="utf-8",
    )
    music = BUILD / "music"
    fetch_music_tools(music)
    subprocess.run(
        [
            sys.executable, "-m", "PyInstaller", str(script), "--name", NAME, "--noconfirm",
            "--clean", "--windowed", "--icon", str(icon), "--version-file", str(info),
            "--add-data", f"{music};music",
            "--distpath", str(DIST), "--workpath", str(BUILD), "--specpath", str(BUILD),
        ],
        check=True,
    )
    program = DIST / NAME
    shutil.copy2(ROOT / "packaging" / "THIRD-PARTY.txt", program)
    for name in ("LICENSE", "LICENSE-ADDENDUM.md", "NOTICE"):
        shutil.copy2(ROOT / name, program / (name if "." in name else f"{name}.txt"))
    try_it(program / f"{NAME}.exe")
    archive = shutil.make_archive(
        str(DIST / f"{NAME}-{__version__}-windows"), "zip", root_dir=DIST, base_dir=NAME
    )
    print(f"{archive}: {Path(archive).stat().st_size / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
