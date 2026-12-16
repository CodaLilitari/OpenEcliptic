"""Binary-only VB6 executable & .dat structural fingerprinting probe.

Used when a legacy MORPG only ships compiled VB6 .exe binaries (e.g. PlayerWorlds 1.4.2,
Total Eclipse 1.0, Midgard Classic, Eclipse Origins 4.3.4 release) or heavily modded
binary .dat files without .bas source code.
"""

from __future__ import annotations

import re
import struct
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .parsers.vb6_binary import find_2d_dyn_array_descriptors


@dataclass
class VB6ExeReport:
    """Static inspection summary for a compiled Windows PE / VB6 executable."""

    path: str
    file_size: int
    is_pe: bool = False
    is_vb6: bool = False
    compilation_mode: str = "unknown"  # "pcode" | "native" | "non_vb6" | "unknown"
    project_name: str = ""
    project_title: str = ""
    exe_name: str = ""
    vb_header_offset: int | None = None
    form_count: int = 0
    module_names: list[str] = field(default_factory=list)
    runtime_imports: list[str] = field(default_factory=list)
    notable_paths: list[str] = field(default_factory=list)
    color_key_hints: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DatDirFingerprint:
    """Record-size and structure fingerprint for a directory of legacy .dat/.map files."""

    directory: str
    file_count: int
    size_histogram: dict[int, int] = field(default_factory=dict)
    sample_files: list[str] = field(default_factory=list)
    detected_2d_descriptors: list[dict[str, int]] = field(default_factory=list)
    inferred_tile_stride: int | None = None
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ProbeSummary:
    """Combined VB6 executable + binary data directory probe report."""

    target: str
    executables: list[VB6ExeReport] = field(default_factory=list)
    dat_fingerprints: list[DatDirFingerprint] = field(default_factory=list)
    modernization_notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


_NOTABLE_IMPORTS = (
    "MSVBVM60.DLL",
    "DX7VB.DLL",
    "DX8VB.DLL",
    "FMOD.DLL",
    "BASS.DLL",
    "MSWINSCK.OCX",
    "MSWINSCN.OCX",
    "MSSCRIPT.OCX",
    "VBMP.OCX",
    "COMSOCKETSERVER.DLL",
    "DAO350.DLL",
    "WINMM.DLL",
)

_PATH_HINT_RE = re.compile(
    rb"(?:[\\/](?:data files|data|gfx|graphics|maps|items|npcs|shops|spells|music|sfx|sound|classes|scripts)[\\/][A-Za-z0-9_.\-\\/%* ]{1,60})",
    re.IGNORECASE,
)

_MODULE_HINT_RE = re.compile(
    rb"\b(?:mod[A-Z][A-Za-z0-9_]{2,28}|frm[A-Z][A-Za-z0-9_]{2,28}|cls[A-Z][A-Za-z0-9_]{2,28})\b"
)


def _va_to_file_offset(
    va: int, image_base: int, sections: list[tuple[int, int, int, int]]
) -> int | None:
    rva = va - image_base
    if rva < 0:
        return None
    for v_addr, v_size, raw_ptr, raw_size in sections:
        span = max(v_size, raw_size)
        if v_addr <= rva < v_addr + span:
            off = raw_ptr + (rva - v_addr)
            return off if off >= 0 else None
    return None


def _read_cstr(data: bytes, offset: int | None, max_len: int = 128) -> str:
    if offset is None or offset < 0 or offset >= len(data):
        return ""
    end = data.find(b"\x00", offset, min(len(data), offset + max_len))
    if end == -1:
        end = min(len(data), offset + max_len)
    raw = data[offset:end]
    if not raw or any(b < 0x20 or b > 0x7E for b in raw):
        return ""
    return raw.decode("ascii", errors="ignore")


