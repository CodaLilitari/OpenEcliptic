"""Permanent end-to-end verification & regression suite for OpenEcliptic.

Covers:
1. Direct C# contract verification against upstream `AscensionGameDev/Intersect-Engine`
   (`SqliteGameContextModelSnapshot.cs`, `IntersectTypeSerializationBinder.cs`,
   `ConditionListsSerializer.cs`, `Entity.cs`, `Options.cs`, `ClientConfiguration.cs`).
2. Cross-family end-to-end CLI pipelines (`inspect` -> `convert` -> `verify-db`) across
   Family A (`playerworlds_1.4.2`, `konfuze_classic`, `midgard_classic`),
   Family B (`eclipsestable`, `eight_destinies`), and
   Family C (`eclipseorigins_2.3`, `eclipseorigins_3.0`, `eclipseorigins_4.3.4_release`,
   `crystalshire_updated`, `skywyre_3`), plus non-standard derivative safety
   (`ms4dmba`, `robin.pokemon_origins`, `deloria`).
3. Pixel-for-pixel geometry, tileset slicing, map-tile coordinate round-trip, color-key
   transparency, RMXP 4x4 sprite repacking, icon cropping, and audio format fidelity.
4. CLI UX and error exit-code contracts.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
ARCHIVES_ROOT = REPO_ROOT / "archives"
UPSTREAM_INTERSECT = REPO_ROOT / "upstream" / "intersect"

sys.path.insert(0, str(REPO_ROOT / "src"))

from openecliptic.assets.audio import is_ogg_vorbis, is_pcm_wav
from openecliptic.assets.graphics import load_and_key_image
from openecliptic.detect import detect_engine
from openecliptic.intersect.lz4pickler import inspect_header, unpickle_string
from openecliptic.intersect.schema import (
    EF_PRODUCT_VERSION,
    GAME_MIGRATION_IDS,
    GUID_COLUMNS_BY_TABLE,
    init_gamedata_db,
)
from openecliptic.intersect import (
    VALID_MAP_ATTRIBUTE_TYPES,
    build_client_config,
    build_server_config,
    write_intersect_project,
)
from openecliptic.intersect import events
from openecliptic.ir import (
    AssetManifest,
    EngineFamily,
    EngineProfile,
    EngineVariant,
    LegacyMap,
    LegacyProject,
    LegacySpell,
    LegacyTile,
    LegacyTileAttr,
    LegacyTileLayer,
    SpellKind,
    TileAttrType,
)
from openecliptic.parsers import parse_legacy_project


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT / "src")
    return subprocess.run(
        [sys.executable, "-m", "openecliptic.cli", *args],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


class TestUpstreamIntersectCSharpContract(unittest.TestCase):
    """Zero-trust contract checks directly against upstream Intersect Engine C# sources."""

    @unittest.skipUnless(
        (UPSTREAM_INTERSECT / "Intersect.Server.Core" / "Migrations" / "Sqlite" / "Game").is_dir(),
        "upstream/intersect checkout not present",
    )
    def test_schema_migrations_tables_columns_and_guids_match_csharp_snapshot(self) -> None:
        mig_dir = UPSTREAM_INTERSECT / "Intersect.Server.Core" / "Migrations" / "Sqlite" / "Game"
        snap_text = (mig_dir / "SqliteGameContextModelSnapshot.cs").read_text(encoding="utf-8")

        # 1. Exact migration list and ProductVersion
        upstream_migs = sorted(
            {
                m.group(1)
                for p in mig_dir.glob("*.cs")
                if p.name != "SqliteGameContextModelSnapshot.cs"
                for m in [re.search(r'\[Migration\("([^"]+)"\)\]', p.read_text(encoding="utf-8", errors="ignore"))]
                if m
            }
        )
        self.assertEqual(upstream_migs, list(GAME_MIGRATION_IDS))
        pv_match = re.search(r'HasAnnotation\("ProductVersion",\s*"([^"]+)"\)', snap_text)
        self.assertIsNotNone(pv_match)
        self.assertEqual(pv_match.group(1), EF_PRODUCT_VERSION)

        # 2. Parse all tables, columns, SQLite column types, and Guid columns from snapshot
        snap_tables: dict[str, dict[str, tuple[str, bool, str]]] = {}
        for chunk in snap_text.split('modelBuilder.Entity("')[1:]:
            to_table = re.search(r'b\.ToTable\("([^"]+)"\);', chunk)
            if to_table:
                tname = to_table.group(1)
                cols = snap_tables.setdefault(tname, {})
                for pm in re.finditer(r'b\.Property<([^>]+)>\("([^"]+)"\)(.*?);', chunk, re.S):
                    clr_type, prop_name, body = pm.group(1), pm.group(2), pm.group(3)
                    cm = re.search(r'\.HasColumnName\("([^"]+)"\)', body)
                    tm = re.search(r'\.HasColumnType\("([^"]+)"\)', body)
                    col_name = cm.group(1) if cm else prop_name
                    col_type = tm.group(1) if tm else "?"
                    is_req = ".IsRequired()" in body or (
                        not clr_type.endswith("?") and clr_type not in ("string", "byte[]")
                    )
                    cols[col_name] = (col_type, is_req, clr_type)

            for om in re.finditer(
                r'b\.OwnsOne\("[^"]+",\s*"([^"]+)",\s*b1 =>\s*\{(.*?)\n\s*\}\);',
                chunk,
                re.S,
            ):
                nav, body = om.group(1), om.group(2)
                t_m = re.search(r'b1\.ToTable\("([^"]+)"\);', body)
                if not t_m:
                    continue
                tname = t_m.group(1)
                cols = snap_tables.setdefault(tname, {})
                for pm in re.finditer(r'b1\.Property<([^>]+)>\("([^"]+)"\)(.*?);', body, re.S):
                    clr_type, prop_name, pbody = pm.group(1), pm.group(2), pm.group(3)
                    if prop_name.endswith("DescriptorId") and "HasColumnName" not in pbody:
                        continue
                    cm = re.search(r'\.HasColumnName\("([^"]+)"\)', pbody)
                    tm = re.search(r'\.HasColumnType\("([^"]+)"\)', pbody)
                    col_name = cm.group(1) if cm else f"{nav}_{prop_name}"
                    col_type = tm.group(1) if tm else "?"
                    cols[col_name] = (col_type, False, f"OWNED:{clr_type}")

        conn = init_gamedata_db(":memory:")
        try:
            ddl_tables: dict[str, dict[str, tuple[str, bool]]] = {}
            for (tname,) in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name != '__EFMigrationsHistory'"
            ):
                ddl_tables[tname] = {
                    name: (ctype, bool(notnull))
                    for _, name, ctype, notnull, _, _ in conn.execute(f'PRAGMA table_info("{tname}")')
                }
        finally:
            conn.close()

        self.assertEqual(set(snap_tables), set(ddl_tables))
        for tname in sorted(snap_tables):
            sc = snap_tables[tname]
            dc = ddl_tables[tname]
            # Every snapshot column must exist in DDL with identical SQLite type and nullability
            for col_name, (s_type, s_req, _) in sc.items():
                self.assertIn(col_name, dc, f"Missing column {tname}.{col_name}")
                d_type, d_nn = dc[col_name]
                self.assertEqual(s_type, d_type, f"Type mismatch on {tname}.{col_name}")
                self.assertEqual(s_req, d_nn, f"Nullability mismatch on {tname}.{col_name}")
            # Only allowed migration-retained extra column is Items_EquipmentProperties.Seed (StatRangeMigration)
            extra = set(dc) - set(sc)
            if tname == "Items_EquipmentProperties":
                self.assertTrue(extra <= {"Seed"}, f"Unexpected extra cols on {tname}: {extra}")
            else:
                self.assertEqual(extra, set(), f"Unexpected extra cols on {tname}: {extra}")

            # Every Guid column in snapshot must be audited by GUID_COLUMNS_BY_TABLE
            snap_guids = {c for c, (_, _, clr) in sc.items() if "Guid" in clr}
            self.assertEqual(snap_guids, set(GUID_COLUMNS_BY_TABLE.get(tname, ())), f"GUID list mismatch on {tname}")

    @unittest.skipUnless(
        (UPSTREAM_INTERSECT / "Framework" / "Intersect.Framework.Core").is_dir(),
        "upstream/intersect checkout not present",
    )
    def test_emitted_type_names_resolve_uniquely_for_intersect_binder(self) -> None:
        fw_root = UPSTREAM_INTERSECT / "Framework" / "Intersect.Framework.Core"
        cs_texts = [p.read_text(encoding="utf-8", errors="ignore") for p in fw_root.rglob("*.cs")]

        core = "Intersect.Framework.Core"
        emitted_types = [
            *VALID_MAP_ATTRIBUTE_TYPES,
            *(f"{core}.GameObjects.Events.Commands.{n}, {core}" for n in events.EVENT_COMMAND_NAMES),
            *(
                f"{core}.GameObjects.Conditions.ConditionMetadata.{n}, {core}"
                for n in events.CONDITION_NAMES
                | {"BooleanVariableComparison", "IntegerVariableComparison"}
            ),
            f"{core}.GameObjects.Events.BooleanVariableMod, {core}",
            f"{core}.GameObjects.Events.IntegerVariableMod, {core}",
            f"{core}.GameObjects.Maps.MapList.MapListFolder, {core}",
            f"{core}.GameObjects.Maps.MapList.MapListMap, {core}",
        ]

        for full_type in emitted_types:
            qualified, asm = [part.strip() for part in full_type.split(",", 1)]
            self.assertEqual(asm, "Intersect.Framework.Core")
            ns, cls_name = qualified.rsplit(".", 1)

            # IntersectTypeSerializationBinder matches by short class name and fails if count != 1
            decl_pat = re.compile(rf"\b(?:class|struct|enum|record)\s+{re.escape(cls_name)}\b")
            decl_matches = [txt for txt in cs_texts if decl_pat.search(txt)]
            self.assertEqual(
                len(decl_matches),
                1,
                f"Expected exactly 1 declaration of {cls_name} in Intersect.Framework.Core, found {len(decl_matches)}",
            )
            self.assertRegex(
                decl_matches[0],
                rf"namespace\s+{re.escape(ns)}\s*[;{{]",
                f"Namespace mismatch for {full_type}",
            )

    @unittest.skipUnless(
        (UPSTREAM_INTERSECT / "Framework" / "Intersect.Framework.Core").is_dir(),
        "upstream/intersect checkout not present",
    )
    def test_config_json_keys_match_upstream_options_and_client_configuration(self) -> None:
        cfg_root = UPSTREAM_INTERSECT / "Framework" / "Intersect.Framework.Core" / "Config"
        client_cfg_cs = (
            UPSTREAM_INTERSECT
            / "Framework"
            / "Intersect.Framework.Core"
            / "Configuration"
            / "ClientConfiguration.cs"
        ).read_text(encoding="utf-8")

        def _cs_members(path: Path) -> set[str]:
            txt = path.read_text(encoding="utf-8")
            return set(re.findall(r"public\s+[^\n;={]+?\s+([A-Z][A-Za-z0-9_]*)\s*(?:\{|;|=)", txt))

        options_members = _cs_members(cfg_root / "Options.cs")
        map_members = _cs_members(cfg_root / "MapOptions.cs")
        layer_members = _cs_members(cfg_root / "LayerOptions.cs")
        sprite_members = _cs_members(cfg_root / "SpriteOptions.cs")
        equip_members = _cs_members(cfg_root / "EquipmentOptions.cs")
        paperdoll_members = _cs_members(cfg_root / "PaperdollOptions.cs")
        db_members = _cs_members(cfg_root / "DatabaseOptions.cs")
        client_members = set(
            re.findall(r"public\s+[^\n;={]+?\s+([A-Z][A-Za-z0-9_]*)\s*(?:\{|;|=)", client_cfg_cs)
        )

        proj = LegacyProject(
            profile=EngineProfile(
                family=EngineFamily.FAMILY_A,
                variant=EngineVariant.PLAYERWORLDS_142,
                root_dir=Path("/tmp/fake"),
            ),
            game_name="ContractCheck",
        )
        manifest = AssetManifest(music={"theme.ogg": "theme.ogg"})
        srv = build_server_config(
            proj,
            map_width=32,
            map_height=26,
            equip_slots=["Helmet", "Armor", "Weapon", "Shield", "Boots", "Ring"],
            tool_types=("Axe",),
            layers=(["Ground"], ["Fringe 1"], ["Fringe 2"]),
        )
        cli = build_client_config(manifest)

        self.assertTrue(set(srv) <= options_members, f"Unknown Options keys: {set(srv) - options_members}")
        for db_key in ("GameDatabase", "PlayerDatabase", "LoggingDatabase"):
            self.assertTrue(set(srv[db_key]) <= db_members)
        self.assertTrue(set(srv["Player"]) <= _cs_members(cfg_root / "PlayerOptions.cs"))
        self.assertTrue(set(srv["Combat"]) <= _cs_members(cfg_root / "CombatOptions.cs"))
        self.assertTrue(set(srv["Map"]) <= map_members)
        self.assertTrue(set(srv["Map"]["Layers"]) <= layer_members)
        self.assertTrue(set(srv["Sprites"]) <= sprite_members)
        self.assertTrue(set(srv["Equipment"]) <= equip_members)
        self.assertTrue(set(srv["Equipment"]["Paperdoll"]) <= paperdoll_members)
        for d in ("Up", "Down", "Left", "Right"):
            self.assertIn("Player", srv["Equipment"]["Paperdoll"][d])
            for slot in srv["Equipment"]["Paperdoll"][d]:
                if slot != "Player":
                    self.assertIn(slot, srv["Equipment"]["Slots"])
        self.assertTrue(set(cli) <= client_members, f"Unknown ClientConfiguration keys: {set(cli) - client_members}")

    def test_event_conditionlists_string_and_spell_vitaldiff_signs_and_family_b_anim_layers(self) -> None:
        """Regression guard for ConditionListsSerializer, Entity.cs VitalDiff signs, and Family B anim layers."""
        prof = EngineProfile(
            family=EngineFamily.FAMILY_B,
            variant=EngineVariant.ECLIPSE_STABLE,
            root_dir=Path("/tmp/synth"),
            map_width=12,
            map_height=12,
            tileset_columns=14,
        )
        manifest = AssetManifest(
            tilesets=["tileset_0.png"],
            tileset_parts={0: [("tileset_0.png", 0, 10, 8)]},
            tileset_sheet_cols={0: 14},
        )
        tile = LegacyTile(
            x=2,
            y=3,
            layers={
                "Ground": LegacyTileLayer(tileset=0, tile_x=1, tile_y=0, raw_tile_index=1),
                "M2Anim": LegacyTileLayer(tileset=0, tile_x=2, tile_y=0, raw_tile_index=2),
                "FAnim": LegacyTileLayer(tileset=0, tile_x=3, tile_y=0, raw_tile_index=3),
            },
            attr=LegacyTileAttr(kind=TileAttrType.BANK),
        )
        proj = LegacyProject(
            profile=prof,
            game_name="ContractSynth",
            maps={1: LegacyMap(index=1, name="Plaza", width=12, height=12, tiles=[tile])},
            spells={
                1: LegacySpell(index=1, name="Heal", kind=SpellKind.HEAL_HP, vital_delta=45),
                2: LegacySpell(index=2, name="ManaBoost", kind=SpellKind.HEAL_MP, vital_delta=20),
                3: LegacySpell(index=3, name="Fireball", kind=SpellKind.DAMAGE_HP, vital_delta=60),
                4: LegacySpell(index=4, name="Recall", kind=SpellKind.WARP, warp_map=1, warp_x=2, warp_y=3, warp_dir=4),
            },
        )

        with tempfile.TemporaryDirectory(prefix="oe_e2e_contract_") as td:
            report = write_intersect_project(proj, manifest, td, verify=True)
            self.assertTrue(report.verification_passed, report.errors)
            self.assertEqual(report.errors, [])

            db_path = Path(td) / "Server" / "resources" / "gamedata.db"
            conn = sqlite3.connect(str(db_path))
            conn.row_factory = sqlite3.Row
            try:
                # 1. Event ConditionLists.Lists must be a JSON string ("[]"), NOT a JSON list
                ev_rows = conn.execute('SELECT "Pages" FROM "Events"').fetchall()
                self.assertEqual(len(ev_rows), 1)
                pages = json.loads(ev_rows[0]["Pages"])
                self.assertIsInstance(pages[0]["ConditionLists"]["Lists"], str)
                self.assertEqual(json.loads(pages[0]["ConditionLists"]["Lists"]), [])

                # 2. Heal spells must have negative VitalDiff; damage positive; Warp_Dir 4 preserved
                spells = {
                    r["Name"]: (json.loads(r["VitalDiff"]), r["Combat_Friendly"], r["Warp_Dir"])
                    for r in conn.execute('SELECT "Name", "VitalDiff", "Combat_Friendly", "Warp_Dir" FROM "Spells"')
                }
                self.assertEqual(spells["Heal"], ([-45, 0], 1, 0))
                self.assertEqual(spells["ManaBoost"], ([0, -20], 1, 0))
                self.assertEqual(spells["Fireball"], ([60, 0], 0, 0))
                self.assertEqual(spells["Recall"][2], 4)

                # 3. M2Anim & FAnim routed cleanly without dropping
                map_row = conn.execute('SELECT "TileData" FROM "Maps" LIMIT 1').fetchone()
                td_json = json.loads(unpickle_string(map_row["TileData"]))
                self.assertEqual(td_json["Ground"][2][3]["X"], 1)
                self.assertEqual(td_json["Mask 2"][2][3]["X"], 2)
                self.assertEqual(td_json["Fringe 1"][2][3]["X"], 3)  # FAnim is Fringe's 2nd frame
            finally:
                conn.close()


