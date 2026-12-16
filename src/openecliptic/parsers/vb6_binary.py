"""VB6 Open ... For Binary serialization reader and dynamic array descriptor helpers."""

from __future__ import annotations

import struct
from dataclasses import dataclass


@dataclass(frozen=True)
class DynArray2DHit:
    """Located VB6 2D dynamic array descriptor inside a binary buffer."""

    offset: int
    width: int
    height: int
    lbound_x: int
    lbound_y: int


class VB6Reader:
    """Zero-padding little-endian reader matching VB6 Open For Binary Put/Get."""

    def __init__(self, data: bytes, offset: int = 0) -> None:
        self.data = data
        self.pos = offset

    @property
    def remaining(self) -> int:
        return max(0, len(self.data) - self.pos)

    @property
    def eof(self) -> bool:
        return self.pos >= len(self.data)

    def seek(self, offset: int) -> None:
        if offset < 0 or offset > len(self.data):
            raise ValueError(f"Seek out of bounds: {offset} (len={len(self.data)})")
        self.pos = offset

    def skip(self, count: int) -> None:
        self.pos = min(len(self.data), self.pos + count)

    def _read(self, fmt: str):
        size = struct.calcsize(fmt)
        if self.pos + size > len(self.data):
            raise EOFError(
                f"Unexpected EOF at offset {self.pos} (need {size}, len={len(self.data)})"
            )
        vals = struct.unpack_from(fmt, self.data, self.pos)
        self.pos += size
        return vals[0] if len(vals) == 1 else vals

    def _read_or(self, fmt: str, default):
        size = struct.calcsize(fmt)
        if self.pos + size > len(self.data):
            self.pos = len(self.data)
            return default
        vals = struct.unpack_from(fmt, self.data, self.pos)
        self.pos += size
        return vals[0] if len(vals) == 1 else vals

    # Strict readers
    def byte(self) -> int:
        return int(self._read("<B"))

    def bytes_raw(self, n: int) -> bytes:
        if self.pos + n > len(self.data):
            raise EOFError(
                f"Unexpected EOF reading {n} bytes at {self.pos} (len={len(self.data)})"
            )
        out = self.data[self.pos : self.pos + n]
        self.pos += n
        return out

    def boolean(self) -> bool:
        return int(self._read("<h")) != 0

    def integer(self) -> int:
        return int(self._read("<h"))

    def uint16(self) -> int:
        return int(self._read("<H"))

    def long(self) -> int:
        return int(self._read("<i"))

    def single(self) -> float:
        return float(self._read("<f"))

    def double(self) -> float:
        return float(self._read("<d"))

    # EOF-tolerant readers (VB6 Get #F, , UDT stops at EOF and leaves tail fields zeroed)
    def byte_or(self, default: int = 0) -> int:
        return int(self._read_or("<B", default))

    def boolean_or(self, default: bool = False) -> bool:
        return int(self._read_or("<h", -1 if default else 0)) != 0

    def integer_or(self, default: int = 0) -> int:
        return int(self._read_or("<h", default))

    def long_or(self, default: int = 0) -> int:
        return int(self._read_or("<i", default))

    def double_or(self, default: float = 0.0) -> float:
        return float(self._read_or("<d", default))

    def fixed_str(self, n: int) -> str:
        raw = self.bytes_raw(n)
        return decode_vb6_fixed_str(raw)

    def fixed_str_or(self, n: int, default: str = "") -> str:
        if self.pos + n > len(self.data):
            raw = self.data[self.pos :]
            self.pos = len(self.data)
            return decode_vb6_fixed_str(raw) if raw else default
        return self.fixed_str(n)

    def var_str(self) -> str:
        length = self.uint16()
        if length == 0:
            return ""
        raw = self.bytes_raw(length)
        return decode_vb6_var_str(raw)

    def var_str_or(self, default: str = "") -> str:
        if self.remaining < 2:
            self.pos = len(self.data)
            return default
        length = self.uint16()
        if length == 0:
            return ""
        if self.remaining < length:
            raw = self.data[self.pos :]
            self.pos = len(self.data)
            return decode_vb6_var_str(raw)
        return decode_vb6_var_str(self.bytes_raw(length))

    def dyn_array_desc(self) -> list[tuple[int, int]]:
        """Read VB6 PutArrayDesc header: cDims:u16 followed by cDims*(cElements:i32, lLbound:i32)."""
        c_dims = self.uint16()
        if c_dims > 8:
            raise ValueError(f"Implausible VB6 dynamic array cDims={c_dims} at offset {self.pos - 2}")
        dims: list[tuple[int, int]] = []
        for _ in range(c_dims):
            c_elem, l_lbound = self._read("<ii")
            dims.append((int(c_elem), int(l_lbound)))
        return dims


def decode_vb6_fixed_str(raw: bytes) -> str:
    """Decode fixed-length VB6 Windows-1252 string, trimming NUL and trailing spaces."""
    nul = raw.find(b"\x00")
    if nul != -1:
        raw = raw[:nul]
    return raw.decode("cp1252", errors="replace").rstrip(" \r\n\t")


def decode_vb6_var_str(raw: bytes) -> str:
    """Decode variable-length VB6 Windows-1252 string."""
    nul = raw.find(b"\x00")
    if nul != -1:
        raw = raw[:nul]
    return raw.decode("cp1252", errors="replace").strip()


def find_2d_dyn_array_descriptors(
    data: bytes,
    min_dim: int = 8,
    max_dim: int = 256,
    start: int = 0,
    end: int | None = None,
) -> list[DynArray2DHit]:
    """Scan binary data for valid 18-byte VB6 2D dynamic array descriptors (cDims=2)."""
    hits: list[DynArray2DHit] = []
    limit = len(data) - 18 if end is None else min(end, len(data) - 18)
    for off in range(max(0, start), max(0, limit) + 1):
        c_dims, w, lb_x, h, lb_y = struct.unpack_from("<Hiiii", data, off)
        if (
            c_dims == 2
            and min_dim <= w <= max_dim
            and min_dim <= h <= max_dim
            and lb_x in (0, 1)
            and lb_y in (0, 1)
        ):
            hits.append(DynArray2DHit(offset=off, width=w, height=h, lbound_x=lb_x, lbound_y=lb_y))
    return hits
