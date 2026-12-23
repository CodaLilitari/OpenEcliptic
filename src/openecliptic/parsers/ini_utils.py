"""Tolerant Windows-1252 INI reader and case-insensitive path helpers for VB6 projects."""

from __future__ import annotations

import re
from pathlib import Path


def read_ini_file(path: Path) -> dict[str, dict[str, str]]:
    """Parse a legacy Windows INI file with case-insensitive sections and keys.

    Handles VB6 WritePrivateProfileString quirks:
    - Windows-1252 / Latin-1 characters
    - ``;`` and ``//`` comment lines and stray blank/prose lines (e.g. PW Data.ini)
    - Spaces around ``=`` and numeric values with leading spaces from VB6 ``STR()``
    - One pair of quotes around a value is not part of it
    - Duplicate sections and keys: the first one wins, as in ``GetPrivateProfileString``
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
            if len(val_clean) >= 2 and val_clean[0] == val_clean[-1] and val_clean[0] in "\"'":
                val_clean = val_clean[1:-1]
            if key_clean:
                sections.setdefault(current_section, {}).setdefault(key_clean, val_clean)
    return sections


def ini_str(
    ini: dict[str, dict[str, str]], section: str, key: str, default: str = ""
) -> str:
    sec = ini.get(section.lower())
    if not sec:
        return default
    return sec.get(key.lower(), default)


_VAL_RE = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eEdD][+-]?\d{1,3})?")


def vb_val(text: str) -> float:
    """VB6 ``Val()``: read the number a string starts with, ignoring spaces. No number is 0."""
    match = _VAL_RE.match("".join(text.split()))
    if match is None:
        return 0.0
    try:
        return float(match.group().lower().replace("d", "e"))
    except (ValueError, OverflowError):
        return 0.0


def ini_int(
    ini: dict[str, dict[str, str]], section: str, key: str, default: int = 0
) -> int:
    """Integer value of a key, read the way the engines do (``Val(GetVar(...))``).

    ``default`` applies when the key is missing or empty, or when its text has no number in it.
    """
    val = ini_str(ini, section, key, "").strip()
    if not val or _VAL_RE.match("".join(val.split())) is None:
        return default
    number = vb_val(val)
    return int(number) if abs(number) < 2**63 else default


def ini_float(
    ini: dict[str, dict[str, str]], section: str, key: str, default: float = 0.0
) -> float:
    val = ini_str(ini, section, key, "").strip()
    if not val or _VAL_RE.match("".join(val.split())) is None:
        return default
    return vb_val(val)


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
        if ch.isdecimal():
            digits = ch + digits
        else:
            break
    return int(digits) if digits else None