def probe_vb6_exe(exe_path: Path) -> VB6ExeReport:
    """Analyze a single PE executable for VB6 header, Native vs P-Code mode, and asset hints."""
    data = exe_path.read_bytes()
    report = VB6ExeReport(path=str(exe_path), file_size=len(data))

    if len(data) < 0x100 or data[:2] != b"MZ":
        report.compilation_mode = "non_pe"
        return report

    pe_off = struct.unpack_from("<I", data, 0x3C)[0]
    if pe_off + 0xF8 > len(data) or data[pe_off : pe_off + 4] != b"PE\x00\x00":
        report.compilation_mode = "non_pe"
        return report

    report.is_pe = True
    num_sections = struct.unpack_from("<H", data, pe_off + 6)[0]
    opt_hdr_size = struct.unpack_from("<H", data, pe_off + 20)[0]
    opt_off = pe_off + 24
    opt_magic = struct.unpack_from("<H", data, opt_off)[0]
    image_base = (
        struct.unpack_from("<I", data, opt_off + 28)[0]
        if opt_magic == 0x10B
        else struct.unpack_from("<Q", data, opt_off + 24)[0]
    )

    sec_off = opt_off + opt_hdr_size
    sections: list[tuple[int, int, int, int]] = []
    for i in range(num_sections):
        entry = sec_off + i * 40
        if entry + 40 > len(data):
            break
        v_size, v_addr, raw_size, raw_ptr = struct.unpack_from("<IIII", data, entry + 8)
        sections.append((v_addr, v_size, raw_ptr, raw_size))

    # Runtime/DLL/OCX string references (ASCII + UTF-16LE)
    upper = data.upper()
    for imp in _NOTABLE_IMPORTS:
        needle_ascii = imp.encode("ascii")
        needle_utf16 = imp.encode("utf-16le")
        if needle_ascii in upper or needle_utf16 in upper:
            report.runtime_imports.append(imp)

    # Locate VB5! header structure
    vb_off = data.find(b"VB5!")
    if vb_off == -1 and "MSVBVM60.DLL" not in report.runtime_imports:
        report.compilation_mode = "non_vb6"
        return report

    report.is_vb6 = True
    if vb_off != -1 and vb_off + 0x68 <= len(data):
        report.vb_header_offset = vb_off
        # VBHeader fields (standard 32-bit VB6 layout):
        # +0x30: lpProjectInfo (VA)
        # +0x40: szProjectExeName (offset relative to VBHeader)
        # +0x44: szProjectTitle   (offset relative to VBHeader)
        # +0x54: szProjectName    (offset relative to VBHeader)
        lp_proj_info = struct.unpack_from("<I", data, vb_off + 0x30)[0]
        off_exe_name = struct.unpack_from("<I", data, vb_off + 0x40)[0]
        off_title = struct.unpack_from("<I", data, vb_off + 0x44)[0]
        off_proj_name = struct.unpack_from("<I", data, vb_off + 0x54)[0]

        if 0 < off_exe_name < 0x1000:
            report.exe_name = _read_cstr(data, vb_off + off_exe_name)
        if 0 < off_title < 0x1000:
            report.project_title = _read_cstr(data, vb_off + off_title)
        if 0 < off_proj_name < 0x1000:
            report.project_name = _read_cstr(data, vb_off + off_proj_name)

        proj_info_off = _va_to_file_offset(lp_proj_info, image_base, sections)
        if proj_info_off is not None and proj_info_off + 0x24 <= len(data):
            # VB6 ProjectInfo:
            # +0x04: lpObjectTable (VA)
            # +0x18: aNativeCode (VA; 0 => P-Code, non-zero => Native x86)
            lp_obj_table = struct.unpack_from("<I", data, proj_info_off + 0x04)[0]
            a_native_code = struct.unpack_from("<I", data, proj_info_off + 0x18)[0]
            report.compilation_mode = "native" if a_native_code != 0 else "pcode"

            obj_table_off = _va_to_file_offset(lp_obj_table, image_base, sections)
            if obj_table_off is not None and obj_table_off + 0x34 <= len(data):
                # ObjectTable: +0x2A wTotalObjects (uint16)
                total_objs = struct.unpack_from("<H", data, obj_table_off + 0x2A)[0]
                if total_objs < 2000:
                    report.form_count = total_objs
        else:
            # Heuristic fallback: presence of __vba* native thunks vs ProcCallEngine
            if b"ProcCallEngine" in data and b"__vbaPut3" not in data:
                report.compilation_mode = "pcode"
            else:
                report.compilation_mode = "native"

    # Extract module/form names and asset path hints
    modules = sorted(
        {m.group(0).decode("ascii", errors="ignore") for m in _MODULE_HINT_RE.finditer(data)}
    )
    report.module_names = modules[:60]

    paths: set[str] = set()
    for m in _PATH_HINT_RE.finditer(data):
        s = m.group(0).decode("ascii", errors="ignore").strip()
        if len(s) >= 4:
            paths.add(s)
    # Also scan UTF-16LE strings for common paths
    utf16_matches = re.findall(
        rb"(?:(?:\\|/)(?:[A-Za-z0-9_.\-\\/% ]\x00){4,50})", data
    )
    for raw_u16 in utf16_matches[:200]:
        try:
            s = raw_u16.decode("utf-16le", errors="ignore").strip()
        except Exception:
            continue
        low = s.lower()
        if any(k in low for k in ("\\maps\\", "\\gfx\\", "\\graphics\\", "\\data\\", ".dat", ".ini", ".bmp", ".png")):
            paths.add(s)
    report.notable_paths = sorted(paths)[:40]

    if b"\xff\x00\xff\x00" in data or b"FF00FF" in upper:
        report.color_key_hints.append("magenta_#FF00FF_candidate")
    if b"SetMaskColorFromPixel" in data:
        report.color_key_hints.append("top_left_pixel_(0,0)")

    if report.compilation_mode == "pcode":
        report.notes.append(
            "VB6 P-Code executable: near-lossless decompilation possible via VB Decompiler / Semi-VB-Decompiler."
        )
    elif report.compilation_mode == "native":
        report.notes.append(
            "VB6 Native x86 executable: inspect __vbaPut3/__vbaGet3 RecordInfo descriptors in Ghidra/IDA or use .dat struct fingerprinting."
        )

    return report


