# How game rules are converted

The data files of the old engines hold only half of a game. The other half is in the server's code: how much health a monster has, how damage is worked out, what "1 in 10" means for loot. A converter that copies only the fields produces a project that loads fine and plays wrong.

This page lists the rules OpenEcliptic carries over, the VB6 routine each one comes from, and what it writes for Intersect. File layouts are in [LEGACY_FORMATS.md](LEGACY_FORMATS.md), Intersect's side is in [INTERSECT_SCHEMA.md](INTERSECT_SCHEMA.md).

| Topic | Code |
| --- | --- |
| Rules the old servers keep in code | `parsers/engine_rules.py` |
| Damage formulas and stat mapping | `combat.py` |
| Items, spells, monsters, shops, classes, sounds | `intersect/records.py` |
| Icons for spells | `intersect/spell_icons.py` |
| Map sizes and borders | `intersect/layout.py` |
| Special tiles, doors, spawns | `intersect/maps.py` |
| Eclipse Origins events | `parsers/eo_events.py`, `intersect/events.py` |
| Respawn and login places | `intersect/boot_points.py` |

Anything that cannot be carried over is counted and named in `CONVERSION_REPORT.md`, under "Left for you to rebuild".

---

## 1. Classes: health, mana, experience, points

| Engine | Maximum health at level 1 | Per level | Experience for the next level | Source |
| --- | --- | --- | --- | --- |
| Mirage 3.0.3, PlayerWorlds, Midgard, Konfuze Classic | `(1 + STR/2 + STR) * 2` | 2 | `(Level + 1) * (all stats + points) * 25` | `modTypes.bas` `GetPlayerMaxHP`, `GetPlayerNextLevel` |
| Elysium, Eclipse Evolution, Eclipse Stable, Eight Destinies | `Stats.ini` `[HP]`: one rate for the level and one for each stat | `AddPerLevel` | `Experience.ini` | `GetPlayerMaxHP`, `GetPlayerNextLevel` |
| Eclipse Origins 2 and 3, The Final Frontier, Skywyre | `(Level/2 + END/2) * factor + base`, with other numbers for the Mage | `factor / 2` | `50/3 * (n^3 - 6n^2 + 17n - 12)`, `n = Level + 1` | `GetPlayerMaxVital`, `GetPlayerNextLevel` |
| Crystalshire | the same | `factor / 2` | `100 + Level^2 * 20` | the same |
| Eclipse Origins 4 with `NewCombat=1` | `4 + END * 10 + 150` | 4 | as above, or `50/3 * n^3` from 4.3 on | `options.ini` `[GameOptions]` |
| Eclipse Worlds | `(Level/2 + END/3) * 15 + 135` | 8 | as Eclipse Origins 2 | `GetPlayerMaxVital` |

- Mana follows the same rules with the magic stat.
- **Regeneration** is a number of points every so many seconds. Intersect takes a percentage every 3 seconds. The converter works out the percentage for each class at level 1.
- **Points per level:** `Int(SPEED / 10)`, between 1 and 3 (Mirage line), or a fixed number if the script's `PlayerLevelUp` gives one. 3 in the Origins line.
- **Start position:** `StartAreas.ini`, class files, `spawn.ini`, or the server's `START_MAP`, `START_X`, `START_Y`. If none of them states one, the class starts on a free tile near the middle of the first map, and the report says so.
- In Intersect, stats never raise maximum health or mana. The report mentions it once if points in some stat stop paying off because of that.

## 2. Combat

Intersect reduces damage by a percentage: `100 / (100 + Defense)`. The old engines subtract points or roll dice, so with Intersect's own formula their monsters hit two to three times too hard. Intersect reads its formulas from `Server/resources/formulas.json`, so each converted game gets its own rule, and items and monsters keep their original numbers.

