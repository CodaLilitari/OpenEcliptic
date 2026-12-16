"""Tolerant Windows-1252 INI reader and case-insensitive path helpers for VB6 projects."""

from __future__ import annotations

from pathlib import Path


def read_ini_file(path: Path) -> dict[str, dict[str, str]]:
    """Parse a legacy Windows INI file with case-insensitive sections and keys.

    Handles VB6 WritePrivateProfileString quirks:
    - Windows-1252 / Latin-1 characters
    - ``;`` and ``//`` comment lines and stray blank/prose lines (e.g. PW Data.ini)
    - Spaces around ``=`` and numeric values with leading spaces from VB6 ``STR()``
    - Duplicate section headers (merged in order, later keys win)
    """
    sections: dict[str, dict[str, str]] = {}
    current_section = ""
    try:
        raw = path.read_bytes()
    except OSError:
        return sections
    text = raw.decode("cp1252", errors="replace")
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(";") or line.startswith("//") or line.startswith("#"):
            continue
        if line.startswith("[") and "]" in line:
            sec = line[1 : line.index("]")].strip().lower()
            current_section = sec
            sections.setdefault(sec, {})
            continue
        if "=" in line:
            key, val = line.split("=", 1)
            key_clean = key.strip().lower()
            val_clean = val.strip()
            if key_clean:
                sections.setdefault(current_section, {})[key_clean] = val_clean
    return sections


def ini_str(
    ini: dict[str, dict[str, str]], section: str, key: str, default: str = ""
) -> str:
    sec = ini.get(section.lower())
    if not sec:
        return default
    return sec.get(key.lower(), default)


def ini_int(
    ini: dict[str, dict[str, str]], section: str, key: str, default: int = 0
) -> int:
    val = ini_str(ini, section, key, "").strip()
    if not val:
        return default
    try:
        return int(float(val))
    except ValueError:
        return default


def ini_float(
    ini: dict[str, dict[str, str]], section: str, key: str, default: float = 0.0
) -> float:
    val = ini_str(ini, section, key, "").strip()
    if not val:
        return default
    try:
        return float(val)
    except ValueError:
        return default


def find_child_ci(parent: Path, name: str) -> Path | None:
    """Find a direct child file or directory matching ``name`` case-insensitively."""
    if not parent.is_dir():
        return None
    direct = parent / name
    if direct.exists():
        return direct
    target = name.lower()
    try:
        for child in parent.iterdir():
            if child.name.lower() == target:
                return child
    except OSError:
        return None
    return None


def find_path_ci(root: Path, *parts: str) -> Path | None:
    """Resolve a multi-segment relative path case-insensitively."""
    cur = root
    for part in parts:
        nxt = find_child_ci(cur, part)
        if nxt is None:
            return None
        cur = nxt
    return cur


def extract_numeric_id(filename: str) -> int | None:
    """Extract the trailing integer ID from names like ``map12.dat``, ``item1.dat``, ``12.dat``."""
    stem = Path(filename).stem
    digits = ""
    for ch in reversed(stem):
        if ch.isdigit():
            digits = ch + digits
        else:
            break
    return int(digits) if digits else None
