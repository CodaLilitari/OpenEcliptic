"""Unit tests for K4os.Compression.LZ4.LZ4Pickler v0 codec & Intersect SQLite schema."""

from __future__ import annotations

import json
import os
import random
import re
import unittest
from pathlib import Path

from openecliptic.intersect.lz4pickler import (
    inspect_header,
    lz4_block_compress_pure,
    lz4_block_decompress_pure,
    pickle,
    pickle_string,
    unpickle,
    unpickle_string,
)
from openecliptic.intersect.schema import (
    EF_PRODUCT_VERSION,
    GAME_MIGRATION_IDS,
    GAME_TABLES,
    dotnet_time_binary,
    init_gamedata_db,
    json_guid,
    sql_guid,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SNAPSHOT_PATH = (
    REPO_ROOT
    / "upstream"
    / "intersect"
    / "Intersect.Server.Core"
    / "Migrations"
    / "Sqlite"
    / "Game"
    / "SqliteGameContextModelSnapshot.cs"
)


class TestLZ4Pickler(unittest.TestCase):
    def test_empty(self) -> None:
        self.assertEqual(pickle(b""), b"")
        self.assertEqual(unpickle(b""), b"")
        self.assertEqual(pickle_string(""), b"")
        self.assertEqual(unpickle_string(b""), "")
        info = inspect_header(b"")
        self.assertEqual(info.unpickled_length, 0)
        self.assertFalse(info.compressed)

    def test_uncompressed_mode_and_short_inputs(self) -> None:
        for payload in (b"a", b"{}", b"123456789012", b'{"Ground":[[]]}'):
            blob = pickle(payload, compress=False, pure_python=True)
            self.assertEqual(blob[0], 0x00)
            self.assertEqual(blob[1:], payload)
            info = inspect_header(blob)
            self.assertFalse(info.compressed)
            self.assertEqual(info.size_of_diff, 0)
            self.assertEqual(info.unpickled_length, len(payload))
            self.assertEqual(unpickle(blob, pure_python=True), payload)

        # Short inputs (< 13 bytes) must automatically fall back to 0x00 uncompressed
        short = b'{"x":1}'
        blob_short = pickle(short, compress=True, pure_python=True)
        self.assertEqual(blob_short[0], 0x00)
        self.assertEqual(unpickle(blob_short, pure_python=True), short)

    def test_incompressible_random_data_falls_back_to_0x00(self) -> None:
        rng = random.Random(1337)
        raw = rng.randbytes(4096)
        blob = pickle(raw, compress=True, pure_python=True)
        self.assertEqual(blob[0], 0x00)
        self.assertEqual(unpickle(blob, pure_python=True), raw)

    def test_header_0x40_small_diff(self) -> None:
        text = json.dumps({"Ground": [{}] * 25}, separators=(",", ":"))
        blob = pickle_string(text, compress=True, pure_python=True)
        info = inspect_header(blob)
        self.assertEqual(blob[0], 0x40)
        self.assertEqual(info.size_of_diff, 1)
        self.assertTrue(info.compressed)
        self.assertTrue(1 <= info.diff <= 255)
        self.assertEqual(info.unpickled_length, len(text.encode("utf-8")))
        self.assertEqual(unpickle_string(blob, pure_python=True), text)

    def test_header_0x80_realistic_32x26_tiledata(self) -> None:
        tid = "a1b2c3d4-0000-4000-8000-000000000001"
        layers = {
            name: [
                [
                    {"TilesetId": tid, "X": x % 8, "Y": y % 8}
                    if name == "Ground"
                    else {}
                    for y in range(26)
                ]
                for x in range(32)
            ]
            for name in ("Ground", "Mask 1", "Mask 2", "Fringe 1", "Fringe 2")
        }
        text = json.dumps(layers, separators=(",", ":"))
        blob = pickle_string(text, compress=True, pure_python=True)
        info = inspect_header(blob)
        self.assertEqual(blob[0], 0x80)
        self.assertEqual(info.size_of_diff, 2)
        self.assertTrue(256 <= info.diff <= 65535)
        self.assertLess(len(blob), len(text) // 10)
        self.assertEqual(unpickle_string(blob, pure_python=True), text)

    def test_header_0xc0_large_64x64_tiledata(self) -> None:
        tid = "a1b2c3d4-0000-4000-8000-000000000001"
        layers = {
            name: [
                [{"TilesetId": tid, "X": x % 8, "Y": y % 8} for y in range(64)]
                for x in range(64)
            ]
            for name in ("Ground", "Mask 1", "Mask 2", "Fringe 1", "Fringe 2")
        }
        text = json.dumps(layers, separators=(",", ":"))
        blob = pickle_string(text, compress=True, pure_python=True)
        info = inspect_header(blob)
        self.assertEqual(blob[0], 0xC0)
        self.assertEqual(info.size_of_diff, 4)
        self.assertGreater(info.diff, 65535)
        self.assertEqual(unpickle_string(blob, pure_python=True), text)

    def test_overlapping_rle_matches_and_long_runs(self) -> None:
        # Tests offset == 1 overlapping copy, multi-byte match length (> 270),
        # and multi-byte literal runs (> 300 unique bytes).
        rng = random.Random(42)
        incompressible = rng.randbytes(400)
        raw = b"A" * 1000 + incompressible + b"XYZ" * 400 + b"tail!"
        comp = lz4_block_compress_pure(raw)
        self.assertTrue(comp)
        self.assertEqual(lz4_block_decompress_pure(comp, len(raw)), raw)

        blob = pickle(raw, compress=True, pure_python=True)
        self.assertEqual(unpickle(blob, pure_python=True), raw)

    def test_utf8_multibyte_strings(self) -> None:
        text = json.dumps({"note": "Привет мир — 魔法の森 — café ⚔️"}, ensure_ascii=False)
        blob = pickle_string(text, compress=True, pure_python=True)
        self.assertEqual(unpickle_string(blob, pure_python=True), text)

    def test_corrupted_header_rejected(self) -> None:
        with self.assertRaises(ValueError):
            unpickle(b"\x01abc")  # unsupported version 1
        with self.assertRaises(ValueError):
            unpickle(b"\xC0\x01\x02")  # truncated 4-byte diff


class TestIntersectSchema(unittest.TestCase):
    def test_init_gamedata_db_tables_and_migrations(self) -> None:
        conn = init_gamedata_db(":memory:")
        try:
            tables = {
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
            self.assertEqual(tables, GAME_TABLES | {"__EFMigrationsHistory"})

            migs = conn.execute(
                'SELECT "MigrationId", "ProductVersion" FROM "__EFMigrationsHistory"'
            ).fetchall()
            self.assertEqual(len(migs), 65)
            self.assertEqual([m[0] for m in migs], list(GAME_MIGRATION_IDS))
            self.assertTrue(all(m[1] == EF_PRODUCT_VERSION for m in migs))
        finally:
            conn.close()

    def test_schema_matches_upstream_model_snapshot(self) -> None:
        if not SNAPSHOT_PATH.exists():
            self.skipTest("Upstream Intersect snapshot not present")
        snap = SNAPSHOT_PATH.read_text(encoding="utf-8")
        snap_tables: dict[str, set[str]] = {}
        for ch in snap.split('modelBuilder.Entity("')[1:]:
            owns = list(
                re.finditer(
                    r'b\.OwnsOne\("([^"]+)",\s*"([^"]+)",\s*b1\s*=>\s*\{(.*?)\n                        \}\);',
                    ch,
                    re.S,
                )
            )
            main_part = ch
            for om in owns:
                main_part = main_part.replace(om.group(0), "")
                onav, obody = om.group(2), om.group(3)
                otname = re.search(r'b1\.ToTable\("([^"]+)"\);', obody).group(1)
                pk_prop = re.search(r'b1\.HasKey\("([^"]+)"\);', obody).group(1)
                for pm in re.finditer(
                    r'b1\.Property<([^>]+)>\("([^"]+)"\)(.*?);', obody, re.S
                ):
                    pname, pbody = pm.group(2), pm.group(3)
                    if pname == pk_prop:
                        continue
                    cn = re.search(r'HasColumnName\("([^"]+)"\)', pbody)
                    snap_tables.setdefault(otname, set()).add(
                        cn.group(1) if cn else f"{onav}_{pname}"
                    )
            tm = re.search(r'b\.ToTable\("([^"]+)"\);', main_part)
            if tm:
                tname = tm.group(1)
                for pm in re.finditer(
                    r'b\.Property<([^>]+)>\("([^"]+)"\)(.*?);', main_part, re.S
                ):
                    pname, pbody = pm.group(2), pm.group(3)
                    cn = re.search(r'HasColumnName\("([^"]+)"\)', pbody)
                    snap_tables.setdefault(tname, set()).add(
                        cn.group(1) if cn else pname
                    )

        conn = init_gamedata_db(":memory:")
        try:
            self.assertEqual(set(snap_tables.keys()), GAME_TABLES)
            for table, expected_cols in snap_tables.items():
                actual_cols = {
                    r[1] for r in conn.execute(f'PRAGMA table_info("{table}")')
                }
                self.assertEqual(
                    expected_cols - actual_cols,
                    set(),
                    f"Missing columns in {table}",
                )
        finally:
            conn.close()

    def test_guid_and_time_helpers(self) -> None:
        raw = "a1b2c3d4-e5f6-4708-89ab-cdef01234567"
        self.assertEqual(sql_guid(raw), raw.upper())
        self.assertEqual(json_guid(raw.upper()), raw.lower())
        self.assertEqual(sql_guid(None), "00000000-0000-0000-0000-000000000000")
        t1 = dotnet_time_binary(1_700_000_000.0, offset_ticks=1)
        t2 = dotnet_time_binary(1_700_000_000.0, offset_ticks=2)
        self.assertGreater(t2, t1)
        self.assertGreater(t1, 1 << 62)


if __name__ == "__main__":
    unittest.main()
