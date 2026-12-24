# OpenEcliptic verification report

This file has three parts. The first covers 0.3.0, the window and the Windows program. The second is the review for 0.2.0, which asked whether a converted game *plays* like the original. The third is the report of 0.1.0, unchanged, which covers the file formats.

---

# Check of 0.3.0 (23 December 2026)

0.3.0 is about using the converter, not about converting better. So the first question was whether it still converts the same. After that, the finished program was used on a real Windows, in one of GitHub's machines, with mouse and keyboard and pictures of the screen.

| Check | Result |
| --- | --- |
| All 27 archives converted with 0.2.0 and with 0.3.0, every file compared | The same, byte for byte: databases, settings, pictures and sounds. The exceptions are the reports, which name the version, and music that was an MP3 file. It gets another random number in its header each time and sounds the same |
| The maps in the window | Joined tiles ("autotiles") agree with a second, separate transcription of the rules in the VB6 client, on random maps. Of the 13 games that have maps, up to three each were looked at |
| The Windows program | Opens a game, turns its pages, converts it with its music, cancels at once, shows what is left to rebuild. Also with the keyboard alone, on a small screen, enlarged to 150 percent, and from folders with names like `Jörg Müller` and `Мир Мышей ☀` |
| "Play it" | Downloads Intersect and checks it, puts the game into it, starts the server and the client, and the client finds the server. The log of the server shows that it left the router alone. The running server of another game is noticed |
| The released program on an ordinary PC (Windows 11, a 4K screen enlarged to 300 percent) | Downloaded from the release page, unpacked in Explorer and started past the warning of Windows, as the README says. Eclipse Origins 3.0 was converted with its music in under 20 seconds, and its database has the same content as one made on Linux. "Play it" fetched Intersect and started the server. The client opened eight seconds later and found it |
| Folders without a game: photos, source code only, several games at once, a whole disk | Each gets an answer that says what to do |
| Damaged copies of all 27 games once more (`scripts/damage_test.py`) | 376 conversions, no crash and no broken database |
| The window on macOS | Opens Eclipse Origins 3.0 and converts it with its music, on an Intel Mac and on one with Apple's own chip. The music was set up as the README says. All tests pass there, too |
| The real Intersect editor (`scripts/editor_test.py`) | All 15 games with anything to edit: 1,136 items, monsters, spells and other records, the 62 maps with the most events (up to ten per game) and the 314 events on them, each opened and saved. No error message, everything means the same as before, `verify-db` accepts the result, and the server starts with it |
| Test suite | 252 tests pass on Python 3.10 and 3.12 with all archives. Without them, as on GitHub's Linux and Windows machines with 3.10 and 3.13, 222 run and 30 are skipped |

The editor had never been tried on a converted game before, because it only runs on Windows. It accepts everything the converter writes. The one mistake was on our side: the editor leaves out every zero when it saves, and `verify-db` broke off at the first missing one. What the editor changes by itself is the same in every game and does no harm. It counts the versions of a map, writes down the type of each command, and fills in two of its own defaults: the reset radius of monsters, and the largest stack of things that do not stack.

What nobody has tried yet: the Windows program on Windows 10, with a strict virus scanner, or with a slow disk or internet connection.

---

# Review for 0.2.0 (23 December 2026)

0.1.0 was checked for its file format, and that part held up: the real Intersect server loads all 27 converted archives. Nobody had checked what the numbers *mean*, though. Most of the rules that make a game are in the code of the old servers and not in their files, so games came out with wrong loot, wrong health, open walls and missing stories. This review compared every rule with the VB6 source and then played converted games in the real engine.

## How it was checked

| Check | Result |
| --- | --- |
| Rules compared with the VB6 source in `upstream/legacy-reference/` | Listed with their routines in [CONVERSION_RULES.md](CONVERSION_RULES.md) |
| Damage formulas run through Intersect's own formula library, next to a simulation of the VB6 rule | 34 cases, no difference |
| All 27 archives converted, then started in the unmodified Intersect server `v0.8.0-beta.583` (`scripts/boot_test.py`) | 27 of 27 convert, pass `verify-db` and start without an error. The MIDI music of three of them (230 tracks) was recorded too |
| A test game with every kind of special tile, played in the real client | Doors and keys, floor switches, class gates, signs, traps, healing, shops (buying and selling), change of looks and class, slides, split maps and their seams, one-way borders, boot points, checkpoints, combat to the exact damage, experience, loss of experience, regeneration, requirements: all as intended |
| The tutorial of Eclipse Origins 3.0, played in the real client | Opening scene, jailbreak, town, forest, monsters and cutting a tree work. With `--keep-staff-events`, the baker makes a normal player an admin, without it he does not |
| The sound of the real client, recorded and compared with the files of the game | Music of the menu, the jail and the forest, the wizard's arrival, hits, a monster's attacks and equipment: each at its moment and complete, 95 to 100 percent alike |
| Every field the parsers read, traced through the conversion of the whole corpus | Each one is used, reported or known to do nothing in the original |
| Damaged copies of all 27 games: files emptied, cut off, too long, full of noise (`scripts/damage_test.py`) | 376 conversions, no crash and no broken database |
| Faults planted in the converter one at a time | 50 of 50 are caught by the tests |
| Test suite | 190 tests pass on Python 3.10 and 3.13. Without the archives, 161 run and 29 are skipped |