def infer_tile_stride(data: bytes, tile_region_start: int, tile_count: int) -> int | None:
    """Estimate repeating TileRec byte stride via autocorrelation across a map's tile region."""
    avail = len(data) - tile_region_start
    if tile_count <= 0 or avail < tile_count * 8:
        return None
    est = avail // tile_count
    if 8 <= est <= 256:
        return est
    return None


def fingerprint_dat_directory(directory: Path) -> DatDirFingerprint:
    """Analyze record sizes and embedded VB6 2D dynamic array descriptors in a .dat/.map folder."""
    files = sorted(
        [p for p in directory.iterdir() if p.is_file() and p.suffix.lower() in (".dat", ".map")]
    )
    hist: dict[int, int] = {}
    for f in files:
        sz = f.stat().st_size
        hist[sz] = hist.get(sz, 0) + 1

    fp = DatDirFingerprint(
        directory=str(directory),
        file_count=len(files),
        size_histogram=dict(sorted(hist.items())),
        sample_files=[f.name for f in files[:5]],
    )

    # Probe up to 3 largest non-eventdata files for VB6 2D dynamic array descriptors
    candidates = [f for f in files if "_eventdata" not in f.name.lower() and f.stat().st_size >= 512]
    candidates.sort(key=lambda p: p.stat().st_size, reverse=True)
    for sample in candidates[:2]:
        data = sample.read_bytes()
        hits = find_2d_dyn_array_descriptors(data, min_dim=10, max_dim=128, start=20, end=256)
        if hits:
            h = hits[0]
            stride = infer_tile_stride(data, h.offset + 18, h.width * h.height)
            fp.detected_2d_descriptors.append(
                {
                    "offset": h.offset,
                    "width": h.width,
                    "height": h.height,
                    "file_size": len(data),
                }
            )
            fp.inferred_tile_stride = stride
            fp.notes.append(
                f"{sample.name}: 18B VB6 2D dynamic array descriptor at offset {h.offset} "
                f"({h.width}x{h.height}, est stride ~{stride}B/tile)"
            )
            break
    return fp


def probe_target(path: Path) -> ProbeSummary:
    """Run VB6 binary & .dat structural probing on an .exe file or legacy game directory."""
    summary = ProbeSummary(target=str(path))
    if path.is_file():
        if path.suffix.lower() == ".exe":
            summary.executables.append(probe_vb6_exe(path))
        elif path.suffix.lower() in (".dat", ".map"):
            summary.dat_fingerprints.append(fingerprint_dat_directory(path.parent))
        return summary

    # Directory scan: inspect up to 12 executables and all directories holding .dat/.map files
    exes = sorted(path.rglob("*.exe"))
    # Skip common Microsoft/installer redistributables
    skip_names = {"vbrun60sp5.exe", "regsvr32.exe", "support.exe", "setup.exe"}
    filtered_exes = [e for e in exes if e.name.lower() not in skip_names]
    for exe in filtered_exes[:12]:
        try:
            summary.executables.append(probe_vb6_exe(exe))
        except OSError:
            continue

    dat_dirs: set[Path] = set()
    for p in path.rglob("*"):
        if p.is_file() and p.suffix.lower() in (".dat", ".map"):
            dat_dirs.add(p.parent)
    for d in sorted(dat_dirs):
        summary.dat_fingerprints.append(fingerprint_dat_directory(d))

    has_bas = any(path.rglob("*.bas"))
    if not has_bas and summary.executables:
        summary.modernization_notes.append(
            "No .bas source files found — compiled-only legacy release; converter relies on binary .dat fingerprinting and VB6 header inspection."
        )
    elif has_bas:
        summary.modernization_notes.append("VB6 .bas source modules present alongside data files.")

    return summary
