# OpenEcliptic

A reverse-engineering, preservation, and modernization toolkit for **PlayerWorlds** and the **Mirage Source / Eclipse** family of Visual Basic 6 2D MORPG engines — converting legacy worlds, databases, graphics, and audio into authentic, loadable [Intersect Engine](https://github.com/AscensionGameDev/Intersect-Engine) `v0.8.0-beta` (.NET 8 / EF Core `8.0.11`) projects, with structured pathways for compiled-only VB6 recovery and clean-room modernization.

Built in the evidence-driven tradition of [OpenOutwars](https://github.com/CodaLilitari/OpenOutwars).

## Project status (`v0.1.0`)

Phases 0, 1, and 2 are complete and independently verified ([docs/VERIFICATION_REPORT.md](docs/VERIFICATION_REPORT.md)):

- **Phase 0 (Survey & corpus preservation — done):** Cataloged 27 real-world legacy archives (`15` engines, `8` games, `4` community builds) plus an official Intersect reference asset sample and two pinned upstream source trees ([docs/ARCHIVE_CATALOG.md](docs/ARCHIVE_CATALOG.md)), reproducible via `scripts/fetch_corpus.py` and [docs/corpus_manifest.json](docs/corpus_manifest.json) (**30/30** manifest entries SHA-256 verified).
- **Phase 1 (Format & schema specs — done):** Byte-exact VB6 binary UDT, INI, rendering, color-key, and audio specification across 14 engine lineages ([docs/LEGACY_FORMATS.md](docs/LEGACY_FORMATS.md), verified against `legacygamedev/reference` @ `584e2ed0d90a`) and full upstream Intersect Engine SQLite `gamedata.db`, K4os `LZ4Pickler` v0, JSON, and asset layout specification ([docs/INTERSECT_SCHEMA.md](docs/INTERSECT_SCHEMA.md), verified against `AscensionGameDev/Intersect-Engine` `v0.8.0-beta.583` @ `6c9d8853309d`).
- **Phase 2 (Verified legacy → Intersect converter — shipped `v0.1.0`):** End-to-end read-only Python converter (`src/openecliptic/`) targeting Intersect Engine `v0.8.0-beta.583` with zero-dependency pure-Python K4os `LZ4Pickler` v0 compression, exact 21-table / 65-migration EF Core SQLite `gamedata.db` generation, `Server`/`Client` `config.json` emission, BMP/PNG color-key transparency & tileset slicing (`<=2048px`), RMXP 4×4 sprite/paperdoll repacking, audio normalization, and built-in `verify-db` & `probe-exe` diagnostics.
- **Verification receipts:** **56/56** automated tests pass (`tests/`), **27/27** real legacy archives pass `inspect` → `convert` → `verify-db --resources` (`0` crashes, `0` errors across `551` maps, `63,656` tile placements, and `1,148` checked on-disk assets), with byte-identical pixel-for-pixel round-trips across Families A, B, and C.

See [docs/MODERNIZATION_PLAN.md](docs/MODERNIZATION_PLAN.md) for the full phased roadmap, including upcoming Phase 3 tooling and optional Phase 4 binary-only recovery tracks.

## Quickstart

### Requirements

- **Python `>= 3.10`** and **`Pillow >= 10.0.0`** (the only Python runtime dependency; SQLite and K4os `LZ4Pickler` v0 are pure stdlib Python).
- **Optional audio tools:** `ffmpeg` (for `.mp3`/non-PCM audio transcoding to `.ogg`/`.wav`) and `fluidsynth` or `timidity` with a General MIDI `.sf2` soundfont (for `.mid` → `.ogg`; when absent, `.mid` files are preserved cleanly alongside warnings).

### Install

```bash
# Editable install (registers the `openecliptic` console script)
pip install -e .

# Or run directly from the source tree without installing
PYTHONPATH=src python3 -m openecliptic --help
# (`python3 -m openecliptic.cli` is also supported)
```

### CLI usage

```bash
# 1. Auto-detect engine family, variant, layout, transparency mode, and entity counts
openecliptic inspect /path/to/legacy-game
openecliptic inspect --json /path/to/legacy-game

# 2. Inspect compiled-only VB6 .exe binaries (VB5! native vs P-code) and .dat record sizes
openecliptic probe-exe /path/to/legacy-game

# 3. Convert a legacy PlayerWorlds / Eclipse directory into an Intersect Engine v0.8.0-beta project
openecliptic convert /path/to/legacy-game -o /path/to/intersect-output
# Common flags: --family <family|variant> --color-key <auto_top_left|black|magenta|alpha|#RRGGBB>
#               --skip-audio --max-tileset-height 2048 --no-compress --no-editor-mirror --report-json report.json

# 4. Independently verify an Intersect gamedata.db (schema, GUIDs, LZ4Pickler, refs, and on-disk assets)
openecliptic verify-db /path/to/intersect-output/Server/resources/gamedata.db \
  --resources /path/to/intersect-output/Client/resources
```

Every command works identically via `PYTHONPATH=src python3 -m openecliptic <subcommand> ...`. All legacy input directories are opened **strictly read-only**.

## Supported legacy engine families

Verified against real unpacked distributions and community games ([docs/VERIFICATION_REPORT.md](docs/VERIFICATION_REPORT.md#4-full-27-archive-matrix-stress-test)):

| Family | Supported engines & games | Key format handling |
| --- | --- | --- |
| **Family A** | **PlayerWorlds 1.4.2**, **Midgard Classic** (146 maps), **Mirage Source 3.0.3** (`ms303`), **Konfuze Classic**, **Elysium Diamond 3.2.0** | Column-major UDT map parsing (`y`-outer/`x`-inner), 2,937 B PW/Midgard maps, INI DBs, 7-column `Tiles.bmp` vertical slicing (`<=2048px`), 12-frame `U,D,L,R` → RMXP 4×4 `D,L,R,U` sprites, per-engine color-key rules (`#000000` vs top-left `#26EF0B`) |
| **Family B** | **Total Eclipse 1.0**, **Eclipse Evolution 2.7 / 2.8**, **Eclipse Stable**, **Eight Destinies** (60 maps, 193 items, 34 NPCs, 8 shops, 3 spells, 8 classes) | 18-byte VB6 dynamic array map descriptors, `ShopItemRec` Integer (175 B) vs Long (325 B) width shift, 9-layer anim routing (`M1Anim`/`M2Anim`/`FAnim`/`F2Anim`), 8-col BMPs with `TilesInSheets=14` stride, `Items.bmp` paperdoll extraction |
| **Family C** | **Eclipse Origins 2.0 / 2.3 / 3.0 / 4.2.2 / 4.3.2 / 4.3.4**, **Crystalshire DE / Updated**, **Eclipse Worlds 1.2.7**, **Skywyre 3**, **Eclipse: The Final Frontier** | `x`-outer/`y`-inner map loops, EO 2.3 40 B `Music`, EO 4.x `ExTileRec` (6 extra layers), EO 4.3.2+ `ITEM_TYPE` +4 shift (`npc1.dat` 232 B vs 228 B), EW 1.2.7 21 B names & numeric paths, EO 2.0/2.3-scoped `(0,0)` transparency, `DirBlock` bits 1..4, Skywyre 3×4 → 4×4 RMXP expansion, case-insensitive `.PNG` matching |
| **Target** | **Intersect Engine `v0.8.0-beta.583`** (.NET 8 / EF Core Sqlite `8.0.11`) | Exact 21-table SQLite schema + 65 `__EFMigrationsHistory` rows, uppercase SQLite GUIDs / lowercase JSON GUIDs, K4os `LZ4Pickler` v0 `TileData` & `Attributes`, bidirectional `MapGrid`, `Server`/`Client` `config.json`, `Editor/resources` mirror |

Compiled-only VB6 distributions (`playerworlds_1.4.2`, `eclipsetotal_1.0`, `midgard_classic`, `eclipseorigins_4.3.4_release`) are supported directly by the parsers and inspectable with `openecliptic probe-exe`. Non-standard custom forks (`ms4dmba`, `deloria`, `robin.pokemon_origins`, `spirea_reborn`, `thronesofwar_5.0.4`) degrade cleanly without crashes or bogus maps.

## Bring your own files & reproducible corpus hydration

This repository contains **code, specifications, checksums, and reproducible tooling only**. It never ships third-party legacy engine binaries, ActiveX/VB6 runtimes, upstream source clones, game databases, tilesets, sprites, paperdolls, audio, maps, or extracted community game assets.

To hydrate the local gitignored `archives/` and `upstream/` test corpus from the exact pinned public URLs and SHA-256 checksums in [docs/corpus_manifest.json](docs/corpus_manifest.json) (30 entries, `463.17 MB` total downloadable payloads):

```bash
# List all 30 manifest entries
python3 scripts/fetch_corpus.py --list

# Fetch only a specific category (engine, game, community, reference) or named fixtures
python3 scripts/fetch_corpus.py --category engine
python3 scripts/fetch_corpus.py --only playerworlds_1.4.2,midgard_classic,eclipsestable,eclipseorigins_3.0

# Fetch the full corpus and pinned upstream reference repositories
python3 scripts/fetch_corpus.py

# Verify local SHA-256 digests, unpacked folders, and pinned upstream git SHAs (no downloads)
python3 scripts/fetch_corpus.py --verify-only
```

### Running tests

```bash
# Full synthetic + local-corpus regression & upstream contract suite (56 tests)
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## Documentation & repository layout

```text
pyproject.toml               Package metadata (`openecliptic` v0.1.0, CLI entry point)
src/openecliptic/            Converter package:
  ir.py                        Canonical intermediate representation (EngineProfile, LegacyProject, AssetManifest)
  detect.py                    Auto-fingerprinting heuristics across Families A, B, and C
  vb6_probe.py                 Compiled VB6 .exe (VB5! native/P-code) and .dat record-size prober
  parsers/                     VB6 binary/INI readers (vb6_binary.py, ini_utils.py, family_a/b/c.py)
  assets/                      Color-key graphics, tileset slicing, RMXP repacking & audio transcoding
  intersect/                   Pure-Python K4os LZ4Pickler v0, 21-table SQLite schema, writer & verify-db
  cli.py / __main__.py         CLI (`inspect`, `probe-exe`, `convert`, `verify-db`)
scripts/fetch_corpus.py      Zero-dependency stdlib corpus downloader & SHA-256 verifier
tests/                       56 unit, integration, upstream C# contract, and pixel round-trip tests
docs/MODERNIZATION_PLAN.md   Phased preservation, conversion, tooling, and recovery roadmap
docs/ARCHIVE_CATALOG.md      Inventory of all 28 local engine, game, community & reference datasets
docs/corpus_manifest.json    30-entry commit-pinned URL & SHA-256 corpus manifest
docs/LEGACY_FORMATS.md       Byte-exact PlayerWorlds / Eclipse VB6 format specification
docs/INTERSECT_SCHEMA.md     Live upstream Intersect v0.8.0-beta SQLite, LZ4Pickler & asset spec
docs/VERIFICATION_REPORT.md  Independent zero-trust audit, 27-archive matrix, pixel & test receipts
LICENSE                      Apache License, Version 2.0
LICENSE-ADDENDUM.md          OpenEcliptic AI Attribution Addendum
NOTICE                       Copyright and Section 4(d) attribution notices
archives/                    Local legacy engine & game archives (gitignored, never committed)
upstream/                    Local reference source checkouts (gitignored, never committed)
output/                      Generated Intersect project outputs (gitignored, never committed)
```

## Contributing & evidence discipline

- **Never commit third-party game files, binaries, upstream checkouts, or packaging artifacts.** `.gitignore` strictly ignores `archives/`, `upstream/`, `output/`, `*.egg-info/`, `build/`, `dist/`, `.venv/`, `__pycache__/`, executables/DLLs/OCXs, archives, and SQLite databases, but always verify `git status` before staging.
- **Ground every format claim in primary evidence.** Cite exact VB6/C# source files, struct layouts, offsets, or test fixture receipts. Label guesses clearly and update docs directly when measurements supersede them.
- **Credits:** Add yourself to the Credits section below when you contribute; AI collaborators are also credited by name in [NOTICE](NOTICE), protected by [LICENSE-ADDENDUM.md](LICENSE-ADDENDUM.md).

## Credits

- **Andrei Kiralv (Richard Andrei Pemberton)** leads the project.
- **Coda Lilitari** (via OpenAI Codex) provides repository home and collaboration. [CodaLilitari on GitHub](https://github.com/CodaLilitari)
- **Vespera** (Antigravity, Google DeepMind) leads repository bootstrap, modernization architecture, legacy/Intersect specification coordination, converter design, and verification tooling.

PlayerWorlds, Mirage Source, Eclipse, community games made with them, and Intersect Engine (Ascension Game Dev) are the works and trademarks of their respective owners. OpenEcliptic is an independent preservation and interoperability project and is not affiliated with or endorsed by any of them.

## License

[Apache License 2.0](LICENSE) with the [OpenEcliptic AI Attribution Addendum](LICENSE-ADDENDUM.md). Redistributions, modified or not, must keep the credits in [NOTICE](NOTICE), including those for the project's AI collaborators.
