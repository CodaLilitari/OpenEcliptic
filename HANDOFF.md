# Handoff

State on 23 December 2026, for whoever continues: Andrei, Coda, Vespera, Red.

## Where things are

- **0.3.0**, with the window and the Windows program, is on `main` and released as `v0.3.0`.
- Releases and their tags are made on GitHub's website, signed in as CodaLilitari. Claude's cloud workspace may push commits, but neither tags nor releases. A few minutes after a release is published, `.github/workflows/release.yml` adds the Windows program to it.
- With the first change after a release, set the version to the next one with `.dev0` in `src/openecliptic/__init__.py`, the only place that holds it. Every report names the version that made it, and a changed converter should not call itself 0.3.0.
- [CHANGELOG.md](CHANGELOG.md) says what changed, [docs/VERIFICATION_REPORT.md](docs/VERIFICATION_REPORT.md) what was wrong and how it was checked, [docs/CONVERSION_RULES.md](docs/CONVERSION_RULES.md) how each rule is converted.

## Try it

```bash
python3 scripts/fetch_corpus.py                    # The old games, 463 MB, into archives/ and upstream/
PYTHONPATH=src python3 -m unittest discover -s tests
PYTHONPATH=src python3 -m openecliptic gui archives/engines/eclipseorigins_3.0
PYTHONPATH=src python3 -m openecliptic convert archives/engines/eclipseorigins_3.0 -o output/eo3
python3 scripts/boot_test.py "/path/to/Intersect Server.dll" output/eo3
python3 scripts/damage_test.py                     # Damaged copies of all games, about ten minutes
python3 scripts/editor_test.py archives/engines/eclipseorigins_3.0     # Only on Windows
```

Eclipse Origins 3.0 is the best game to look at: a scripted opening, a jailbreak, a town, a forest with monsters. Eight Destinies has the most items and shops, Midgard the most maps. With FluidSynth and a SoundFont installed you also hear the music ([README.md](README.md#music)). Without them, the tests that need music are skipped, and without a screen those of the window (`xvfb-run -a` provides one).

**Without a Windows computer,** GitHub's machines will do: they have a screen, a mouse and a keyboard. On the page [Editor](https://github.com/CodaLilitari/OpenEcliptic/actions/workflows/editor.yml), "Run workflow" opens games in the real Intersect editor and keeps pictures of it. The window was tested in the same way, also on GitHub's Macs (`macos-latest` and `macos-15-intel`). Those are not part of the usual tests, because it can take hours until one is free. Intersect's client needs a graphics card, but takes the software one of [mesa-dist-win](https://github.com/pal1000/mesa-dist-win) if its `opengl32.dll` and `libgallium_wgl.dll` lie next to it.

## How the converter is put together

`detect.py` finds the engine. `parsers/family_a|b|c.py` read files into the classes of `ir.py`, and only read. `parsers/engine_rules.py` and `combat.py` then add what the old server does in code. `assets/` converts pictures and sounds. `intersect/writer.py` writes the project with `records.py`, `layout.py`, `maps.py`, `events.py`, `spell_icons.py`, `boot_points.py` and `config.py`, and `verify.py` checks the result.

`job.py` runs all of that, for the command line and for the window alike.

Whatever gets lost goes into `project.losses`, and from there into the report. A record brings its own along in `lost`. Please keep it that way: a converter that drops things silently is worse than one that cannot do them.

## How the window is put together

`gui/app.py` is the window: what it shows, what the buttons do, and every sentence it says. `gui/look.py` and `gui/drawing.py` hold fonts, colors and everything drawn. `preview.py` paints the maps straight from the old files, before anything is converted. `play.py` knows Intersect's official package: where to get it, how to check it, where the converted files belong, and how to start it.

It looks like a star chart, after the name of the project. The map lies in the graduated frame of a printed map, one field per tile. The progress bar is the ecliptic, the path of the sun: an eclipse at the old game, full sun at the new one. Yellow is only ever the button to press next, and Enter presses it.

Everything that takes longer than a blink runs in a thread (`gui/background.py`) and calls its `progress` function often. That is also where "Cancel" gets through, so a new long step needs it, too.

`packaging/build_windows.py` makes the program with PyInstaller and starts it once, because missing parts only show then.

## What is open

In the order I would take it:

1. **A signature for the Windows program.** It works without one, but Windows warns before the first start, and some virus scanners may not like it. A signature does not end that at once: Windows trusts a publisher only after enough people have used signed releases. The cheapest way for a person in the USA is Azure Artifact Signing, about 10 dollars a month and a check of one's ID ([Microsoft's overview](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/code-signing-options), December 2026). [SignPath Foundation](https://signpath.org/terms) signs open source for free, but only if every part has an OSI-approved license. Our addendum and the instruments probably rule that out.
2. **Projectiles, quests, conversations.** Intersect has a counterpart for each. The bows of Elysium and Eclipse are the smallest step: an arrow is a picture and a range (`Arrows.ini`, `Arrows.bmp`).
3. **Server scripts.** The report lists their routines. Eight Destinies keeps mining, woodcutting and its respawn "portals" there.
4. **Weather and panoramas** of Eclipse Origins 3 and 4.
5. **Five archives with unknown engines:** `deloria`, `ms4dmba`, `robin.pokemon_origins`, `spirea_reborn`, `thronesofwar_5.0.4`.

Missing files nobody can convert: Eight Destinies has no pictures for its tilesets 0, 1 and 3, and Midgard links to maps that are not in the archive. Another copy of either game would help.

## Traps that cost time

- **Python's garbage collector takes parts of the window apart in whatever thread it happens to run,** and Tk then ends the whole program. `background.py` keeps it off while it works.
- **Intersect's server ignores `--no-upnp` if `--no-port-check` is there as well.** It then opens a port in the router after all.
- **Tools that control the screen can freeze the warning of Windows** about the unsigned program: if they hide its window, "Run anyway" stops reacting. A person has to press it, with the tool switched off.
- **A label that is shortened to its own width can go on forever:** the shorter text makes it narrower, and so on. The paths in the window therefore ask for no width of their own.
- **Now and then, Intersect's server cannot read the first message of a client or an editor** ("Error decrypting cipherdata" in its window). That has nothing to do with the game. Logging in again helps.
- **Intersect's editor leaves out every zero** when it saves. Whatever reads its files has to take a missing number for 0.
- **An event command with a missing branch list crashes the whole Intersect server** as soon as a player runs it, not when it loads. `events.py` therefore has no default for branches, and `verify-db` checks them.
- **Intersect stops an event the moment its page no longer applies.** A command that ends its own page must come last.
- **Dying changes the map before `OnRespawn` runs.** That is why the event that remembers the boot point waits half a second.
- **A slide must last longer than a step,** or the client skips it and shows the player one tile off.
- **An animation on an event that is not there yet plays nothing.** The flash in which someone appears has to go to the tile.
- **A sound needs `CompleteSound = 1`,** or it stops with the last picture of its animation.
- **With `Scripting=1`, routines in the game's script replace the server's own code.** Reading only the VB6 source gives the wrong answer then.
- **The compiled server is a source too.** The special tiles of PlayerWorlds and Midgard were read from their `.exe` files.
