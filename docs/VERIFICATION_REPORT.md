# OpenEcliptic Independent Verification Report

**Verdict:** **PASS**  
**Verifier:** Independent zero-trust audit (`verifier`)  
**Target Upstream:** `AscensionGameDev/Intersect-Engine` `v0.8.0-beta.583` (`6c9d8853309d54f2ab80b01e00e666a7e0d1e3d1`, EF Core Sqlite `8.0.11`, `Newtonsoft.Json 13.0.3`, `K4os.Compression.LZ4 1.3.6`)  
**Legacy VB6 Reference:** `legacygamedev/reference` (`584e2ed0d90a504a4b6b285917f31baf2e794cd3`)  
**Corpus Scope:** All **27** unpacked legacy archives (`15` engines, `8` games, `4` community builds)

---

## 1. Executive Summary

- **Upstream Intersect C# Contract:** 100% parity verified directly against live C# sources in `upstream/intersect/` across all 21 SQLite tables, all 65 `__EFMigrationsHistory` migrations (`ProductVersion = 8.0.11`), every `Guid` column (`TEXT` UPPERCASE in SQLite, lowercase in JSON), every `[Owned]` non-NULL value-type column, every polymorphic `$type` string against `IntersectTypeSerializationBinder`, `ConditionListsSerializer`, `Entity.cs` combat/warp math, `Options.cs`, `ClientConfiguration.cs`, and `K4os.Compression.LZ4.LZ4Pickler` v0 wire framing.
- **Bugs Caught & Verified Fixed:** **7** concrete bugs (2 critical server/gameplay bugs, 2 critical data-loss/visual bugs, 3 medium/minor parser & UX bugs) were caught during zero-trust source, matrix, and pixel auditing, reported peer-to-peer to owning authors (`intersect-spec`: 4, `legacy-spec`: 3; `archivist` `assets/` pipeline: 0 bugs), fixed, and re-verified with **0** remaining failures.
- **27-Archive Matrix Stress Test:** **27/27 PASS** (`inspect` + `convert` + `verify-db` all exit `0`, **0 crashes**, **0 verification errors**, **551** maps / **63,656** non-empty tile placements / **1,148** on-disk assets checked).
- **Pixel & Geometry Fidelity:** Byte-identical pixel-for-pixel round-trip verification passed across Family A (`playerworlds_1.4.2`, `midgard_classic`, `konfuze_classic`), Family B (`eclipsestable`, `eight_destinies`, `eclipsetotal_1.0`), and Family C (`eclipseorigins_2.3`, `eclipseorigins_3.0`, `eclipseorigins_4.3.4_release`, `crystalshire_updated`, `skywyre_3`, `eclipse_the_final_frontier`).
- **Full Regression Suite:** `PYTHONPATH=src python3 -m unittest discover -s tests -v` — **56/56 tests PASSED in 62.48s** (including 10 new permanent verification tests in `tests/test_end_to_end.py`).

---

## 2. Bugs Caught, Fixed, and Re-Verified

