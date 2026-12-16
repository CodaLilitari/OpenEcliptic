# OpenEcliptic Modernization Plan

OpenEcliptic follows the phased, evidence-driven modernization framework established in [OpenOutwars](https://github.com/CodaLilitari/OpenOutwars) (`docs/roadmap.md`): preserve and catalog real legacy artifacts locally without redistributing them, reverse-engineer every format and schema directly from primary source code and binary evidence, build a verified read-only conversion and parity pipeline, and stage modern dual-front-door tooling plus clean-room / binary-only recovery pathways where needed.

The primary goal is to rescue and modernize 2D MORPGs built on **PlayerWorlds** and the broader **Mirage Source / Eclipse** Visual Basic 6 engine family by converting their worlds, databases, art, and audio cleanly into [Intersect Engine](https://github.com/AscensionGameDev/Intersect-Engine) — while keeping an honest, structured path open for compiled-only VB6 builds and custom-engine preservation.

---

## Guiding principles

- **Code, specifications, and reproducible tooling only ("Bring your own files").** This repository never commits third-party legacy engines, compiled executables, ActiveX/VB6 runtimes, game databases, tilesets, sprites, audio, maps, or cloned upstream repositories. All inspection and conversion tools treat input game archives as strictly read-only.
- **Zero guesswork; cite primary evidence.** Every VB6 UDT field offset, string encoding rule, tile attribute enum, sprite direction order, color-key transparency convention, and Intersect SQLite column or binary/compressed blob format must be grounded in actual source files, hex receipts, or measured test fixtures. Guesses are marked explicitly and corrected in place when disproven.
- **License hygiene.** OpenEcliptic is licensed under [Apache License 2.0](../LICENSE) with the [OpenEcliptic AI Attribution Addendum](../LICENSE-ADDENDUM.md) and [NOTICE](../NOTICE). Any future companion tools bound to incompatible licenses (for example, GPL editor add-ons) live in strictly separate repositories.

---

## Phase 0: Survey & corpus preservation (`in progress`)

Establish a reproducible local test corpus covering the full PlayerWorlds and Eclipse lineage so converter design is driven by real games rather than idealized specs.

- **Engine lineage corpus (local `archives/`, never committed):**
  - Mirage Source baselines (`ms303`, `ms4dmba`)
  - **PlayerWorlds** (`1.4.2`) and bridge ancestors (`Konfuze Classic`, `Elysium Diamond`)
  - **Eclipse Evolution / Total / Stable** (`Total Eclipse 1.0`, `Eclipse Evolution 2.7/2.8`, `Eclipse Stable`)
  - **Eclipse Origins & derivatives** (`Eclipse Origins 2.0 / 2.3 / 3.0 / 4.2.2 / 4.3.2`, `Eclipse Worlds 1.2.7`)
- **Real community games & resource packs (local `archives/`, never committed):**
  - Representative games across eras (such as `Crystalshire DE`, `Deloria`, `Eight Destinies`, `Spirea Reborn`, `Thrones of War`, `Midgard Classic`, `Skywyre 3`, `Pokemon Origins`, and additional community builds/packs).
- **Cataloging & fingerprinting (`docs/ARCHIVE_CATALOG.md`):**
  - Record upstream source URLs, local layout, source-available (`.vbp`/`.bas`/`.frm`) vs. compiled-only (`.exe`) status, asset counts, image dimensions, transparency conventions, and data file formats observed.
  - Flag binary-only clients early so Phase 4 decompilation/fingerprinting scope is known from day one.

---

## Phase 1: Reverse-engineering & format specification (`in progress`)

Produce byte-exact, implementation-ready specifications for both ends of the conversion pipeline directly from real source trees (kept locally under gitignored `upstream/`).

### 1A. Legacy VB6 engine formats (`docs/LEGACY_FORMATS.md`)

Audit `modTypes.bas`, `modConstants.bas`, `modDatabase.bas`, DirectDraw7/DirectX8 rendering routines, and audio modules across:

- **Family A:** PlayerWorlds 1.4.2 (and deltas vs. Mirage Source, Konfuze Classic, Elysium Diamond)
- **Family B:** Total Eclipse 1.0, Eclipse Evolution 2.7/2.8, Eclipse Stable
- **Family C:** Eclipse Origins 2.0–4.3.2, Eclipse Worlds 1.2.7, Crystalshire DE

Document with byte-level precision:
- VB6 `Open ... For Binary` + `Put`/`Get` serialization rules (`Byte`, `Boolean`, `Integer`, `Long`, `Single`, fixed-length `String * N` padding, variable-length `String` uint16 length prefixes inside UDTs, fixed array bounds `0 To N` vs `1 To N`, and dynamic array descriptors vs. explicit dimension headers) verified against every `Save*`/`Load*` sub.
- INI and script formats (`classes.ini`, `data.ini`, `config.ini`, SadScript `Main.txt`).
- Map dimensions, layer stacks, and exact integer values for tile attributes, item/NPC/spell/shop/resource/animation/class enums.
- Rendering and asset geometry verified directly from blitting code (`BltTile`, `BltPlayer`, `BltNpc`, `BltItem`, `BltPaperdoll`, surface init): directory layout, tile sizes, tileset column counts, mega-sheet vs. per-sprite files, frame sizes, exact direction order, frame order per direction, color-key transparency rules (`(0,0)` pixel vs. `#FF00FF` vs. `#000000` vs. alpha), and audio formats.
- Deterministic auto-detection heuristics to fingerprint an arbitrary legacy directory by layout, filenames, file sizes, header bytes, and `.vbp` metadata.

### 1B. Target Intersect Engine schema & assets (`docs/INTERSECT_SCHEMA.md`)

Audit the live upstream `AscensionGameDev/Intersect-Engine` C# source and EF Core SQLite migrations (recording exact commit SHA and version):
- Exact SQLite `gamedata.db` table DDL, `__EFMigrationsHistory`, SQLite pragmas, and **exact GUID storage format** (verified against EF Core SQLite converters).
- Exact encoding and compression of every game-object table (`Maps` including `TileData`, `AttributeData`, `Layers`, `Lights`, `Events`, `Spawns`, neighbor GUIDs, `MapFolders`; `Tilesets`; `Items`; `Npcs`; `Shops`; `Spells`; `Resources`; `Animations`; `Classes`; `Projectiles`; `Quests`).
- Exact client/editor/server resource directory layout (`tilesets`, `entities`, `paperdoll`, `items`, `animations`, `faces`, `fogs`, `resources`, `music`, `sounds`, `gui`), `.png`/`.ogg`/`.wav` requirements, sprite direction row order verified directly from C# rendering code, paperdoll/animation grid geometry, and `resources/config.json` options.

---

## Phase 2: Verified legacy → Intersect converter & parity harness (`planned`)

Build a clean, modular, deterministic converter that transforms legacy PlayerWorlds and Eclipse projects into authentic, loadable Intersect Engine servers and clients without ever mutating the input archive.

- **Auto-fingerprinting & inspection CLI:** Identify engine family, variant, map/entity counts, missing references, and binary/asset anomalies before converting.
- **Modular binary & INI readers:** Family-specific readers (`Family A`, `Family B`, `Family C`) outputting a canonical intermediate representation (IR) with explicit provenance, bounds checking, and lossless diagnostics for unsupported or custom fields.
- **Asset & audio normalization pipeline:**
  - Graphics: BMP/PNG decoding, deterministic color-key transparency extraction to 32-bit RGBA PNG, tileset sizing/registration into `Tilesets`, mega-sheet slicing, sprite direction-row remapping to Intersect's verified row order, paperdoll alignment, and animation sheet grid conversion.
  - Audio: `.mid`/`.wav`/`.mp3` normalization into Intersect-compatible `.ogg`/`.wav` directories with consistent naming and manifest mapping.
- **Authentic Intersect emitter:**
  - Generate `gamedata.db` adhering to Intersect's exact EF Core SQLite schema, GUID encoding, compressed `TileData`/`AttributeData`, map neighbor links, and deterministic stable IDs (so re-running conversion produces reproducible diffs).
  - Emit matching `resources/config.json` (`MapOptions`, `SpriteOptions`, `EquipmentOptions`, etc.) and a human/machine-readable migration report flagging every mapped, approximated, and unmapped feature (including SadScript hooks).
- **Automated verification & parity harness:**
  - Committed synthetic unit tests (zero third-party data) covering VB6 binary decoding, sprite/tileset transforms, `TileData` encode/decode roundtrips, and SQLite schema constraints.
  - Local read-only integration tests against the Phase 0 real-world corpus (PlayerWorlds 1.4.2, Eclipse Evolution/Stable, Eclipse Origins, and real community games).
  - End-to-end validation loading generated `gamedata.db` + `config.json` + assets directly in upstream Intersect Server and Intersect Editor.

---

## Phase 3: Modernization, modding tools & agent-ready workflows (`planned`)

Adopt `OpenOutwars`'s dual front-door tooling architecture so both human world-builders and AI agents operate safely over one shared, validated core:

- **One shared operation core:** Typed migration and inspection operations with JSON Schema (Draft 2020-12) definitions, atomic `inspect` / `plan` / `apply` transactions, strict source-path overwrite refusal, reference-integrity checks, structured before/after diffs, and SHA-256 read/write receipts.
- **Dual front doors:**
  - **Human review UI:** Interactive visual migration auditor showing side-by-side legacy vs. converted maps, tilesets, sprite sheets, and entity tables with explicit accept/override controls for ambiguous mappings.
  - **Scriptable CLI & MCP stdio server:** Exposing the exact same operation registry for batch migration, automated quality audits, and agent-assisted game rescue workflows.
- **Script & behavior migration aids:** Static analyzer for VB6 SadScript (`Main.txt`) and custom server hooks that catalogs triggers, maps standard patterns to Intersect Events where possible, and generates structured stubs/checklists for custom logic.
- **Modern asset enhancement hooks & CI:** Optional content-hashed HD texture/sound pack overlay support (safe fallback to converted originals), multi-platform CI, and automated zero-third-party-asset repository checks.

---

## Phase 4: Clean-room modernization & binary-only decompilation pathways (`optional / parallel`)

Not every historic PlayerWorlds or Eclipse world ships with VB6 source code, and not every custom engine fork maps 1:1 onto stock Intersect mechanics. Phase 4 keeps two clean-room escape hatches open in parallel:

- **Binary-only VB6 `.exe` recovery pathway:**
  - Detect native-code vs. VB6 P-code executables and extract embedded form/resource/symbol clues.
  - Maintain tool-neutral CSV symbol maps (`address,name,kind,confidence,comment`, following `OpenOutwars` conventions) for preserved binary-only builds when needed.
  - Infer custom UDT field additions/record strides directly from `.dat` corpora and disassembled `LoadMap`/`LoadItem`/`LoadNpc` routines so closed-source community games can still be migrated.
- **Standalone clean-room compatibility runtime (if needed):**
  - For legacy games whose core mechanics, tile/lighting behavior, or network rules diverge fundamentally from Intersect Engine, stage an optional clean-room portable runtime or Intersect plugin/fork extension backed by deterministic headless verification traces and modern cross-platform rendering/networking — strictly separated from any legacy binary code.

---

## Immediate next steps

1. Complete Phase 0 corpus collection and publish `docs/ARCHIVE_CATALOG.md` with fixture recommendations across PlayerWorlds, Eclipse Evolution/Stable, Eclipse Origins, and real games.
2. Complete Phase 1A (`docs/LEGACY_FORMATS.md`) and Phase 1B (`docs/INTERSECT_SCHEMA.md`) directly from real VB6 and Intersect C# source trees.
3. Implement Phase 2's core Python converter package, synthetic roundtrip test suite, and local real-corpus verification harness against PlayerWorlds 1.4.2, Eclipse Evolution/Stable, Eclipse Origins, and Crystalshire DE.
4. Validate generated Intersect projects by booting them against upstream Intersect Server / Editor and documenting parity gaps for Phase 3.