@unittest.skipUnless(ARCHIVES_ROOT.is_dir(), "local archives/ corpus not present")
class TestCrossFamilyEndToEndAndPixelFidelity(unittest.TestCase):
    """End-to-end CLI conversion + pixel-for-pixel visual/geometry audits across all 3 families."""

    def _convert_and_verify(
        self,
        rel_archive: str,
        out_dir: Path,
        *,
        skip_audio: bool = True,
    ) -> tuple[dict, dict]:
        src = ARCHIVES_ROOT / rel_archive
        self.assertTrue(src.is_dir(), f"Missing fixture {src}")

        ins = _run_cli("inspect", str(src), "--json")
        self.assertEqual(ins.returncode, 0, ins.stderr)
        ins_data = json.loads(ins.stdout)

        rep_json = out_dir / "cli_report.json"
        conv_args = ["convert", str(src), "-o", str(out_dir), "--report-json", str(rep_json)]
        if skip_audio:
            conv_args.append("--skip-audio")
        else:
            conv_args.append("--keep-midi")
        conv = _run_cli(*conv_args)
        self.assertEqual(conv.returncode, 0, conv.stderr)
        report = json.loads(rep_json.read_text(encoding="utf-8"))
        self.assertTrue(report["verification_passed"], report["errors"])
        self.assertEqual(report["errors"], [])

        db_path = out_dir / "Server" / "resources" / "gamedata.db"
        res_dir = out_dir / "Client" / "resources"
        ver = _run_cli("verify-db", str(db_path), "--resources", str(res_dir), "--json")
        self.assertEqual(ver.returncode, 0, ver.stderr)
        ver_data = json.loads(ver.stdout)
        self.assertTrue(ver_data["passed"], ver_data["errors"])
        return ins_data, report

    def _assert_tile_roundtrip_pixels(
        self,
        rel_archive: str,
        out_dir: Path,
        legacy_tileset_path: Path,
        sheet_idx: int,
        *,
        stride: int | None = None,
        min_matches: int = 15,
    ) -> None:
        src_dir = ARCHIVES_ROOT / rel_archive
        prof = detect_engine(src_dir)
        proj = parse_legacy_project(src_dir, profile=prof)
        src_rgba = load_and_key_image(legacy_tileset_path, transparency_mode=prof.transparency_mode)

        db_path = out_dir / "Server" / "resources" / "gamedata.db"
        ts_dir = out_dir / "Client" / "resources" / "tilesets"
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        try:
            ts_by_id = {
                r["Id"].lower(): r["Name"]
                for r in conn.execute('SELECT "Id", "Name" FROM "Tilesets"')
            }
            # Verify every tileset PNG is RGBA, <=2048px, and tile_height-aligned
            for p in ts_dir.glob("*.png"):
                with Image.open(p) as im:
                    self.assertEqual(im.mode, "RGBA", f"{p.name} not RGBA")
                    self.assertLessEqual(im.height, 2048, f"{p.name} height > 2048")
                    self.assertEqual(im.height % 32, 0, f"{p.name} height not 32px-aligned")

            matched = 0
            for mid, lmap in sorted(proj.maps.items()):
                row = conn.execute(
                    'SELECT "TileData" FROM "Maps" WHERE "Name" = ? LIMIT 1',
                    (lmap.name or f"Map {mid}",),
                ).fetchone()
                if row is None:
                    continue
                inspect_header(row["TileData"])
                td = json.loads(unpickle_string(row["TileData"]))
                for t in lmap.tiles:
                    tl = t.layers.get("Ground")
                    if tl is None or tl.tileset != sheet_idx:
                        continue
                    if prof.zero_tile_transparent and tl.tile_x == 0 and tl.tile_y == 0 and tl.autotile == 0:
                        continue
                    cell = td["Ground"][t.x][t.y]
                    self.assertTrue(cell and cell.get("TilesetId"), f"Missing Ground cell at ({t.x},{t.y})")
                    fname = ts_by_id[cell["TilesetId"].lower()]
                    with Image.open(ts_dir / fname) as out_im:
                        out_crop = out_im.convert("RGBA").crop(
                            (cell["X"] * 32, cell["Y"] * 32, (cell["X"] + 1) * 32, (cell["Y"] + 1) * 32)
                        )
                    if stride is not None and tl.raw_tile_index is not None:
                        ltx, lty = tl.raw_tile_index % stride, tl.raw_tile_index // stride
                    else:
                        ltx, lty = tl.tile_x, tl.tile_y
                    src_crop = src_rgba.crop((ltx * 32, lty * 32, (ltx + 1) * 32, (lty + 1) * 32))
                    self.assertEqual(
                        out_crop.tobytes(),
                        src_crop.tobytes(),
                        f"Pixel mismatch at map {mid} ({t.x},{t.y}) -> {fname}({cell['X']},{cell['Y']})",
                    )
                    matched += 1
                    if matched >= min_matches:
                        return
            self.assertGreaterEqual(matched, min_matches, f"Only matched {matched} tiles on {rel_archive}")
        finally:
            conn.close()

    def test_family_a_playerworlds_and_konfuze_pixel_and_colorkey_fidelity(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oe_e2e_fama_") as td:
            # 1. PlayerWorlds 1.4.2 (with audio!)
            pw_out = Path(td) / "pw"
            ins, rep = self._convert_and_verify("engines/playerworlds_1.4.2", pw_out, skip_audio=False)
            self.assertEqual(ins["variant"], "playerworlds_1.4.2")
            self.assertTrue(ins["compiled_only"])
            self.assertEqual(rep["counts"]["maps"], 1)
            self.assertEqual(rep["counts"]["events"], 3)
            self._assert_tile_roundtrip_pixels(
                "engines/playerworlds_1.4.2",
                pw_out,
                ARCHIVES_ROOT / "engines/playerworlds_1.4.2/playerworlds_1.4.2/client/GFX/Tiles.bmp",
                sheet_idx=0,
                stride=7,
            )
            # Pixel-exact 12-frame -> 4x4 RMXP verification
            pw_src = load_and_key_image(
                ARCHIVES_ROOT / "engines/playerworlds_1.4.2/playerworlds_1.4.2/client/GFX/Sprites.bmp",
                transparency_mode="black",
            )
            with Image.open(pw_out / "Client/resources/entities/1.png") as pw_ent:
                self.assertEqual(pw_ent.mode, "RGBA")
                self.assertEqual(pw_ent.size, (128, 128))
                self.assertEqual(pw_ent.getchannel("A").getextrema(), (0, 255))
                for out_r, leg_d in enumerate((1, 2, 3, 0)):
                    for out_c, foff in enumerate((0, 1, 0, 2)):
                        sc = pw_src.crop(((leg_d * 3 + foff) * 32, 32, (leg_d * 3 + foff + 1) * 32, 64))
                        oc = pw_ent.crop((out_c * 32, out_r * 32, (out_c + 1) * 32, (out_r + 1) * 32))
                        self.assertEqual(sc.tobytes(), oc.tobytes())
            # Audio checks: WAV valid PCM, MIDIs preserved cleanly
            wavs = list((pw_out / "Client/resources/sounds").glob("*.wav"))
            self.assertGreater(len(wavs), 0)
            self.assertTrue(all(is_pcm_wav(w) for w in wavs[:10]))
            self.assertGreater(len(list((pw_out / "Client/resources/music_midi_unconverted").glob("*.mid"))), 0)

            # 2. Konfuze Classic: #26EF0B top-left color-key must produce transparent corners!
            kf_out = Path(td) / "konfuze"
            kf_ins, _ = self._convert_and_verify("engines/konfuze_classic", kf_out, skip_audio=True)
            self.assertEqual(kf_ins["variant"], "konfuze_classic")
            self.assertEqual(kf_ins["transparency_mode"], "auto_top_left")
            for sp_file in sorted((kf_out / "Client/resources/entities").glob("*.png"))[:15]:
                with Image.open(sp_file) as im:
                    self.assertEqual(im.mode, "RGBA")
                    self.assertEqual(
                        im.getchannel("A").getextrema(),
                        (0, 255),
                        f"Konfuze sprite {sp_file.name} failed #26EF0B color-key",
                    )

    def test_family_b_eclipsestable_and_eight_destinies_fidelity(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oe_e2e_famb_") as td:
            # 1. Eclipse Stable: TilesInSheets=14 stride on 8-col BMP + mp3->ogg + wav
            es_out = Path(td) / "es"
            ins, rep = self._convert_and_verify("engines/eclipsestable", es_out, skip_audio=False)
            self.assertEqual(ins["variant"], "eclipse_stable")
            self.assertEqual(rep["counts"]["maps"], 1)
            self._assert_tile_roundtrip_pixels(
                "engines/eclipsestable",
                es_out,
                ARCHIVES_ROOT / "engines/eclipsestable/eclipsestable/Client/GFX/Tiles0.bmp",
                sheet_idx=0,
                stride=14,
            )
            oggs = list((es_out / "Client/resources/music").glob("*.ogg"))
            self.assertGreater(len(oggs), 0)
            self.assertTrue(all(is_ogg_vorbis(o) for o in oggs))

            # 2. Eight Destinies: 60 maps, healing spells with a negative VitalDiff, and as events
            #    40 shops, 19 signs, 9 banks, 11 doors, a door switch, a notice, a talking shopkeeper,
            #    2 scripted tiles, 1 scripted spell and the maps' boot points
            ed_out = Path(td) / "ed"
            ed_ins, ed_rep = self._convert_and_verify("games/eight_destinies", ed_out, skip_audio=True)
            self.assertEqual(ed_ins["variant"], "eight_destinies")
            self.assertEqual(ed_rep["counts"]["maps"], 60)
            self.assertEqual(ed_rep["counts"]["items"], 193)
            self.assertEqual(ed_rep["counts"]["events"], 86)
            conn = sqlite3.connect(str(ed_out / "Server/resources/gamedata.db"))
            try:
                for (vd_json,) in conn.execute(
                    'SELECT "VitalDiff" FROM "Spells" WHERE "Combat_Friendly" = 1'
                ):
                    vd = json.loads(vd_json)
                    self.assertTrue(all(v <= 0 for v in vd), f"Friendly heal spell had positive VitalDiff: {vd}")
            finally:
                conn.close()

    def test_family_c_eo23_eo30_eo434_csu_and_skywyre_pixel_fidelity(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oe_e2e_famc_") as td:
            # 1. EO 2.3 (DX7 BMP color-key + paperdolls + 64x32->32x32 items + animations)
            eo23_out = Path(td) / "eo23"
            _, rep23 = self._convert_and_verify("engines/eclipseorigins_2.3", eo23_out, skip_audio=True)
            self.assertEqual(rep23["counts"]["maps"], 4)
            self._assert_tile_roundtrip_pixels(
                "engines/eclipseorigins_2.3",
                eo23_out,
                ARCHIVES_ROOT / "engines/eclipseorigins_2.3/eclipseorigins_2.3/client/data files/graphics/tilesets/1.bmp",
                sheet_idx=1,
            )
            self.assertGreater(len(list((eo23_out / "Client/resources/paperdolls").glob("*.png"))), 0)
            for item_png in (eo23_out / "Client/resources/items").glob("*.png"):
                with Image.open(item_png) as im:
                    self.assertEqual(im.size, (32, 32))

            # 2. EO 4.3.4 release: regression for (0,0) grass tiles (500/500 recovered on map1.dat!)
            eo434_out = Path(td) / "eo434"
            ins434, rep434 = self._convert_and_verify("community/eclipseorigins_4.3.4_release", eo434_out, skip_audio=True)
            self.assertEqual(ins434["variant"], "eclipse_origins_4.3.4")
            self.assertEqual(rep434["counts"]["maps"], 301)
            ts1_434 = next(
                p
                for p in (ARCHIVES_ROOT / "community/eclipseorigins_4.3.4_release").rglob("*")
                if p.is_file() and p.name.lower() == "1.png" and "tileset" in str(p.parent).lower()
            )
            self._assert_tile_roundtrip_pixels(
                "community/eclipseorigins_4.3.4_release",
                eo434_out,
                ts1_434,
                sheet_idx=1,
                min_matches=25,
            )

            # 3. Crystalshire Updated: split map.ini + 87B/tile .dat + (0,0) water tiles
            csu_out = Path(td) / "csu"
            self._convert_and_verify("community/crystalshire_updated", csu_out, skip_audio=True)
            csu_ts1 = next((ARCHIVES_ROOT / "community/crystalshire_updated").rglob("tilesets/1.png"))
            self._assert_tile_roundtrip_pixels(
                "community/crystalshire_updated",
                csu_out,
                csu_ts1,
                sheet_idx=1,
                min_matches=25,
            )

            # 4. Skywyre 3: 3x4 (96x128) -> 4x4 (128x128) RMXP expansion byte-identical
            sw_out = Path(td) / "skywyre"
            self._convert_and_verify("games/skywyre_3", sw_out, skip_audio=True)
            sw_src = Image.open(next((ARCHIVES_ROOT / "games/skywyre_3").rglob("characters/1.png"))).convert("RGBA")
            with Image.open(sw_out / "Client/resources/entities/1.png") as sw_ent:
                self.assertEqual(sw_ent.size, (128, 128))
                fw, fh = sw_src.width // 3, sw_src.height // 4
                for r in range(4):
                    for oc_i, sc_i in enumerate((1, 0, 1, 2)):
                        self.assertEqual(
                            sw_src.crop((sc_i * fw, r * fh, (sc_i + 1) * fw, (r + 1) * fh)).tobytes(),
                            sw_ent.crop((oc_i * fw, r * fh, (oc_i + 1) * fw, (r + 1) * fh)).tobytes(),
                        )

    def test_non_standard_derivatives_never_emit_corrupt_1x1_maps_or_crash(self) -> None:
        with tempfile.TemporaryDirectory(prefix="oe_e2e_deriv_") as td:
            for rel in ("engines/ms4dmba", "games/robin.pokemon_origins", "games/deloria"):
                out_dir = Path(td) / Path(rel).name
                ins, rep = self._convert_and_verify(rel, out_dir, skip_audio=True)
                self.assertEqual(ins["family"], "unknown", f"{rel} should not be misclassified")
                self.assertLess(len(rep["warnings"]), 10, f"{rel} emitted excessive warning spam")
                self.assertFalse(
                    any("1x1" in w for w in rep["warnings"]),
                    f"{rel} emitted bogus 1x1 map warning: {rep['warnings']}",
                )


class TestCliUxAndErrorExitCodes(unittest.TestCase):
    """Verify CLI subcommands, clean error reporting, and exit codes."""

    def test_help_and_error_exit_codes(self) -> None:
        self.assertEqual(_run_cli("--help").returncode, 0)
        for sub in ("inspect", "probe-exe", "convert", "verify-db"):
            self.assertEqual(_run_cli(sub, "--help").returncode, 0)

        # Nonexistent inputs -> exit 2 (verify-db -> exit 1)
        p_ins = _run_cli("inspect", "/nonexistent/legacy/path")
        self.assertEqual(p_ins.returncode, 2)
        self.assertNotIn("Traceback", p_ins.stderr)

        p_probe = _run_cli("probe-exe", "/nonexistent/target.exe")
        self.assertEqual(p_probe.returncode, 2)
        self.assertNotIn("Traceback", p_probe.stderr)

        p_conv = _run_cli("convert", "/nonexistent/legacy/path", "-o", "/tmp/oe_nonexistent")
        self.assertEqual(p_conv.returncode, 2)
        self.assertNotIn("Traceback", p_conv.stderr)

        p_ver = _run_cli("verify-db", "/nonexistent/gamedata.db")
        self.assertEqual(p_ver.returncode, 1)
        self.assertNotIn("Traceback", p_ver.stderr)

    @unittest.skipUnless(
        (ARCHIVES_ROOT / "engines" / "playerworlds_1.4.2").is_dir(),
        "local archives/ corpus not present",
    )
    def test_invalid_family_and_color_key_return_exit_2_without_traceback(self) -> None:
        pw = str(ARCHIVES_ROOT / "engines" / "playerworlds_1.4.2")
        p_fam = _run_cli("inspect", pw, "--family", "not_a_real_family")
        self.assertEqual(p_fam.returncode, 2)
        self.assertIn("Error:", p_fam.stderr)
        self.assertNotIn("Traceback", p_fam.stderr)

        with tempfile.TemporaryDirectory(prefix="oe_cli_ck_") as td:
            p_ck = _run_cli("convert", pw, "-o", td, "--color-key", "notacolor")
            self.assertEqual(p_ck.returncode, 2)
            self.assertIn("Error:", p_ck.stderr)
            self.assertNotIn("Traceback", p_ck.stderr)


if __name__ == "__main__":
    unittest.main()
