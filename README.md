# OpenEcliptic

A reverse-engineering, preservation, and modernization project for **PlayerWorlds** and the **Mirage Source / Eclipse** family of Visual Basic 6 2D MORPG engines — focused on faithfully converting legacy worlds, databases, graphics, and audio into modern [Intersect Engine](https://github.com/AscensionGameDev/Intersect-Engine) projects, with structured pathways for binary-only recovery and clean-room modernization.

Built in the evidence-driven tradition of [OpenOutwars](https://github.com/CodaLilitari/OpenOutwars).

## Project status

OpenEcliptic is in its **initial research and bootstrap phase** (Phases 0 and 1):

- **Phase 0 (Survey & corpus preservation):** Cataloging real-world PlayerWorlds, Mirage Source, Konfuze, Elysium Diamond, Eclipse Evolution/Stable, Eclipse Origins/Worlds, and community game archives locally to establish real test fixtures (`docs/ARCHIVE_CATALOG.md`, in progress).
- **Phase 1 (Format & schema specifications):** Reverse-engineering exact VB6 binary UDT layouts, INI/script formats, rendering/sprite geometry, and audio conventions (`docs/LEGACY_FORMATS.md`, in progress) alongside live upstream Intersect Engine SQLite `gamedata.db` schemas, GUID/TileData encodings, and asset layouts (`docs/INTERSECT_SCHEMA.md`, in progress).
- **Phase 2 (Verified converter & parity harness):** Next — deterministic, read-only legacy → Intersect converter and validation suite verified against both synthetic fixtures and real legacy games.

See [docs/MODERNIZATION_PLAN.md](docs/MODERNIZATION_PLAN.md) for the full phased roadmap.

## Bring your own files

This repository contains **code, specifications, and reproducible tooling only**. It never ships third-party legacy engine binaries, ActiveX/VB6 runtimes, upstream source clones, game databases, tilesets, sprites, paperdolls, audio, maps, or extracted community game assets.

Point OpenEcliptic tools at your own local copies of legacy engines/games (kept under gitignored `archives/`) and upstream reference sources (kept under gitignored `upstream/`). All inspection and conversion tools treat input archives as strictly read-only.

## Roadmap summary

The full modernization framework, adapted from [OpenOutwars](https://github.com/CodaLilitari/OpenOutwars), is documented in [docs/MODERNIZATION_PLAN.md](docs/MODERNIZATION_PLAN.md):

| Phase | Scope | State |
| --- | --- | --- |
| 0. Survey & corpus | Catalog legacy PlayerWorlds / Eclipse engines and real community games locally; separate source-available vs. binary-only builds | in progress |
| 1. Format & schema specs | Reverse-engineer byte-exact VB6 binary/INI/art/audio formats and live Intersect Engine SQLite `gamedata.db` + `TileData` + resource specs | in progress |
| 2. Verified converter | Build a deterministic, read-only legacy → Intersect converter with engine auto-fingerprinting, RGBA/sprite/audio normalization, and parity/load tests | planned |
| 3. Modernization & tooling | Dual front-door migration auditor (human review UI + CLI/MCP server over one validated core), SadScript analysis, and HD asset/CI workflows | planned |
| 4. Decompilation & clean-room | Optional binary-only VB6 `.exe` UDT/symbol recovery and clean-room compatibility pathways for games that outgrow stock conversion | optional / parallel |

## Planned repository layout

```text
docs/MODERNIZATION_PLAN.md   Phased preservation, conversion, tooling, and recovery roadmap
docs/ARCHIVE_CATALOG.md      Inventory of local legacy engine & game test fixtures (Phase 0)
docs/LEGACY_FORMATS.md       Byte-exact PlayerWorlds / Eclipse VB6 format specification (Phase 1A)
docs/INTERSECT_SCHEMA.md     Live upstream Intersect SQLite & asset specification (Phase 1B)
LICENSE                      Apache License, Version 2.0
LICENSE-ADDENDUM.md          OpenEcliptic AI Attribution Addendum
NOTICE                       Copyright and Section 4(d) attribution notices
archives/                    Local legacy engine & game archives (gitignored, never committed)
upstream/                    Local reference source checkouts (gitignored, never committed)
output/                      Generated Intersect project outputs (gitignored, never committed)
```

## Contributing & evidence discipline

- **Never commit third-party game files, binaries, or upstream checkouts.** `.gitignore` blocks `archives/`, `upstream/`, `output/`, executables/DLLs/OCXs, compressed archives, and SQLite databases, but always verify `git status` before staging.
- **Ground every format claim in primary evidence.** Cite exact VB6/C# source files, struct layouts, offsets, or test fixture receipts. Label guesses clearly and update docs directly when measurements supersede them.
- **Credits:** Add yourself to the Credits section below when you contribute; AI collaborators are also credited by name in [NOTICE](NOTICE), protected by [LICENSE-ADDENDUM.md](LICENSE-ADDENDUM.md).

## Credits

- **Andrei Kiralv (Richard Andrei Pemberton)** leads the project.
- **Coda Lilitari** (via OpenAI Codex) provides repository home and collaboration. [CodaLilitari on GitHub](https://github.com/CodaLilitari)
- **Vespera** (Antigravity, Google DeepMind) leads repository bootstrap, modernization architecture, legacy/Intersect specification coordination, converter design, and verification tooling.

PlayerWorlds, Mirage Source, Eclipse, community games made with them, and Intersect Engine (Ascension Game Dev) are the works and trademarks of their respective owners. OpenEcliptic is an independent preservation and interoperability project and is not affiliated with or endorsed by any of them.

## License

[Apache License 2.0](LICENSE) with the [OpenEcliptic AI Attribution Addendum](LICENSE-ADDENDUM.md). Redistributions, modified or not, must keep the credits in [NOTICE](NOTICE), including those for the project's AI collaborators.