`verify-db` was rewritten along the way. It now finds what would crash the server later (event branches that lead nowhere), positions outside a map, borders that do not fit together, and numbers that the Intersect editor refuses to open. The databases of 0.1.0 fail it for `ms303`, `eclipse_the_final_frontier`, `eclipseorigins_2.0`, `eclipseorigins_3.0` and `eight_destinies`.

## What was wrong in 0.1.0

The first scene of Eclipse Origins 3.0, converted with both versions:

<img src="images/eclipse-origins-opening.png" width="480" alt="Two screenshots of a prison cell. With 0.1.0 the player is stuck in the corner of the wall, the cell has no door and nobody else is there. With 0.2.0 the player is in the cell, the door is locked and a wizard in a blue robe has appeared.">

| Area | 0.1.0 | 0.2.0 |
| --- | --- | --- |
| Loot | "1 in 2" from Eclipse Origins became 2 percent, a half from Crystalshire 0.5 percent, and "always" (0) became never | The original odds |
| Monsters | Health and experience made up for Mirage games | The server's own formulas |
| Spells | Effects of Elysium and Eclipse (`Spells.bmp`) converted, but shown by no spell. No icons, so learned spells of the older engines were empty slots | Every spell shows its effect and has an icon |
| Sounds | Those of monsters, resources, equipment and spells dropped. Sounds longer than their animation cut off | Played when the original plays them |
| Music | On computers without FluidSynth, a SoundFont and ffmpeg, maps lost the names of their tracks. The menu played the first track of the alphabet | Maps keep the names, so it can be added later. The menu plays the original's track |
| Classes | 100 health, 30 mana, no growth, no regeneration, one experience curve for every engine | Per engine, from its source and its ini files |
| Start | New players of 12 games start in the top left corner, often inside a wall | The original start position |
| Damage | Intersect's percentage armor: hits two to three times too hard | The original formula, through `formulas.json` |
| Pace | Walking speed taken from Agility (383 instead of 167 ms per tile), monsters at one tile per second | The original pace |
| Weapons and tools | Speed in a field Intersect never reads. Tools never set or mixed up, so nothing that needs a tool could be harvested | Attack interval and tool numbers |
| Walls | 9,164 walls of Eight Destinies could be walked through, as could the empty rest of small maps | Blocked |
| Special tiles | PlayerWorlds' types 7 to 11, Eclipse Origins' doors, banks and keys were taken for something else. Slides pushed the wrong way | Read from the source or the compiled server |
| Events | 40 to 50 scripted events per Eclipse Origins game dropped without a word | Translated. What cannot be is reported |
| Items | Types of Eclipse Evolution 1.0 to 2.4 off by one: armor became two-handed weapons | Right for each version |
| Requirements | Never written | Level, stats, class and access, with a message |
| Magic | Area spells around a target hit around the caster. Long cooldowns misread. Healing reduced by magic resistance. Mirage spells without range | As in the original |
| Shops | About 120 rows in Eight Destinies sold "1 gold for 1 sword" | The shop buys the sword |
| Maps | Larger than 64 tiles cut off. One-way borders dropped. The second frame of water and torches drawn over the first (1,417 tiles in Midgard). Fog inverted | Split without a seam, warps, animated tiles, right strength |
| People | Characters who only appear in a story always there. Nobody could be talked to | As in the original |
| Safety | A second conversion deleted the existing database without asking. A folder called "midgard" anywhere in the path decided the engine | Needs `--force`, and the old file stays until the new one is complete. Only the game's own folders count |
| Honesty | Games that were not recognised still got "PASSED" and nothing else. Pictures and sounds that the source lacks went unmentioned | The report says what is missing |

## The 27 archives

"To rebuild" counts the things that `CONVERSION_REPORT.md` lists for the game.