| Rules | Attack, Ability Power, Defense, Magic Resist, Speed | A hit | A spell |
| --- | --- | --- | --- |
| Mirage and Eclipse up to Stable | STR, MAGI, DEF, none, SPEED | `STR/2 + weapon - protection` | `MAGI/4 + Data1 - protection` |
| Elysium | the same | the same, plus `Rnd * 5 - 2` | the same, plus `Rnd * 5 - 2` |
| Eight Destinies | the same | `STR/2 + weapon - protection`, plus or minus 10 | `MAGI/2 + Data1`, plus or minus 10 |
| Eclipse Origins 2 and 3, 4 with `NewCombat=0` | STR, INT, **AGI**, WILL, **END** | `rand(1, 0.425 * STR * weapon + Level/5 - rand(1, AGI * 2))` | the spell's own number |
| Eclipse Origins 4 | STR, INT, **WILL**, **END**, AGI | `STR*2 + weapon*2 + Level*3 + rand(0, 20) - (WILL*2 + Level*3 + armor)` | the same sum |
| Crystalshire | STR, INT, END, WILL, AGI | `weapon * (1 + 5% per STR) +/- 10% - armor/3` | the spell's number, plus or minus 10% |
| Skywyre | as Eclipse Origins 2 | as Eclipse Origins 2, minus armor | multiplied by the caster's level |
| Eclipse Worlds | STR, INT, END, Spirit, AGI | `rand(half, all)` of `0.425 * STR * weapon + Level/5 - END/4 - armor` | `rand(half, all)` of `Vital + INT/3`, minus Spirit |

- A stat goes to the place where it does the same job. In Eclipse Origins 2 it is Agility that lowers damage, so it becomes Defense. Endurance only raised health. It moves to Speed, the place left over, so that requirements on it still work.
- **Armor** is worth as many points of Defense as the formula needs to give the original amount.
- **Speed:** Intersect takes the walking pace from the Speed stat: `1000 / (1 + ln(Speed))` milliseconds per tile. The old engines walk at one pace. Classes therefore start at the Speed value of that pace, and the old stat is added on top. Requirements on that stat are raised by the same amount.
- **Weapon speed** is the attack interval in milliseconds. Without one it is the engines' `AttackTimer`, one second.
- **Experience lost on death:** a third in the Mirage line (`NpcAttackPlayer`) and in Eclipse Origins 4 (unless `ExpLoss=1`), nothing in Eclipse Origins 2 and 3. Intersect takes it on every death, the old engines only when a monster was the killer.
- Spells do no damage on their own if the original has none, and healing ignores magic resistance.

## 3. Monsters

- **Health and experience:** Mirage monsters have neither in their files. The server uses `STR * DEF` health and `STR * DEF * 2` experience (`GetNpcMaxHP`, `AttackNpc`). Zero is a real result: such a monster cannot be hit, and it cannot in the converted game either.
- **Loot:** Mirage, Elysium, Eclipse and Eclipse Origins 2 and 3 roll `Int(Rnd * DropChance) + 1 = 1`, so 10 means one in ten, and 0 means always. Eclipse Origins 4 stores a percentage. Crystalshire, Skywyre and Eclipse Worlds store a fraction from 0 to 1.
- **Pace:** one step per 500 ms server tick, in every engine.
- **Amounts that vary:** The Final Frontier drops 5, 10 or 20 percent more or less of a currency (`RandCurrency`). Intersect gets the lowest and the highest amount.
- **Peaceful characters with something to say** become events, because only events can talk in Intersect. They wander as before. Shopkeepers stand still.
- **Spawns:** a spawn tile gives a slot of the map its place. If several tiles name the same slot, the last one in the server's loop wins (`SpawnNpc`). Monsters that only an event calls do not appear by themselves.

## 4. Items, shops, spells

