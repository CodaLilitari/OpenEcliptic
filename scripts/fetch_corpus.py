#!/usr/bin/env python3
"""Clean-room reproducible corpus fetcher and SHA-256 verifier for OpenEcliptic.

Zero third-party dependencies (Python 3.10+ standard library only).

Examples:
    # Verify all local archives/ and upstream/ against docs/corpus_manifest.json:
    python3 scripts/fetch_corpus.py --verify-only

    # Fetch and unpack only the engine category into the default repository root:
    python3 scripts/fetch_corpus.py --category engine

    # Fetch specific fixtures into a custom directory:
    python3 scripts/fetch_corpus.py --only playerworlds_1.4.2,midgard_classic --dest /tmp/corpus
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = REPO_ROOT / "docs" / "corpus_manifest.json"
USER_AGENT = "OpenEcliptic-CorpusFetcher/1.0"


def sha256_file(path: Path) -> str:
    """Compute lowercase SHA-256 hex digest of a file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def download_file(url: str, dest: Path, expected_sha256: str | None = None, timeout: int = 240) -> str:
    """Download `url` atomically to `dest`, optionally verifying `expected_sha256`."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest.with_name(dest.name + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    h = hashlib.sha256()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp, open(tmp_path, "wb") as out:
            while True:
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                h.update(chunk)
        digest = h.hexdigest()
        if expected_sha256 and digest != expected_sha256.lower():
            tmp_path.unlink(missing_ok=True)
            raise ValueError(
                f"SHA-256 mismatch for {dest.name}: expected {expected_sha256}, got {digest}"
            )
        tmp_path.replace(dest)
        return digest
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def safe_unpack_zip(zip_path: Path, dest_dir: Path) -> tuple[int, int]:
    """Safely unpack `zip_path` into `dest_dir`, normalizing Windows separators and blocking traversal."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    extracted = 0
    failed = 0
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            rel = info.filename.replace("\\", "/").lstrip("/")
            parts = [p for p in rel.split("/") if p not in ("", ".", "..")]
            if not parts:
                continue
            target = dest_dir.joinpath(*parts)
            if info.is_dir() or rel.endswith("/"):
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                try:
                    with zf.open(info, "r") as src, open(target, "wb") as dst:
                        dst.write(src.read())
                    extracted += 1
                except Exception:
                    failed += 1
    return extracted, failed


def _dir_has_files(path: Path) -> bool:
    if not path.exists() or not path.is_dir():
        return False
    for p in path.rglob("*"):
        if p.is_file():
            return True
    return False


