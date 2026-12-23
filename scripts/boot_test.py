#!/usr/bin/env python3
"""Start converted games in a real Intersect server and show what it complains about.

    python3 scripts/boot_test.py "/path/to/Intersect Server.dll" output/my_game [more games ...]

The first path is the server of Intersect v0.8.0-beta.583, either the program itself or the
``.dll`` (which needs the .NET 8 runtime). Each game runs in a temporary copy, so the converted
files stay as they are. The server listens on port 5400 meanwhile: stop your own one first.

Exit code 0 means that every game started without an error.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

STARTED = "Server started"
PROBLEM = re.compile(r" (ERR|FTL)\]|Exception|Unhandled")
# Computers without a router that supports UPnP always report these
HARMLESS = re.compile(r"UPnP|NatDeviceNotFoundException|Open\.Nat")


def boot(server: Path, game: Path, timeout: float) -> tuple[bool, list[str]]:
    """``(started, problems)`` for one converted game."""
    source = game / "Server"
    if not (source / "resources" / "gamedata.db").is_file():
        return False, [f"{source / 'resources' / 'gamedata.db'} does not exist"]
    with tempfile.TemporaryDirectory(prefix="openecliptic_boot_") as folder:
        shutil.copytree(source, folder, dirs_exist_ok=True)
        command = ["dotnet", str(server)] if server.suffix == ".dll" else [str(server)]
        process = subprocess.Popen(
            [*command, "--no-upnp", "--no-port-check", "--no-halt"],
            cwd=folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace",
        )
        lines: list[str] = []
        assert process.stdout is not None and process.stdin is not None
        reader = threading.Thread(target=lambda out=process.stdout: lines.extend(out), daemon=True)
        reader.start()

        deadline = time.monotonic() + timeout
        started = False
        while not started and process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.25)
            started = any(STARTED in line for line in lines)
        if process.poll() is None:
            time.sleep(1 if started else 0)  # Maps and events are loaded by now
            try:
                process.stdin.write("exit\n")
                process.stdin.close()
                process.wait(15)
            except (OSError, subprocess.TimeoutExpired):
                process.kill()
                process.wait()
        reader.join(5)
    problems = [
        line.strip() for line in lines if PROBLEM.search(line) and not HARMLESS.search(line)
    ]
    if not started and not problems:
        problems = [line.strip() for line in lines[-5:]] or ["The server printed nothing"]
    return started, problems


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("server", type=Path, help="Intersect Server program or .dll")
    parser.add_argument("games", type=Path, nargs="+", help="Folders that openecliptic wrote")
    parser.add_argument("--timeout", type=float, default=90, help="Seconds to wait for each start")
    args = parser.parse_args()
    if not args.server.is_file():
        parser.error(f"there is no server at {args.server}")

    failed = 0
    for game in args.games:
        started, problems = boot(args.server.resolve(), game.resolve(), args.timeout)
        good = started and not problems
        failed += not good
        print(f"{'ok    ' if good else 'FAILED'} {game}", flush=True)
        for problem in problems[:10]:
            print(f"         {problem}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