- **Requirements** (level, stats, class, access) become usage requirements with a message that says what is missing. A spell book also carries the requirements of its spell, as the old servers check both.
- **Item types:** Eclipse Evolution inserted "two-handed" as type 2 in version 2.5. Every later number is one higher from then on.
- **Potions** that do more than one thing do the rest through an event. In Eclipse Origins, `AddHP`, `AddMP` and `AddEXP` count for consumables only.
- **Tools:** in Eclipse Origins, `Data3` of a weapon has to equal the resource's `ToolRequired`: 1 hatchet, 2 fishing rod, 3 pickaxe.
- **Shops:** Mirage shops are lists of swaps. A row that hands out money ("1 Sword for 28 Gold") is the shop *buying* a sword. Rows with several items for one price are sold one by one, with the price rounded up. The report lists them.
- **Spells:** range 0 means around or on the caster, above 0 needs a target. In Elysium and Eclipse, `AE` is a switch, and the spell then hits everything within `Range`. Cast time, cooldown, duration and interval are stored in seconds in the Origins line.
- **Mirage spells** have no mana cost in the files: it is `level + Data1 + Data2 + Data3` (`CastSpell`).
- **Spell effects** of Elysium and Eclipse are rows of `Spells.bmp` and `BigSpells.bmp`, twelve pictures each. The client draws the next picture with the first screen after `SpellTime` milliseconds, and it draws a screen every 31 or 35 (`BltSpell`). So 40 means 62 or 70.
- **Spell icons:** the older engines list spells by name. Intersect shows nothing but the icon, so a spell without one would be an empty slot. It gets the fullest picture of its effect, the picture of the scroll that teaches it, or its initials.
- **Resources:** the message for a success ("You receive a log.") is an event. Intersect does not let players hit a resource that is used up, so the message for that case is only reported.

## 5. Maps

- Every map of an Intersect project has the same size, 10x10 to 64x64. The converter picks the size that needs the fewest pieces and the fewest broken borders. Larger maps become several pieces that join without a seam, in a folder of the editor's map list. Smaller maps leave empty tiles on the right and at the bottom, which are blocked.
- **Borders** that lead both ways and fit on a flat grid become real borders. One-way borders, and those that would put two maps in one place, become warps along the edge.
- **Two-frame tiles** (water, torches: the `Anim` layers) become animated autotiles in new tilesets, `animated_1.png` and so on.
- **Fog:** all engines but Eclipse Worlds store how *transparent* it is, Intersect stores how opaque.
- **Item tiles** come back after 2 minutes (Mirage line) or 5 minutes (Origins line).

### Special tiles

| Old tile | In Intersect |
| --- | --- |
| Blocked, Eight Destinies' arrow pass, roof block | Blocked |
| Warp, Eclipse Origins' "door" (a warp that shows a door opening) | Warp |
| Key door | A door event, open for five seconds for everyone. It asks for the key and takes it if the tile says so |
| Key opener (floor switch) | An event that opens that door |
| Item, NPC avoid, resource, slide, hookshot | The attribute of the same name. A resource stays solid after it was cut down, as in the original |
| Shop, bank, notice, heal, trap, kill | An event that runs when a player steps on it |
| Sign | A blocked tile with an event that shows the text |
| Class block | An event that only the listed classes can walk through |
| Class change, sprite change | An event. The sprite change asks first and takes the price |
| Guild door | Blocked, and reported |
| Sound | A sound attribute (Origins line, looped) or an event (older engines, played once) |
| NPC spawn | The place of that monster. In Eight Destinies: so many of one kind around the tile |
| Light | A light in the same color. Converted games are always bright, so it only shows on maps you make dark |
| Checkpoint | See the next section |
| Scripted, on-click, house | An empty event that marks the place, and an entry in the report |

PlayerWorlds has its own numbers for types 7 to 11, which were read from its compiled server: 7 hurts, 8 heals, 10 is a second warp, 11 is a sign from `signs.ini`.

## 6. Where players come back

A map's *boot point* has two uses, and it depends on the engine which of them applies.

| Engines | Players who left the game on this map come back there | Players who died on this map respawn there |
| --- | --- | --- |
| Mirage, PlayerWorlds, Midgard, Konfuze Classic | yes (`LeftGame`) | no |
| Konfuze Debugged, Elysium, Total Eclipse, Eclipse Evolution 1.0 and 2.4, Eight Destinies | yes, unless a script says otherwise | only if a script does it |
| Eclipse Evolution 2.7 and 2.8, Eclipse Stable | yes, unless a script says otherwise | yes, unless a script says otherwise |
| The Origins line, Eclipse Worlds | no | yes (`OnDeath`) |

With `Scripting=1` in `Data.ini`, the routines `LeftGame` and `OnDeath` of the game's script take the place of the server's code. The converter looks whether they mention the boot map. The script that comes with Eclipse Stable, for example, uses it on death but not on leaving.