| Archive | Engine | Maps | Events | Items / monsters / shops / spells | Classes | To rebuild |
| --- | --- | ---: | ---: | --- | ---: | --- |
| `engines/eclipseevolution_2.7` | `eclipse_evolution_2.7` | none | 0 | 0 / 0 / 0 / 0 | 1 | 1 (1 kind) |
| `engines/eclipseevolution_2.8` | `eclipse_evolution_2.8` | none | 0 | 0 / 0 / 0 / 0 | 1 | 1 (1 kind) |
| `engines/eclipseorigins_2.0` | `eclipse_origins_2.0` | 1 | 3 | 5 / 1 / 0 / 2 | 2 | 2 (1 kind) |
| `engines/eclipseorigins_2.3` | `eclipse_origins_2.3` | 4 | 47 | 9 / 3 / 2 / 2 | 2 | 383 (3 kinds) |
| `engines/eclipseorigins_3.0` | `eclipse_origins_3.0` | 5 | 47 | 9 / 4 / 2 / 3 | 2 | 386 (5 kinds) |
| `engines/eclipseorigins_4.2.2` | `eclipse_origins_4.2.2` | 8 | 56 | 9 / 2 / 2 / 2 | 3 | 23 (11 kinds) |
| `engines/eclipseorigins_4.3.2` | `eclipse_origins_4.3.2` | none | 0 | 0 / 0 / 0 / 0 | none | 2 (1 kind) |
| `engines/eclipsestable` | `eclipse_stable` | 1 | 2 | 4 / 1 / 0 / 1 | 3 | 85 (5 kinds) |
| `engines/eclipsetotal_1.0` | `total_eclipse_1.0` | 1 | 0 | 0 / 0 / 0 / 0 | 4 | 38 (1 kind) |
| `engines/eclipseworlds_1.2.7` | `eclipse_worlds_1.2.7` | none | 0 | 0 / 0 / 0 / 0 | none | 2 (1 kind) |
| `engines/elysiumdiamond_3.2.0` | `elysium_diamond` | none | 0 | 0 / 0 / 0 / 0 | 3 | 10 (1 kind) |
| `engines/konfuze_classic` | `konfuze_classic` | 2 | 0 | 0 / 1 / 0 / 0 | 1 | 1 (1 kind) |
| `engines/ms303` | `ms303` | none | 4 | 214 / 172 / 52 / 76 | 23 | 178 (7 kinds) |
| `engines/ms4dmba` | not known | none | 0 | 0 / 0 / 0 / 0 | none | everything |
| `engines/playerworlds_1.4.2` | `playerworlds_1.4.2` | 1 | 3 | 0 / 0 / 0 / 0 | 3 | 12 (2 kinds) |
| `games/crystalshire_de` | `crystalshire_de` | none | 0 | 0 / 0 / 0 / 0 | 3 | 2 (1 kind) |
| `games/deloria` | not known | none | 0 | 0 / 0 / 0 / 0 | none | everything |
| `games/eight_destinies` | `eight_destinies` | 60 | 86 | 193 / 34 / 8 / 3 | 8 | 68 (7 kinds) |
| `games/midgard_classic` | `midgard_classic` | 146 | 68 | 0 / 0 / 0 / 0 | 6 | 149 (2 kinds) |
| `games/robin.pokemon_origins` | not known | none | 0 | 0 / 0 / 0 / 0 | none | everything |
| `games/skywyre_3` | `skywyre_3` | 1 | 0 | 0 / 0 / 0 / 0 | 12 | 3 (2 kinds) |
| `games/spirea_reborn` | not known | none | 0 | 0 / 0 / 0 / 0 | none | everything |
| `games/thronesofwar_5.0.4` | not known | none | 0 | 0 / 0 / 0 / 0 | none | everything |
| `community/crystalshire_updated` | `crystalshire_updated` | 1 | 4 | 8 / 4 / 1 / 4 | 3 | 7 (3 kinds) |
| `community/eclipse_the_final_frontier` | `final_frontier` | 6 | 47 | 11 / 2 / 2 / 2 | 2 | 384 (6 kinds) |
| `community/eclipseorigins_4.3.4_release` | `eclipse_origins_4.3.4` | 301 | 9 | 30 / 10 / 4 / 1 | 3 | 20 (7 kinds) |
| `community/xtremeworlds_1.9.7_source` | `xtremeworlds` | none | 0 | 0 / 0 / 0 / 0 | none | 2 (1 kind) |

Five archives (`deloria`, `ms4dmba`, `robin.pokemon_origins`, `spirea_reborn`, `thronesofwar_5.0.4`) use engines the converter does not know. Only their pictures and sounds are converted. Several others are bare engines without a single map. Eight Destinies comes without the pictures for its tilesets 0, 1 and 3, so 73,854 of its tiles stay empty until someone finds them. Midgard has 107 warps and 42 borders to maps that are not in the archive.

## What this review did not cover

- **The Intersect editor was not run.** It needs Windows. Its limits were read from its source, and `verify-db` checks them.
- The client ran without a graphics card, and its sound was recorded instead of heard.
- On Windows only the test suite ran (on GitHub), without the old games.
- No long session, and never more than one player at a time.
- PlayerWorlds, Midgard and Total Eclipse have no server source. PlayerWorlds' and Midgard's special tiles were read from the compiled servers, their other rules are those of Mirage Source 3.0.3.

---

# Report of 0.1.0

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
