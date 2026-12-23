# Changelog

## 0.3.0 (not released yet)

Converting a game no longer takes a command line.

### Added
- **A window.** Open the folder of an old game, look through its maps as the old client drew them, convert it, and read what is left to rebuild. `openecliptic gui` starts it.
- **A program for Windows** that needs no installation. FluidSynth and a set of instruments are inside, so the music works right away.
- **"Play it"** (Windows): downloads Intersect from its own release page, checks it, puts the converted game into it and starts the server and the client. The server is started in a way that leaves your router alone.
- `scripts/editor_test.py` lets the real Intersect editor open and save everything in a converted game, and compares the game before and after. It runs on Windows, or on GitHub.
- `packaging/build_windows.py` builds the Windows program. GitHub does it for every push, and adds the program to every release.

### Changed
- `ffmpeg` is only needed for `.wma` files. Without it, `.mp3` files and compressed sounds are converted with libsndfile, which comes with FluidSynth.
- On a Mac, SoundFonts are also looked for in `~/Library/Audio/Sounds/Banks`. The [README](README.md#music) says how to get the music there.
- Maps, items and everything else are converted exactly as in 0.2.0. There is no need to convert a game again.

### Fixed
- `verify-db` broke off with an error at games that had been saved in the Intersect editor.
- On Windows, helper programs were also looked for in the current folder. That could have been the folder of the old game, and any `ffmpeg.exe` in it would have been started.
- Recognising the engine no longer means searching a whole disk if somebody picks `C:\`.

## 0.2.0 (23 December 2026)

A converted game now plays like the original, not only looks like it. [docs/VERIFICATION_REPORT.md](docs/VERIFICATION_REPORT.md) lists what was wrong in 0.1.0 and how it was checked, [docs/CONVERSION_RULES.md](docs/CONVERSION_RULES.md) explains every rule.

**Convert your games again.** Projects made with 0.1.0 have wrong loot, health, damage, start positions and special tiles. `openecliptic convert ... --force` replaces an old database. Choose a new folder if you have already worked on it in the Intersect editor.

### Added
- Each engine's own rules for health, mana, experience, regeneration, damage, walking pace, loot and start positions, with a `formulas.json` for the Intersect server.
- Eclipse Origins events: 38 of 50 kinds of commands, with pages, branches, choices and movement routes.
- Doors with keys and floor switches, class gates, signs, traps, healing tiles, notices, changes of looks and class, checkpoints and boot points.
- Two-frame map tiles (water, torches) as animated tiles.
- Maps larger than 64x64 are split without a seam. One-way borders become warps.
- Requirements of items and spells, with a message.
- People you can talk to, and shops that buy what they bought before.
- Spell effects of Elysium and Eclipse (`Spells.bmp`, `BigSpells.bmp`), and an icon for every spell. Without one, Intersect shows an empty slot.
- Sounds of monsters, spells, resources and equipment, and the fixed sounds of Elysium and Eclipse for hits, doors and warps.
- Messages when a tree is cut or a fish is caught.
- `--soundfont` chooses the instruments for MIDI music, `--keep-midi` leaves the music for later.
- "Left for you to rebuild" in every report: what was found but not carried over, and where. Also a list of pictures and sounds that the game refers to but does not contain.
- `scripts/boot_test.py` starts converted games in a real Intersect server. `scripts/damage_test.py` converts damaged copies of the old games and looks for crashes.
- `--keep-staff-events` keeps story events that make players moderators or admins, like those in the tutorial of Eclipse Origins. Without it they are left out and reported.
- `--force`, `--version`, and `--family` with the name of any engine.
- Tests run on GitHub, on Linux and Windows.

### Changed
- MIDI music no longer needs `ffmpeg`, only FluidSynth and a SoundFont. It is converted several times faster and at a normal volume.
- Maps name their music even if it could not be converted, so that it can be added later. The main menu plays the track the game had there, not the first one of the alphabet.
- Sounds of animations play to their end. They stopped together with the last picture.
- Damaged files no longer stop a conversion or lead to records the editor cannot open.
- An existing `gamedata.db` is never replaced without `--force`, and stays untouched if a conversion fails.
- `verify-db` also finds what would crash the server later or stop the Intersect editor from opening a record.
- Engines are recognised by the game's own folders only, not by the whole path.
- Games of unknown engines say so instead of only printing `PASSED`.
- `pyproject.toml` states the license in the current form. The old one stops installing in February 2027.
- Screenshots of converted games are allowed in `docs/images/`. They are the only third-party artwork here, and the license does not cover them.

## 0.1.0 (16 December 2026)

First release: 27 archives cataloged, file formats documented, converter for maps, items, monsters, shops, spells, pictures and sounds.