The first use becomes a common event that runs at login. The second becomes a pair of common events: one remembers the current map's point, the other uses it on respawn.

Two engines also have *checkpoint* tiles, which save a place for one player. In Eclipse Worlds, stepping on the tile saves the place written in it. In The Final Frontier, clicking the tile from beside saves the tile itself. A map's boot point outranks them, and without either, players respawn where their class starts.

## 7. Eclipse Origins events

`map<N>_eventdata.dat` files (Origins 2.3 to 4) are translated page by page: conditions, graphics, movement routes, triggers and 38 of the 50 kinds of commands, with branches and choices. Pages keep their order, because in both engines the last page that matches is the one that runs.

Three things differ on purpose:

- **A command that ends its own page is moved behind the commands that still ran.** Intersect stops an event the moment its page no longer applies. Origins checks only between ticks, so "set switch, then warp" still warped.
- **An animation on an event that may not be there yet plays on its tile.** Intersect plays nothing on an event without an active page. In the tutorial, the flash comes first and the wizard appears in it.
- **Commands that give players staff rights are left out** and reported, because on a public server they would hand admin rights to strangers. The tutorial that ships with Eclipse Origins has five of them. `--keep-staff-events` keeps them: rank 1 (monitor) becomes Intersect's moderator, ranks 2 to 4 (mapper, developer, creator) become admin. Those three may edit the game, which in Intersect only admins can.

## 8. Sound and music

- **Music** becomes `.ogg`, named like the old file in lower case. If a track exists as a recording and as MIDI, the recording is used. MIDI tracks are played by FluidSynth, a little louder than its default, which would leave them far below recorded music.
- Maps keep the name of their track even if it could not be converted. Intersect's client then stays silent, and plays the file as soon as it is there.
- **The main menu** plays the track named in the client's `config.ini` (`MenuMusic`) or in the server's `options.ini` (`MainMenuMusic`), otherwise one called `title` or `menu`.
- **Sounds** become `.wav`. The old servers send a picture and a sound apart, in Intersect most sounds need an animation that brings them along. So a monster, spell or resource with a sound of its own shows a copy of its animation with that sound, or an animation that is nothing but a sound.
- When they play: a monster's sound when it hits, a resource's when it falls, a spell's where it hits (Origins line) or when it is cast (older engines), an item's when it is used, put on or taken off. In Eclipse Origins 4 and Skywyre, a weapon's sound also belongs to its hits.
- **Sounds of the engine:** the servers of Elysium and Eclipse send "sound" packets, for which the client plays fixed files: `sword.wav` for a hit, `pain.wav` for a player who gets hurt, `key.wav` for a door that is unlocked, `warp.wav` for a warp. Elysium has `Attack1.wav` to `Attack7.wav` for hits, and the first one is used. Intersect plays the sound of a weapon with every swing, not only with every hit. Critical hits and misses have no sound of their own.

## 9. Not converted

- **Server scripts** (`Main.txt`, `Main.ess`, `Main.as`). The report names every routine of a script that the server runs. Two rules are read out of them: the points per level and the use of boot points.
- **Quests**, Crystalshire's conversations, Elysium's speech files, projectiles, pets, zones, weather, panoramas and pictures shown by events have no parser yet.
- **Bows** of Elysium and Eclipse (weapons whose `Data3` is the number of an arrow) hit like swords until someone gives them a projectile.
- **Elements** (Eclipse's `Element`, Eight Destinies' sixteen elemental numbers), the weapon skills of The Final Frontier, monsters that pick up items, the boss rooms of Crystalshire and a number of settings of Eclipse Worlds are read and reported, but have no effect.
- **Stamina**, repair shops, monster speech, random dungeons and roofs that vanish have no counterpart in Intersect.
- **Walls between two tiles** (`DirBlock` in the Origins line): Intersect blocks whole tiles only, so players can cross them. A tile is closed if such walls make it unreachable from every side.

Engines that ship without source code (PlayerWorlds, Midgard) use the rules of Mirage Source 3.0.3, which they were built on. The report says so.