def verify_entry(entry: dict[str, Any], dest_root: Path, check_unpacked: bool = True) -> tuple[bool, str]:
    """Verify one manifest entry against `dest_root`."""
    kind = entry["kind"]
    name = entry["name"]

    if kind == "zip":
        zip_path = dest_root / entry["zip_relpath"]
        if not zip_path.is_file():
            return False, f"MISSING zip: {entry['zip_relpath']}"
        actual_size = zip_path.stat().st_size
        if entry.get("size_bytes") is not None and actual_size != entry["size_bytes"]:
            return False, f"SIZE mismatch ({actual_size} != {entry['size_bytes']}): {entry['zip_relpath']}"
        actual_sha = sha256_file(zip_path)
        if actual_sha != entry["sha256"].lower():
            return False, f"SHA256 mismatch ({actual_sha[:12]} != {entry['sha256'][:12]}): {entry['zip_relpath']}"
        if check_unpacked and entry.get("unpack_relpath"):
            unpack_dir = dest_root / entry["unpack_relpath"]
            if not _dir_has_files(unpack_dir):
                return False, f"MISSING unpacked files: {entry['unpack_relpath']}"
        return True, f"OK zip ({actual_size / (1024 * 1024):.2f} MB, sha256={actual_sha[:12]})"

    if kind == "files":
        base_dir = dest_root / entry["target_relpath"]
        files = entry.get("files", [])
        agg = hashlib.sha256()
        for fmeta in files:
            fpath = base_dir / fmeta["relpath"]
            if not fpath.is_file():
                return False, f"MISSING reference file: {entry['target_relpath']}/{fmeta['relpath']}"
            actual_size = fpath.stat().st_size
            if actual_size != fmeta["size_bytes"]:
                return False, f"SIZE mismatch on {fmeta['relpath']}: {actual_size} != {fmeta['size_bytes']}"
            fsha = sha256_file(fpath)
            if fsha != fmeta["sha256"].lower():
                return False, f"SHA256 mismatch on {fmeta['relpath']}"
            agg.update(f"{fmeta['relpath']}:{fsha}\n".encode("utf-8"))
        agg_hex = agg.hexdigest()
        if entry.get("sha256") and agg_hex != entry["sha256"].lower():
            return False, f"AGGREGATE SHA256 mismatch on {name}"
        return True, f"OK files ({len(files)} files, sha256={agg_hex[:12]})"

    if kind == "git":
        repo_dir = dest_root / entry["target_relpath"]
        if not (repo_dir / ".git").exists():
            return False, f"MISSING git repo: {entry['target_relpath']}"
        proc = subprocess.run(
            ["git", "-C", str(repo_dir), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            return False, f"GIT error in {entry['target_relpath']}: {proc.stderr.strip()}"
        actual_sha = proc.stdout.strip()
        expected_sha = entry["commit_sha"].lower()
        if actual_sha.lower() != expected_sha:
            return False, f"COMMIT mismatch ({actual_sha[:12]} != {expected_sha[:12]}): {entry['target_relpath']}"
        return True, f"OK git (HEAD={actual_sha[:12]})"

    return False, f"Unknown manifest entry kind: {kind!r}"


def fetch_entry(
    entry: dict[str, Any],
    dest_root: Path,
    *,
    unpack: bool = True,
    force: bool = False,
) -> tuple[bool, str]:
    """Download, verify, and (if applicable) unpack/clone one manifest entry."""
    kind = entry["kind"]

    if not force:
        ok, msg = verify_entry(entry, dest_root, check_unpacked=unpack)
        if ok:
            return True, f"CACHED {msg}"

    if kind == "zip":
        zip_path = dest_root / entry["zip_relpath"]
        need_dl = force or (not zip_path.is_file()) or (sha256_file(zip_path) != entry["sha256"].lower())
        if need_dl:
            download_file(entry["url"], zip_path, expected_sha256=entry["sha256"])
        if unpack and entry.get("unpack_relpath"):
            unpack_dir = dest_root / entry["unpack_relpath"]
            if force or not _dir_has_files(unpack_dir):
                extracted, failed = safe_unpack_zip(zip_path, unpack_dir)
                if failed > 0:
                    return False, f"Unpack had {failed} failed file(s) ({extracted} extracted)"
        return verify_entry(entry, dest_root, check_unpacked=unpack)

    if kind == "files":
        base_dir = dest_root / entry["target_relpath"]
        for fmeta in entry.get("files", []):
            fpath = base_dir / fmeta["relpath"]
            if force or not fpath.is_file() or sha256_file(fpath) != fmeta["sha256"].lower():
                download_file(fmeta["url"], fpath, expected_sha256=fmeta["sha256"])
        return verify_entry(entry, dest_root, check_unpacked=unpack)

    if kind == "git":
        repo_dir = dest_root / entry["target_relpath"]
        target_sha = entry["commit_sha"]
        branch = entry.get("branch")
        if not (repo_dir / ".git").exists():
            repo_dir.parent.mkdir(parents=True, exist_ok=True)
            cmd = ["git", "clone", "--depth", "1"]
            if branch:
                cmd.extend(["--branch", branch])
            cmd.extend([entry["url"], str(repo_dir)])
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
            if proc.returncode != 0:
                return False, f"git clone failed: {proc.stderr.strip()}"
        # Ensure exact pinned commit is checked out
        head = subprocess.run(
            ["git", "-C", str(repo_dir), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        ).stdout.strip()
        if head.lower() != target_sha.lower():
            fetch_proc = subprocess.run(
                ["git", "-C", str(repo_dir), "fetch", "--depth", "1", "origin", target_sha],
                capture_output=True,
                text=True,
                check=False,
            )
            if fetch_proc.returncode != 0:
                return False, f"git fetch {target_sha[:12]} failed: {fetch_proc.stderr.strip()}"
            co_proc = subprocess.run(
                ["git", "-C", str(repo_dir), "checkout", "--detach", target_sha],
                capture_output=True,
                text=True,
                check=False,
            )
            if co_proc.returncode != 0:
                return False, f"git checkout {target_sha[:12]} failed: {co_proc.stderr.strip()}"
        return verify_entry(entry, dest_root, check_unpacked=unpack)

    return False, f"Unknown manifest entry kind: {kind!r}"


def _split_multi(values: list[str] | None) -> set[str]:
    out: set[str] = set()
    if not values:
        return out
    for v in values:
        for part in v.split(","):
            s = part.strip().lower()
            if s:
                out.add(s)
    return out


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Fetch and/or verify OpenEcliptic legacy archives & upstream reference repos."
    )
    p.add_argument(
        "--manifest",
        type=Path,
        default=DEFAULT_MANIFEST,
        help=f"Path to corpus_manifest.json (default: {DEFAULT_MANIFEST})",
    )
    p.add_argument(
        "--dest",
        type=Path,
        default=REPO_ROOT,
        help=f"Destination repository root containing archives/ and upstream/ (default: {REPO_ROOT})",
    )
    p.add_argument(
        "--category",
        action="append",
        help="Filter by category: engine, game, community, reference, or all (repeatable or comma-separated).",
    )
    p.add_argument(
        "--only",
        action="append",
        help="Filter by exact entry name(s) (repeatable or comma-separated).",
    )
    p.add_argument(
        "--verify-only",
        action="store_true",
        help="Only verify local SHA-256 checksums, unpacked folders, and pinned git SHAs without downloading.",
    )
    p.add_argument(
        "--no-unpack",
        action="store_true",
        help="Skip zip unpacking (and skip unpacked-folder presence check during --verify-only).",
    )
    p.add_argument(
        "--force",
        action="store_true",
        help="Re-download and re-unpack selected entries even if already present and valid.",
    )
    p.add_argument(
        "--list",
        action="store_true",
        help="List matching manifest entries and exit.",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    manifest_path: Path = args.manifest.resolve()
    if not manifest_path.is_file():
        print(f"ERROR: Manifest not found: {manifest_path}", file=sys.stderr)
        return 2

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries: list[dict[str, Any]] = manifest.get("entries", [])

    cats = _split_multi(args.category)
    only = _split_multi(args.only)

    selected: list[dict[str, Any]] = []
    for entry in entries:
        if cats and "all" not in cats and entry["category"].lower() not in cats:
            continue
        if only and entry["name"].lower() not in only:
            continue
        selected.append(entry)

    if only:
        found_names = {e["name"].lower() for e in selected}
        missing = sorted(only - found_names)
        if missing:
            print(f"ERROR: Unknown entry name(s) in --only: {', '.join(missing)}", file=sys.stderr)
            return 2

    if not selected:
        print("No manifest entries matched the given filters.", file=sys.stderr)
        return 1

    if args.list:
        for e in selected:
            sz = f"{e['size_bytes'] / (1024 * 1024):6.2f} MB" if isinstance(e.get("size_bytes"), int) else "    (git)"
            print(f"[{e['category']:9s}] {e['name']:32s} {sz}  {e['url']}")
        print(f"Total listed: {len(selected)}")
        return 0

    dest_root: Path = args.dest.resolve()
    check_unpacked = not args.no_unpack
    passed = 0
    failed = 0

    for entry in selected:
        try:
            if args.verify_only:
                ok, msg = verify_entry(entry, dest_root, check_unpacked=check_unpacked)
            else:
                ok, msg = fetch_entry(entry, dest_root, unpack=check_unpacked, force=args.force)
        except Exception as exc:
            ok, msg = False, f"ERROR: {exc}"

        status = "PASS" if ok else "FAIL"
        print(f"[{status}] [{entry['category']:9s}] {entry['name']:32s} {msg}")
        if ok:
            passed += 1
        else:
            failed += 1

    mode = "Verified" if args.verify_only else "Processed"
    print(f"\n{mode} {len(selected)} entries: {passed} passed, {failed} failed.")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