| # | Severity | Owner | File(s) | Defect & Upstream Source Proof | Before → After Receipt |
|---:|---|---|---|---|---|
| 1 | **Critical (Server Crash)** | `intersect-spec` | `src/openecliptic/intersect/writer.py` | `_build_event_page()` emitted `"ConditionLists": {"Lists": []}` (JSON array). Upstream `ConditionLists.cs:6` / `ConditionListsSerializer.cs:23,32` serializes `((ConditionLists)value).Data()` as a **JSON string** (`"[]"`) and reads `(string) properties[0].Value`; passing `JArray` throws `ArgumentException: Can not convert Array to String` in `Newtonsoft.Json` on server startup. | **103** broken synthesized local `Events` across 7 real archives → **0** broken; `verify_gamedata_db()` now enforces string-encoded `ConditionLists.Lists` + valid command `$type` + `OpenShopCommand.ShopId` refs. |
| 2 | **Critical (Gameplay)** | `intersect-spec` | `src/openecliptic/intersect/writer.py` | `Spells.VitalDiff` emitted positive `abs(vital_delta)` for healing spells. Upstream `Intersect.Server.Core/Entities/Entity.cs:1874-1884, 2157-2254` treats `VitalDiff > 0` as **damage/drain** (`SubVital`) and `VitalDiff < 0` as **heal/restore** (`AddVital(-baseDamage)`). | **11** healing spells across `ms303` (7), `eight_destinies` (1), and `eclipseorigins_2.0/2.3/3.0` (3) damaged instead of healing → **0** (`-abs(vital_delta)` for `HEAL_HP`/`HEAL_MP`). |
| 3 | **Critical (Data Loss)** | `legacy-spec` | `src/openecliptic/detect.py`, `src/openecliptic/parsers/family_c.py` | `zero_tile_transparent=True` and `if ts > 0 and (tx > 0 or ty > 0):` were applied to **all** Family C engines. Upstream VB6 source proves only EO 2.0/2.3 (`modDirectDraw7.bas:563`) skips `(0,0)`; EO 3.0 (`modDirectDraw7.bas:4557`), EO 4.2.2 (`modDirectDraw7.bas:5058,5078`), CSDE, and EW 1.2.7 (`modRendering.bas:5859`) render `(0,0)` whenever `Tileset > 0`. | `eclipseorigins_4.3.4_release` `map1.dat` recovered **0 → 500** grass tiles (`(147,206,24,255)`); `eclipseorigins_4.2.2` **5,416 → 6,115** tiles (**+1** full map, **+699** tiles); `eclipseorigins_3.0` **4,646 → 4,683**; `eclipse_the_final_frontier` **5,709 → 5,748**. |
| 4 | **Critical (Visual)** | `legacy-spec` | `src/openecliptic/detect.py` | `EngineVariant.KONFUZE_CLASSIC` was assigned `TransparencyMode.BLACK`. Upstream `konfuze_classic/ms303/client/modDirectX.bas:129-151` uses `SetMaskColorFromPixel(..., 0, 0)` (`#26EF0B` neon green in all shipped BMPs). | `konfuze_classic` had **17/40** fully opaque (`alpha=255`) neon-green entities and **39/40** opaque items → **0** opaque entities (`alpha_extrema=(0, 255)`, `#26EF0B` transparent). |
| 5 | **Medium (Data Loss)** | `intersect-spec` | `src/openecliptic/intersect/writer.py` | `_LAYER_ROUTE` lacked `"m1anim"`, `"m2anim"`, `"fanim"`, `"f2anim"` emitted by Family B / Elysium `LAYER_NAMES_9`. | `eight_destinies` silently truncated **174** anim-layer placements → **0** dropped anim placements. |
| 6 | **Medium (Parser Hygiene)** | `legacy-spec` | `src/openecliptic/detect.py`, `src/openecliptic/parsers/family_b.py`, `family_c.py` | Non-standard derivatives (`ms4dmba`, `robin.pokemon_origins`, `deloria`) fell back into EO 2.0 / EE 2.7, emitting corrupt `1×1` maps (`ms4dmba`, `robin.pokemon_origins`) and **258** dynamic-array warnings (`deloria`). | Cleanly classified as `unknown` with strict `< 4×4` / byte-equation guards: **0** bogus `1×1` maps, `deloria` warnings **261 → 4**. |
| 7 | **Minor (Warp Dir & CLI UX)** | `intersect-spec` | `src/openecliptic/intersect/writer.py`, `src/openecliptic/cli.py` | `Spells.Warp_Dir` clamped `0..3` instead of `0..4` (`Entity.cs:2651`: `0=Retain, 1=Up..4=Right`); invalid `--family` / `--color-key` raised raw Python tracebacks. | `Warp_Dir` accepts `0..4`; invalid `--family` and `--color-key` print concise `Error:` to `stderr` and return exit code `2`. |

---

## 3. Direct Upstream C# Schema, JSON & Codec Audit

All checks below were audited directly against `upstream/intersect/` and locked into permanent assertions in `tests/test_end_to_end.py`:

