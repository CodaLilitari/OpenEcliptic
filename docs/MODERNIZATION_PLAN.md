# OpenEcliptic Modernization Plan

OpenEcliptic follows the phased, evidence-driven modernization framework established in [OpenOutwars](https://github.com/CodaLilitari/OpenOutwars) (`docs/roadmap.md`): preserve and catalog real legacy artifacts locally without redistributing them, reverse-engineer every format and schema directly from primary source code and binary evidence, build a verified read-only conversion and parity pipeline, and stage modern dual-front-door tooling plus clean-room / binary-only recovery pathways where needed.

The primary goal is to rescue and modernize 2D MORPGs built on **PlayerWorlds** and the broader **Mirage Source / Eclipse** Visual Basic 6 engine family by converting their worlds, databases, art, and audio cleanly into [Intersect Engine](https://github.com/AscensionGameDev/Intersect-Engine) (`v0.8.0-beta.583`, .NET 8 / EF Core `8.0.11`) — while keeping an honest, structured path open for compiled-only VB6 builds and custom-engine preservation.

---

## Guiding principles

- **Code, specifications, and reproducible tooling only ("Bring your own files").** This repository never commits third-party legacy engines, compiled executables, ActiveX/VB6 runtimes, game databases, tilesets, sprites, audio, maps, or cloned upstream repositories. The only exceptions are screenshots of converted games in [docs/images](images/README.md). Local test corpora are hydrated reproducibly from pinned public URLs and SHA-256 digests via `scripts/fetch_corpus.py` and [docs/corpus_manifest.json](corpus_manifest.json). All inspection and conversion tools treat input game archives as strictly read-only.
- **Zero guesswork; cite primary evidence.** Every VB6 UDT field offset, string encoding rule, tile attribute enum, sprite direction order, color-key transparency convention, and Intersect SQLite column or binary/compressed blob format must be grounded in actual source files, hex receipts, or measured test fixtures. Guesses are marked explicitly and corrected in place when disproven.
- **License hygiene.** OpenEcliptic is licensed under [Apache License 2.0](../LICENSE) with the [OpenEcliptic AI Attribution Addendum](../LICENSE-ADDENDUM.md) and [NOTICE](../NOTICE). The screenshots in [docs/images](images/README.md) are excluded from the license, because the artwork in them belongs to others. Any future companion tools bound to incompatible licenses (for example, GPL editor add-ons) live in strictly separate repositories.

---

## Phase 0: Survey & corpus preservation (`done`)

Establish a reproducible local test corpus covering the full PlayerWorlds and Eclipse lineage so converter design is driven by real games rather than idealized specs.

- **Reproducible clean-room hydration (`scripts/fetch_corpus.py`, [docs/corpus_manifest.json](corpus_manifest.json)):**
  - 30 commit-pinned entries (`463.17 MB` total downloadable payloads) with exact SHA-256 digests, byte sizes, traversal-safe unpacking, and `--verify-only` / `--category` / `--only` filters (`30/30` verified locally).
- **Engine lineage & community game corpus (local `archives/`, never committed — 28 datasets, 2.2 GB unpacked):**
  - **15 legacy engines:** Mirage Source (`ms303`, `ms4dmba`), **PlayerWorlds 1.4.2**, bridge ancestors (`konfuze_classic`, `elysiumdiamond_3.2.0`), **Total Eclipse 1.0**, **Eclipse Evolution 2.7 / 2.8**, **Eclipse Stable**, **Eclipse Origins 2.0 / 2.3 / 3.0 / 4.2.2 / 4.3.2**, and **Eclipse Worlds 1.2.7**.
  - **8 legacy games & 4 community builds:** `crystalshire_de`, `crystalshire_updated`, `deloria`, `eight_destinies`, `spirea_reborn`, `thronesofwar_5.0.4`, `midgard_classic`, `skywyre_3`, `robin.pokemon_origins`, `eclipse_the_final_frontier`, `eclipseorigins_4.3.4_release`, and `xtremeworlds_1.9.7_source`.
  - **Reference sample & pinned upstreams:** 24-file official `AscensionGameDev/Intersect-Assets` reference sample plus pinned `upstream/intersect` (`6c9d8853309d`) and `upstream/legacy-reference` (`584e2ed0d90a`).
- **Cataloging & compiled-only watchlist ([docs/ARCHIVE_CATALOG.md](ARCHIVE_CATALOG.md)):**
  - Documented exact URLs, source vs. compiled-only status (flagging `playerworlds_1.4.2`, `eclipsetotal_1.0`, `midgard_classic`, and `eclipseorigins_4.3.4_release` as VB6 native compiled-only), asset counts, dimensions, and measured per-sheet BMP `(0,0)` color keys.

---

## Phase 1: Reverse-engineering & format specification (`done`)

Produce byte-exact, implementation-ready specifications for both ends of the conversion pipeline directly from real source trees (kept locally under gitignored `upstream/`).

### 1A. Legacy VB6 engine formats ([docs/LEGACY_FORMATS.md](LEGACY_FORMATS.md))

Audited 14 engine lineages directly from `legacygamedev/reference` (`584e2ed0d90a504a4b6b285917f31baf2e794cd3`) and cross-checked against `.NET` `VB6File.vb` and real binary fixtures across:

- **Family A:** Mirage Source 3.0.3, PlayerWorlds 1.4.2 (plus Midgard Classic), Konfuze Classic, Elysium Diamond 3.2.0 / 3.3.0
- **Family B:** Total Eclipse 1.0, Eclipse Evolution 1.0 / 2.7 / 2.8, Eclipse Stable (plus Eight Destinies)
- **Family C:** Eclipse Origins 2.0 / 2.3 / 3.0 / 4.2.2 / 4.3.2 / 4.3.4, Crystalshire DE / Updated, Eclipse Worlds 1.2.7, Skywyre 3, Eclipse: The Final Frontier

Documented and resolved critical binary and rendering traps:
- Whole-UDT `Put` column-major tile order (`y`-outer/`x`-inner in Families A/B) vs. field-by-field `For x ... For y` (`x`-outer/`y`-inner in Family C).
- 18-byte VB6 dynamic 2D array descriptor (`uint16(2) + int32(W) + int32(0) + int32(H) + int32(0)`) in Elysium/EE/ES vs. explicit header dimensions in EO/CSDE/EW.
- Hidden 2-byte length-prefixed variable strings inside UDTs, `ShopItemRec` Integer→Long shift (`175 B` vs `325 B` in Eclipse Stable), EO 2.3 40 B `Music`, EO 4.x `ExTileRec` (6 extra layers), EO 4.3.2+ `ITEM_TYPE` +4 shift (`npc1.dat` `232 B` vs `228 B`), EW 1.2.7 `NAME_LENGTH=21` & 5 B `TileDataRec`, EO `DirBlock` bits 1..4 (`2,4,8,16`), EO 2.0/2.3-only `(0,0)` tile transparency, and all 4 color-key transparency modes (`#000000`, top-left `(0,0)`, `#FF00FF`, PNG alpha).

### 1B. Target Intersect Engine schema & assets ([docs/INTERSECT_SCHEMA.md](INTERSECT_SCHEMA.md))

Audited live upstream `AscensionGameDev/Intersect-Engine` `v0.8.0-beta.583` (`6c9d8853309d54f2ab80b01e00e666a7e0d1e3d1`, .NET 8, `EF Core Sqlite 8.0.11`, `Newtonsoft.Json 13.0.3`, `K4os.Compression.LZ4 1.3.6`):
- Exact 21-table SQLite `gamedata.db` DDL + all 65 `__EFMigrationsHistory` rows (`8.0.11`), UPPERCASE SQLite `TEXT` GUIDs vs. lowercase JSON GUIDs, non-NULL `[Owned]` value-type columns, `Items.Bound` (`CanDrop`) inversion, `ConditionListsSerializer` string-encoded `Lists`, negative `Spells.VitalDiff` heal semantics, `Resources.States` non-reserved GUIDs, and unique `IntersectTypeSerializationBinder` `$type` resolution.
- Pure-Python `K4os.Compression.LZ4.LZ4Pickler` v0 wire codec wrapping UTF-8 JSON for `Maps.TileData` and `Maps.Attributes`.
- Exact `Client`/`Editor`/`Server` resource layouts (`paperdolls/` plural, RMXP 4-row `D,L,R,U` sprites, `.png`/`.ogg`/`.wav`, `<=2048px` tilesets, `10..64` map bounds, bidirectional `MapGrid`, `Options.cs` & `ClientConfiguration.cs`).

---

## Phase 2: Verified legacy → Intersect converter & parity harness (`done — v0.1.0, reworked for 0.2.0`)

**0.2.0** (23 December 2026) adds what 0.1.0 lacked: the rules that the old servers keep in code. A converted game has the original health, damage, loot, levels, pace, doors, shops and events, and it was tested in the running Intersect server and client. See [CONVERSION_RULES.md](CONVERSION_RULES.md) and the first part of [VERIFICATION_REPORT.md](VERIFICATION_REPORT.md). The rest of this section describes 0.1.0.

Shipped as the installable `openecliptic` `v0.1.0` Python package (`pyproject.toml`, `src/openecliptic/`, `tests/`) with independent zero-trust verification documented in [docs/VERIFICATION_REPORT.md](VERIFICATION_REPORT.md):

- **CLI & inspection (`src/openecliptic/cli.py`, `__main__.py`, `detect.py`, `vb6_probe.py`):**
  - `openecliptic inspect`, `probe-exe`, `convert`, and `verify-db` (also runnable via `PYTHONPATH=src python3 -m openecliptic`).
  - Engine auto-fingerprinting across Families A, B, and C plus VB6 `.exe` (`VB5!` native vs. P-code) and `.dat` record-size probing for compiled-only titles.
- **Canonical IR & modular readers (`src/openecliptic/ir.py`, `parsers/`):**
  - Read-only parsers (`vb6_binary.py`, `ini_utils.py`, `family_a.py`, `family_b.py`, `family_c.py`) emitting canonical IR with deterministic diagnostics and clean degradation for unrecognized custom forks.
- **Asset & audio normalization (`src/openecliptic/assets/`):**
  - Per-sheet BMP/PNG color-keying to 32-bit RGBA PNG, `<=2048px` 32 px-aligned tileset slicing (preserving stride remapping such as PW stride-7 and Eclipse Stable `TilesInSheets=14`), 12-frame `U,D,L,R` and Skywyre 3×4 → RMXP 4×4 sprite/paperdoll repacking, item/spell icon cropping, animation grid inference, and `.wav`/`.ogg`/`.mid` audio handling.
- **Authentic Intersect emitter & validator (`src/openecliptic/intersect/`):**
  - Pure-Python K4os `LZ4Pickler` v0 codec (`lz4pickler.py`), exact 21-table / 65-migration SQLite DDL (`schema.py`), deterministic stable-GUID database + `config.json` writer (`writer.py`), and comprehensive `verify-db` integrity checker.
- **Verification receipts ([docs/VERIFICATION_REPORT.md](VERIFICATION_REPORT.md)):**
  - **56/56** unit, contract, and end-to-end tests passing (`tests/test_assets.py`, `test_end_to_end.py`, `test_intersect_writer.py`, `test_lz4pickler.py`, `test_parsers.py`).
  - **27/27** real legacy archives passing `inspect` → `convert` → `verify-db --resources` (`0` crashes, `0` errors; `551` maps, `63,656` tile placements, `1,148` verified on-disk assets) with **7** bugs caught during independent C#/VB6/pixel auditing, fixed by owning authors, and locked into regression tests.

---

## Phase 3: Modernization, modding tools & agent-ready workflows (`planned`)

Adopt `OpenOutwars`'s dual front-door tooling architecture so both human world-builders and AI agents operate safely over one shared, validated core:

- **Live .NET 8 Intersect Engine boot smoke tests (`done`):** `scripts/boot_test.py` starts converted games in the real server, `scripts/editor_test.py` lets the real editor open and save everything in them. Test games were played in the real client.
- **One shared operation core:** Typed migration, repair, and inspection operations with JSON Schema (Draft 2020-12) definitions, atomic `inspect` / `plan` / `apply` transactions, strict source-path overwrite refusal, reference-integrity checks, structured before/after diffs, and SHA-256 read/write receipts.
- **Dual front doors:**
  - **Human review UI (`begun`):** Since 0.3.0 a window shows the old maps, converts the game and lists what is left to rebuild. Still open: interactive visual migration auditor showing side-by-side legacy vs. converted maps, tilesets, sprite sheets, and entity tables with explicit accept/override controls for ambiguous mappings.
  - **Scriptable CLI & MCP stdio server:** Exposing the exact same operation registry for batch migration, automated quality audits, and agent-assisted game rescue workflows.
- **Script & behavior migration aids:** Eclipse Origins events are translated since 0.2.0, and the report names every routine of a game's server script. Still open: static analyzer for VB6 SadScript (`Main.txt` / `.ess`) and Archangel (`.as`) scripts that catalogs triggers, maps standard patterns to Intersect Events where possible, and generates structured stubs/checklists for custom logic.
- **Modern asset enhancement hooks & CI:** Optional content-hashed HD texture/sound pack overlay support (safe fallback to converted originals), multi-platform CI workflows, and automated zero-third-party-asset repository checks.

---

## Phase 4: Clean-room modernization & binary-only decompilation pathways (`optional / parallel`)

Not every historic PlayerWorlds or Eclipse world ships with VB6 source code, and not every custom engine fork maps 1:1 onto stock Intersect mechanics. Phase 4 keeps two clean-room escape hatches open in parallel:

- **Binary-only VB6 `.exe` recovery pathway:**
  - Build on `openecliptic probe-exe` (`src/openecliptic/vb6_probe.py`) to extend native-code vs. VB6 P-code analysis and embedded form/module/resource extraction for closed-source builds (`playerworlds_1.4.2`, `eclipsetotal_1.0`, `midgard_classic`, `eclipseorigins_4.3.4_release`, and non-standard custom forks like `deloria` or `ms4dmba`).
  - Maintain tool-neutral CSV symbol maps (`address,name,kind,confidence,comment`, following `OpenOutwars` conventions) and infer custom UDT field additions/record strides directly from `.dat` corpora and disassembled `LoadMap`/`LoadItem`/`LoadNpc` routines.
- **Standalone clean-room compatibility runtime (if needed):**
  - For legacy games whose core mechanics, tile/lighting behavior, or network rules diverge fundamentally from Intersect Engine, stage an optional clean-room portable runtime or Intersect plugin/fork extension backed by deterministic headless verification traces and modern cross-platform rendering/networking — strictly separated from any legacy binary code.

---

## Immediate next steps

1. Try the Windows program on ordinary computers, not only on GitHub's.
2. Projectiles: the bows of Elysium and Eclipse first, whose arrows are only a picture and a range (`Arrows.ini`), then those of Eclipse Origins 4 and Crystalshire. After that quests (Eclipse Origins 4, Eclipse Worlds) and Crystalshire's conversations. Intersect has a counterpart for each.
3. Translate the common parts of SadScript and Archangel scripts into events: mining and woodcutting, saved places, chat commands.
4. Weather and panoramas for Eclipse Origins 3 and 4.
5. Expand Phase 4 binary-only UDT fingerprinting for custom community forks (`deloria`, `ms4dmba`, `robin.pokemon_origins`, `spirea_reborn`, `thronesofwar_5.0.4`).
6. Phase 3's shared operation core, visual migration diff viewer, and companion MCP server.
