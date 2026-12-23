# Handoff

State on 23 December 2026, for whoever continues: Andrei, Coda, Vespera, Red.

## Where things are

- **0.2.0** is on `main`. The branch `review/faithful-conversion` is merged and no longer needed.
- The release page and its tag `v0.2.0` have to be made by a person, under Releases on GitHub. Claude's workspace may push commits, but neither tags nor releases.
- With the first change after the release, set the version to `0.3.0.dev0` in `src/openecliptic/__init__.py`, the only place that holds it. Every report names the version that made it, and a changed converter should not call itself 0.2.0.
- [CHANGELOG.md](CHANGELOG.md) says what changed, [docs/VERIFICATION_REPORT.md](docs/VERIFICATION_REPORT.md) what was wrong and how it was checked, [docs/CONVERSION_RULES.md](docs/CONVERSION_RULES.md) how each rule is converted.

## For Andrei to decide

Events that make players staff are left out on purpose. The Eclipse Origins tutorial has five. Should there be a flag to keep them?

## Try it

```bash
python3 scripts/fetch_corpus.py                    # The old games, 463 MB, into archives/ and upstream/
PYTHONPATH=src python3 -m unittest discover -s tests
PYTHONPATH=src python3 -m openecliptic convert archives/engines/eclipseorigins_3.0 -o output/eo3
python3 scripts/boot_test.py "/path/to/Intersect Server.dll" output/eo3
python3 scripts/damage_test.py                     # Damaged copies of all games, about ten minutes
```

Eclipse Origins 3.0 is the best game to look at: a scripted opening, a jailbreak, a town, a forest with monsters. Eight Destinies has the most items and shops, Midgard the most maps. With FluidSynth and a SoundFont installed you also hear the music ([README.md](README.md#music)). Without them, the tests that need music are skipped.

## How the converter is put together

`detect.py` finds the engine. `parsers/family_a|b|c.py` read files into the classes of `ir.py`, and only read. `parsers/engine_rules.py` and `combat.py` then add what the old server does in code. `assets/` converts pictures and sounds. `intersect/writer.py` writes the project with `records.py`, `layout.py`, `maps.py`, `events.py`, `spell_icons.py`, `boot_points.py` and `config.py`, and `verify.py` checks the result.

Whatever gets lost goes into `project.losses`, and from there into the report. A record brings its own along in `lost`. Please keep it that way: a converter that drops things silently is worse than one that cannot do them.

## What is open

In the order I would take it:

1. **The Intersect editor.** It needs Windows and was never run on a converted game. Its limits were read from its source.
2. **Projectiles, quests, conversations.** Intersect has a counterpart for each. The bows of Elysium and Eclipse are the smallest step: an arrow is a picture and a range (`Arrows.ini`, `Arrows.bmp`).
3. **Server scripts.** The report lists their routines. Eight Destinies keeps mining, woodcutting and its respawn "portals" there.
4. **Weather and panoramas** of Eclipse Origins 3 and 4.
5. **Five archives with unknown engines:** `deloria`, `ms4dmba`, `robin.pokemon_origins`, `spirea_reborn`, `thronesofwar_5.0.4`.

Missing files nobody can convert: Eight Destinies has no pictures for its tilesets 0, 1 and 3, and Midgard links to maps that are not in the archive. Another copy of either game would help.

## Traps that cost time

- **An event command with a missing branch list crashes the whole Intersect server** as soon as a player runs it, not when it loads. `events.py` therefore has no default for branches, and `verify-db` checks them.
- **Intersect stops an event the moment its page no longer applies.** A command that ends its own page must come last.
- **Dying changes the map before `OnRespawn` runs.** That is why the event that remembers the boot point waits half a second.
- **A slide must last longer than a step,** or the client skips it and shows the player one tile off.
- **An animation on an event that is not there yet plays nothing.** The flash in which someone appears has to go to the tile.
- **A sound needs `CompleteSound = 1`,** or it stops with the last picture of its animation.
- **With `Scripting=1`, routines in the game's script replace the server's own code.** Reading only the VB6 source gives the wrong answer then.
- **The compiled server is a source too.** The special tiles of PlayerWorlds and Midgard were read from their `.exe` files.
