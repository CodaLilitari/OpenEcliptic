#!/usr/bin/env python3
"""Converts damaged copies of the games in archives/ and looks for crashes and broken databases.

Old files come from old disks. Whatever is in them, the converter has to finish, and what it
writes has to pass verify-db. Pictures, sounds and programs are left out to save time.

    python3 scripts/damage_test.py                       # All games, about ten minutes
    python3 scripts/damage_test.py --rounds 5 ms303      # One game, more damage
"""

from __future__ import annotations

import argparse
import random
import shutil
import sys
import tempfile
import traceback
from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from openecliptic.intersect import verify_gamedata_db, write_intersect_project  # noqa: E402
from openecliptic.ir import AssetManifest  # noqa: E402
from openecliptic.parsers import parse_legacy_project  # noqa: E402

ARCHIVES = REPO_ROOT / "archives"
DATA_FILES = {
    "", ".as", ".cls", ".dat", ".ess", ".ini", ".map", ".mapp", ".prop", ".txt", ".vbp",
}


def damage(data: bytes, kind: str, rnd: random.Random) -> bytes:
    size = len(data)
    if kind == "empty":
        return b""
    if kind == "cut off":
        return data[: rnd.randrange(size + 1)]
    if kind == "too long":
        return data + bytes(rnd.randrange(1, 300))
    broken = bytearray(data)
    if kind == "noise":
        for _ in range(max(1, size // 200)):
            broken[rnd.randrange(size)] = rnd.randrange(256)
    else:  # A gap filled with ones, as erased flash memory has it
        start = rnd.randrange(size)
        broken[start : start + 64] = b"\xff" * len(broken[start : start + 64])
    return bytes(broken)


def convert(game: Path, out: Path) -> str:
    """Returns what went wrong, or an empty string."""
    try:
        project = parse_legacy_project(game)
        write_intersect_project(
            project, AssetManifest(), out, mirror_editor_resources=False, verify=False
        )
        database = out / "Server" / "resources" / "gamedata.db"
        errors = verify_gamedata_db(database, check_assets_exist=False).errors
        return f"verify-db: {errors[0][:150]}" if errors else ""
    except Exception as exc:  # noqa: BLE001 - every crash counts, whatever it is
        ours = [f for f in traceback.extract_tb(exc.__traceback__) if "openecliptic" in f.filename]
        place = f"{Path(ours[-1].filename).name}:{ours[-1].lineno}" if ours else "?"
        return f"{type(exc).__name__} at {place}: {str(exc)[:120]}"


def copies(source: Path, folder: Path, rounds: int) -> Iterator[tuple[str, Path]]:
    """The game without pictures and sounds, one folder up, in parts, and damaged."""
    whole = folder / "download" / source.name
    for file in source.rglob("*"):
        if file.is_file() and not file.is_symlink() and file.suffix.lower() in DATA_FILES:
            target = whole / file.relative_to(source)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, target)
    whole.mkdir(parents=True, exist_ok=True)
    yield "whole", whole
    yield "one folder up", whole.parent
    profile = parse_legacy_project(whole).profile
    for name, part in (("server", profile.server_dir), ("client", profile.client_dir)):
        if part is not None and part.is_dir() and part != whole:
            yield f"only the {name}", part
    files = [file for file in whole.rglob("*") if file.is_file() and file.stat().st_size]
    for number in range(rounds):
        for kind in ("empty", "cut off", "too long", "noise", "ones"):
            rnd = random.Random(f"{source.name} {kind} {number}")  # The same damage every time
            broken = folder / "broken"
            shutil.rmtree(broken, ignore_errors=True)
            shutil.copytree(whole, broken)
            share = rnd.choice((0.05, 0.3, 1.0))
            for file in files:
                if rnd.random() < share:
                    target = broken / file.relative_to(whole)
                    target.write_bytes(damage(file.read_bytes(), kind, rnd))
            yield f"{kind}, round {number + 1}", broken


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("games", nargs="*", help="Names of archives. All of them if left out.")
    parser.add_argument("--rounds", type=int, default=2, help="How often to damage each game.")
    args = parser.parse_args()

    games = [
        folder for group in ("engines", "games", "community")
        for folder in sorted((ARCHIVES / group).glob("*"))
        if folder.is_dir() and (not args.games or folder.name in args.games)
    ]
    if not games:
        print("No games found. scripts/fetch_corpus.py downloads them.", file=sys.stderr)
        return 2
    troubles: dict[str, list[str]] = defaultdict(list)
    runs = 0
    for game in games:
        with tempfile.TemporaryDirectory(prefix="openecliptic_damage_") as folder:
            before = runs
            for what, copy in copies(game, Path(folder), args.rounds):
                out = Path(folder) / "out"
                trouble = convert(copy, out)
                if trouble:
                    troubles[trouble].append(f"{game.name} ({what})")
                shutil.rmtree(out, ignore_errors=True)
                runs += 1
        print(f"{game.name}: {runs - before} conversions", flush=True)
    print(f"\n{runs} conversions, {sum(map(len, troubles.values()))} with trouble")
    for trouble, where in sorted(troubles.items(), key=lambda item: -len(item[1])):
        print(f"  {len(where)} x {trouble}\n      {where[0]}")
    return 1 if troubles else 0


if __name__ == "__main__":
    raise SystemExit(main())
