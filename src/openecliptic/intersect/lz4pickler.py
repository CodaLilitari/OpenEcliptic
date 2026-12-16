"""Pure-Python K4os.Compression.LZ4.LZ4Pickler (v0) encoder & decoder.

Exact wire compatibility with Intersect Engine v0.8.0-beta (`K4os.Compression.LZ4` 1.3.6),
which uses `LZ4Pickler.Pickle(Encoding.Default.GetBytes(json), LZ4Level.L00_FAST)` for
`Maps.TileData` and `Maps.Attributes` SQLite BLOB columns.

Wire format (Version 0, from `K4os.Compression.LZ4/LZ4Pickler.{pickle,unpickle}.cs`):
  - Empty input (`len == 0`) -> empty bytes `b""`.
  - Byte 0 (`header`):
      * Bits 0..2: version (must be `0`)
      * Bits 3..5: `0`
      * Bits 6..7: `sizeCode` (`0` -> 0 bytes, `1` -> 1 byte, `2` -> 2 bytes, `3` -> 4 bytes)
  - Bytes `1 .. 1 + sizeOfDiff`: little-endian unsigned `diff = raw_len - payload_len`.
  - Remaining bytes:
      * If `diff == 0` (`header == 0x00`): raw uncompressed payload copied verbatim.
      * If `diff > 0`: raw LZ4 block (no size prefix), decompressing to `len(payload) + diff`.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

try:
    import lz4.block as _native_lz4_block  # type: ignore[import-not-found]
except ImportError:
    _native_lz4_block = None

_VERSION_MASK = 0x07
_MAX_MATCH_DISTANCE = 0xFFFF
_MIN_MATCH = 4
_LAST_LITERALS = 5
_MF_LIMIT = 12


@dataclass(frozen=True)
class PickleHeaderInfo:
    """Decoded metadata from a K4os LZ4Pickler v0 blob."""

    version: int
    size_of_diff: int
    data_offset: int
    diff: int
    compressed: bool
    payload_length: int
    unpickled_length: int


def inspect_header(blob: bytes | bytearray | memoryview) -> PickleHeaderInfo:
    """Decode and validate the K4os LZ4Pickler header without decompressing."""
    view = memoryview(blob)
    if len(view) == 0:
        return PickleHeaderInfo(
            version=0,
            size_of_diff=0,
            data_offset=0,
            diff=0,
            compressed=False,
            payload_length=0,
            unpickled_length=0,
        )

    header = view[0]
    version = header & _VERSION_MASK
    if version != 0:
        raise ValueError(f"Unsupported K4os LZ4Pickler version: {version}")

    size_code = (header >> 6) & 0x03
    size_of_diff = 4 if size_code == 3 else size_code
    data_offset = 1 + size_of_diff
    payload_length = len(view) - data_offset
    if payload_length < 0:
        raise ValueError(
            f"Corrupted K4os LZ4Pickler header: blob too short ({len(view)} < {data_offset})"
        )

    diff = 0 if size_of_diff == 0 else int.from_bytes(view[1:data_offset], "little")
    return PickleHeaderInfo(
        version=version,
        size_of_diff=size_of_diff,
        data_offset=data_offset,
        diff=diff,
        compressed=(diff != 0),
        payload_length=payload_length,
        unpickled_length=payload_length + diff,
    )


def lz4_block_compress_pure(src: bytes | bytearray | memoryview) -> bytes:
    """Pure-Python LZ4 raw block compressor compatible with K4os `LZ4Codec.Decode`.

    Returns `b""` when input is shorter than `_MF_LIMIT + 1` (13 bytes), signaling
    the caller to emit an uncompressed K4os frame (`0x00` + raw).
    """
    data = bytes(src)
    n = len(data)
    if n < _MF_LIMIT + 1:
        return b""

    out = bytearray()
    hash_table: dict[bytes, int] = {}
    anchor = 0
    pos = 0
    limit = n - _MF_LIMIT
    match_limit = n - _LAST_LITERALS

    def _write_ext_length(buf: bytearray, length: int) -> None:
        while length >= 255:
            buf.append(255)
            length -= 255
        buf.append(length)

    while pos < limit:
        key = data[pos : pos + 4]
        ref = hash_table.get(key)
        hash_table[key] = pos
        if (
            ref is None
            or pos == ref
            or (pos - ref) > _MAX_MATCH_DISTANCE
            or data[ref : ref + 4] != key
        ):
            pos += 1
            continue

        # Extend match forward up to match_limit (preserving final 5 literal bytes).
        match_len = _MIN_MATCH
        max_len = match_limit - pos
        # Fast-skip chunks when non-overlapping
        step = pos - ref
        if step >= 64:
            while match_len + 64 <= max_len and data[ref + match_len : ref + match_len + 64] == data[pos + match_len : pos + match_len + 64]:
                match_len += 64
        while match_len < max_len and data[ref + match_len] == data[pos + match_len]:
            match_len += 1

        lit_len = pos - anchor
        ml_code = match_len - _MIN_MATCH
        token = (min(lit_len, 15) << 4) | min(ml_code, 15)
        out.append(token)
        if lit_len >= 15:
            _write_ext_length(out, lit_len - 15)
        if lit_len:
            out.extend(data[anchor:pos])

        out.extend(struct.pack("<H", pos - ref))
        if ml_code >= 15:
            _write_ext_length(out, ml_code - 15)

        pos += match_len
        anchor = pos
        if pos < limit:
            hash_table[data[pos - 2 : pos + 2]] = pos - 2

    # Final literal-only sequence (must cover at least last 5 bytes)
    lit_len = n - anchor
    out.append(min(lit_len, 15) << 4)
    if lit_len >= 15:
        _write_ext_length(out, lit_len - 15)
    if lit_len:
        out.extend(data[anchor:n])
    return bytes(out)


def lz4_block_decompress_pure(src: bytes | bytearray | memoryview, expected_len: int) -> bytes:
    """Pure-Python LZ4 raw block decompressor compatible with K4os `LZ4Codec.Encode`."""
    data = memoryview(src)
    n = len(data)
    out = bytearray()
    i = 0

    while i < n:
        token = data[i]
        i += 1

        lit_len = token >> 4
        if lit_len == 15:
            while True:
                if i >= n:
                    raise ValueError("Truncated LZ4 literal length extension")
                b = data[i]
                i += 1
                lit_len += b
                if b != 255:
                    break

        if i + lit_len > n:
            raise ValueError(
                f"Truncated LZ4 literal run: need {lit_len} bytes at offset {i}, len={n}"
            )
        if lit_len:
            out.extend(data[i : i + lit_len])
            i += lit_len

        if i >= n:
            break

        if i + 2 > n:
            raise ValueError("Truncated LZ4 match offset")
        offset = data[i] | (data[i + 1] << 8)
        i += 2
        if offset == 0 or offset > len(out):
            raise ValueError(f"Invalid LZ4 match offset {offset} at output size {len(out)}")

        match_len = (token & 0x0F) + _MIN_MATCH
        if (token & 0x0F) == 15:
            while True:
                if i >= n:
                    raise ValueError("Truncated LZ4 match length extension")
                b = data[i]
                i += 1
                match_len += b
                if b != 255:
                    break

        start = len(out) - offset
        if offset >= match_len:
            out.extend(out[start : start + match_len])
        else:
            # Overlapping copy (RLE / periodic pattern)
            for j in range(match_len):
                out.append(out[start + j])

    if len(out) != expected_len:
        raise ValueError(
            f"LZ4 decoded length mismatch: got {len(out)}, expected {expected_len}"
        )
    return bytes(out)


def pickle(
    data: bytes | bytearray | memoryview,
    *,
    compress: bool = True,
    pure_python: bool = False,
) -> bytes:
    """Encode raw bytes into K4os `LZ4Pickler` v0 format."""
    raw = bytes(data)
    raw_len = len(raw)
    if raw_len == 0:
        return b""

    if compress:
        if _native_lz4_block is not None and not pure_python:
            comp = _native_lz4_block.compress(raw, store_size=False)
        else:
            comp = lz4_block_compress_pure(raw)

        if comp and len(comp) < raw_len:
            diff = raw_len - len(comp)
            if diff <= 0xFF:
                return bytes((0x40, diff)) + comp
            if diff <= 0xFFFF:
                return b"\x80" + struct.pack("<H", diff) + comp
            return b"\xC0" + struct.pack("<I", diff) + comp

    # Uncompressed valid v0 K4os frame (sizeCode=0 -> header=0x00)
    return b"\x00" + raw


def unpickle(
    blob: bytes | bytearray | memoryview,
    *,
    pure_python: bool = False,
) -> bytes:
    """Decode K4os `LZ4Pickler` v0 bytes back to original raw bytes."""
    view = memoryview(blob)
    if len(view) == 0:
        return b""

    info = inspect_header(view)
    payload = view[info.data_offset :]
    if not info.compressed:
        return bytes(payload)

    if _native_lz4_block is not None and not pure_python:
        result = _native_lz4_block.decompress(
            bytes(payload), uncompressed_size=info.unpickled_length
        )
        if len(result) != info.unpickled_length:
            raise ValueError(
                f"LZ4 decoded length mismatch: got {len(result)}, expected {info.unpickled_length}"
            )
        return result

    return lz4_block_decompress_pure(payload, info.unpickled_length)


def pickle_string(
    text: str,
    *,
    compress: bool = True,
    pure_python: bool = False,
) -> bytes:
    """Equivalent to Intersect's `LZ4.PickleString(string)` (UTF-8 without BOM)."""
    return pickle(text.encode("utf-8"), compress=compress, pure_python=pure_python)


def unpickle_string(
    blob: bytes | bytearray | memoryview,
    *,
    pure_python: bool = False,
) -> str:
    """Equivalent to Intersect's `LZ4.UnPickleString(byte[])` (UTF-8 without BOM)."""
    return unpickle(blob, pure_python=pure_python).decode("utf-8")
