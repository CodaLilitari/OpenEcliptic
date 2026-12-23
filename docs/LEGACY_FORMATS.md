# Legacy VB6 MORPG Engine Format Specification

**Source Provenance:** Reverse-engineered directly from real VB6 engine source code in [`legacygamedev/reference`](https://github.com/legacygamedev/reference) (commit `584e2ed0d90a504a4b6b285917f31baf2e794cd3`, cloned at `upstream/legacy-reference/`), cross-verified against Microsoft's open-source VB6 file-I/O compatibility implementation ([`dotnet/runtime` `VB6File.vb`](https://github.com/dotnet/runtime/blob/main/src/libraries/Microsoft.VisualBasic.Core/src/Microsoft/VisualBasic/CompilerServices/VB6File.vb)).

**Target Families Covered:**
- **Family A:** Mirage Source 3.0.3 (`ms303`), **PlayerWorlds 1.4.2** (`playerworlds_1.4.2`), Konfuze Classic & Debugged (`konfuze_classic`, `konfuze_debugged`), Elysium Diamond 3.2.0 / 3.3.0 (`elysiumdiamond_3.2.0`, `elysiumdiamond_3.3.0`)
- **Family B:** Total Eclipse 1.0 (`eclipsetotal_1.0`), Eclipse Evolution 1.0 & **2.7** (`eclipseevolution_1.0`, `eclipseevolution_2.7`), **Eclipse Stable** (`eclipsestable`)
- **Family C:** **Eclipse Origins 2.0 / 2.3 / 3.0 / 4.2.2 / 4.3.2** (`eclipseorigins_*`), **Crystalshire DE** (`crystalshire_de`), **Eclipse Worlds 1.2.7** (`eclipseworlds_1.2.7`) (plus ancestor note on `ms4dmba`)

> **File layouts only.** What the servers *do* with these fields (damage, health, loot odds, level curves, respawn places) is in [CONVERSION_RULES.md](CONVERSION_RULES.md).

> **Closed-Source Note:** `playerworlds_1.4.2` (Kaelian Software) and `eclipsetotal_1.0` (Marsh/Baron) were distributed as compiled VB6 executables without `.bas` source code. Their exact `.ini`, script, audio, and documentation files in `upstream/legacy-reference/` were audited directly, and their binary lineage is anchored to their immediate open-source parent/successor (`ms303` and `eclipseevolution_1.0`, respectively) with deterministic `.dat` fingerprinting rules in Sections 3.2, 4.1, and 7.

---

## 1. Master Comparison Matrix

| Engine | Map Binary Layout | Tile Loop Order | Entity Storage | Map Size (Default) | Tile Size / Sheet Cols | Sprite Sheet Geometry | Sprite Dir Order | Transparency Rule | Audio Engine / Formats | Scripting / Events |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **MS 3.0.3** | Whole-UDT `Put` (fixed `Tile`) | Row-by-row (`y` outer, `x` inner) | Root `.ini` (`items.ini`, `npcs.ini`, …) | 16×12 (`0..15`, `0..11`) | 32×32, **7 cols** (`tiles.bmp`) | Single `sprites.bmp`, 12 frames/row (`32×32`) | U, D, L, R (`0,1,2,3`) | `#000000` (hardcoded) | `winmm` MCI `.mid` + `.wav` | None |
| **PlayerWorlds 1.4.2** | MS 3.0.3-lineage `.dat` (closed-src) | Row-by-row (MS3 lineage) | `.ini` + `.dat` maps + Access DB bans | 16×12 (MS3 base) | 32×32, **7 cols** (`7×1000`) | Single `GFX\Sprites.bmp`, 12 frames/row | U, D, L, R (`0,1,2,3`) | `#000000` (MS3 lineage) | `.mp3/.ogg/.wav/.wma/.asf/.mid`, `SFX\*.wav` | Archangel (`Main.as`, `Commands.as`) |
| **Konfuze Classic** | Whole-UDT `Put` (fixed `Tile`) | Row-by-row (`y` outer, `x` inner) | `Core Files\*.ini` | 16×12 (`10` map NPCs) | 32×32, **7 cols** | Single `sprites.bmp`, 12 frames/row | U, D, L, R | Top-left pixel `(0,0)` (`#26EF0B`) | `winmm` `.mid` / `.wav` | None |
| **Elysium Diamond 3.2.0 / 3.3.0** | Whole-UDT `Put` (**18B dynamic `Tile()` desc**) | Row-by-row (`y` outer, `x` inner) | Per-entity `.dat` + `Classes\ClassN.ini` | 20×14 (`Scrolling=0`) or 31×31 (`Scrolling=1`) | 32×32, **14 cols** (`GFX\tiles0..6.bmp`) | `GFX\sprites.bmp` (`SIZE_X×SIZE_Y`, 12 fr/row) + `bigsprites.bmp` | U, D, L, R | Top-left pixel `(0,0)` | DX7 DirectMusic `.mid` + DirectSound `.wav` | SadScript (`Main.txt`) |
| **Eclipse Evolution 1.0** | Whole-UDT `Put` (**18B dynamic `Tile()` desc**) | Row-by-row (`y` outer, `x` inner) | Per-entity `.dat` + `Classes\ClassN.ini` | 20×15 or 31×31 | 32×32, **14 cols** (`GFX\Tiles0..10.bmp`) | `GFX\Sprites.bmp` (`32×32` or `32×64`), 12 fr/row | U, D, L, R | Top-left pixel `(0,0)` | `VBMP` / DX7 | SadScript (`Main.txt`) |
| **Eclipse Evolution 2.7** | Whole-UDT `Put` (**18B dynamic `Tile()` desc**) | Row-by-row (`y` outer, `x` inner) | Per-entity `.dat` (`Shop` **175B**), `Classes\Class0..N.ini` | 20×15 (`Scrolling=0`) or `(ScrollX+1)×(ScrollY+1)` (def 31×31) | 32×32, **14 cols** (`GFX\Tiles0..10.bmp`, `Tiles10`=light) | `GFX\Sprites.bmp` (`SpriteSize` 0=`32×32`, 1=`32×64`), `BigSprites.bmp` (`64×64`), `Items.bmp`=paperdoll | U, D, L, R | Top-left pixel `(0,0)` | `VBMP.VBMPlayer` (`Music\`, `SFX\`, `BGS\`) | SadScript (`Scripts\Main.txt`) |
| **Eclipse Stable** | Whole-UDT `Put` (**18B dynamic `Tile()` desc**) | Row-by-row (`y` outer, `x` inner) | Per-entity `.dat` (`Shop` **325B**, `Char` +4B hdr) | Same as EE 2.7 | 32×32, **14 cols** (`GFX\Tiles0..10.bmp`) | Same as EE 2.7 | U, D, L, R | Top-left pixel `(0,0)` | `VBMP.VBMPlayer` | Modular SadScript (`Main.ess` + `Main.txt`) |
| **Eclipse Origins 2.0** | Field-by-field `Put` (NO desc) | **Column-by-column (`x` outer, `y` inner)** | `data\<type>\<type>N.dat`, `classes.ini`, `.bin` accts | Dynamic `MaxX+1 × MaxY+1` (def 15×12) | 32×32, arbitrary `(x,y)` per `tilesets\N.bmp` | Per-file `characters\N.bmp`, dynamic `W/4 × H/4` (4×4 grid) | **RMXP:** D, L, R, U (`0,1,2,3`) | Top-left pixel `(0,0)` | DX7 DirectMusic `.mid` + DirectSound `.wav` | None |
| **Eclipse Origins 2.3** | Field-by-field `Put` (`Music*40`) | **Column-by-column (`x` outer, `y` inner)** | Same as EO 2.0 + `mapN_eventdata.dat` (INI) | Dynamic (def 15×12) | Same as EO 2.0 | Same as EO 2.0 | **RMXP:** D, L, R, U | Top-left pixel `(0,0)` | DX7 DirectMusic `.mid` + DirectSound `.wav` | Event System (INI) |
| **Eclipse Origins 3.0** | Field-by-field `Put` (+BGS/Fx/Autotile/`Data4`) | **Column-by-column (`x` outer, `y` inner)** | Same as EO 2.3 | Dynamic (def 15×12) | 32×32, `.png` + Autotiles (`0..5`) | Per-file `characters\N.png`, dynamic `W/4 × H/4` | **RMXP:** D, L, R, U | **PNG native alpha** (DX8) | **FMOD** (`.mid`, `.mp3`, `.ogg`, `.wav`) | Event System (INI) |
| **Eclipse Origins 4.2.2 / 4.3.2** | Field-by-field `Put` (+**`ExTile`** 6 extra layers!) | **Column-by-column (`x` outer, `y` inner)** | Same + `quests\`, `projectiles\`, `zones\*.ini` | Dynamic (def 25×20) | 32×32, `.png` + Autotiles + 11 total layers | Modular `CharMode=1` (`body/hair/shirt/pants/shoes`) or `characters\N.png` | **RMXP:** D, L, R, U | **PNG native alpha** (DX8) | **FMOD** (`.mid`, `.mp3`, `.ogg`, `.wav`) | Event System (INI) + Quests |
| **Crystalshire DE** | Field-by-field `Put` (+Autotile, +`BossNpc`) | **Column-by-column (`x` outer, `y` inner)** | Same as EO 2.0 + `convs\convN.dat` | Dynamic (def 25×19) | 32×32, `.bmp` + Autotiles | Per-file `characters\N.bmp`, dynamic `W/4 × H/4` | **RMXP:** D, L, R, U | **`#FF00FF` magenta** (DX8) | **FMOD** (`.mid`, `.mp3`, `.ogg`, `.wav`) | Conversations (`ConvRec`) |
| **Eclipse Worlds 1.2.7** | Field-by-field `Put` (`TileData` 5B, `NAME_LEN=21`) | **Column-by-column (`x` outer, `y` inner)** | Numeric filenames `data\<type>\N.dat` (**binary classes!**) | Dynamic (min 26×21) | 32×32, `.png` + Autotiles | Per-file `characters\N.png`, dynamic `W/4 × H/4` | **RMXP:** D, L, R, U (diags→L/R) | **PNG native alpha** (DX8) | **BASS** (`.mp3/.ogg/.wav`) + DirectMusic `.mid` | Event System (INI) + Quests |

---

## 2. VB6 Binary Serialization Rules (`Open ... For Binary`)

Every legacy VB6 engine in this family persists binary files using VB6's `Open FileName For Binary As #F` with `Put #F, , Var` and `Get #F, , Var`. **Do NOT confuse in-memory VB6 struct alignment (`LenB`) with on-disk binary serialization (`Len`).**

### 2.1 Primitive Types & Packing

On disk, VB6 writes UDT fields **strictly packed with ZERO alignment padding** in little-endian (`<`) byte order:

| VB6 Type | Disk Size | Python `struct` | Notes |
| :--- | :---: | :---: | :--- |
| `Byte` | 1 | `<B` | Unsigned 0..255 |
| `Boolean` | 2 | `<h` | Signed 16-bit LE: `0` = `False`, **`-1` (`0xFFFF`)** = `True` (any non-zero is truthy on read) |
| `Integer` | 2 | `<h` | Signed 16-bit LE (`-32768..32767`) |
| `Long` | 4 | `<i` | Signed 32-bit LE (`-2147483648..2147483647`) |
| `Single` | 4 | `<f` | IEEE-754 32-bit float LE |
| `Double` | 8 | `<d` | IEEE-754 64-bit float LE |
| `Currency` | 8 | `<q` | Scaled signed 64-bit integer (`value / 10000`) |
| `Date` | 8 | `<d` | OLE Automation double (days since 1899-12-30) |
| `String * N` (fixed) | `N` | `{N}s` | Raw **Windows-1252 (ANSI)** bytes (NOT UTF-16!), NO length prefix, right-padded with ASCII space `0x20` (or `0x00` if zeroed via `ZeroMemory`). Strip trailing `0x00` and `0x20` when reading. |
| `String` (variable, **inside a UDT**) | `2 + L` | `<H` + `{L}s` | **2-byte unsigned LE length prefix `L`** (`uint16`) followed by `L` raw Windows-1252 bytes (`PutStringWithLength`). Empty string = `00 00` (2 bytes). |
| `String` (standalone `Put #F, , s`) | `L` | `{L}s` | Standalone `Put` of a variable-length string writes NO length prefix — only UDT members have the 2-byte prefix! (In EO `SaveMap`, `Name`/`Music`/`BGS` are `String * N`, so always fixed `N` bytes.) |

### 2.2 Fixed vs. Dynamic Arrays Inside a UDT (CRITICAL TRAP)

Verified directly from Microsoft's `VB6File.vb` (`PutHandler`, `PutFixedArray`, `PutDynamicArray`, `PutArrayDesc`, `PutArrayData`):

1. **Fixed-Size Array inside a UDT** (e.g., `Tile(0 To 15, 0 To 11) As TileRec`, `Npc(1 To 5) As Byte`, `FurnitureBlocks(0 To 3, 0 To 3) As Long`):
   - **NO header / descriptor bytes.**
   - Element count per dimension is `(UBound - LBound + 1)` — **inclusive on both ends**! (`0 To 15` = **16** elements, `1 To 5` = **5** elements.)
   - **2D element order is COLUMN-MAJOR** (first dimension varies fastest):
     ```python
     # VB6: Arr(0 To MAX_X, 0 To MAX_Y) written via Put #F, , UDT
     for y in range(0, MAX_Y + 1):       # 2nd dimension = OUTER loop
         for x in range(0, MAX_X + 1):   # 1st dimension = INNER loop
             read_element(x, y)
     ```
     Because maps declare `Tile(0 To MAX_MAPX, 0 To MAX_MAPY)`, VB6's column-major order writes tiles **visually row-by-row** (`(0,0), (1,0), ..., (MAX_MAPX,0), (0,1), ...`).

2. **Dynamic Array inside a UDT** (e.g., `Tile() As TileRec` in Elysium Diamond 3.2.0, EE 1.0, EE 2.7, Eclipse Stable, when written via `Put #F, , Map(MapNum)`):
   - VB6 **prepends a `2 + 8 * cDims` byte array descriptor** (`PutArrayDesc`):
     - `cDims` (`<H`, 2 bytes): number of dimensions (`0` if unallocated — no further bytes written; `2` for 2D `Tile()`).
     - For each dimension `d = 0 .. cDims - 1` **in VB6 declaration order** (Dim 0 = `X` FIRST, Dim 1 = `Y` SECOND):
       - `cElements` (`<i`, 4 bytes): number of elements along dimension `d` (e.g., `MAX_MAPX + 1`).
       - `lLbound` (`<i`, 4 bytes): lower bound of dimension `d` (e.g., `0`).
   - For a 2D map array `ReDim Map(i).Tile(0 To MAX_MAPX, 0 To MAX_MAPY)`:
     ```text
     Offset  Size  Type   Value
     +0      2     uint16 2               (cDims)
     +2      4     int32  MAX_MAPX + 1    (width: e.g. 20 or 31)
     +6      4     int32  0               (X lower bound)
     +10     4     int32  MAX_MAPY + 1    (height: e.g. 15 or 31)
     +14     4     int32  0               (Y lower bound)
     Total descriptor = 18 bytes!
     ```
   - Immediately followed by `width * height` elements in **column-major (visual row-by-row)** order (`y` outer `0..height-1`, `x` inner `0..width-1`).
   - **Bonus for Auto-Detection:** Because `Tile()` stores its own `(width, height)` inside the 18-byte descriptor, our converter can recover the exact dimensions of any Elysium / EE / Eclipse Stable map **even if `Data.ini` is missing!**

3. **Explicit Loop Serialization (`Eclipse Origins` / `Crystalshire DE` / `Eclipse Worlds` / `MS4`):**
   - These engines **DO NOT** call `Put #F, , Map(MapNum)`! Instead `SaveMap` writes header fields one-by-one, writes `MaxX` and `MaxY` (`Byte`), writes **NO 18-byte array descriptor**, and loops:
     ```vb
     For x = 0 To Map(mapNum).MaxX
         For y = 0 To Map(mapNum).MaxY
             Put #F, , Map(mapNum).Tile(x, y)
         Next
     Next
     ```
   - **TRAP:** This writes tiles **column-by-column** (`x` outer, `y` inner: `(0,0), (0,1), ..., (0,MaxY), (1,0), ...`) — the **exact matrix transpose** of Family A/B! Failing to distinguish these two tile orders transposes every single map diagonally.

### 2.3 Reference Python VB6 Binary Reader

```python
import struct

class VB6Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def _read(self, fmt: str):
        size = struct.calcsize(fmt)
        if self.pos + size > len(self.data):
            raise EOFError(f"Unexpected EOF at {self.pos} (need {size}, len {len(self.data)})")
        vals = struct.unpack_from(fmt, self.data, self.pos)
        self.pos += size
        return vals[0] if len(vals) == 1 else vals

    def byte(self) -> int:      return self._read("<B")
    def boolean(self) -> bool:  return self._read("<h") != 0
    def integer(self) -> int:   return self._read("<h")
    def long(self) -> int:      return self._read("<i")
    def single(self) -> float:  return self._read("<f")
    def double(self) -> float:  return self._read("<d")

    def fixed_str(self, n: int) -> str:
        raw = self.data[self.pos : self.pos + n]
        if len(raw) != n:
            raise EOFError(f"Unexpected EOF reading fixed_str({n}) at {self.pos}")
        self.pos += n
        # ZeroMemory leaves NULs; VB6 assignment pads with spaces
        nul = raw.find(b"\x00")
        if nul != -1:
            raw = raw[:nul]
        return raw.decode("cp1252", errors="replace").rstrip(" ")

    def var_str(self) -> str:
        length = self._read("<H")
        raw = self.data[self.pos : self.pos + length]
        if len(raw) != length:
            raise EOFError(f"Unexpected EOF reading var_str({length}) at {self.pos}")
        self.pos += length
        return raw.decode("cp1252", errors="replace")

    def dyn_array_desc(self) -> list[tuple[int, int]]:
        """Reads VB6 UDT dynamic array descriptor. Returns [(cElements, lLbound), ...]."""
        c_dims = self._read("<H")
        dims = []
        for _ in range(c_dims):
            c_elem, l_lbound = self._read("<ii")
            dims.append((c_elem, l_lbound))
        return dims
```

---

## 3. Family A: Mirage Source 3.0.3, PlayerWorlds 1.4.2, Konfuze, & Elysium Diamond

### 3.1 Mirage Source 3.0.3 (`ms303`)

Source: `ms303/server/modTypes.bas`, `ms303/server/modDatabase.bas`, `ms303/client/modDirectX.bas`, `ms303/client/modGameLogic.bas`, `ms303/client/modSound.bas`.

#### Core Constants
- `NAME_LENGTH = 20`, `MAX_MAPS = 1000`, `MAX_MAPX = 15`, `MAX_MAPY = 11` (**16×12 tiles**), `PIC_X = 32`, `PIC_Y = 32`
- `MAX_ITEMS = 255`, `MAX_NPCS = 255`, `MAX_SHOPS = 255`, `MAX_SPELLS = 255`, `MAX_MAP_ITEMS = 20`, `MAX_MAP_NPCS = 5`, `MAX_TRADES = 8`, `MAX_INV = 50`, `MAX_PLAYER_SPELLS = 20`, `MAX_CHARS = 3`
- `DIR_UP = 0`, `DIR_DOWN = 1`, `DIR_LEFT = 2`, `DIR_RIGHT = 3`
- `MAP_MORAL_NONE = 0`, `MAP_MORAL_SAFE = 1`

#### Enums (`ms303/server/modTypes.bas`)
- **Tile Types (`TILE_TYPE_*`):** `0=WALKABLE`, `1=BLOCKED`, `2=WARP` (`Data1=Map, Data2=X, Data3=Y`), `3=ITEM` (`Data1=ItemNum, Data2=Value`), `4=NPCAVOID`, `5=KEY` (`Data1=ItemNum, Data2=Take`), `6=KEYOPEN` (`Data1=X, Data2=Y`).
- **Item Types (`ITEM_TYPE_*`):** `0=NONE`, `1=WEAPON`, `2=ARMOR`, `3=HELMET`, `4=SHIELD`, `5=POTIONADDHP`, `6=POTIONADDMP`, `7=POTIONADDSP`, `8=POTIONSUBHP`, `9=POTIONSUBMP`, `10=POTIONSUBSP`, `11=KEY`, `12=CURRENCY`, `13=SPELL`.
- **NPC Behaviors (`NPC_BEHAVIOR_*`):** `0=ATTACKONSIGHT`, `1=ATTACKWHENATTACKED`, `2=FRIENDLY`, `3=SHOPKEEPER`, `4=GUARD`.
- **Spell Types (`SPELL_TYPE_*`):** `0=ADDHP`, `1=ADDMP`, `2=ADDSP`, `3=SUBHP`, `4=SUBMP`, `5=SUBSP`, `6=GIVEITEM`.

#### Binary Map Format (`maps\map<N>.dat`)
Saved via whole-UDT `Put #f, , Map(MapNum)` (**fixed 2,925 bytes**; legacy `OldMapRec` without `Indoors` = **2,924 bytes**):

| Offset | Size | Type | Field | Notes |
| :---: | :---: | :--- | :--- | :--- |
| `0` | 20 | `String * 20` | `Name` | Map title |
| `20` | 4 | `Long` | `Revision` | Incrementing cache revision |
| `24` | 1 | `Byte` | `Moral` | `0=None, 1=Safe` |
| `25` | 8 | `Integer[4]` | `Up, Down, Left, Right` | Neighbor map IDs (2B each) |
| `33` | 1 | `Byte` | `Music` | Track number → `music<N>.mid` |
| `34` | 2 | `Integer` | `BootMap` | Where players who left the game on this map come back (`LeftGame`). Not used on death |
| `36` | 1 | `Byte` | `BootX` | |
| `37` | 1 | `Byte` | `BootY` | |
| `38` | 1 | `Byte` | `Shop` | Map-level shop ID |
| `39` | 1 | `Byte` | `Indoors` | `0=No, 1=Yes` (omitted in `OldMapRec`) |
| `40` | 2880 | `TileRec[16,12]` | `Tile(0..15, 0..11)` | **Row-by-row** (`y=0..11` outer, `x=0..15` inner); 192 × 15B |
| `2920` | 5 | `Byte[5]` | `Npc(1..5)` | NPC IDs (`1..255`) |

**`TileRec` (15 bytes):** `Ground` (`Integer`, 2), `Mask` (`Integer`, 2), `Anim` (`Integer`, 2), `Fringe` (`Integer`, 2), `Type` (`Byte`, 1), `Data1` (`Integer`, 2), `Data2` (`Integer`, 2), `Data3` (`Integer`, 2).
- Note: `Anim` is the alternate animation frame for `Mask` (toggled by `MapAnim` every tick if `Anim > 0`).

#### INI Entity Formats (`ms303/server/modDatabase.bas`)
All non-map entities are stored in root INI files (1-based except `classes.ini` which is **0-based**):
- **`classes.ini`**: `[INIT] MaxClasses=<N>` (inclusive upper bound, so `0..MaxClasses`), `[CLASS0]..[CLASS<N>]` with `Name, Sprite, STR, DEF, SPEED, MAGI`.
- **`items.ini`**: `[ITEM1]..[ITEM255]` with `Name, Pic, Type, Data1, Data2, Data3`.
- **`npcs.ini`**: `[NPC1]..[NPC255]` with `Name, AttackSay, Sprite, SpawnSecs, Behavior, Range, DropChance, DropItem, DropItemValue, STR, DEF, SPEED, MAGI`. `DropChance=N` means one in N, and 0 means always (`Int(Rnd * DropChance) + 1 = 1`). Health and experience are not in the file: the server uses `STR * DEF` and twice that.
- **`shops.ini`**: `[SHOP1]..[SHOP255]` with `Name, JoinSay, LeaveSay, FixesItems, GiveItem1..8, GiveValue1..8, GetItem1..8, GetValue1..8`.
- **`spells.ini`**: `[SPELL1]..[SPELL255]` with `Name, ClassReq, Type, Data1, Data2, Data3` (note: `LevelReq` is in `SpellRec` but omitted by `SaveSpell`/`LoadSpells` in stock MS 3.0.3!).
- **`accounts\<Login>.ini`**: `[GENERAL]` (`Login, Password`), `[CHAR1..3]` (`Name, Class, Sex, Sprite, Level, Exp, Access, PK, Guild, HP, MP, SP, STR, DEF, SPEED, MAGI, POINTS, ArmorSlot, WeaponSlot, HelmetSlot, ShieldSlot, Map, X, Y, Dir, InvItemNum1..50, InvItemVal1..50, InvItemDur1..50, Spell1..20`).

#### Graphics & Audio (`ms303`)
- **Files in client root (`App.Path`):** `tiles.bmp`, `sprites.bmp`, `items.bmp`.
- **Color Key:** Hardcoded pure black `#000000` (`key.low = 0: key.high = 0`).
- **Tileset (`tiles.bmp`):** **7 columns** (`col = tile Mod 7`, `row = tile \ 7`), `32×32` px per tile.
- **Sprites (`sprites.bmp`):** Mega-sheet, 1 row per sprite (`y = Sprite * 32`), **12 frames horizontally** (`x = (Dir * 3 + Anim) * 32`), `32×32` px. `Dir`: `0=Up, 1=Down, 2=Left, 3=Right`. `Anim`: `0=Stand/Step1, 1=Step2, 2=Attack`.
- **Items (`items.bmp`):** Single vertical column (`x = 0`, `y = Pic * 32`), `32×32` px.
- **Audio:** `music<N>.mid` in client root via `mciSendString("open ... type sequencer")`; `.wav` via `sndPlaySound`.

---

### 3.2 PlayerWorlds 1.4.2 (`playerworlds_1.4.2`)

PlayerWorlds 1.4.2 (Kaelian Software, 2003–2004) is a **closed-source derivative of Mirage Source 3.0.3**. Only shipped runtime configs, Archangel scripts, and changelogs exist in `upstream/legacy-reference/playerworlds_1.4.2/`.

#### Verified Files & Formats from Shipped Distribution
1. **Server `Classes.ini`:** Identical schema to MS 3.0.3 (`[INIT] MaxClasses=2`, `[CLASS0]..[CLASS2]` with `Name, Sprite, STR, DEF, SPEED, MAGI`).
2. **Server `StartAreas.ini` (PW-unique fingerprint!):**
   ```ini
   [INIT]
   Phrase= Starting Town
   MaxStartAreas=5
   [AREA0]
   Name=Inn
   Map=1
   X=7
   Y=8
   ```
3. **Server `motd.ini`:** `[MOTD] Msg=...` plus `[GAME]` server-list metadata (`ServerList, SetIPManually, IP, TextColor1, Textcolor2, linkcolor, vlinkcolor, bg, bgcolor, background, Website, Owner, Email, Description, DescLine2..5`).
4. **Server `Scripts\Main.as` & `Scripts\Commands.as` (Archangel Scripting — VBScript-syntax `.as` files!):**
   - Events: `OnLoad`, `OnUnload`, `OnReload(Player)`, `JoinGame(Player)`, `LeftGame(Player)`, `OnLevelUp(Player)`, `OnTime(tTime)`, plus v1.4 map script hooks (`OnScriptedTile`, `JoinMap`, `LeaveMap`) and NPC chat scripts.
   - `Scripts\Archangel\setup.ini`, `Scripts\Colors.txt`.
5. **Client `Data.ini`:** `[Settings]` (`LastAccount`, `LastPassword` (64-hex encrypted/hashed), `Maximize`, `Music`, `SFX`, `PM`, `SpellGFX`, `MusicType=.mp3`, `IP`, `Port=7234`, `Start`, `Help`, `Board`, `GHall`, `GCreate`, `News`), `[Safelist]` (`Loc1Name..Loc3Name`, `Secure=1`).
6. **Client `msg.pw`:** INI-style customizable client messages (`[SERVERDOWN]`, `[WAITTOPICKUPITEM]`, `[LOSTCONNECTION]`, `[WALKANDCAST]`, `[NOSPELL]`, `[MUSTSELECTSPELL]`, `[MUSTSELECTITEM]`, `[DELETECHARACTERCONFIRM]`, each with `Message=` and optional `Color=0..15`).
7. **Server `READ ME FIRST.txt` & `Versions.txt` — Confirmed Schema Deltas vs. MS 3.0.3:**
   - **INI entity files preserved** (`READ ME FIRST.txt`: *"import all of your .ini files (except for MOTD.ini)... account .ini files, Main.as, and map files"*).
   - **Tileset geometry:** Still **7 columns**, expanded from `7 × 255` to **`7 × 1000`** (`v1.2 #017`); graphics moved under client `GFX\` folder (`v1.3 #007` mentions `GFX` folder for spell GFX).
   - **Item & NPC pic caps:** Expanded from `255` to `1000` (`v1.3 #002–003`); max map items expanded from `20` to `255` (`v1.3 #003`).
   - **Added Tile Types** (numbers read from the tile checks in the compiled 1.4.2 server): `7` = damage (`Data1` HP, unless the armor in `Data2` is worn), `8` = heal (full recover), `10` = Warp2 (plays the warp sound), `11` = sign (stops players, `Data1` = number in `signs.ini`: `[SIGN1] Header, Line1..3`). `9` is the editor's "Set Sprite", which the server never tests for. Also a non-respawning map flag (`v1.2 #011`).
   - **Midgard Classic** has `7` = heal and `8` = kill instead.
   - **Added Shop/Item/Spell Fields:** Shops support 2-items-for-1 trades (`v1.4 #002`); items have Level requirement (`v1.4 #024`); spells have MP Used & Min MAGI (`v1.4 #025–026`).
   - **Banlist:** Converted to Microsoft Access `.mdb` database in v1.4 (`v1.4 #003`).
   - **Audio (`client\SFX\sounds explanation.txt` & `Data.ini`):**
     - Music supports `.raw`, `.wav`, `.mp2`, `.mp3`, `.ogg`, `.wma`, `.asf`, `.mid` (via `MusicType=` in `Data.ini`; `.mid` does not loop).
     - SFX are `.wav` files in `client\SFX\` with hardcoded names: `magic1..N.wav`, `SABER3.wav` (crit), `sword2.wav` (hit), `sword8.wav` (miss), `pain.wav`, `heal.wav`, `warp.wav`, `key.wav`, `gulp.wav`, `chant1.wav`, `blocked.wav`.
8. **Parsing Real PlayerWorlds `.dat` Maps:** Because PW 1.4.2 source is unavailable, the converter must fingerprint real PW `map<N>.dat` files using the MS 3.0.3 layout (`Name*20`, `Revision Long`, `Moral Byte`, …) and infer exact `sizeof(TileRec)` and header length by file-size factorization `(filesize - hdr - tail) / 192` (since 16×12 = 192 tiles) and periodicity probing (see Section 7.2).

---

### 3.3 Konfuze Classic (`konfuze_classic`) & Konfuze Debugged (`konfuze_debugged`)

- **Konfuze Classic (`konfuze_classic/ms303/`):** Direct MS 3.0.3 mod with:
  - Entity INIs relocated to `server\Core Files\` (`classes.ini`, `items.ini`, `npcs.ini`, `shops.ini`, `spells.ini`, `Configuration.ini`).
  - `MAX_MAP_NPCS = 10` (up from 5) → **`map<N>.dat` = 2,930 bytes** (+5B at end).
  - `ClassRec`: `MaleSprite` & `FemaleSprite` replace single `Sprite`.
  - `NpcRec`: adds `MaxHP` & `GiveEXP` in `modTypes.bas` (note: stock `SaveNpc` forgot to write them to `npcs.ini`!).
  - `ShopRec`: removes `FixesItems`; `PlayerInvRec` & `MapItemRec`: remove `Dur`.
- **Konfuze Debugged (`konfuze_debugged/`):** Major rewrite that introduced the **modern 9-layer dynamic map & binary entity format** inherited by Elysium and Eclipse Evolution:
  - Entities moved to per-record binary files: `items\item<N>.dat`, `npcs\npc<N>.dat`, `shops\shop<N>.dat`, `spells\spells<N>.dat`, `maps\map<N>.dat`.
  - `TileRec` expanded to 9 layers (`Ground, Mask, Anim, Mask2, M2Anim, Fringe, FAnim, Fringe2, F2Anim` as `Long`) + `String1..3` + `Light` + `GroundSet..F2AnimSet As Byte`.
  - `MapRec` uses `Name As String * 40`, `Music As String` (variable-length), and dynamic `Tile() As TileRec` saved via whole-UDT `Put #f, , Map(MapNum)` (18-byte descriptor!).

---

### 3.4 Elysium Diamond 3.2.0 & 3.3.0 (`elysiumdiamond_3.2.0`, `3.3.0`)

Source: `elysiumdiamond_3.2.0/Server/modTypes.bas`, `modDatabase.bas`, `modGeneral.bas`, `Client/modDirectX.bas`, `Client/modGameLogic.bas`, `Client/modSound.bas`. (3.3.0 only adds `PAPERDOLL_ON` / `SCROLLING_ON` runtime globals and 2 packet chars — **on-disk binary structs are 100% identical to 3.2.0**.)

#### Map Dimensions & Dynamic Limits (`Server/Data.ini`)
- `Data.ini` `[CONFIG]`: `Scrolling=0` → `MAX_MAPX=19, MAX_MAPY=13` (**20×14 tiles** — note Y is 13, not 14!). `Scrolling=1` → `MAX_MAPX=30, MAX_MAPY=30` (**31×31 tiles**).
- `Data.ini` `[MAX]`: `MAX_PLAYERS, MAX_ITEMS, MAX_NPCS, MAX_SHOPS, MAX_SPELLS, MAX_MAPS, MAX_MAP_ITEMS, MAX_GUILDS, MAX_GUILD_MEMBERS, MAX_EMOTICONS, MAX_LEVEL, MAX_PARTIES, MAX_PARTY_MEMBERS, MAX_SPEECH`.
- Hardcoded constants: `NAME_LENGTH = 20`, `MAX_MAP_NPCS = 15`, `MAX_TRADES = 66`, `MAX_NPC_DROPS = 10`, `MAX_INV = 24`, `MAX_PLAYER_SPELLS = 20`, `MAX_ARROWS = 100`, `MAX_SPEECH_OPTIONS = 20`, `MAX_FRIENDS = 20`.

#### Enums (`elysiumdiamond_3.2.0/Server/modTypes.bas`)
- **Map Morals:** `0=NONE`, `1=SAFE`, `2=NO_PENALTY`.
- **Tile Types (`TILE_TYPE_*`):** `0=WALKABLE`, `1=BLOCKED`, `2=WARP`, `3=ITEM`, `4=NPCAVOID`, `5=KEY`, `6=KEYOPEN`, `7=HEAL`, `8=KILL`, `9=SHOP`, `10=CBLOCK`, `11=ARENA`, `12=SOUND`, `13=SPRITE_CHANGE`, `14=SIGN`, `15=DOOR`, `16=NOTICE`, `17=CHEST`, `18=CLASS_CHANGE`, `19=SCRIPTED`, `20=NONE`.
- **Item Types:** `0..13` same as MS 3.0.3, plus `14=PET`.
- **Spell Types:** `0..5` same as MS 3.0.3, plus `6=PET` (replaced `GIVEITEM`).

#### Binary File Schemas (All Whole-UDT `Put #f, , Rec`)

1. **Maps (`maps\map<N>.dat`):**
   - `Name` (`String*40`), `Revision` (`Long`), `Moral` (`Byte`), `Up, Down, Left, Right` (`Long[4]`), `Music` (**var `String`**, `2+L`B), `BootMap` (`Long`), `BootX` (`Byte`), `BootY` (`Byte`), `Shop` (`Long`), `Indoors` (`Byte`) → **74B minimum pre-tile** (when `Music=""`).
   - **18-byte VB6 dynamic array descriptor** for `Tile(0 To MAX_MAPX, 0 To MAX_MAPY)`: `uint16(2), int32(W), int32(0), int32(H), int32(0)`.
   - `W × H` × `TileRec` in **row-by-row order** (`y` outer, `x` inner).
     - **`TileRec` (95B minimum when `String1..3=""`):**
       - 9 layer tile indices (`Long[9]`, 36B): `Ground, Mask, Anim, Mask2, M2Anim, Fringe, FAnim, Fringe2, F2Anim`
       - `Type` (`Byte`, 1B), `Data1, Data2, Data3` (`Long[3]`, 12B)
       - `String1, String2, String3` (**3 × var `String`**, `6+L1+L2+L3`B)
       - `Light` (`Long`, 4B)
       - 9 layer tileset indices (`Long[9]`, **36B — 4 bytes each, NOT `Byte`!**): `GroundSet, MaskSet, AnimSet, Mask2Set, M2AnimSet, FringeSet, FAnimSet, Fringe2Set, F2AnimSet`.
   - Post-tile tail (**195 bytes**): `Npc(1..15)` (`Long[15]`, 60B) + `NpcSpawn(1..15)` (`LocRec[15]`: `Used Byte, X Long, Y Long` = 9B × 15 = 135B).
   - Empty map size: **26,887B** (20×14) or **91,582B** (31×31).

2. **Items (`items\item<N>.dat` — 244 bytes):**
   `Name*20`, `Desc*150`, `Pic` (`Long`), `Type` (`Byte`), `Data1..3` (`Long[3]`), `StrReq, DefReq, SpeedReq, MagicReq, ClassReq` (`Long[5]`), `AccessReq` (`Byte`), `AddHP, AddMP, AddSP, AddStr, AddDef, AddMagi, AddSpeed, AddEXP, AttackSpeed` (`Long[9]`).
3. **NPCs (`npcs\npc<N>.dat` — 286 bytes):**
   `Name*20`, `AttackSay*100`, `Sprite, SpawnSecs` (`Long[2]`), `Behavior, Range` (`Byte[2]`), `STR, DEF, Speed, Magi, Big, MaxHp, Exp, SpawnTime, Speech` (`Long[9]`), `ItemNPC(1..10)` (`10 × (ItemNum Long, ItemValue Long, Chance Long)` = 120B).
4. **Shops (`shops\shop<N>.dat` — 6,557 bytes):**
   `Name*20`, `JoinSay*100`, `LeaveSay*100`, `FixesItems` (`Byte`), `TradeItem(1..6)` of `TradeItemsRec` (`6 × 66 × (GiveItem, GiveValue, GetItem, GetValue As Long)` = 6,336B).
5. **Spells (`spells\spells<N>.dat` — 69 bytes; note plural `spells<N>.dat`!):**
   `Name*20`, `ClassReq, LevelReq, MPCost, Sound, Type, Data1..3` (`Long[8]`), `Range` (`Byte`), `SpellAnim, SpellTime, SpellDone, AE` (`Long[4]`).
6. **Speeches (`speech\speech<N>.dat` — variable):**
   `Name` (var `String`), `num(0..20)` (`21` × `InvSpeechRec`: `Exit Byte, text var-Str, SaidBy Byte, Respond Byte, Script Long, Responces(1..3) of (text var-Str, GoTo Long, Exit Byte)`).
7. **INI Files:** `Classes\info.ini` (`[INFO] MaxClasses=3`) + `Classes\Class1..N.ini` (**1-based!**, `[CLASS]` with `Name, MaleSprite, FemaleSprite, str, DEF, SPEED, MAGI, MAP, X, Y, Locked`), `Arrows.ini`, `emoticons.ini`, `experience.ini`, `Accounts\<Login>.ini`.

#### Graphics & Audio (`elysiumdiamond_3.2.0`)
- **Directory:** `Client\GFX\` — `sprites.bmp`, `bigsprites.bmp`, `items.bmp`, `emoticons.bmp`, `spells.bmp`, `arrows.bmp`, `tiles0.bmp`..`tiles6.bmp` (`ExtraSheets = 6`; **`tiles6.bmp`** is the night/lighting overlay!).
- **Color Key:** Top-left pixel `(0,0)` (`SetMaskColorFromPixel Surf, 0, 0`).
- **Tilesets:** **14 columns** (`TilesInSheets = 14`), `32×32` px.
- **Items (`items.bmp`):** **6 columns** (`col = Pic Mod 6`, `row = Pic \ 6`), `32×32` px.
- **Sprites (`sprites.bmp`):** 12 frames/row (`Dir * 3 + Anim`, `DIR_UP=0, DIR_DOWN=1, DIR_LEFT=2, DIR_RIGHT=3`), configurable `SIZE_X × SIZE_Y` (typically `32×32` or `32×64`, rendered in two passes: `BltPlayer` bottom `PIC_Y` + `BltPlayerTop` upper `SIZE_Y - PIC_Y`).
- **Audio:** DirectMusic7 (`Music\<Song>`, `.mid`) + DirectSound7 (`SFX\<Sound>`, `.wav`).

---

## 4. Family B: Total Eclipse 1.0, Eclipse Evolution 1.0 / 2.7, & Eclipse Stable

### 4.1 Total Eclipse 1.0 (`eclipsetotal_1.0`) & Eclipse Evolution 1.0 (`eclipseevolution_1.0`)

- **Total Eclipse 1.0** was closed-source; its shipped `Server\Data.ini`, `Classes\Class0..3.ini` (**0-based!**), `Stats.ini`, `Tiles.ini`, `Arrows.ini`, `elements.ini`, `emoticons.ini`, `experience.ini`, and `Scripts\Main.txt` match **Eclipse Evolution 1.0** (the open-source continuation). Note TE 1.0 `Data.ini` uses `32x64 = 1` (later renamed `SpriteSize=1` in EE 2.7) and `PaperDoll = 0`.
- **Eclipse Evolution 1.0 binary record deltas vs. EE 2.7:**
  - `MapRec`: `Name*40` (vs `*20`), `Revision/Up/Down/Left/Right/BootMap/Shop` as `Long` (vs `Integer`), `Npc(1..15) As Long`, NO `SpawnX`/`SpawnY`/`Scrolling`/`Weather`, ends with `Owner As String`. `TileRec` already uses `GroundSet..F2AnimSet As Byte` (68B min, identical to EE 2.7!).
  - `ItemRec` = **252 bytes** (lacks `MagicReq`, `TwoHanded`; `Stackable` & `Bound` are `Long` instead of `Byte`).
  - `NpcRec` = **286 bytes** (lacks `SPRITESIZE As Byte`).
  - `ShopRec` = **7,613 bytes** (old `TradeItem(1..7)` × 66 × 16B layout, replaced in EE 2.7 by `ShopItemRec`).

---

### 4.2 Eclipse Evolution 2.7 (`eclipseevolution_2.7`)

Source: `eclipseevolution_2.7/Server/Source/modConstants.bas`, `modTypes.bas`, `modDatabase.bas`, `modGeneral.bas`, `Client/Source/modDirectX.bas`, `modGameLogic.bas`, `modGameEditor.bas`, `modSound.bas`.

#### Map Dimensions & Constants
- `Server\Data.ini` `[CONFIG]`:
  - `Scrolling=0` → `MAX_MAPX=19, MAX_MAPY=14` (**20×15 tiles**).
  - `Scrolling=1` → `MAX_MAPX=ScrollX, MAX_MAPY=ScrollY` (default `ScrollX=30, ScrollY=30` → **31×31 tiles**).
  - `SpriteSize`: `0` = `32×32`, `1` = `32×64`, `2` = `64×64`; `PaperDoll`: `0` or `1`; `Custom`: `0` or `1` (head/body/legs customizer).
- Hardcoded: `NAME_LENGTH = 20`, `MAX_CHARS = 3`, `MAX_INV = 24`, `MAX_BANK = 50`, `MAX_MAP_NPCS = 15`, `MAX_PLAYER_SPELLS = 20`, `MAX_NPC_DROPS = 10`, `MAX_SHOP_ITEMS = 25`, `MAX_ARROWS = 100`.

#### Exact Enum Tables (`eclipseevolution_2.7/Server/Source/modConstants.bas`)

**Map Morals:** `0=NONE`, `1=SAFE`, `2=NO_PENALTY`, `3=HOUSE`.

**Tile Attributes (`TILE_TYPE_*`) & Data Bindings (verified from `modGameEditor.bas`):**

| Value | Constant | `Data1` / `Data2` / `Data3` | `String1` / `String2` / `String3` |
| :---: | :--- | :--- | :--- |
| `0` | `WALKABLE` | — | — |
| `1` | `BLOCKED` | — | — |
| `2` | `WARP` | `Data1=Map`, `Data2=X`, `Data3=Y` | — |
| `3` | `ITEM` | `Data1=ItemNum`, `Data2=Amount` | — |
| `4` | `NPCAVOID` | — | — |
| `5` | `KEY` | `Data1=KeyItemNum`, `Data2=TakeKey (0/1)` | — |
| `6` | `KEYOPEN` | `Data1=TargetX`, `Data2=TargetY` | `String1=OpenMessage` |
| `7` | `HEAL` | — (full heal) | — |
| `8` | `KILL` | — (instant kill) | — |
| `9` | `SHOP` | `Data1=ShopNum` | — |
| `10` | `CBLOCK` | `Data1..3=AllowedClass1..3` (0-based class numbers) | — |
| `11` | `ARENA` | `Data1=RespawnMap`, `Data2=X`, `Data3=Y` | — |
| `12` | `SOUND` | — | `String1=SoundFileName` |
| `13` | `SPRITE_CHANGE` | `Data1=SpriteID`, `Data2=ItemID`, `Data3=Price` | — |
| `14` | `SIGN` | — | `String1..3=SignLine1..3` |
| `15` | `DOOR` | — | — |
| `16` | `NOTICE` | — | `String1=Title`, `String2=Text`, `String3=SoundFile` |
| `17` | `CHEST` | — | — |
| `18` | `CLASS_CHANGE` | `Data1=NewClass`, `Data2=RequiredClass` (0-based, `-1` = any) | — |
| `19` | `SCRIPTED` | `Data1=ScriptCaseNum` | — |
| `20` | *(commented: `NPC_SPAWN`)* | unused | — |
| `21` | `HOUSE` | `Data1=Price`, `Data2=ItemID` | `String1=HouseOwner` |
| `22` | *(commented: `CANON`)* | unused | — |
| `23` | `BANK` | — | — |
| `24` | *(commented: `SKILL`)* | unused | — |
| `25` | `GUILDBLOCK` | — | `String1=GuildName` |
| `26` | `HOOKSHOT` | — | — |
| `27` | `WALKTHRU` | — | — |
| `28` | `ROOF` | — | `String1=RoofGroupId` |
| `29` | `ROOFBLOCK` | — | `String1=RoofGroupId` |
| `30` | `ONCLICK` | `Data1=ScriptCaseNum` | — |
| `31` | `LOWER_STAT` | `Data1..3` = HP, MP, SP to take away | `String1=Message` |

Eight Destinies has `20` = `NPC_SPAWN` (`Data1` = NPC, `Data2` = how many, `Data3` = radius) and `21` = `ARROWPASS`, which stops players and lets arrows through.

**Item Types (`ITEM_TYPE_*`):**
`0=NONE`, `1=WEAPON`, `2=TWO_HAND`, `3=ARMOR`, `4=HELMET`, `5=SHIELD`, `6=LEGS`, `7=RING`, `8=NECKLACE`, `9=POTIONADDHP`, `10=POTIONADDMP`, `11=POTIONADDSP`, `12=POTIONSUBHP`, `13=POTIONSUBMP`, `14=POTIONSUBSP`, `15=KEY`, `16=CURRENCY`, `17=SPELL`, `18=SCRIPTED`.
**Before 2.5** (Total Eclipse, Evolution 1.0 and 2.4) there is no `TWO_HAND`, so every number from `2` on is one lower. Items of 2.4 and of the 2.5 beta are both 250 bytes long, so the file size does not tell them apart.

**NPC Behaviors (`NPC_BEHAVIOR_*`):**
`0=ATTACKONSIGHT`, `1=ATTACKWHENATTACKED`, `2=FRIENDLY`, `3=SHOPKEEPER`, `4=GUARD`, `5=SCRIPTED`.

**Spell Types (`SPELL_TYPE_*`):**
`0=ADDHP`, `1=ADDMP`, `2=ADDSP`, `3=SUBHP`, `4=SUBMP`, `5=SUBSP`, `6=GIVEITEM` (and `SPELL_TYPE_SCRIPTED = 6` — duplicate constant value in EE 2.7!).

#### Binary File Schemas (All Whole-UDT `Put #f, , Rec`)

1. **Maps (`maps\map<N>.dat`):**
   - **Pre-Tile Header (40B minimum when `music=""`):**

     | Offset | Size | Type | Field |
     | :---: | :---: | :--- | :--- |
     | `0` | 20 | `String * 20` | `Name` |
     | `20` | 2 | `Integer` | `Revision` |
     | `22` | 1 | `Byte` | `Moral` |
     | `23` | 8 | `Integer[4]` | `Up, Down, Left, Right` |
     | `31` | `2+L` | var `String` | `music` (`uint16 len` + filename) |
     | `+0` | 2 | `Integer` | `BootMap` |
     | `+2` | 1 | `Byte` | `BootX` |
     | `+3` | 1 | `Byte` | `BootY` |
     | `+4` | 2 | `Integer` | `Shop` |
     | `+6` | 1 | `Byte` | `Indoors` |

   - **Dynamic Array Descriptor (18 bytes):** `uint16(2), int32(W), int32(0), int32(H), int32(0)`.
   - **Tiles (`W × H` × `TileRec`, row-by-row: `y` outer, `x` inner):**
     - **`TileRec` (68B minimum when `String1..3=""`):**
       - `Ground, Mask, Anim, Mask2, M2Anim, Fringe, FAnim, Fringe2, F2Anim` (`Long[9]`, 36B)
       - `Type` (`Byte`, 1B), `Data1, Data2, Data3` (`Long[3]`, 12B)
       - `String1, String2, String3` (3 × var `String`, `6 + L1 + L2 + L3`B)
       - `Light` (`Long`, 4B)
       - `GroundSet, MaskSet, AnimSet, Mask2Set, M2AnimSet, FringeSet, FAnimSet, Fringe2Set, F2AnimSet` (`Byte[9]`, **9B**).
   - **Post-Tile Tail (65B minimum when `Owner=""`):**
     - `NPC(1..15)` (`Integer[15]`, 30B)
     - `SpawnX(1..15)` (`Byte[15]`, 15B)
     - `SpawnY(1..15)` (`Byte[15]`, 15B)
     - `Owner` (var `String`, `2 + L`B)
     - `Scrolling` (`Byte`, 1B)
     - `Weather` (`Integer`, 2B)
   - Empty map file size: **20,523B** (20×15) or **65,471B** (31×31).

2. **Items (`items\item<N>.dat` — 254 bytes):**
   `Name*20`, `Desc*150`, `Pic` (`Long`), `Type` (`Byte`), `Data1..3` (`Long[3]`), `StrReq, DefReq, SpeedReq, MagicReq, ClassReq` (`Long[5]`), `AccessReq` (`Byte`), `addHP, addMP, addSP, AddStr, AddDef, AddMagi, AddSpeed, AddEXP, AttackSpeed, Price` (`Long[10]`), `Stackable` (`Byte`), `Bound` (`Byte`), `TwoHanded` (`Long`).
3. **NPCs (`npcs\npc<N>.dat` — 287 bytes):**
   `Name*20`, `AttackSay*100`, `Sprite, SpawnSecs` (`Long[2]`), `Behavior, Range` (`Byte[2]`), `STR, DEF, Speed, Magi, Big, MAXHP, Exp, SpawnTime` (`Long[8]`), `ItemNPC(1..10)` (`10 × 12B = 120B`), `Element` (`Long`), `SPRITESIZE` (`Byte`).
4. **Shops (`shops\shop<N>.dat` — 175 bytes in EE 2.7):**
   `Name*20`, `FixesItems, BuysItems, ShowInfo` (`Byte[3]`), `ShopItem(1..25)` of `ShopItemRec` (`ItemNum Integer, Price Integer, Amount Integer` = 6B × 25 = 150B), `CurrencyItem` (`Integer`).
5. **Spells (`spells\spells<N>.dat` — 77 bytes):**
   `Name*20`, `ClassReq, LevelReq, MPCost, Sound, Type, Data1..3` (`Long[8]`), `Range` (`Byte`), `SpellAnim, SpellTime, SpellDone, AE, Big, Element` (`Long[6]`).
6. **Accounts & Characters:**
   - `Accounts\<Login>_Info.ini`: `[ACCESS]` (`Login, Password, Email`, optional `verified`).
   - `Accounts\<Login>\Char1..3.dat`: Binary `PlayerRec` (whole-UDT `Put`), includes variable `Guild As String` at offset 20, 7 equipment slots (`Integer`), `Inv(1..24)` (`PlayerInvRec`: `num Integer, Value Long, Dur Integer` = 8B), `Spell(1..20)` (`Integer`), `Bank(1..50)` (`BankRec` = 8B), `Map Integer, X Byte, Y Byte, Dir Byte, TargetNPC Integer, Head/Body/Leg Integer, PAPERDOLL Byte, MAXHP/MAXMP/MAXSP Long`.

#### INI & SadScript Formats (`eclipseevolution_2.7`)
- **`Server\Classes\Class0.ini .. Class<N>.ini` (0-based, sequential probe until missing!):** `[CLASS]` with `Name, MaleSprite, FemaleSprite, Desc, STR, DEF, SPEED, MAGI, MAP, X, Y, Locked`. *(Bug in EE 2.7 `LoadClasses`: default generator writes `Description=` while loader reads `Desc=`!)*
- **`Server\Stats.ini`:** `[HP]`, `[MP]`, `[SP]` each with `AddPerLevel, AddPerStr, AddPerDef, AddPerMagi, AddPerSpeed`.
- **`Server\Elements.ini`:** `[ELEMENTS]` `ElementName0..N, ElementStrong0..N, ElementWeak0..N`.
- **`Server\Arrows.ini`:** `[Arrow1..100]` `ArrowName, ArrowPic, ArrowRange, ArrowAmount`.
- **`Server\Emoticons.ini`:** `[EMOTICONS]` `Emoticon0..N, EmoticonC0..N`.
- **`Server\Experience.ini`:** `[EXPERIENCE]` `Exp1..MAX_LEVEL`.
- **`Server\Scripts\Main.txt` (SadScript — VBScript executed by `MSScriptControl`):**
  Key lifecycle/gameplay subs: `OnServerLoad`, `OnScriptReload`, `OnNewChar`, `JoinGame`, `LeftGame`, `PlayerLevelUp`, `UsingStatPoints`, `OnAttack`, `OnArrowHit`, `PlayerHit`, `ScriptedTile(Index, Script)`, `OnClick(Index, Script)`, `ScriptedSpell(Index, Script)`, `ScriptedNPC(Index, Script)`, `ScriptedItem(Index, Script)`, `OnMapLoad`, `OnNPCDeath`, `OnPVPDeath`, `OnArenaDeath`, `OnDeath`, `Commands(Index)`, `HotScript(Index, KeyID)`, `MenuScripts`.

---

### 4.3 Eclipse Stable (`eclipsestable`) — Exact Deltas vs. EE 2.7

Verified by direct `diff` of `eclipsestable/Server/Source/` against `eclipseevolution_2.7/Server/Source/`:
1. **`ShopItemRec` WIDENED TO `Long` (CRITICAL BINARY TRAP!):**
   - `ItemNum As Long`, `Price As Long`, `Amount As Long` (12B/slot instead of 6B).
   - **`shops\shop<N>.dat` = 325 bytes** (vs. **175 bytes** in EE 2.7!).
2. **`PlayerRec` VERSIONED HEADER (`Char1..3.dat`):**
   - Prepends 4 bytes before `Name*20`: `Vflag As Byte (= 128)`, `Ver As Byte (= 2)`, `SubVer As Byte (= 8)`, `Rel As Byte (= 0)`.
   - Widens `X As Integer`, `Y As Integer` (2B each instead of `Byte`).
   - On load, if first byte `Vflag <> 128`, Eclipse Stable falls back to `V000PlayerRec` (exact EE 2.7 layout).
3. **`MapRec`, `TileRec`, `ItemRec`, `NpcRec`, `SpellRec`:** **100% byte-identical** to EE 2.7!
4. **`Data.ini`:** Adds `GameVersion=1.1`, `WalkFix=0`, `MAX_STAT=30`, `MAX_BANKSLOTS=30`.
5. **Scripting:** Supports modular **`Scripts\Main.ess`** (`#include` directives loading `Scripts\Events\`, `Scripts\Functions\`, `Scripts\Modules\`) alongside legacy `Main.txt`.
6. **`Big-Client`:** Identical data/rendering schemas with a larger viewport form (`picScreen`).

---

### 4.4 Family B Graphics & Audio Layouts

Verified from `eclipseevolution_2.7/Client/Source/modDirectX.bas`, `modGameLogic.bas`, `modSound.bas`:
- **Directory:** `Client\GFX\` — `Tiles0.bmp`..`Tiles10.bmp`, `Sprites.bmp`, `BigSprites.bmp`, `Items.bmp`, `Spells.bmp`, `BigSpells.bmp`, `Arrows.bmp`, `Emoticons.bmp`, plus (if `Custom=1`) `heads.bmp`, `bodys.bmp`, `legs.bmp`.
- **Color Key:** Top-left pixel `(0,0)` on every surface (`SetMaskColorFromPixel Surf, 0, 0`).
- **Tilesets (`Tiles0..10.bmp`):** **14 columns** (`TilesInSheets = 14`, `ExtraSheets = 10`), `32×32` px.
  - **`Tiles10.bmp` is special:** Used for `Night()` light masks (`vbSrcAnd` ROP, default darkness tile index `31`), weather particles (rain at col 6, snow at tile 14), and speech-bubble 9-slice tiles!
- **Character Sprites (`Sprites.bmp`):** Mega-sheet, **12 frames per row** (`Left = (Dir * 3 + Anim) * 32`), `Dir`: `0=Up, 1=Down, 2=Left, 3=Right`; `Anim`: `0=Stand, 1=Walk, 2=Attack`:
  - `SpriteSize = 0`: `32×32` px per frame (`Top = Sprite * 32`).
  - `SpriteSize = 1`: `32×64` px per frame (`Top = Sprite * 64`; drawn split: bottom 32px in `BltPlayer`, top 32px in `BltPlayerTop` above fringe/entities).
  - `BigSprites.bmp` (`Npc.Big = 1`): `64×64` px per frame (`Top = Sprite * 64`, `Left = (Dir * 3 + Anim) * 64`, 12 frames = 768 px wide).
- **Items & Paperdoll (`Items.bmp` — DUAL-MODE TRAP!):**
  - Ground/inventory icon: **6-column grid** of `32×32` tiles (`Top = (Pic \ 6) * 32`, `Left = (Pic Mod 6) * 32`).
  - When `PaperDoll = 1` in `Data.ini`: **`Items.bmp` is ALSO blitted directly as the paperdoll overlay sheet** using `Top = Item.Pic * 64 (+ 32 for lower half)` and `Left = (Dir * 3 + Anim) * 32`! (Equipped items draw in Z-order: behind body when `DIR_UP`, in front otherwise.)
- **Spells (`Spells.bmp` / `BigSpells.bmp`):** 1 spell per row (`Top = SpellAnim * 32`, frames horizontally `Left = Frame * 32`). `BigSpells.bmp`, for spells with `Big = 1`, has pictures of 96x96. Twelve frames, `SpellTime` milliseconds for each, `SpellDone` repeats. With 0 repeats nothing is shown (`modDirectX.bas` `BltSpell`).
- **Audio:** Uses `VBMP.VBMPlayer` OCX (DirectShow/MCI wrapper supporting `.mid`, `.mp3`, `.wav`, `.ogg`, `.wma` and `http://` streams):
  - `Client\Music\<Map.music>` (BGM)
  - `Client\SFX\<Sound>` (SFX)
  - `Client\BGS\<Sound>` (BGS — note EE 2.7 `PlayBGS` has a famous bug checking `FileExists("\SFX\" & Sound)` before playing `\BGS\`!).

---

## 5. Family C: Eclipse Origins 2.0–4.3.2, Crystalshire DE, & Eclipse Worlds 1.2.7

> **Note on Ancestor (`ms4dmba`):** Mirage Source 4 (`ms4dmba/Server/Src/modDatabase.bas`) introduced the field-by-field `SaveMap` with `For x = 0 To MaxX: For y = 0 To MaxY: Put #F, , Map(MapNum).Tile(x, y)` (column-by-column, NO 18-byte descriptor). Robin Perris built Eclipse Origins directly on this architecture.

### 5.1 Eclipse Origins 2.0 (`eclipseorigins_2.0`)

Source: `eclipseorigins_2.0/server/src/modConstants.bas`, `modEnumerations.bas`, `modTypes.bas`, `modDatabase.bas`, `client/src/modDirectDraw7.bas`, `modSound.bas`.

#### Core Constants & Enums
- `NAME_LENGTH = 20`, `ACCOUNT_LENGTH = 12`, `MAX_MAPS = 100`, default `MAX_MAPX = 14`, `MAX_MAPY = 11` (**15×12 tiles**), `PIC_X = 32`, `PIC_Y = 32`
- `MAX_ITEMS = 255`, `MAX_NPCS = 255`, `MAX_ANIMATIONS = 255`, `MAX_SHOPS = 50`, `MAX_SPELLS = 255`, `MAX_RESOURCES = 100`, `MAX_MAP_NPCS = 30`, `MAX_TRADES = 30`, `MAX_INV = 35`, `MAX_PLAYER_SPELLS = 35`, `MAX_BANK = 99`, `MAX_HOTBAR = 12`
- **`MapLayer` (1-based, 5 layers):** `1=Ground, 2=Mask, 3=Mask2, 4=Fringe, 5=Fringe2`
- **`Stats` (1-based, 5 stats):** `1=Strength, 2=Endurance, 3=Intelligence, 4=Agility, 5=Willpower`
- **`Vitals` (1-based, 2 vitals):** `1=HP, 2=MP`
- **`Equipment` (1-based, 4 slots):** `1=Weapon, 2=Armor, 3=Helmet, 4=Shield`
- **Map Morals:** `0=NONE`, `1=SAFE`
- **Directions:** `0=DIR_UP`, `1=DIR_DOWN`, `2=DIR_LEFT`, `3=DIR_RIGHT`
- **`DirBlock` Bitmask (`Byte` on every `TileRec` — OFF-BY-ONE BIT TRAP!):**
  Verified from `modPlayer.bas` lines 286–387 (`isDirBlocked(Tile.DirBlock, DIR_* + 1)` using `2 ^ Dir`):
  - **Bit 0 (`0x01`):** UNUSED!
  - **Bit 1 (`0x02`):** Blocked UP (`DIR_UP + 1 = 1` → `2^1`)
  - **Bit 2 (`0x04`):** Blocked DOWN (`DIR_DOWN + 1 = 2` → `2^2`)
  - **Bit 3 (`0x08`):** Blocked LEFT (`DIR_LEFT + 1 = 3` → `2^3`)
  - **Bit 4 (`0x10`):** Blocked RIGHT (`DIR_RIGHT + 1 = 4` → `2^4`)
- **Tile Types (`TILE_TYPE_*`) & Data Bindings (`modGameEditors.bas`):**

| Value | Constant | `Data1` | `Data2` | `Data3` |
| :---: | :--- | :--- | :--- | :--- |
| `0` | `WALKABLE` | — | — | — |
| `1` | `BLOCKED` | — | — | — |
| `2` | `WARP` | `MapNum` | `X` | `Y` |
| `3` | `ITEM` | `ItemNum` | `Amount` | — |
| `4` | `NPCAVOID` | — | — | — |
| `5` | `KEY` | `KeyItemNum` | `TakeKey (0/1)` | — |
| `6` | `KEYOPEN` | `DoorX` | `DoorY` | — |
| `7` | `RESOURCE` | `ResourceNum` | — | — |
| `8` | `DOOR` | `WarpMap` | `WarpX` | `WarpY` |
| `9` | `NPCSPAWN` | `MapNpcSlot` | `Dir` | — |
| `10` | `SHOP` | `ShopNum` | — | — |
| `11` | `BANK` | — | — | — |
| `12` | `HEAL` | `VitalType (1=HP,2=MP)` | `Amount` | — |
| `13` | `TRAP` | `Damage` | — | — |
| `14` | `SLIDE` | `Direction (0..3)` | — | — |

- **Item Types (`ITEM_TYPE_*`):** `0=NONE, 1=WEAPON, 2=ARMOR, 3=HELMET, 4=SHIELD, 5=CONSUME, 6=KEY, 7=CURRENCY, 8=SPELL` (`Data1=SpellNum` for Spell, `Data2=Damage/Defense` for Weapon/Armor).
- **NPC Behaviors (`NPC_BEHAVIOUR_*`):** `0=ATTACKONSIGHT, 1=ATTACKWHENATTACKED, 2=FRIENDLY, 3=SHOPKEEPER, 4=GUARD`.
- **Spell Types (`SPELL_TYPE_*`):** `0=DAMAGEHP, 1=DAMAGEMP, 2=HEALHP, 3=HEALMP, 4=WARP`.
- **Units:** `CastTime`, `CDTime`, `Duration`, `Interval`, `StunDuration` and a resource's `RespawnTime` are in seconds. A weapon's `Speed` is in milliseconds, and its `Data3` is the tool number (1 hatchet, 2 fishing rod, 3 pickaxe).
- **`DropChance`:** one in N, as in Mirage. Origins 4 rolls its ten `DropChances` as percentages and no longer reads the single drop. Crystalshire, Skywyre and Eclipse Worlds store a fraction from 0 to 1.

#### Binary File Schemas (`eclipseorigins_2.0/server/src/modDatabase.bas`)

1. **Maps (`server\data\maps\map<N>.dat` AND client cache `client\data files\maps\map<N>.map` — IDENTICAL FORMAT!):**
   Written field-by-field (**NO dynamic array descriptor!**):
   - **Header (69 bytes):**

     | Offset | Size | Type | Field |
     | :---: | :---: | :--- | :--- |
     | `0` | 20 | `String * 20` | `Name` |
     | `20` | 20 | `String * 20` | `Music` |
     | `40` | 4 | `Long` | `Revision` |
     | `44` | 1 | `Byte` | `Moral` |
     | `45` | 16 | `Long[4]` | `Up, Down, Left, Right` |
     | `61` | 4 | `Long` | `BootMap` |
     | `65` | 1 | `Byte` | `BootX` |
     | `66` | 1 | `Byte` | `BootY` |
     | `67` | 1 | `Byte` | `MaxX` (inclusive; width = `MaxX + 1`) |
     | `68` | 1 | `Byte` | `MaxY` (inclusive; height = `MaxY + 1`) |

   - **Tiles (`(MaxX+1) × (MaxY+1)` × 74 bytes, COLUMN-BY-COLUMN: `x` outer `0..MaxX`, `y` inner `0..MaxY`!):**
     - **`TileRec` (74 bytes):**
       - `Layer(1..5)` of `TileDataRec` (`x Long, y Long, Tileset Long` = 12B × 5 = 60B). **Note:** In EO 2.0 / 2.3 ONLY, `(x=0, y=0)` is NEVER rendered even if `Tileset > 0` (`modDirectDraw7.bas:560`: `(.Layer(i).x > 0 Or .Layer(i).y > 0)`). EO 3.0+, EO 4.x, Crystalshire DE/Updated, Skywyre 3, Final Frontier, and Eclipse Worlds 1.2.7 DO render `(0,0)` whenever `Tileset > 0`.
       - `Type` (`Byte`, 1B), `Data1, Data2, Data3` (`Long[3]`, 12B), `DirBlock` (`Byte`, 1B).
   - **Map NPCs (120 bytes):** `Npc(1..30)` (`Long[30]`).
   - Exact file size formula: `69 + (MaxX + 1) * (MaxY + 1) * 74 + 120` (default 15×12 = **13,509 bytes**).

2. **Items (`data\items\item<N>.dat` — 374 bytes, whole-UDT `Put`):**
   `name*20`, `Desc*255`, `Sound*20`, `Pic` (`Long`), `Type` (`Byte`), `Data1..3` (`Long[3]`), `ClassReq, AccessReq, LevelReq` (`Long[3]`), `Mastery` (`Byte`), `price` (`Long`), `Add_Stat(1..5)` (`Byte[5]`), `Rarity` (`Byte`), `Speed, Handed` (`Long[2]`), `BindType` (`Byte`), `Stat_Req(1..5)` (`Byte[5]`), `Animation, Paperdoll, AddHP, AddMP, AddEXP, CastSpell` (`Long[6]`), `instaCast` (`Byte`).
3. **NPCs (`data\npcs\npc<N>.dat` — 187 bytes, whole-UDT `Put`):**
   `name*20`, `AttackSay*100`, `Sound*20`, `Sprite, SpawnSecs` (`Long[2]`), `Behaviour, Range` (`Byte[2]`), `DropChance, DropItem, DropItemValue` (`Long[3]`), `Stat(1..5)` (`Byte[5]`), `HP, exp, Animation, Damage, Level` (`Long[5]`).
4. **Shops (`data\shops\shop<N>.dat` — 504 bytes, whole-UDT `Put`):**
   `name*20`, `BuyRate` (`Long`), `TradeItem(1..30)` of `(Item, ItemValue, costitem, costvalue As Long)` (`30 × 16B = 480B`).
5. **Spells (`data\spells\spells<N>.dat` — 368 bytes, whole-UDT `Put`; note plural `spells<N>.dat`!):**
   `name*20`, `Desc*255`, `Sound*20`, `Type` (`Byte`), `MPCost, LevelReq, AccessReq, ClassReq, CastTime, CDTime, Icon, Map, x, y` (`Long[10]`), `Dir` (`Byte`), `Vital, Duration, Interval` (`Long[3]`), `Range` (`Byte`), `IsAoE` (`Boolean`, 2B), `AoE, CastAnim, SpellAnim, StunDuration` (`Long[4]`).
6. **Resources (`data\resources\resource<N>.dat` — 111 bytes, whole-UDT `Put`):**
   `name*20`, `SuccessMessage*20`, `EmptyMessage*20`, `Sound*20`, `ResourceType` (`Byte`), `ResourceImage, ExhaustedImage, ItemReward, ToolRequired, health, RespawnTime` (`Long[6]`), `Walkthrough` (`Boolean`, 2B), `Animation` (`Long`).
7. **Animations (`data\animations\animation<N>.dat` — 72 bytes, whole-UDT `Put`):**
   `name*20`, `Sound*20`, `Sprite(0..1)` (`Long[2]`), `Frames(0..1)` (`Long[2]`), `LoopCount(0..1)` (`Long[2]`), `LoopTime(0..1)` (`Long[2]`). *(Index `0` = below player/ground layer, `1` = above player/fringe layer!)*
8. **Accounts (`data\accounts\<Login>.bin` — 580 bytes) & Banks (`data\banks\<Login>.bin` — 792 bytes):**
   Whole-UDT `Put` of `PlayerRec` (single character per account!) and `BankRec` (`99 × (Num Long, Value Long)`).
9. **INI Files:**
   - `data\classes.ini`: `[INIT] MaxClasses=2`, `[CLASS1..N]` (**1-based!**) with `Name`, `MaleSprite=1,2` (comma-separated list!), `FemaleSprite=2,3`, `Strength, Endurance, Intelligence, Agility, Willpower`, `StartItemCount`, `StartItem1..K`, `StartValue1..K`, `StartSpellCount`, `StartSpell1..K`. *(Note EO 2.0/2.3 `SaveClasses` bug writes `Maleprite`/`Femaleprite` when auto-creating!)*
   - `data\options.ini`: `[OPTIONS]` (`Game_Name, Port, MOTD, Website`).
   - `client\data files\config.ini`: `[Options]` (`Game_Name, Username, Password, SavePass, IP, Port, MenuMusic, Music, Sound, Debug`).

---

### 5.2 Eclipse Origins 2.3 (`eclipseorigins_2.3`) — Exact Deltas vs. EO 2.0

1. **`MapRec.Music` widened from 20B to 40B** (`MUSIC_LENGTH = 40`):
   - Map header grows from **69B → 89B**.
   - Map size formula: `89 + (MaxX + 1) * (MaxY + 1) * 74 + 120` (default 15×12 = **13,529 bytes**).
2. **`PlayerRec` (`accounts\<Login>.bin`):** Appends `Switches(0 To 1000) As Byte` (1001B) + `Variables(0 To 1000) As Long` (4004B) → **5,585 bytes**.
3. **Companion Event File (`data\maps\map<N>_eventdata.dat`):** Despite its `.dat` extension, it is a plain **Windows INI file**:
   - `[Events] EventCount=<K>`
   - `[Event<i>]` (`Name, Global, x, y, PageCount`)
   - `[Event<i>Page<p>]` (conditions `chkVariable/Switch/HasItem/SelfSwitch`, graphic `GraphicType, Graphic, GraphicX/Y/X2/Y2`, movement `MoveType, MoveSpeed, MoveFreq, IgnoreMoveRoute, RepeatMoveRoute, MoveRouteCount, MoveRoute<r>Index/Data1..6`, flags `WalkAnim, DirFix, WalkThrough, ShowName, Trigger, Position`, `CommandListCount`)
   - `[Event<i>Page<p>CommandList<c>]` (`CommandCount, ParentList`)
   - `[Event<i>Page<p>CommandList<c>Command<m>]` (`Index, Text1..5, Data1..6, ConditionalBranch.*, MoveRouteCount, ...`).
4. **Items, NPCs, Shops, Spells, Resources, Animations:** **100% byte-identical** to EO 2.0!

---

### 5.3 Eclipse Origins 3.0 (`eclipseorigins_3.0`) — Exact Deltas vs. EO 2.3

1. **Map Header expands from 89B → 165B:**
   - Adds `BGS As String * 40` immediately after `Music*40` (at offset `60..99`).
   - Adds 9 `Long`s (36 bytes) immediately after `BootY` (before `MaxX`): `Weather, WeatherIntensity, Fog, FogSpeed, FogOpacity, Red, Green, Blue, Alpha`. Despite its name, `FogOpacity` is how *transparent* the fog is (`255 - FogOpacity` is drawn). Only Eclipse Worlds stores the opacity itself.
2. **`TileRec` expands from 74B → 81B minimum (VARIABLE-LENGTH!):**
   - Adds `Autotile(1 To 5) As Byte` (5B) immediately after `Layer(1..5)`.
   - Adds **`Data4 As String`** (variable-length `uint16 len + bytes`, 2B when empty) between `Data3` and `DirBlock`!
3. **Map NPCs expand from 120B → 240B (INTERLEAVED!):**
   ```vb
   For x = 1 To 30
       Put #F, , Map(mapnum).Npc(x)           ' Long (4B)
       Put #F, , Map(mapnum).NpcSpawnType(x)  ' Long (4B)
   Next
   ```
   - Empty 15×12 map (with all `Data4=""`) = `165 + 180*81 + 240` = **14,985 bytes**.
4. **New Tile Type:** `TILE_TYPE_SOUND = 15` (`Data4` stores sound filename!). The Final Frontier, a fork of 3.0, adds `TILE_TYPE_PLAYERSPAWN = 16`: clicking it from beside makes it the player's own respawn place.
5. **Autotile Enum Values (`Autotile(layer)`):** `0=NONE`, `1=NORMAL` (RMXP 2×3), `2=FAKE` (animated normal), `3=ANIM` (3-frame animated), `4=CLIFF`, `5=WATERFALL`.
6. **Renderer & Audio Upgrade:** DirectX 8 (`modDirectDraw7.bas` renamed internally to DX8 textures), **`GFX_EXT = ".png"`** with native PNG alpha, **FMOD** (`fmod.dll`: `FMUSIC_LoadSong` for `.mid`, `FSOUND_Stream_Open` for `.mp3/.ogg/.wav`).
7. **Items, NPCs, Shops, Spells, Resources, Animations:** **100% byte-identical** to EO 2.0/2.3!

---

### 5.4 Eclipse Origins 4.2.2 & 4.3.2 (`eclipseorigins_4.2.2`, `4.3.2`) — Exact Deltas vs. EO 3.0

1. **Map File Appends `ExTile` (6 EXTRA LAYERS!):**
   - Header (165B), `Tile(0..MaxX, 0..MaxY)` (81B+ each, column-by-column), and interleaved `Npc`/`NpcSpawnType` (240B) are **identical to EO 3.0**.
   - **Appended at EOF** (`x` outer `0..MaxX`, `y` inner `0..MaxY`): `ExTile(x, y)` (**78 bytes each**):
     - `Layer(1..6)` of `TileDataRec` (`ExMapLayer`: `1=Mask3, 2=Mask4, 3=Mask5, 4=Fringe3, 5=Fringe4, 6=Fringe5` → 72B)
     - `Autotile(1..6)` (`Byte[6]`, 6B).
   - Default `MAX_MAPX = 24, MAX_MAPY = 19` (25×20); empty map = `165 + 500*81 + 240 + 500*78` = **79,905 bytes**.
2. **New Tile Types:** `16=HOUSE`, `17=INSTANCE`, `18=RANDOMDUNGEON`.
3. **`ItemRec` (`data\items\item<N>.dat` — 511 bytes):**
   EO 2.0 `ItemRec` (374B) + `Stackable` (`Byte`, 1B) + `FurnitureWidth` (`Long`, 4B) + `FurnitureHeight` (`Long`, 4B) + `FurnitureBlocks(0..3, 0..3)` (`Long[16]`, 64B, column-major) + `FurnitureFringe(0..3, 0..3)` (`Long[16]`, 64B, column-major).
4. **CRITICAL ENUM SHIFT TRAP BETWEEN EO 4.2.2 AND EO 4.3.2:**
   - **EO 4.2.2 `ITEM_TYPE_*`:** `0=NONE, 1=WEAPON, 2=ARMOR, 3=HELMET, 4=SHIELD, 5=CONSUME, 6=KEY, 7=CURRENCY, 8=SPELL, 9=FURNITURE`. (`Equipment`: 4 slots.)
   - **EO 4.3.2 `ITEM_TYPE_*`:** Inserts 4 armor/accessory types at `5..8`, **shifting everything ≥5 by +4!**
     `0=NONE, 1=WEAPON, 2=ARMOR, 3=HELMET, 4=SHIELD, 5=RING, 6=NECKLACE, 7=GLOVES, 8=COAT, 9=CONSUME, 10=KEY, 11=CURRENCY, 12=SPELL, 13=FURNITURE`. (`Equipment`: 8 slots: `Weapon..Coat`.)
5. **`NpcRec` (`data\npcs\npc<N>.dat`):**
   - **EO 4.2.2 (228 bytes):** EO 2.0 `NpcRec` (187B) + `DropChances(1..10)` (`Byte[10]`), `DropItems(1..10)` (`Byte[10]`), `DropItemValues(1..10)` (`Integer[10]`), `ItemBehaviour` (`Byte`).
   - **EO 4.3.2 (232 bytes):** Appends **`Projectile As Long`** (+4B). *(Use `sizeof(npc1.dat) == 232` vs `228` to auto-detect 4.3.2 vs 4.2.2 and pick the right `ITEM_TYPE_*` enum!)*
6. **`SpellRec` (`data\spells\spells<N>.dat` — 378 bytes):**
   EO 2.0 `SpellRec` (368B) + `Pet` (`Long`), `IsProjectile` (`Boolean`, 2B), `Projectile` (`Long`). New `SPELL_TYPE_PET = 5`.
7. **New Binary/INI Types:**
   - `data\projectiles\Projectile<N>.dat` (**33 bytes**): `Name*20, Sprite Long, Range Byte, speed Long, Damage Long`.
   - `data\quests\quest<N>.dat`: Whole-UDT `QuestRec` (`modSvQuests.bas`).
   - `data\zones\zone<N>.ini`: INI zone spawn/weather config.
   - `server\options.ini` (moved from `server\data\options.ini` to `server\options.ini`!): adds `DataFolder=default`, `MapCount=300`, `[GameOptions] NewCombat, MaxLevel, MainMenuMusic`.
   - `client\Data Files\<ServerDir>\graphics\`: client GFX/Audio paths include a per-server folder (`ServerDir`, e.g. `default`)!
   - `data\classes.ini`: adds `[GAME] CharMode=1` and modular paperdoll/face part lists (`MHair, MHeads, MClothes, MEars, MEtc, MEyebrows, MEyes, MMouth, MNose, MFaces` + `F*` equivalents).

---

### 5.5 Crystalshire DE (`crystalshire_de`) — Exact Deltas vs. EO 2.0

Robin Perris's DX8 commercial release of EO (`crystalshire_de/server/src/modTypes.bas`, `modDatabase.bas`, `client/src/modDirectX8.bas`):
1. **Maps (`data\maps\map<N>.dat`):**
   - Header = **69 bytes** (identical to EO 2.0: `Music*20`, NO `BGS`, NO weather/tint).
   - **`TileRec` = 79 bytes** (EO 2.0 74B + `Autotile(1..5) As Byte` after `Layer`; **NO `Data4` string!**).
   - NPCs = 30 × `Long` (120B), followed by **`BossNpc As Long` (+4B)** at EOF!
   - Exact size: `69 + (MaxX+1)*(MaxY+1)*79 + 124` (default 25×19 = **37,718 bytes**).
   - New constants: `MAP_MORAL_BOSS = 2`, `TILE_TYPE_CHAT = 15`, `ITEM_TYPE_UNIQUE = 9`.
2. **`NpcRec` (`data\npcs\npc<N>.dat` — 553 bytes):**
   Drops old single `DropChance/Item/Value`, adds `Conv As Long`, `DropChance(1..30) As Double` (240B IEEE-754!), `DropItem(1..30) As Byte` (30B), `DropItemValue(1..30) As Integer` (60B), `Spirit As Long`, `Spell(1..10) As Long` (40B).
3. **`SpellRec` (`data\spells\spells<N>.dat` — 380 bytes):** EO 2.0 (368B) + `UniqueIndex, NextRank, NextUses` (`Long[3]`).
4. **Conversations (`data\convs\conv<N>.dat`):** `ConvWrapperRec` (`Name*20, chatCount Long, Conv() As ConvRec`).
5. **`ItemRec` (374B), `ShopRec` (504B), `ResourceRec` (111B), `AnimationRec` (72B):** Identical to EO 2.0!
6. **CRITICAL GRAPHICS TRAPS IN CRYSTALSHIRE DE:**
   - Uses DX8 (`modDirectX8.bas`) with **`GFX_EXT = ".bmp"`** and **HARDCODED MAGENTA `#FF00FF` COLOR KEY** (`CreateTextureFromFileEx(..., RGB(255, 0, 255), ...)` at line 392) — NOT `(0,0)` pixel, NOT PNG alpha!
   - **Animations (`animations\<N>.bmp`):** Uses **5-column × 192×192 RMXP grid** (`AnimColumns = 5`, `Width=192, Height=192`), NOT EO 2.0's single horizontal strip!
   - **Audio:** FMOD (`modMusic.bas` + `modFMod.bas`).

---

### 5.6 Eclipse Worlds 1.2.7 (`eclipseworlds_1.2.7`)

Source: `eclipseworlds_1.2.7/Server/src/modConstants.bas`, `modEnumerations.bas`, `modTypes.bas`, `modDatabase.bas`, `Client/src/modRendering.bas`, `clsAudio.cls`.

#### Key Breaking Differences vs. Standard EO
1. **Pure Numeric Filenames (NO prefix!):**
   - `data\maps\1.dat` (+ `data\maps\1_eventdata.dat`)
   - `data\items\1.dat`, `data\npcs\1.dat`, `data\shops\1.dat`, `data\spells\1.dat`, `data\resources\1.dat`, `data\animations\1.dat`
   - **Binary Classes:** `data\classes\1.dat` (**471 bytes**, whole-UDT `ClassRec` — NO `classes.ini`!)
   - Plus `data\titles\1.dat`, `data\morals\1.dat`, `data\emoticons\1.dat`, `data\quests\1.dat`.
2. **String Lengths Changed:** `NAME_LENGTH = 21` (NOT 20!), `FILE_LENGTH = 50` (for `Music`, `BGS`, `Sound`).
3. **Renumbered Enums (`modConstants.bas` & `modEnumerations.bas`):**
   - **`MapLayer`:** `1=Ground, 2=Mask, 3=Cover, 4=Fringe, 5=Roof` (5 layers).
   - **`Stats`:** `1=Strength, 2=Endurance, 3=Intelligence, 4=Agility, 5=Spirit`.
   - **`Equipment` (8 slots):** `1=Weapon, 2=Body, 3=Head, 4=Shield, 5=Hands, 6=Feet, 7=Ring, 8=Neck`.
   - **`TILE_TYPE_*` (Key/KeyOpen/Door REMOVED!):** `0=WALKABLE, 1=BLOCKED, 2=WARP, 3=ITEM, 4=NPCAVOID, 5=RESOURCE, 6=NPCSPAWN, 7=SHOP, 8=BANK, 9=HEAL, 10=TRAP, 11=SLIDE, 12=CHECKPOINT, 13=SOUND`. A checkpoint saves the place in `Data1..3` (map, X, Y).
   - **`ITEM_TYPE_*`:** `0=NONE, 1=EQUIPMENT` (slot stored in `Item.EquipSlot`!), `2=CONSUME, 3=TITLE, 4=SPELL, 5=TELEPORT, 6=RESETSTATS, 7=AUTOLIFE, 8=SPRITE, 9=RECIPE`.
   - **`NPC_BEHAVIOR_*`:** `0=ATTACKONSIGHT, 1=ATTACKWHENATTACKED, 2=GUARD, 3=QUEST`.
   - **`SPELL_TYPE_*`:** `0..4` same as EO 2.0, plus `5=RECALL, 6=WARPTOTARGET`.
   - **8-Directional Constants:** `0..3` = U/D/L/R, `4=UPLEFT, 5=UPRIGHT, 6=DOWNLEFT, 7=DOWNRIGHT` (diagonals render using Left/Right sprite rows).
4. **Compact Binary Structs:**
   - **Maps (`data\maps\<N>.dat`):**
     - Header (**191 bytes**): `Name*21, Music*50, BGS*50, Revision Long, Moral Byte, Up/Down/Left/Right Long[4], BootMap Long, BootX/Y Byte[2], Weather/Intensity Long[2], Fog/Speed/Opacity Long[3], Panorama Long, Red/Green/Blue/Alpha Long[4], MaxX Byte, MaxY Byte, NPC_HighIndex Byte`.
     - **`TileDataRec` shrunk to 5 bytes:** `x As Integer` (2B), `Y As Integer` (2B), `Tileset As Byte` (1B)!
     - **`TileRec` (46 bytes minimum when `Data4=""`):** `Layer(1..5)` (25B) + `Autotile(1..5)` (5B) + `Type` (1B) + `Data1..3` (12B) + `Data4` (var `String`, 2B+L) + `DirBlock` (1B). Written **column-by-column** (`x` outer, `y` inner).
     - **Map NPCs (400 bytes):** `MAX_MAP_NPCS = 50`, interleaved `NPC(x) Long` + `NPCSpawnType(x) Long` (`50 × 8B`).
     - Empty min-size map (`26×21`, `MIN_MAPX=25, MIN_MAPY=20`) = **25,707 bytes**.
   - **Fixed Record Sizes:** `ClassRec` = **471B**, `ItemRec` = **417B**, `NPCRec` = **613B**, `ShopRec` = **746B** (`TradeItemRec` has dual cost `CostItem/CostValue` + `CostItem2/CostValue2` = 24B × 30), `SpellRec` = **399B**, `ResourceRec` = **160B**, `AnimationRec` = **103B**.
5. **Graphics & Audio:**
   - DX8 + GDI+ with **`GFX_EXT = ".png"`** (native PNG alpha) under `Client\data files\graphics\`.
   - **Animations:** 5-column square grid (`Width = ImgWidth \ 5`, `Height = Width`, row-major frame index).
   - **Audio (`clsAudio.cls`):** **BASS (`bass.dll`)** for `.mp3/.ogg/.wav` + DX7 DirectMusic fallback for `.mid`.

---

### 5.7 Family C Graphics & Audio Summary

- **Directory Structure:**
  `Client\Data Files\graphics\` (or `Client\Data Files\<ServerDir>\graphics\` in EO 4.x):
  `tilesets\`, `characters\`, `paperdolls\`, `items\`, `animations\`, `resources\`, `spellicons\`, `faces\`, plus (EO 3.0+) `fogs\`, `misc\`, `gui\`, (EO 4.x) `projectiles\`, `pictures\`, `body\`, `hair\`, `shirt\`, `pants\`, `shoes\`, (EW 1.2.7) `panoramas\`.
  All asset files are **1-indexed numeric filenames** (`1.bmp` or `1.png`, `2.bmp` or `2.png`, …).
- **Character & Paperdoll Sheets (`characters\<N>.*`, `paperdolls\<N>.*`):**
  - **4 columns × 4 rows**, dynamic frame dimensions: `frame_w = img_w // 4`, `frame_h = img_h // 4`.
  - **Row Order (RMXP standard — DIFFERENT from `DIR_*` enum!):**
    - Row `0` = **Down** (`DIR_DOWN = 1`)
    - Row `1` = **Left** (`DIR_LEFT = 2`)
    - Row `2` = **Right** (`DIR_RIGHT = 3`)
    - Row `3` = **Up** (`DIR_UP = 0`)
  - **Column Order (`Anim`):** `0` = Stand / Idle, `1` = Walk Left-foot, `2` = Stand / Step2, `3` = Walk Right-foot (also reused as Attack frame when `Attacking = 1`!).
- **Items (`items\<N>.*`) & Spell Icons (`spellicons\<N>.*`):**
  - EO 2.0/2.3/3.0/4.x items are typically **`64×32`**: left `32×32` (`x=0..31`) = map drop sprite, right `32×32` (`x=32..63`) = inventory/hotbar icon (if width > 64, animated map drop strip).
  - Spell icons are **`64×32`**: left `32×32` = ready icon, right `32×32` = cooldown/dimmed icon.
- **Animations (`animations\<N>.*`):**
  - **EO 2.0 / 2.3 / 3.0 / 4.2.2 / 4.3.2:** Single horizontal strip (`frame_w = img_w // FrameCount`, `frame_h = img_h`).
  - **Crystalshire DE:** 5-column × `192×192` RMXP grid.
  - **Eclipse Worlds 1.2.7:** 5-column square grid (`frame_w = frame_h = img_w // 5`).
- **Audio Directories:** `Client\Data Files\music\` and `Client\Data Files\sound\`.

---

## 6. Auto-Detection Heuristics (Deterministic Fingerprinting Pipeline)

Run these checks in order to identify the exact engine family and version of any legacy project directory with zero manual configuration:

### Stage 1: Directory & Filename Signatures
| Discriminating Check | Detected Family / Engine |
| :--- | :--- |
| `StartAreas.ini` OR `Scripts\Main.as` OR `msg.pw` exists | **PlayerWorlds 1.4.2** (Family A) |
| `Core Files\classes.ini` exists | **Konfuze Classic** (Family A) |
| Root `items.ini` + `npcs.ini` + `classes.ini` + `maps\map1.dat` | **Mirage Source 3.0.3** (Family A) |
| `Classes\info.ini` + `Classes\Class1.ini` + `speech\` | **Elysium Diamond 3.2.0 / 3.3.0** (Family A) |
| `Scripts\Main.ess` OR `Data.ini` contains `GameVersion=` / `WalkFix=` | **Eclipse Stable** (Family B) |
| `Data.ini` + `Classes\Class0.ini` + `Scripts\Main.txt` + `GFX\Tiles0.bmp` | **Eclipse Evolution 2.7 / 1.0 / Total Eclipse 1.0** (Family B — refine via Stage 3) |
| `data\maps\1.dat` + `data\classes\1.dat` (numeric-only filenames, no prefix) | **Eclipse Worlds 1.2.7** (Family C) |
| `data\convs\` exists OR `GFX` uses `.bmp` with `#FF00FF` corners + DX8 | **Crystalshire DE** (Family C) |
| `data\projectiles\` OR `data\zones\` OR root `options.ini` (`DataFolder=`) | **Eclipse Origins 4.2.2 / 4.3.2** (Family C — refine via Stage 3) |
| `data\maps\map1_eventdata.dat` exists AND client `graphics\tilesets\1.png` | **Eclipse Origins 3.0** (Family C) |
| `data\maps\map1_eventdata.dat` exists AND client `graphics\tilesets\1.bmp` | **Eclipse Origins 2.3** (Family C) |
| `data\maps\map1.dat` + `data\classes.ini` + NO `*_eventdata.dat` | **Eclipse Origins 2.0** (Family C) |

### Stage 2: `.vbp` Project Inspection (If Source Is Present)
- `dx7vb.dll` only → MS 3.0.3, Konfuze, Elysium, EE, ES, EO 2.0, EO 2.3.
- `dx8vb.dll` present → EO 3.0, EO 4.x, Crystalshire DE, Eclipse Worlds 1.2.7.
- `VBMP` / `COMSocketServer.dll` / `msscript.ocx` → Family B (EE 2.7 / Eclipse Stable).
- `MajorVer`/`MinorVer`/`RevisionVer` & `Title`: `"Mirage"` (`3.0.4`), `"Elysium Diamond"` (`3.2.0`), `"Eclipse SE  Server"` (Eclipse Stable), `"EclipseOriginsServer"` (`4.2.2` / `4.3.2`), `"Eclipse Worlds"` (`1.2.7`).

### Stage 3: Exact Binary `.dat` File-Size Fingerprint Table (Zero-Ambiguity Disambiguator)

| Engine | `item1.dat` | `npc1.dat` | `shop1.dat` | `spells1.dat` | `resource1.dat` | `animation1.dat` | `map1.dat` (Empty Default) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **MS 3.0.3** | *(INI)* | *(INI)* | *(INI)* | *(INI)* | — | — | **2,925B** (`Old`: 2,924B) |
| **Konfuze Classic** | *(INI)* | *(INI)* | *(INI)* | *(INI)* | — | — | **2,930B** |
| **Elysium Diamond 3.2/3.3** | **244B** | **286B** | **6,557B** | **69B** | — | — | **26,887B** (20×14) / **91,582B** (31×31) |
| **Eclipse Evolution 1.0** | **252B** | **286B** | **7,613B** | **77B** | — | — | var (dyn desc @ offset 74) |
| **Eclipse Evolution 2.7** | **254B** | **287B** | **175B** | **77B** | — | — | **20,523B** (20×15) / **65,471B** (31×31) |
| **Eclipse Stable** | **254B** | **287B** | **325B** | **77B** | — | — | **20,523B** (20×15) / **65,471B** (31×31) |
| **Eclipse Origins 2.0** | **374B** | **187B** | **504B** | **368B** | **111B** | **72B** | `189 + 74·W·H` (**13,509B** @ 15×12) |
| **Eclipse Origins 2.3** | **374B** | **187B** | **504B** | **368B** | **111B** | **72B** | `209 + 74·W·H` (**13,529B** @ 15×12) |
| **Eclipse Origins 3.0** | **374B** | **187B** | **504B** | **368B** | **111B** | **72B** | `≥ 405 + 81·W·H` (**14,985B** @ 15×12) |
| **Eclipse Origins 4.2.2** | **511B** | **228B** | **504B** | **378B** | **111B** | **72B** | `≥ 405 + 159·W·H` (**79,905B** @ 25×20) |
| **Eclipse Origins 4.3.2** | **511B** | **232B** | **504B** | **378B** | **111B** | **72B** | `≥ 405 + 159·W·H` (**79,905B** @ 25×20) |
| **Crystalshire DE** | **374B** | **553B** | **504B** | **380B** | **111B** | **72B** | `193 + 79·W·H` (**37,718B** @ 25×19) |
| **Eclipse Worlds 1.2.7** | **417B** | **613B** | **746B** | **399B** | **160B** | **103B** | `≥ 591 + 46·W·H` (**25,707B** @ 26×21) |

### Stage 4: Structural Validation Inside `map1.dat`
1. **Family B / Elysium dynamic descriptor probe:** Read `music_len = uint16` at offset `31` (EE/ES) or `61` (ED/EE1.0). Jump past `music` + fixed boot/shop/indoors bytes (`+7` for EE/ES, `+11` for ED/EE1.0) and verify the 18-byte signature `02 00 <W:int32> 00 00 00 00 <H:int32> 00 00 00 00` where `10 <= W, H <= 255`.
2. **Family C exact equation check:**
   - Read `(MaxX, MaxY)` at offset `(67, 68)` (EO 2.0 / CSDE), `(87, 88)` (EO 2.3), `(163, 164)` (EO 3.0 / 4.x), or `(188, 189)` (EW 1.2.7).
   - For EO 3.0 vs EO 4.x: parse the variable-length `Data4` tiles through `W * H` tiles + 240B NPCs; if `remaining_bytes == 0` → **EO 3.0**; if `remaining_bytes == W * H * 78` → **EO 4.2.2 / 4.3.2**!

---

## 7. Decompilation & Modernization Notes (Binary-Only Legacy Games)

When a user only has compiled VB6 `.exe` binaries and `.dat`/`.ini`/`.bmp` game data (e.g., closed-source PlayerWorlds 1.4.2, Total Eclipse 1.0, or heavily customized Eclipse builds whose source was lost):

### 7.1 Inspecting Compiled VB6 Executables
- **Header Check (`VB5!` magic):** Every VB6 PE binary imports `MSVBVM60.DLL` (`ThunRTMain`) and contains a `VBHeader` struct starting with ASCII `VB5!`.
  - Inspect `ProjectInfo.aNativeCode` (at `VBHeader` → `lpProjectInfo`): `0` = **P-Code** (VB6 stack bytecode — near-lossless decompilation of forms, UDTs, constants, and `SaveMap`/`LoadMap` logic via *VB Decompiler* or *Semi-VB-Decompiler*); non-zero = **Native x86 Code** (disassemble with *Ghidra* / *IDA Pro* + VB6 FLIRT/runtime signatures).
- **Locating Serialization Code in Native Binaries:** Cross-reference calls to `MSVBVM60.DLL` exports:
  - `__vbaFileOpen` (maps to `Open ... For Binary`)
  - `__vbaPut3` / `__vbaPutRec3` / `__vbaGet3` / `__vbaGetRec3` (maps to `Put`/`Get` — their type-descriptor argument points to the VB6 `RecordInfo` / `UserDefinedType` metadata table embedded in the binary, which lists exact field types and array bounds!).
  - `LoadPicture` / `CreateSurfaceFromFile` / `D3DXCreateTextureFromFileEx` (reveals exact asset paths, extensions, and hardcoded color-key values like `0x00FF00FF`).

### 7.2 Struct Fingerprinting from `.dat` Files Alone (Without `.exe` or Source)
When converting a heavily modded or closed-source game from its `.dat` files alone:
1. **Scan for Fixed-String Boundaries:** Every VB6 UDT begins with `Name As String * N` (`0x20`-padded ASCII, usually `N = 20`, `21`, `30`, or `40`), followed immediately by binary integers (`Revision`, `Pic`, `Type`). Comparing 3+ non-empty records reveals exact string boundaries.
2. **Scan for VB6 2D Dynamic Array Descriptors:** Search `map*.dat` for the 18-byte regex `\x02\x00[\x0a-\xff]\x00\x00\x00\x00\x00\x00\x00[\x0a-\xff]\x00\x00\x00\x00\x00\x00\x00`. Finding it immediately proves whole-UDT `Put`, yields exact `(Width, Height)`, and splits the file into `(pre-tile header, tile grid, post-tile NPC tail)`.
3. **Tile Stride Autocorrelation:** On an empty or mostly-uniform map (e.g., all grass tiles), compute byte-offset autocorrelation across the tile region; the strongest repeating period `P` gives exact `sizeof(TileRec)`, and `(tile_region_bytes / P)` confirms `W × H` (and reveals whether variable-length strings exist inside `TileRec`).
4. **Cross-File Consistency:** Match `Item.Pic`, `Npc.Sprite`, and `Tile.Layer.Tileset` indices against actual dimensions of `GFX\Sprites.bmp`, `GFX\Items.bmp`, or `tilesets\1..N.png` to validate field offsets before emitting Intersect database records.
