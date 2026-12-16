"""Canonical Intermediate Representation (IR) for legacy VB6 MORPG projects."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any


class EngineFamily(str, Enum):
    """Broad legacy VB6 engine lineage."""

    FAMILY_A = "family_a"  # Mirage Source 3 / PlayerWorlds / Konfuze / Elysium
    FAMILY_B = "family_b"  # Total Eclipse / Eclipse Evolution / Eclipse Stable
    FAMILY_C = "family_c"  # Eclipse Origins / Crystalshire / Eclipse Worlds / Skywyre
    UNKNOWN = "unknown"


class EngineVariant(str, Enum):
    """Specific detected engine version or known game variant."""

    # Family A
    MS303 = "ms303"
    PLAYERWORLDS_142 = "playerworlds_1.4.2"
    MIDGARD_CLASSIC = "midgard_classic"
    KONFUZE_CLASSIC = "konfuze_classic"
    KONFUZE_DEBUGGED = "konfuze_debugged"
    ELYSIUM_DIAMOND = "elysium_diamond"

    # Family B
    TOTAL_ECLIPSE_10 = "total_eclipse_1.0"
    ECLIPSE_EVOLUTION_10 = "eclipse_evolution_1.0"
    ECLIPSE_EVOLUTION_27 = "eclipse_evolution_2.7"
    ECLIPSE_EVOLUTION_28 = "eclipse_evolution_2.8"
    ECLIPSE_STABLE = "eclipse_stable"
    EIGHT_DESTINIES = "eight_destinies"

    # Family C
    ECLIPSE_ORIGINS_20 = "eclipse_origins_2.0"
    ECLIPSE_ORIGINS_23 = "eclipse_origins_2.3"
    ECLIPSE_ORIGINS_30 = "eclipse_origins_3.0"
    ECLIPSE_ORIGINS_422 = "eclipse_origins_4.2.2"
    ECLIPSE_ORIGINS_432 = "eclipse_origins_4.3.2"
    ECLIPSE_ORIGINS_434 = "eclipse_origins_4.3.4"
    CRYSTALSHIRE_DE = "crystalshire_de"
    CRYSTALSHIRE_UPDATED = "crystalshire_updated"
    ECLIPSE_WORLDS_127 = "eclipse_worlds_1.2.7"
    SKYWYRE_3 = "skywyre_3"
    FINAL_FRONTIER = "final_frontier"
    XTREMEWORLDS = "xtremeworlds"

    UNKNOWN = "unknown"


class SpriteLayout(str, Enum):
    """Source character sprite sheet organization."""

    MEGA_STRIP_12 = "mega_strip_12"          # Single Sprites.bmp, 12 frames/row (U,D,L,R x 3)
    PER_FILE_RMXP_4X4 = "per_file_rmxp_4x4"  # Per-sprite files, 4x4 grid (D,L,R,U)
    PER_FILE_RMVX_3X4 = "per_file_rmvx_3x4"  # Per-sprite files, 3x4 grid (D,L,R,U)
    MODULAR_PARTS = "modular_parts"          # EO 4.x CharMode=1 layered body/hair/clothes


class TransparencyMode(str, Enum):
    """Legacy graphic transparency rule."""

    AUTO_TOP_LEFT = "auto_top_left"  # Sample pixel (0,0) per BMP; preserve alpha on PNG
    BLACK = "black"                  # Hardcoded #000000 (MS 3.0.3 / PW)
    MAGENTA = "magenta"              # Hardcoded #FF00FF (Crystalshire DE DX8 BMP)
    ALPHA = "alpha"                  # Native PNG alpha channel
    EXPLICIT_RGB = "explicit_rgb"    # User-supplied explicit RGB color key


@dataclass
class EngineProfile:
    """Detected structure and rendering conventions of a legacy MORPG directory."""

    family: EngineFamily
    variant: EngineVariant
    version_guess: str = ""
    root_dir: Path = field(default_factory=lambda: Path("."))
    client_dir: Path | None = None
    server_dir: Path | None = None
    graphics_dir: Path | None = None
    music_dir: Path | None = None
    sound_dir: Path | None = None
    map_width: int = 16
    map_height: int = 12
    tile_width: int = 32
    tile_height: int = 32
    tileset_columns: int | None = None  # 7 (MS3/PW), 14 (ED/EE/ES), None (EO dynamic x/y)
    sprite_width: int = 32
    sprite_height: int = 32
    sprite_layout: SpriteLayout = SpriteLayout.MEGA_STRIP_12
    transparency_mode: TransparencyMode = TransparencyMode.AUTO_TOP_LEFT
    paperdoll_enabled: bool = False
    zero_tile_transparent: bool = False  # True for Family C where (0,0) tile is never rendered
    animation_layout: str = "horizontal_strip"  # horizontal_strip | grid_5col_192 | grid_5col_square | mega_row_32
    compiled_only: bool = False
    confidence: float = 0.0
    notes: list[str] = field(default_factory=list)


class TileAttrType(str, Enum):
    """Canonical tile attribute classification across all legacy families."""

    WALKABLE = "walkable"
    BLOCKED = "blocked"
    WARP = "warp"
    ITEM = "item"
    NPC_AVOID = "npc_avoid"
    KEY = "key"
    KEY_OPEN = "key_open"
    RESOURCE = "resource"
    DOOR = "door"
    SHOP = "shop"
    BANK = "bank"
    HEAL = "heal"
    KILL = "kill"
    TRAP = "trap"
    SLIDE = "slide"
    SOUND = "sound"
    NPC_SPAWN = "npc_spawn"
    SCRIPTED = "scripted"
    LIGHT = "light"
    CHECKPOINT = "checkpoint"
    SIGN = "sign"
    NOTICE = "notice"
    CLASS_BLOCK = "class_block"
    CLASS_CHANGE = "class_change"
    SPRITE_CHANGE = "sprite_change"
    ARENA = "arena"
    CHEST = "chest"
    HOUSE = "house"
    GUILD_BLOCK = "guild_block"
    HOOKSHOT = "hookshot"
    WALKTHRU = "walkthru"
    ROOF = "roof"
    ROOF_BLOCK = "roof_block"
    ONCLICK = "onclick"
    CHAT = "chat"
    INSTANCE = "instance"
    RANDOM_DUNGEON = "random_dungeon"
    OTHER = "other"


@dataclass
class LegacyTileLayer:
    """A single tile placement on one map layer."""

    tileset: int = 0  # Legacy tileset sheet index (0-based Family A/B, 1-based Family C)
    tile_x: int = 0   # 0-based tile column within the legacy tileset
    tile_y: int = 0   # 0-based tile row within the legacy tileset
    autotile: int = 0  # 0=None, 1=Normal, 2=Fake, 3=Anim, 4=Cliff, 5=Waterfall
    raw_tile_index: int | None = None  # Linear index from Family A/B


@dataclass
class LegacyTileAttr:
    """Normalized tile attribute with preserved raw parameters for lossless reporting."""

    kind: TileAttrType = TileAttrType.WALKABLE
    warp_map: int = 0
    warp_x: int = 0
    warp_y: int = 0
    warp_dir: int = 0
    item_id: int = 0
    item_amount: int = 0
    take_item: bool = False
    target_x: int = 0
    target_y: int = 0
    resource_id: int = 0
    shop_id: int = 0
    npc_slot: int = 0
    npc_dir: int = 0
    heal_vital: int = 0  # 0=all/HP, 1=HP, 2=MP
    heal_amount: int = 0
    damage: int = 0
    slide_dir: int = 0  # Legacy DIR_*: 0=Up, 1=Down, 2=Left, 3=Right
    sound_file: str = ""
    script_id: int = 0
    light_value: int = 0
    text_lines: list[str] = field(default_factory=list)
    raw_type: int = 0
    raw_data: tuple[int, int, int] = (0, 0, 0)
    raw_strings: tuple[str, ...] = ()


@dataclass
class LegacyTile:
    """Canonical representation of one map cell."""

    x: int
    y: int
    layers: dict[str, LegacyTileLayer] = field(default_factory=dict)
    attr: LegacyTileAttr = field(default_factory=LegacyTileAttr)
    # Normalized 4-bit directional block mask:
    #   bit 0 (0x01) = Up, bit 1 (0x02) = Down, bit 2 (0x04) = Left, bit 3 (0x08) = Right
    dir_block: int = 0
    light: int = 0


@dataclass
class LegacyMapNpcSpawn:
    """NPC spawn entry attached to a legacy map."""

    slot: int
    npc_id: int
    x: int | None = None
    y: int | None = None
    dir: int = 1
    spawn_type: int = 0


@dataclass
class LegacyMap:
    """Canonical legacy map record."""

    index: int
    name: str
    width: int
    height: int
    revision: int = 0
    moral: int = 0
    up: int = 0
    down: int = 0
    left: int = 0
    right: int = 0
    music: str = ""
    bgs: str = ""
    boot_map: int = 0
    boot_x: int = 0
    boot_y: int = 0
    shop: int = 0
    indoors: bool = False
    tiles: list[LegacyTile] = field(default_factory=list)
    npc_spawns: list[LegacyMapNpcSpawn] = field(default_factory=list)
    boss_npc: int = 0
    weather: int = 0
    weather_intensity: int = 0
    fog: int = 0
    fog_speed: int = 0
    fog_opacity: int = 0
    panorama: int = 0
    tint_rgba: tuple[int, int, int, int] = (0, 0, 0, 0)
    event_count: int = 0
    raw_events: dict[str, Any] = field(default_factory=dict)
    source_file: str = ""

    def tile_at(self, x: int, y: int) -> LegacyTile | None:
        """Return tile at (x, y) if present."""
        idx = y * self.width + x
        if 0 <= idx < len(self.tiles) and self.tiles[idx].x == x and self.tiles[idx].y == y:
            return self.tiles[idx]
        for tile in self.tiles:
            if tile.x == x and tile.y == y:
                return tile
        return None


class ItemKind(str, Enum):
    """Canonical legacy item category."""

    NONE = "none"
    EQUIPMENT = "equipment"
    CONSUMABLE = "consumable"
    CURRENCY = "currency"
    SPELL = "spell"
    KEY = "key"
    FURNITURE = "furniture"
    SCRIPTED = "scripted"
    OTHER = "other"


class EquipSlot(str, Enum):
    """Canonical equipment slot."""

    NONE = "none"
    WEAPON = "weapon"
    ARMOR = "armor"
    HELMET = "helmet"
    SHIELD = "shield"
    LEGS = "legs"
    BOOTS = "boots"
    GLOVES = "gloves"
    RING = "ring"
    NECKLACE = "necklace"
    COAT = "coat"


@dataclass
class LegacyItem:
    """Canonical legacy item record."""

    index: int
    name: str
    description: str = ""
    sound: str = ""
    pic: int = 0
    paperdoll: int = 0
    animation: int = 0
    kind: ItemKind = ItemKind.NONE
    equip_slot: EquipSlot = EquipSlot.NONE
    two_handed: bool = False
    damage: int = 0
    defense: int = 0
    speed: int = 0
    price: int = 0
    stackable: bool = False
    bound: bool = False  # True = soulbound / cannot drop (Intersect writer inverts to CanDrop=0)
    add_hp: int = 0
    add_mp: int = 0
    add_sp: int = 0
    add_exp: int = 0
    stat_bonuses: dict[str, int] = field(default_factory=dict)
    stat_reqs: dict[str, int] = field(default_factory=dict)
    level_req: int = 0
    class_req: int = 0
    access_req: int = 0
    cast_spell: int = 0
    teach_spell: int = 0
    rarity: int = 0
    raw_type: int = 0
    raw_data: tuple[int, int, int] = (0, 0, 0)


@dataclass
class LegacyNpcDrop:
    """Single loot drop entry for an NPC."""

    item_id: int
    quantity: int = 1
    chance: float = 0.0  # Normalized 0.0..100.0 percentage


@dataclass
class LegacyNpc:
    """Canonical legacy NPC record."""

    index: int
    name: str
    attack_say: str = ""
    sound: str = ""
    sprite: int = 0
    big_sprite: bool = False
    sprite_size: int = 0
    spawn_secs: int = 0
    behavior: int = 0
    range: int = 0
    level: int = 1
    max_hp: int = 0
    max_mp: int = 0
    damage: int = 0
    exp: int = 0
    stats: dict[str, int] = field(default_factory=dict)
    drops: list[LegacyNpcDrop] = field(default_factory=list)
    spells: list[int] = field(default_factory=list)
    animation: int = 0
    projectile: int = 0


@dataclass
class LegacyShopTrade:
    """One buyable trade row in a shop."""

    item_id: int
    item_quantity: int = 1
    cost_item_id: int = 0
    cost_amount: int = 0


@dataclass
class LegacyShop:
    """Canonical legacy shop record."""

    index: int
    name: str
    join_say: str = ""
    leave_say: str = ""
    buy_rate: int = 100
    currency_item_id: int = 0
    fixes_items: bool = False
    buys_items: bool = True
    trades: list[LegacyShopTrade] = field(default_factory=list)


class SpellKind(str, Enum):
    """Canonical legacy spell category."""

    DAMAGE_HP = "damage_hp"
    DAMAGE_MP = "damage_mp"
    DAMAGE_SP = "damage_sp"
    HEAL_HP = "heal_hp"
    HEAL_MP = "heal_mp"
    HEAL_SP = "heal_sp"
    WARP = "warp"
    GIVE_ITEM = "give_item"
    PET = "pet"
    SCRIPTED = "scripted"
    OTHER = "other"


@dataclass
class LegacySpell:
    """Canonical legacy spell record."""

    index: int
    name: str
    description: str = ""
    sound: str = ""
    kind: SpellKind = SpellKind.DAMAGE_HP
    icon: int = 0
    mp_cost: int = 0
    level_req: int = 0
    class_req: int = 0
    access_req: int = 0
    cast_time_ms: int = 0
    cooldown_ms: int = 0
    vital_delta: int = 0
    duration_ms: int = 0
    interval_ms: int = 0
    range: int = 0
    is_aoe: bool = False
    aoe_radius: int = 0
    stun_ms: int = 0
    cast_anim: int = 0
    spell_anim: int = 0
    warp_map: int = 0
    warp_x: int = 0
    warp_y: int = 0
    warp_dir: int = 0
    raw_type: int = 0
    raw_data: tuple[int, int, int] = (0, 0, 0)


@dataclass
class LegacyResource:
    """Canonical harvestable resource record (EO / CSDE / EW)."""

    index: int
    name: str
    success_message: str = ""
    empty_message: str = ""
    sound: str = ""
    resource_type: int = 0
    alive_image: int = 0
    exhausted_image: int = 0
    item_reward: int = 0
    reward_min: int = 1
    reward_max: int = 1
    tool_required: int = 0
    health: int = 1
    respawn_ms: int = 0
    walkthrough: bool = False
    animation: int = 0


@dataclass
class LegacyAnimation:
    """Canonical two-layer animation record (EO / CSDE / EW)."""

    index: int
    name: str
    sound: str = ""
    lower_sprite: int = 0
    lower_frames: int = 1
    lower_loop_count: int = 1
    lower_frame_ms: int = 100
    upper_sprite: int = 0
    upper_frames: int = 1
    upper_loop_count: int = 1
    upper_frame_ms: int = 100


@dataclass
class LegacyClass:
    """Canonical starting character class."""

    index: int
    name: str
    description: str = ""
    male_sprites: list[int] = field(default_factory=list)
    female_sprites: list[int] = field(default_factory=list)
    stats: dict[str, int] = field(default_factory=dict)
    base_hp: int = 100
    base_mp: int = 30
    spawn_map: int = 1
    spawn_x: int = 0
    spawn_y: int = 0
    spawn_dir: int = 1
    start_items: list[tuple[int, int]] = field(default_factory=list)
    start_spells: list[int] = field(default_factory=list)
    locked: bool = False


@dataclass(frozen=True)
class TilesetSliceRef:
    """Remapped tile coordinates in an output Intersect tileset PNG."""

    filename: str
    tile_x: int
    tile_y: int


@dataclass
class AssetManifest:
    """Output of the asset modernization pipeline for binding into Intersect DB records."""

    tilesets: list[str] = field(default_factory=list)
    # Direct per-tile lookup (optional/sparse override): (sheet_idx, tx, ty) -> TilesetSliceRef
    tileset_remap: dict[tuple[int, int, int], TilesetSliceRef] = field(default_factory=dict)
    # Slice-range lookup (compact & O(parts) for huge sheets):
    #   legacy_sheet_idx -> [(output_filename, start_row, row_count, col_count), ...]
    tileset_parts: dict[int, list[tuple[str, int, int, int]]] = field(default_factory=dict)
    # Legacy sheet width in tiles (columns), used when resolving linear indices
    tileset_sheet_cols: dict[int, int] = field(default_factory=dict)

    sprites: dict[int, str] = field(default_factory=dict)       # id -> filename in entities/
    big_sprites: dict[int, str] = field(default_factory=dict)   # id -> filename in entities/
    items: dict[int, str] = field(default_factory=dict)         # id -> filename in items/
    paperdolls: dict[int, str] = field(default_factory=dict)    # id -> filename in paperdolls/
    animations: dict[int, str] = field(default_factory=dict)    # id -> filename in animations/
    animation_grids: dict[str, tuple[int, int]] = field(default_factory=dict)  # filename -> (h_frames, v_frames)
    spell_icons: dict[int, str] = field(default_factory=dict)   # id -> filename in spells/
    faces: dict[int, str] = field(default_factory=dict)         # id -> filename in faces/
    fogs: dict[int, str] = field(default_factory=dict)          # id -> filename in fogs/
    resources: dict[int, str] = field(default_factory=dict)     # id -> filename in resources/
    music: dict[str, str] = field(default_factory=dict)         # lower key (name or stem) -> filename in music/
    sounds: dict[str, str] = field(default_factory=dict)        # lower key (name or stem) -> filename in sounds/
    unconverted_midi: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def remap_tile(self, sheet_idx: int, tx: int, ty: int) -> TilesetSliceRef | None:
        """Map a legacy (sheet_idx, tx, ty) to an Intersect (filename, new_tx, new_ty)."""
        if tx < 0 or ty < 0:
            return None
        direct = self.tileset_remap.get((sheet_idx, tx, ty))
        if direct is not None:
            return direct
        parts = self.tileset_parts.get(sheet_idx)
        if not parts:
            return None
        for filename, start_row, row_count, col_count in parts:
            if start_row <= ty < start_row + row_count:
                if col_count <= 0 or tx < col_count:
                    return TilesetSliceRef(filename=filename, tile_x=tx, tile_y=ty - start_row)
                return None
        return None

    def remap_linear_tile(
        self, sheet_idx: int, linear_idx: int, columns: int | None = None
    ) -> TilesetSliceRef | None:
        """Map a Family A/B linear tile index into a remapped Intersect tileset cell."""
        if linear_idx < 0:
            return None
        cols = columns or self.tileset_sheet_cols.get(sheet_idx)
        if not cols or cols <= 0:
            return None
        tx = linear_idx % cols
        ty = linear_idx // cols
        return self.remap_tile(sheet_idx, tx, ty)

    def resolve_music(self, legacy_name: str) -> str:
        """Resolve a legacy music reference (filename, stem, or numeric track) to output .ogg filename."""
        key = legacy_name.strip().lower()
        if not key or key in ("none", "none.", "0"):
            return ""
        if key in self.music:
            return self.music[key]
        stem = Path(key).stem
        if stem in self.music:
            return self.music[stem]
        if key.isdigit() and f"music{key}" in self.music:
            return self.music[f"music{key}"]
        return ""

    def resolve_sound(self, legacy_name: str) -> str:
        """Resolve a legacy sound reference to output .wav filename."""
        key = legacy_name.strip().lower()
        if not key or key in ("none", "none.", "0"):
            return ""
        if key in self.sounds:
            return self.sounds[key]
        stem = Path(key).stem
        if stem in self.sounds:
            return self.sounds[stem]
        return ""


@dataclass
class LegacyProject:
    """Complete parsed legacy MORPG dataset ready for Intersect generation."""

    profile: EngineProfile
    game_name: str = ""
    maps: dict[int, LegacyMap] = field(default_factory=dict)
    items: dict[int, LegacyItem] = field(default_factory=dict)
    npcs: dict[int, LegacyNpc] = field(default_factory=dict)
    shops: dict[int, LegacyShop] = field(default_factory=dict)
    spells: dict[int, LegacySpell] = field(default_factory=dict)
    resources: dict[int, LegacyResource] = field(default_factory=dict)
    animations: dict[int, LegacyAnimation] = field(default_factory=dict)
    classes: dict[int, LegacyClass] = field(default_factory=dict)
    scripts: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


@dataclass
class ConversionReport:
    """Structured summary emitted after a legacy → Intersect conversion run."""

    source_dir: str
    output_dir: str
    engine_family: str
    engine_variant: str
    version_guess: str = ""
    counts: dict[str, int] = field(default_factory=dict)
    asset_counts: dict[str, int] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    verification_passed: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_markdown(self) -> str:
        lines = [
            f"# OpenEcliptic Conversion Report",
            "",
            f"- **Source:** `{self.source_dir}`",
            f"- **Output:** `{self.output_dir}`",
            f"- **Detected Engine:** `{self.engine_family}` / `{self.engine_variant}`"
            + (f" ({self.version_guess})" if self.version_guess else ""),
            f"- **Verification:** `{'PASSED' if self.verification_passed else 'FAILED'}`",
            "",
            "## Game Object Counts",
        ]
        for k, v in sorted(self.counts.items()):
            lines.append(f"- **{k}:** {v}")
        lines.extend(["", "## Asset Counts"])
        for k, v in sorted(self.asset_counts.items()):
            lines.append(f"- **{k}:** {v}")
        if self.warnings:
            lines.extend(["", f"## Warnings ({len(self.warnings)})"])
            for w in self.warnings:
                lines.append(f"- {w}")
        if self.errors:
            lines.extend(["", f"## Errors ({len(self.errors)})"])
            for e in self.errors:
                lines.append(f"- {e}")
        return "\n".join(lines) + "\n"
