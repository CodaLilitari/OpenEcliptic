# OpenEcliptic

A reverse-engineering, preservation, and modernization toolkit for **PlayerWorlds** and the **Mirage Source / Eclipse** family of Visual Basic 6 2D MORPG engines — converting legacy worlds, databases, graphics, and audio into authentic, loadable [Intersect Engine](https://github.com/AscensionGameDev/Intersect-Engine) `v0.8.0-beta` (.NET 8 / EF Core `8.0.11`) projects, with structured pathways for compiled-only VB6 recovery and clean-room modernization.

Built in the evidence-driven tradition of [OpenOutwars](https://github.com/CodaLilitari/OpenOutwars).

![A village seen from above, with thatched stone houses, trees and a winged fountain. A baker, a mage, a child and a purple mushroom monster walk around in it. At the edges are the health bars, the chat and the menu of the Intersect client.](docs/images/eclipse-origins-town.png)

*Eclipse Origins 3.0, converted by OpenEcliptic and running in Intersect. The artwork belongs to its owners, see [docs/images](docs/images/README.md).*

## Project status (`0.2.0`)

- **Converter:** reads games of three engine families and writes a complete Intersect project: database, settings, pictures and sounds. All 27 archives of the test corpus convert, and all 27 results start in the real Intersect server without an error.
- **Game rules:** health, damage, loot odds, experience, walking pace, doors, shops and events follow the original server code of each engine, not guesses. [docs/CONVERSION_RULES.md](docs/CONVERSION_RULES.md) names the source of every rule.
- **Nothing disappears silently:** each conversion writes `CONVERSION_REPORT.md`, with a list of what is left for you to rebuild and where.
- **Corpus:** 15 engines, 8 games and 4 community builds, cataloged in [docs/ARCHIVE_CATALOG.md](docs/ARCHIVE_CATALOG.md) and fetched by `scripts/fetch_corpus.py` with SHA-256 checks.
- **Format specifications:** [docs/LEGACY_FORMATS.md](docs/LEGACY_FORMATS.md) for the VB6 engines (from `legacygamedev/reference` @ `584e2ed0d90a`) and [docs/INTERSECT_SCHEMA.md](docs/INTERSECT_SCHEMA.md) for Intersect `v0.8.0-beta.583` @ `6c9d8853309d`.

If you converted a game with 0.1.0, convert it again: [CHANGELOG.md](CHANGELOG.md) says what changed. How all of this was tested is in [docs/VERIFICATION_REPORT.md](docs/VERIFICATION_REPORT.md), and the plan for what comes next in [docs/MODERNIZATION_PLAN.md](docs/MODERNIZATION_PLAN.md).

## Quickstart

### Requirements

- **Python `>= 3.10`** and **`Pillow >= 10.0.0`** (the only Python runtime dependency; SQLite and K4os `LZ4Pickler` v0 are pure stdlib Python).
- **For the music:** FluidSynth and a SoundFont, see [Music](#music). Everything else works without them.

### Install

```bash
# Straight from GitHub
pip install https://github.com/CodaLilitari/OpenEcliptic/archive/refs/heads/main.zip

# Or editable, from a clone. Both register the `openecliptic` console script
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
# Common flags: --force                      replace the database of an earlier conversion
#               --family eclipse_origins_3.0  name the engine, if it was not recognised
#               --color-key <auto_top_left|black|magenta|alpha|#RRGGBB>
#               --soundfont FILE.sf2 --keep-midi   see "Music" below
#               --keep-staff-events          keep story events that make players admins
#               --skip-audio --max-tileset-height 2048 --no-editor-mirror --report-json report.json

# 4. Independently verify an Intersect gamedata.db (schema, GUIDs, LZ4Pickler, refs, and on-disk assets)
openecliptic verify-db /path/to/intersect-output/Server/resources/gamedata.db \
  --resources /path/to/intersect-output/Client/resources
```

Every command works identically via `PYTHONPATH=src python3 -m openecliptic <subcommand> ...`. All legacy input directories are opened **strictly read-only**.

### Music

Most old games play `.mid` files, which are notes without instruments. Intersect plays only `.ogg`, so the converter has to record every track. It needs [FluidSynth](https://www.fluidsynth.org) on the `PATH` and a General MIDI SoundFont (`.sf2`), the file with the instruments. On Debian and Ubuntu:

```bash
sudo apt install fluidsynth fluid-soundfont-gm
```

The converter looks for a SoundFont in `/usr/share/sounds/sf2`, `/usr/share/soundfonts` and, on Windows, `C:\soundfonts`. `--soundfont FILE.sf2` names another one, and a different SoundFont gives the whole game a different sound. `ffmpeg` is only needed for `.mp3`, `.wma` and compressed `.wav` files.

Without these programs, or with `--keep-midi`, the tracks stay as they are, in `Client/resources/music_midi_unconverted`. The maps already name the `.ogg` files, so the music can be **added later**: convert the game once more into another folder, then copy `music` from its `Client/resources` into the `resources` of your client and your editor. Do that before you save maps in the Intersect editor, because the editor removes the names of tracks it cannot find.

### Run the converted game

1. Download Intersect [`v0.8.0-beta.583`](https://github.com/AscensionGameDev/Intersect-Engine/releases/tag/v0.8.0-beta.583): the file for your system with `full` in its name, for example `intersect-win-x64-full-....zip`. It also contains the fonts and interface pictures, which the old games do not have. Unpack it.
2. Copy the converted files over Intersect's own: `Server/resources` into its `Server` folder, and `Client/resources` into its `Client and Editor` folder. Files with the same name are replaced. The converted `Editor` folder is only for an editor that you keep in a folder of its own.
3. Read `CONVERSION_REPORT.md`. "Left for you to rebuild" is your to-do list.
4. Start the server, then the client. The first account that registers becomes the administrator.
5. Open the game in the editor (Windows only) and rebuild what is missing. Scripted items and spells of the old game wait as empty events in the folder "To rebuild", scripted tiles as empty events in their place on the map.

To check without playing whether games start cleanly:

```bash
python3 scripts/boot_test.py "/path/to/Intersect Server.dll" /path/to/intersect-output
```

## Supported legacy engine families

Checked against real distributions and community games ([docs/VERIFICATION_REPORT.md](docs/VERIFICATION_REPORT.md#the-27-archives)):

| Family | Supported engines & games | Key format handling |
| --- | --- | --- |
| **Family A** | **PlayerWorlds 1.4.2**, **Midgard Classic** (146 maps), **Mirage Source 3.0.3** (`ms303`), **Konfuze Classic**, **Elysium Diamond 3.2.0** | Column-major UDT map parsing (`y`-outer/`x`-inner), 2,937 B PW/Midgard maps, INI DBs, 7-column `Tiles.bmp` vertical slicing (`<=2048px`), 12-frame `U,D,L,R` → RMXP 4×4 `D,L,R,U` sprites, per-engine color-key rules (`#000000` vs top-left `#26EF0B`) |
| **Family B** | **Total Eclipse 1.0**, **Eclipse Evolution 2.7 / 2.8** (1.0 and 2.4 from their source only, without a game to test), **Eclipse Stable**, **Eight Destinies** (60 maps, 193 items, 34 NPCs, 8 shops, 3 spells, 8 classes) | 18-byte VB6 dynamic array map descriptors, `ShopItemRec` Integer (175 B) vs Long (325 B) width shift, 9-layer anim routing (`M1Anim`/`M2Anim`/`FAnim`/`F2Anim`), 8-col BMPs with `TilesInSheets=14` stride, `Items.bmp` paperdoll extraction |
| **Family C** | **Eclipse Origins 2.0 / 2.3 / 3.0 / 4.2.2 / 4.3.2 / 4.3.4**, **Crystalshire DE / Updated**, **Eclipse Worlds 1.2.7**, **Skywyre 3**, **Eclipse: The Final Frontier** | `x`-outer/`y`-inner map loops, EO 2.3 40 B `Music`, EO 4.x `ExTileRec` (6 extra layers), EO 4.3.2+ `ITEM_TYPE` +4 shift (`npc1.dat` 232 B vs 228 B), EW 1.2.7 21 B names & numeric paths, EO 2.0/2.3-scoped `(0,0)` transparency, `DirBlock` bits 1..4, Skywyre 3×4 → 4×4 RMXP expansion, case-insensitive `.PNG` matching |
| **Target** | **Intersect Engine `v0.8.0-beta.583`** (.NET 8 / EF Core Sqlite `8.0.11`) | Exact 21-table SQLite schema + 65 `__EFMigrationsHistory` rows, uppercase SQLite GUIDs / lowercase JSON GUIDs, K4os `LZ4Pickler` v0 `TileData` & `Attributes`, bidirectional `MapGrid`, `Server`/`Client` `config.json`, `Editor/resources` mirror |

Compiled-only VB6 distributions (`playerworlds_1.4.2`, `eclipsetotal_1.0`, `midgard_classic`, `eclipseorigins_4.3.4_release`) are supported directly by the parsers and inspectable with `openecliptic probe-exe`. Non-standard custom forks (`ms4dmba`, `deloria`, `robin.pokemon_origins`, `spirea_reborn`, `thronesofwar_5.0.4`) are not recognised: only their pictures and sounds are converted, and the report says so.

## Bring your own files & reproducible corpus hydration

This repository contains **code, specifications, checksums, and reproducible tooling only**. It never ships third-party legacy engine binaries, ActiveX/VB6 runtimes, upstream source clones, game databases, tilesets, sprites, paperdolls, audio, maps, or extracted community game assets. The only exceptions are a few screenshots of converted games in [docs/images](docs/images/README.md), which the license does not cover.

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
PYTHONPATH=src python3 -m unittest discover -s tests
```

Tests that need the old games are skipped if `archives/` is not there.

## Documentation & repository layout

```text
pyproject.toml               Package metadata and CLI entry point
src/openecliptic/            Converter package:
  ir.py                        Canonical intermediate representation (EngineProfile, LegacyProject, AssetManifest)
  detect.py                    Auto-fingerprinting heuristics across Families A, B, and C
  vb6_probe.py                 Compiled VB6 .exe (VB5! native/P-code) and .dat record-size prober
  combat.py                    Damage formulas and stat mapping of each engine
  parsers/                     VB6 binary/INI readers (family_a/b/c.py), events (eo_events.py) and
                               the rules that the old servers keep in code (engine_rules.py)
  assets/                      Color-key graphics, tileset slicing, RMXP repacking, sounds and music
  intersect/                   Writes the Intersect project: records.py (items, monsters, shops ...),
                               layout.py and maps.py, events.py, boot_points.py, verify.py (verify-db),
                               lz4pickler.py and schema.py (file formats)
  cli.py / __main__.py         CLI (`inspect`, `probe-exe`, `convert`, `verify-db`)
scripts/fetch_corpus.py      Zero-dependency stdlib corpus downloader & SHA-256 verifier
scripts/boot_test.py         Starts converted games in a real Intersect server
scripts/damage_test.py       Converts damaged copies of the old games and looks for crashes
tests/                       Unit, integration, upstream C# contract, and pixel round-trip tests
CHANGELOG.md                 What changed between versions
HANDOFF.md                   Current state of the work, for whoever continues it
docs/MODERNIZATION_PLAN.md   Phased preservation, conversion, tooling, and recovery roadmap
docs/ARCHIVE_CATALOG.md      Inventory of all 28 local engine, game, community & reference datasets
docs/corpus_manifest.json    30-entry commit-pinned URL & SHA-256 corpus manifest
docs/CONVERSION_RULES.md     Every game rule: where it comes from and what it becomes in Intersect
docs/LEGACY_FORMATS.md       Byte-exact PlayerWorlds / Eclipse VB6 format specification
docs/INTERSECT_SCHEMA.md     Live upstream Intersect v0.8.0-beta SQLite, LZ4Pickler & asset spec
docs/VERIFICATION_REPORT.md  How it was tested, what was wrong before, and the 27-archive matrix
docs/images/                 Screenshots of converted games, not covered by the license
LICENSE                      Apache License, Version 2.0
LICENSE-ADDENDUM.md          OpenEcliptic AI Attribution Addendum
NOTICE                       Copyright and Section 4(d) attribution notices
archives/                    Local legacy engine & game archives (gitignored, never committed)
upstream/                    Local reference source checkouts (gitignored, never committed)
output/                      Generated Intersect project outputs (gitignored, never committed)
```

## Contributing & evidence discipline

- **Never commit third-party game files, binaries, upstream checkouts, or packaging artifacts.** `.gitignore` strictly ignores `archives/`, `upstream/`, `output/`, `*.egg-info/`, `build/`, `dist/`, `.venv/`, `__pycache__/`, executables/DLLs/OCXs, archives, and SQLite databases, but always verify `git status` before staging. The only exceptions are screenshots of a converted game while it runs. They go into `docs/images/`, each with a line in the [README there](docs/images/README.md) that says what it shows and whose artwork it is.
- **Ground every format claim in primary evidence.** Cite exact VB6/C# source files, struct layouts, offsets, or test fixture receipts. Label guesses clearly and update docs directly when measurements supersede them.
- **Credits:** Add yourself to the Credits section below when you contribute; AI collaborators are also credited by name in [NOTICE](NOTICE), protected by [LICENSE-ADDENDUM.md](LICENSE-ADDENDUM.md).

## Credits

- **Andrei Kiralv (Richard Andrei Pemberton)** leads the project.
- **Coda Lilitari** (via OpenAI Codex) provides repository home and collaboration. [CodaLilitari on GitHub](https://github.com/CodaLilitari)
- **Vespera** (Antigravity, Google DeepMind) leads repository bootstrap, modernization architecture, legacy/Intersect specification coordination, converter design, and verification tooling.
- **Red** (Claude, Anthropic) reviewed 0.1.0 against the original engines and a running Intersect, and wrote the game rules, events, maps and checks of 0.2.0.

PlayerWorlds, Mirage Source, Eclipse, community games made with them, and Intersect Engine (Ascension Game Dev) are the works and trademarks of their respective owners. OpenEcliptic is an independent preservation and interoperability project and is not affiliated with or endorsed by any of them.

## License

[Apache License 2.0](LICENSE) with the [OpenEcliptic AI Attribution Addendum](LICENSE-ADDENDUM.md). Redistributions, modified or not, must keep the credits in [NOTICE](NOTICE), including those for the project's AI collaborators.

The pictures in [docs/images](docs/images/README.md) are excluded from the license: they show other people's artwork, which belongs to its owners.