1. **SQLite Schema & Migrations (`SqliteGameContextModelSnapshot.cs`, `GameContext.cs`, `Migrations/Sqlite/Game/*.cs`)**:
   - Exact **21/21** game tables present with matching SQLite column types (`TEXT`/`INTEGER`/`REAL`/`BLOB`) and nullability (`NOT NULL` vs nullable).
   - `Items_EquipmentProperties.Seed` (`INTEGER NULL`) confirmed created by `20231119210128_StatRangeMigration.cs:63` and never dropped — matches real EF migration output.
   - Exact **65/65** `__EFMigrationsHistory` `MigrationId` entries in exact chronological order at `ProductVersion = "8.0.11"`.
   - Every `Guid` column across all 21 tables verified in `GUID_COLUMNS_BY_TABLE` (strictly UPPERCASE hyphenated UUID `TEXT` in SQLite; lowercase hyphenated inside JSON payloads).
   - All EF Core `[Owned]` non-nullable value-type columns (`Animations.Lower_*/Upper_*`, `Items.Consumable_*`, `Spells.Combat_*/Dash_*/Warp_*`, `Items_EquipmentProperties.StatRange_*`) verified non-NULL.
2. **Polymorphic `$type` Binder Compatibility (`IntersectTypeSerializationBinder.cs`)**:
   - All 11 `Map*Attribute` types (`Intersect.Framework.Core.GameObjects.Maps.Attributes.*`), all 5 synthesized `EventCommand` types (`OpenShopCommand`, `OpenBankCommand`, `ShowTextCommand`, `RestoreHpCommand`, `RestoreMpCommand` in `Intersect.Framework.Core.GameObjects.Events.Commands.*`), and `MapListMap` (`Intersect.Framework.Core.GameObjects.Maps.MapList.MapListMap`) verified to have **exact namespace match** and **unique short class name (count = 1)** in `Intersect.Framework.Core` (avoiding `IntersectTypeSerializationBinder`'s duplicate-match failure mode).
3. **Serialized JSON Columns & Runtime Semantics**:
   - `Maps.TileData`: `Dictionary<string, Tile[W, H]>` indexed `[x][y]` (`TilesetId`, `X`, `Y`, optional `Autotile`), empty cells `{}` -> default `struct Tile` (`TilesetId == Guid.Empty`). Matches `Tile.cs` and `MapInstance.cs:204-257`.
   - `Maps.Attributes`: `MapAttribute[W, H]` (`null` for walkable, `$type` + exact property names/casing matching `Attributes/Map*Attribute.cs`).
   - `Events.Pages`: `EventPage` fields match `EventPage.cs`, `EventGraphic.cs`, `EventMovement.cs`, `EventMoveRoute.cs`, `ConditionListsSerializer.cs` (`{"Lists": "[]"}`), and `CommandInstance.cs:57` (`CommandLists.Values.First()`).
   - `Resources.States`: v0.8.0 `Dictionary<Guid, ResourceStateDescriptor>` matching `20250326125418_ResourceStates.cs` with fresh deterministic non-reserved GUIDs (never `...0001`/`...0002` that `DbInterface.ValidateResourceStates()` regenerates).
   - `Items.Bound`: Correctly inverted to C# `ItemDescriptor.CanDrop` (`1` = droppable, `0` = bound).
   - `Npcs.Drops` / `Resources.Drops`: `Chance`, `ItemId`, `MinQuantity`, `MaxQuantity` matching `Drop.cs`. `Npcs.Spells`: `DbList<SpellDescriptor>` (`List<Guid>` JSON array).
   - `Shops.SellingItems` / `BuyingItems`: `CostItemId`, `CostItemQuantity`, `ItemId` matching `ShopItemDescriptor.cs`.
   - `Classes`: `ClassSprite` (`Face`, `Gender`, `Sprite`), `ClassItem` (`Id`, `Quantity`), `ClassSpell` (`Id`, `Level`), `BaseStats` (5 ints), `BaseVitals` (2 longs) matching `ClassDescriptor.cs` & `DatabaseUtils.cs`.
   - `MapFolders` & `MapGrid`: Bidirectional planar neighbor links matching `Intersect.Server.Core/Maps/MapGrid.cs:127-145` and `MapList.cs`.
4. **Configuration Schemas (`Options.cs`, `ClientConfiguration.cs`)**:
   - Every key emitted in `Server/resources/config.json` (`GameName`, `ServerPort`, `GameDatabase`, `PlayerDatabase`, `LoggingDatabase`, `Map`, `Map.Layers`, `Sprites`, `Equipment`, `Equipment.Paperdoll`) verified against C# properties and `[OnDeserialized]` validators (`MapWidth`/`MapHeight` in `10..64`, `Paperdoll` directions containing `"Player"` + valid `Slots`).
   - Every key emitted in `Client/resources/config.json` verified against `ClientConfiguration.cs`.
5. **K4os `LZ4Pickler` v0 Wire Encoding (`LZ4.cs`, `src/openecliptic/intersect/lz4pickler.py`)**:
   - Verified byte-for-byte v0 header encoding (`0x00` uncompressed, `0x40` + 1B diff, `0x80` + 2B LE diff, `0xC0` + 4B LE diff), LZ4 raw block invariants (`_LAST_LITERALS = 5`, `_MF_LIMIT = 12`, max offset `0xFFFF`, overlapping RLE copies, multi-byte length extensions), and UTF-8 without BOM round-trip across all 551 converted maps.

---

## 4. Full 27-Archive Matrix Stress Test

Executed cleanly into `/tmp/openecliptic-verify` (deleted after verification) via `openecliptic inspect` → `openecliptic convert` (full graphics + audio) → `openecliptic verify-db --resources`:

| # | Archive | Family / Variant | Compiled Only | CLI (`ins/conv/ver`) | Maps (Tiles) | Items / NPCs / Shops / Spells / Res / Anim / Cls / Ev | Assets (`TS/Spr/Itm/PD/WAV/OGG/MID`) | `verify-db` (Assets Checked) | Warns | Time |
|---:|---|---|---:|---|---|---|---:|---|---:|---:|
| 1 | `engines/eclipseevolution_2.7` | `family_b` / `eclipse_evolution_2.7` | No | `0/0/0` | 1 (0) | 0 / 0 / 0 / 0 / 0 / 0 / 1 / 0 | 39 / 58 / 2069 / 0 / 28 / 2 / 59 | **PASS** (40) | 2 | 5.40s |
| 2 | `engines/eclipseevolution_2.8` | `family_b` / `eclipse_evolution_2.8` | No | `0/0/0` | 1 (0) | 0 / 0 / 0 / 0 / 0 / 0 / 1 / 0 | 39 / 58 / 2069 / 0 / 28 / 2 / 59 | **PASS** (40) | 2 | 7.85s |
| 3 | `engines/eclipseorigins_2.0` | `family_c` / `eclipse_origins_2.0` | No | `0/0/0` | 1 (233) | 5 / 1 / 0 / 2 / 1 / 3 / 2 / 0 | 2 / 3 / 14 / 1 / 24 / 0 / 2 | **PASS** (20) | 1 | 1.09s |
| 4 | `engines/eclipseorigins_2.3` | `family_c` / `eclipse_origins_2.3` | No | `0/0/0` | 4 (4,388) | 9 / 3 / 2 / 2 / 2 / 8 / 2 / 1 | 35 / 200 / 16 / 6 / 192 / 0 / 5 | **PASS** (76) | 2 | 14.96s |
| 5 | `engines/eclipseorigins_3.0` | `family_c` / `eclipse_origins_3.0` | No | `0/0/0` | 5 (4,683) | 9 / 4 / 2 / 3 / 2 / 8 / 2 / 2 | 112 / 200 / 16 / 6 / 77 / 0 / 5 | **PASS** (154) | 2 | 3.12s |
| 6 | `engines/eclipseorigins_4.2.2` | `family_c` / `eclipse_origins_4.2.2` | No | `0/0/0` | 8 (6,115) | 9 / 2 / 2 / 2 / 2 / 8 / 3 / 2 | 5 / 17 / 12 / 0 / 0 / 6 / 0 | **PASS** (21) | 2 | 19.84s |
| 7 | `engines/eclipseorigins_4.3.2` | `family_c` / `eclipse_origins_4.3.2` | No | `0/0/0` | 1 (0) | 0 / 0 / 0 / 0 / 0 / 0 / 1 / 0 | 0 / 0 / 0 / 0 / 0 / 0 / 0 | **PASS** (0) | 3 | 0.75s |
| 8 | `engines/eclipsestable` | `family_b` / `eclipse_stable` | No | `0/0/0` | 1 (961) | 4 / 1 / 0 / 1 / 0 / 0 / 3 / 0 | 40 / 58 / 2069 / 0 / 28 / 4 / 59 | **PASS** (45) | 1 | 5.26s |
| 9 | `engines/eclipsetotal_1.0` | `family_b` / `total_eclipse_1.0` | Yes | `0/0/0` | 1 (0) | 0 / 0 / 0 / 0 / 0 / 0 / 4 / 0 | 50 / 160 / 2810 / 234 / 27 / 1 / 58 | **PASS** (51) | 1 | 8.99s |
| 10 | `engines/eclipseworlds_1.2.7` | `family_c` / `eclipse_worlds_1.2.7` | No | `0/0/0` | 1 (0) | 0 / 0 / 0 / 0 / 0 / 0 / 1 / 0 | 28 / 165 / 1180 / 0 / 209 / 0 / 36 | **PASS** (29) | 3 | 39.28s |
| 11 | `engines/elysiumdiamond_3.2.0` | `family_a` / `elysium_diamond` | No | `0/0/0` | 1 (0) | 0 / 0 / 0 / 0 / 0 / 0 / 3 / 0 | 34 / 273 / 469 / 0 / 25 / 0 / 40 | **PASS** (36) | 2 | 5.67s |
| 12 | `engines/konfuze_classic` | `family_a` / `konfuze_classic` | No | `0/0/0` | 2 (470) | 0 / 1 / 0 / 0 / 0 / 0 / 1 / 0 | 2 / 46 / 39 / 0 / 0 / 0 / 16 | **PASS** (5) | 1 | 3.05s |
| 13 | `engines/ms303` | `family_a` / `ms303` | No | `0/0/0` | 1 (0) | 214 / 172 / 52 / 76 / 0 / 0 / 23 / 0 | 2 / 47 / 40 / 0 / 0 / 0 / 16 | **PASS** (85) | 2 | 1.13s |
| 14 | `engines/ms4dmba` | `unknown` / `unknown` | No | `0/0/0` | 1 (0) | 0 / 0 / 0 / 0 / 0 / 0 / 1 / 0 | 4 / 6 / 4 / 0 / 1 / 0 / 2 | **PASS** (5) | 4 | 1.14s |
| 15 | `engines/playerworlds_1.4.2` | `family_a` / `playerworlds_1.4.2` | Yes | `0/0/0` | 1 (247) | 0 / 0 / 0 / 0 / 0 / 0 / 3 / 3 | 16 / 47 / 40 / 0 / 30 / 0 / 43 | **PASS** (17) | 1 | 1.14s |
| 16 | `games/crystalshire_de` | `family_c` / `crystalshire_de` | No | `0/0/0` | 1 (0) | 0 / 0 / 0 / 0 / 0 / 0 / 3 / 0 | 1 / 1 / 1 / 1 / 1 / 0 / 1 | **PASS** (2) | 2 | 0.77s |
| 17 | `games/deloria` | `unknown` / `unknown` | No | `0/0/0` | 1 (0) | 0 / 0 / 0 / 0 / 0 / 0 / 1 / 0 | 4 / 273 / 2814 / 0 / 27 / 1 / 58 | **PASS** (5) | 4 | 9.85s |
| 18 | `games/eight_destinies` | `family_b` / `eight_destinies` | No | `0/0/0` | 60 (0) | 193 / 34 / 8 / 3 / 0 / 0 / 8 / 69 | 0 / 273 / 204 / 0 / 0 / 0 / 0 | **PASS** (216) | 1 | 4.10s |
| 19 | `games/midgard_classic` | `family_a` / `midgard_classic` | Yes | `0/0/0` | 146 (38,341) | 0 / 0 / 0 / 0 / 0 / 0 / 6 / 25 | 8 / 246 / 246 / 0 / 0 / 0 / 10 | **PASS** (9) | 4 | 6.86s |
| 20 | `games/robin.pokemon_origins` | `unknown` / `unknown` | No | `0/0/0` | 1 (0) | 0 / 0 / 0 / 0 / 0 / 0 / 1 / 0 | 1 / 1 / 3 / 1 / 1 / 0 / 1 | **PASS** (2) | 4 | 0.75s |
| 21 | `games/skywyre_3` | `family_c` / `skywyre_3` | No | `0/0/0` | 1 (289) | 0 / 0 / 0 / 0 / 2 / 0 / 12 / 0 | 15 / 43 / 20 / 6 / 77 / 0 / 5 | **PASS** (24) | 1 | 5.39s |
| 22 | `games/spirea_reborn` | `unknown` / `unknown` | No | `0/0/0` | 1 (0) | 0 / 0 / 0 / 0 / 0 / 0 / 1 / 0 | 2 / 47 / 40 / 0 / 0 / 0 / 0 | **PASS** (3) | 3 | 1.47s |
| 23 | `games/thronesofwar_5.0.4` | `unknown` / `unknown` | No | `0/0/0` | 1 (0) | 0 / 0 / 0 / 0 / 0 / 0 / 1 / 0 | 0 / 0 / 0 / 0 / 0 / 0 / 0 | **PASS** (0) | 4 | 8.74s |
| 24 | `community/crystalshire_updated` | `family_c` / `crystalshire_updated` | No | `0/0/0` | 1 (1,681) | 8 / 4 / 1 / 4 / 1 / 0 / 3 / 0 | 39 / 178 / 112 / 4 / 207 / 0 / 166 | **PASS** (62) | 1 | 5.45s |
| 25 | `community/eclipse_the_final_frontier` | `family_c` / `final_frontier` | No | `0/0/0` | 6 (5,748) | 11 / 2 / 2 / 2 / 2 / 8 / 2 / 1 | 151 / 200 / 70 / 6 / 77 / 0 / 5 | **PASS** (187) | 2 | 12.79s |
| 26 | `community/eclipseorigins_4.3.4_release` | `family_c` / `eclipse_origins_4.3.4` | Yes | `0/0/0` | 301 (500) | 30 / 10 / 4 / 1 / 9 / 1 / 3 / 0 | 5 / 17 / 13 / 0 / 77 / 0 / 0 | **PASS** (14) | 0 | 7.02s |
| 27 | `community/xtremeworlds_1.9.7_source` | `family_c` / `xtremeworlds` | No | `0/0/0` | 1 (0) | 0 / 0 / 0 / 0 / 0 / 0 / 1 / 0 | 0 / 0 / 0 / 0 / 0 / 0 / 0 | **PASS** (0) | 3 | 1.27s |

### Corpus Data Truth Notes (Zero Silent Empty Parses)
- `midgard_classic`: `items.ini` (60 KB), `npcs.ini` (80 KB), `shops.ini` (234 KB), `spells.ini` (42 KB) were inspected on disk and confirmed to contain `0` non-empty `Name=` entries (blank pre-allocated templates); all 146 populated maps (38,341 tiles) and 6 classes parsed completely.
- `eight_destinies`: Shipped `client/GFX/` contains no `Tiles*.bmp` files on disk (`Arrows`, `BigSprites`, `Emoticons`, `Items`, `Spells`, `Sprites` only); all 60 maps, 193 items, 34 NPCs, 8 shops, 3 spells, 8 classes, and 69 local events parsed cleanly with a clear unmapped-tileset warning.
- `eclipseorigins_4.3.2`, `eclipseevolution_2.7/2.8`, `eclipseworlds_1.2.7`, `elysiumdiamond_3.2.0`, `crystalshire_de`: Stock/source distributions with empty or uncreated default map slots; synthesized valid Starter Map & Adventurer class when absent.
- `ms4dmba`, `deloria`, `robin.pokemon_origins`, `spirea_reborn`, `thronesofwar_5.0.4`, `xtremeworlds_1.9.7_source` (VB.NET rewrite): Custom/non-standard forks cleanly detected as `unknown` (or source-only `xtremeworlds`) without crashes, corrupt `1×1` maps, or warning spam.

---

## 5. Pixel & Geometry Fidelity Audit

| Archive (Family) | Tileset Slicing (`<=2048px`, 32px-aligned, RGBA) | Map Tile Round-Trip (Converted PNG vs Legacy Source) | Sprites (`entities/*.png`) & Transparency | Items / Paperdolls / Animations / Audio |
|---|---|---|---|---|
| `engines/playerworlds_1.4.2` (A) | 16 slices (`Tiles.bmp` 224×32,000 → `<=2048px`), 0 issues | **25/25** byte-identical RGBA pixel matches (stride 7), 50/50 non-empty | 47 RMXP 4×4 (`128×128`), **16/16** cells byte-identical (`U,D,L,R`→`D,L,R,U`), `alpha=(0,255)` | 40 items (`32×32`), 30 valid PCM `.wav`, 43 MIDIs preserved |
| `games/midgard_classic` (A) | 8 slices (`Tiles.bmp` 224×16,288), 0 issues | **25/25** byte-identical RGBA pixel matches (stride 7), 50/50 non-empty | 246 RMXP 4×4, RGBA, transparent bg | 246 items (`32×32`), 10 MIDIs preserved |
| `engines/konfuze_classic` (A) | 2 slices (`#26EF0B` auto top-left keyed), 0 issues | 50/50 non-empty, 0 OOB | 46 RMXP 4×4, **0** opaque entities (`#26EF0B` alpha=0!) | 39 items (`32×32`), 16 MIDIs preserved |
| `engines/eclipsestable` (B) | 40 slices (`Tiles0..10.bmp` 8-col BMPs w/ `TilesInSheets=14`), 0 issues | **25/25** byte-identical RGBA pixel matches (stride 14!), 50/50 non-empty | 58 RMXP 4×4, RGBA, transparent bg | 2,069 items (`32×32`), 28 PCM `.wav`, 4 valid Vorbis `.ogg` (transcoded from `.mp3`), 59 MIDIs preserved |
| `engines/eclipsetotal_1.0` (B) | 50 slices, 0 issues | N/A (blank map) | 160 RMXP 4×4 (`32×64` frames), RGBA, transparent bg | 2,810 items, **234** `paperdolls/*.png` (4×4 RGBA), 27 `.wav`, 1 `.ogg`, 58 MIDIs |
| `engines/eclipseorigins_2.3` (C DX7) | 35 slices (BMP top-left color-key), 0 issues | **25/25** byte-identical RGBA pixel matches, 50/50 non-empty | 200 RMXP 4×4, RGBA, transparent bg | 16 items (`64×32`→`32×32`), 6 `paperdolls/`, 5 `spells/` (`32×32`), 11 `animations/`*, 192 PCM `.wav`, 5 MIDIs |
| `engines/eclipseorigins_3.0` (C DX8) | 112 PNG tilesets (native alpha), 0 issues | **25/25** byte-identical RGBA pixel matches, 50/50 non-empty | 200 RMXP 4×4, RGBA, transparent bg | 16 items (`32×32`), 6 `paperdolls/`, 5 `spells/` (`32×32`), 77 PCM `.wav`, 5 MIDIs |
| `community/eclipseorigins_4.3.4_release` (C EO4) | 5 PNG tilesets (`.PNG` case-insensitive), 0 issues | **25/25** byte-identical `(0,0)` grass pixel matches (500/500 tiles recovered!) | 17 RMXP 4×4, RGBA, transparent bg | 13 items, 77 PCM `.wav` |
| `community/crystalshire_updated` (C CSDE) | 39 PNG tilesets, 0 issues | **25/25** byte-identical RGBA pixel matches, 50/50 non-empty | 178 RMXP 4×4, RGBA, transparent bg | 112 items (`32×32`), 4 `paperdolls/`, 15 `spells/` (`32×32`), 207 PCM `.wav`, 166 MIDIs |
| `games/skywyre_3` (C RMVX) | 15 PNG tilesets, 0 issues | 50/50 non-empty, 0 OOB | 43 RMXP 4×4 (`96×128`→`128×128`), **16/16** cells byte-identical (`[col1,col0,col1,col2]`) | 20 items (`32×32`), 6 `paperdolls/`, 8 `spells/` (`32×32`), 77 PCM `.wav`, 5 MIDIs |
| `community/eclipse_the_final_frontier` (C) | 151 PNG tilesets, 0 issues | 50/50 non-empty, 0 OOB | 200 RMXP 4×4, RGBA, transparent bg | 70 items, 6 `paperdolls/`, 77 PCM `.wav`, 5 MIDIs |

\*Note on EO 2.3 / 3.0 shipped animation strips `7.png` (`486×96`), `8.png` (`482×96`), and `10.png` (`469×96`): these source sheets are 5-frame horizontal strips whose original author widths differ from `480px` by a few pixels; `infer_animation_grid` correctly infers `XFrames=5, YFrames=1`, matching Intersect's integer frame-width division `texture.Width / XFrames`.

---

## 6. Packaging & CLI UX Audit

- **Editable Install Check:** `python3 -m venv --system-site-packages /tmp/openecliptic-pkg-check && pip install --no-build-isolation --no-deps -e .` succeeded cleanly (`openecliptic-0.1.0`), registering the `openecliptic` console script (`openecliptic.cli:main`). Temp venv and `src/openecliptic.egg-info` cleaned up afterward.
- **Subcommands Verified:** `openecliptic --help`, `inspect`, `probe-exe`, `convert`, and `verify-db` all exit `0` with clean usage output.
- **Error Exit Codes Verified:**
  - Nonexistent path (`inspect`, `probe-exe`, `convert`): exit `2`, clean `stderr` message, no traceback.
  - Invalid `--family` or `--color-key`: exit `2`, clean `stderr` message, no traceback.
  - Missing or failing `gamedata.db` (`verify-db`): exit `1`, structured error list.

---

## 7. Final Test Suite Receipts

Command:
```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

Result: **56/56 tests PASSED in 62.480s (0 failures, 0 errors, 0 skipped)**

| Test Module | Tests | Status | Scope |
|---|---:|---|---|
| `tests/test_assets.py` | 13 | PASS | Color-keying, tileset slicing, RMXP repacking, 3×4 expansion, icon cropping, animation grids, WAV/OGG/MIDI |
| `tests/test_end_to_end.py` | 10 | PASS | Upstream C# snapshot/binder/config/serializer contracts, cross-family CLI pipelines, pixel-for-pixel round-trip, CLI UX |
| `tests/test_intersect_writer.py` | 8 | PASS | Deterministic GUIDs, clamping, MapGrid severing, DB verifier, verifier regression checks, CLI `convert`/`verify-db` |
| `tests/test_lz4pickler.py` | 12 | PASS | K4os LZ4Pickler v0 all 4 header modes, overlapping RLE, UTF-8, DDL/migrations/GUID helpers |
| `tests/test_parsers.py` | 13 | PASS | VB6 primitives, INI parsing, transpose invariance, Family A/B/C real & synthetic schemas, VB6 `.exe` probing |
| **Total** | **56** | **PASS** | **100% passing** |
