"""Canonical Intermediate Representation (IR) for legacy VB6 MORPG projects."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

from .combat import DEFAULT_RULES, CombatRules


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
    ECLIPSE_EVOLUTION_24 = "eclipse_evolution_2.4"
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

    @property
    def family(self) -> EngineFamily:
        if self is EngineVariant.UNKNOWN:
            return EngineFamily.UNKNOWN
        if self in _FAMILY_A_VARIANTS:
            return EngineFamily.FAMILY_A
        return EngineFamily.FAMILY_B if self in _FAMILY_B_VARIANTS else EngineFamily.FAMILY_C

    @property
    def label(self) -> str:
        """The name people know it by."""
        return _LABELS.get(self) or self.value.replace("_", " ").title()


_LABELS = {  # Where the value does not turn into the right name by itself
    EngineVariant.MS303: "Mirage Source 3.0.3",
    EngineVariant.PLAYERWORLDS_142: "PlayerWorlds 1.4.2",
    EngineVariant.KONFUZE_DEBUGGED: "Konfuze (debugged)",
    EngineVariant.CRYSTALSHIRE_DE: "Crystalshire DE",
    EngineVariant.FINAL_FRONTIER: "The Final Frontier",
    EngineVariant.XTREMEWORLDS: "XtremeWorlds",
}
_FAMILY_A_VARIANTS = frozenset(
    {
        EngineVariant.MS303,
        EngineVariant.PLAYERWORLDS_142,
        EngineVariant.MIDGARD_CLASSIC,
        EngineVariant.KONFUZE_CLASSIC,
        EngineVariant.KONFUZE_DEBUGGED,
        EngineVariant.ELYSIUM_DIAMOND,
    }
)
_FAMILY_B_VARIANTS = frozenset(
    {
        EngineVariant.TOTAL_ECLIPSE_10,
        EngineVariant.ECLIPSE_EVOLUTION_10,
        EngineVariant.ECLIPSE_EVOLUTION_24,
        EngineVariant.ECLIPSE_EVOLUTION_27,
        EngineVariant.ECLIPSE_EVOLUTION_28,
        EngineVariant.ECLIPSE_STABLE,
        EngineVariant.EIGHT_DESTINIES,
    }
)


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
    ARROW_PASS = "arrow_pass"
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
    heal_vital: int = 0  # 0=all, 1=HP, 2=MP
    heal_amount: int = 0  # 0 = heal completely
    damage: int = 0
    mana_damage: int = 0
    safe_item: int = 0  # Wearing this item avoids the tile's damage (PlayerWorlds)
    class_ids: tuple[int, ...] = ()  # Classes a CLASS_BLOCK lets through, or (new, required)
    spawn_npc: int = 0  # NPC_SPAWN tiles that name an NPC directly (Eight Destinies)
    spawn_count: int = 1
    slide_dir: int = 0  # Legacy DIR_*: 0=Up, 1=Down, 2=Left, 3=Right
    sound_file: str = ""
    script_id: int = 0
    light: tuple[int, int, int, int] | None = None  # Strength, red, green, blue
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


class EventCommandKind(str, Enum):
    """Canonical Eclipse Origins event command (``EventType`` in ``modEnumerations.bas``)."""

    ADD_TEXT = "add_text"
    SHOW_TEXT = "show_text"
    SHOW_CHOICES = "show_choices"
    PLAYER_VAR = "player_var"
    PLAYER_SWITCH = "player_switch"
    SELF_SWITCH = "self_switch"
    CONDITION = "condition"
    EXIT_PROCESS = "exit_process"
    CHANGE_ITEMS = "change_items"
    RESTORE_HP = "restore_hp"
    RESTORE_MP = "restore_mp"
    LEVEL_UP = "level_up"
    CHANGE_LEVEL = "change_level"
    CHANGE_SKILLS = "change_skills"
    CHANGE_CLASS = "change_class"
    CHANGE_SPRITE = "change_sprite"
    CHANGE_SEX = "change_sex"
    CHANGE_PK = "change_pk"
    WARP_PLAYER = "warp_player"
    SET_MOVE_ROUTE = "set_move_route"
    PLAY_ANIMATION = "play_animation"
    PLAY_BGM = "play_bgm"
    FADEOUT_BGM = "fadeout_bgm"
    PLAY_SOUND = "play_sound"
    STOP_SOUND = "stop_sound"
    CUSTOM_SCRIPT = "custom_script"
    SET_ACCESS = "set_access"
    OPEN_BANK = "open_bank"
    OPEN_SHOP = "open_shop"
    GIVE_EXP = "give_exp"
    SHOW_CHAT_BUBBLE = "show_chat_bubble"
    LABEL = "label"
    GOTO_LABEL = "goto_label"
    SPAWN_NPC = "spawn_npc"
    FADE_IN = "fade_in"
    FADE_OUT = "fade_out"
    FLASH_WHITE = "flash_white"
    SET_FOG = "set_fog"
    SET_WEATHER = "set_weather"
    SET_TINT = "set_tint"
    WAIT = "wait"
    OPEN_MAIL = "open_mail"
    BEGIN_QUEST = "begin_quest"
    END_QUEST = "end_quest"
    QUEST_TASK = "quest_task"
    SHOW_PICTURE = "show_picture"
    HIDE_PICTURE = "hide_picture"
    WAIT_MOVEMENT = "wait_movement"
    HOLD_PLAYER = "hold_player"
    RELEASE_PLAYER = "release_player"
    UNKNOWN = "unknown"


@dataclass
class LegacyMoveStep:
    """One step of an event move route (``index`` is the raw engine opcode, 1..43)."""

    index: int
    data: tuple[int, int, int, int, int, int] = (0, 0, 0, 0, 0, 0)


@dataclass
class LegacyEventCommand:
    """One event command. ``data``/``text`` keep the engine's own Data1..6 / Text1..5 order."""

    kind: EventCommandKind
    raw_index: int = 0
    text: tuple[str, str, str, str, str] = ("", "", "", "", "")
    data: tuple[int, int, int, int, int, int] = (0, 0, 0, 0, 0, 0)
    # Conditional branch: which test, its operands, and the command lists for each outcome
    condition: int = 0
    condition_data: tuple[int, int, int] = (0, 0, 0)
    then_list: int = 0
    else_list: int = 0
    # SET_MOVE_ROUTE
    route: list[LegacyMoveStep] = field(default_factory=list)


@dataclass
class LegacyEventPage:
    """One page of a legacy event; later pages win when their conditions are met."""

    # Conditions (all enabled ones must hold)
    variable: tuple[int, int, int] | None = None   # (variable id, comparator 0..5, value)
    switch: tuple[int, bool] | None = None         # (switch id, required state)
    has_item: tuple[int, int] | None = None        # (item id, amount)
    self_switch: tuple[int, bool] | None = None    # (0-based self switch, required state)
    # Appearance
    graphic_type: int = 0     # 0=none, 1=character sprite, 2=tileset cut-out
    graphic: int = 0
    graphic_x: int = 0
    graphic_y: int = 0
    graphic_x2: int = 0
    graphic_y2: int = 0
    # Movement
    move_type: int = 0        # 0=fixed, 1=random, 2=route
    move_speed: int = 0       # 0..5
    move_freq: int = 0        # 0..4
    ignore_if_blocked: bool = False
    repeat_route: bool = False
    route: list[LegacyMoveStep] = field(default_factory=list)
    # Options
    walk_anim_off: bool = False
    dir_fix: bool = False
    walk_through: bool = False
    show_name: bool = False
    trigger: int = 0          # 0=action button, 1=player touch, 2=parallel process
    position: int = 1         # 0=below player, 1=same layer, 2=above player
    # Command lists keyed by the engine's 1-based list number; list 1 is the entry point
    lists: dict[int, list[LegacyEventCommand]] = field(default_factory=dict)

    @property
    def always(self) -> bool:
        """No conditions: whatever happens, the event is there."""
        return not (self.variable or self.switch or self.has_item or self.self_switch)


@dataclass
class LegacyEvent:
    """A scripted map event."""

    index: int
    name: str = ""
    x: int = 0
    y: int = 0
    is_global: bool = False
    pages: list[LegacyEventPage] = field(default_factory=list)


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
    events: list[LegacyEvent] = field(default_factory=list)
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


# What a record holds but no rule carries over: kind, reason and, if it helps, a detail
Lost = tuple[str, str, str]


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
    defense: int = 0  # Armor points
    speed: int = 0  # Weapon attack interval in milliseconds (0 = engine default)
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
    class_req: int = 0  # Key into LegacyProject.classes (0 = any class)
    class_any: tuple[int, ...] = ()  # Several allowed classes (Skywyre); empty = use class_req
    access_req: int = 0
    tool: int = 0  # 0 = not a tool, otherwise the engine's tool number (see tool_names)
    cast_spell: int = 0
    teach_spell: int = 0
    rarity: int = 0
    raw_type: int = 0
    raw_data: tuple[int, int, int] = (0, 0, 0)
    lost: list[Lost] = field(default_factory=list)


@dataclass
class LegacyNpcDrop:
    """Single loot drop entry for an NPC."""

    item_id: int
    quantity: int = 1
    chance: float = 0.0  # Normalized 0.0..100.0 percentage
    spread: float = 0.0  # 0.1 = up to 10% more or less than ``quantity``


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
    hp_regen_percent: int = 0
    exp: int = 0
    stats: dict[str, int] = field(default_factory=dict)
    drops: list[LegacyNpcDrop] = field(default_factory=list)
    spells: list[int] = field(default_factory=list)
    animation: int = 0
    spawn_time: int = 0  # 0=always, 1=day only, 2=night only
    lost: list[Lost] = field(default_factory=list)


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
    PROJECTILE = "projectile"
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
    class_req: int = 0  # Key into LegacyProject.classes (0 = any class)
    access_req: int = 0
    stat_reqs: dict[str, int] = field(default_factory=dict)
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
    lost: list[Lost] = field(default_factory=list)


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
    lost: list[Lost] = field(default_factory=list)


# Rows of BigSpells.bmp share one numbering with those of Spells.bmp. They start here
BIG_SPELL_PICTURES = 1000


@dataclass
class LegacyAnimation:
    """Two pictures that move, below and above a character, with a sound."""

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
    hp_per_level: int = 0
    mp_per_level: int = 0
    hp_regen_percent: int = 0  # Percent of max HP regained per Intersect regen tick (3 s)
    mp_regen_percent: int = 0
    points_per_level: int = 1
    # Experience needed to go from level N to N+1. Empty = Intersect's own curve.
    experience_to_next: dict[int, int] = field(default_factory=dict)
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
    has_audio: bool = True  # False: the user asked to leave sounds and music out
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
        if key.isdecimal() and f"music{key}" in self.music:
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


class LossLog:
    """Everything the converter saw but could not carry over, grouped by kind.

    Nothing should disappear without an entry here: a designer needs to know what to
    rebuild by hand, and where.
    """

    MAX_EXAMPLES = 12

    def __init__(self) -> None:
        self._entries: dict[tuple[str, str], dict[str, Any]] = {}

    def add(self, kind: str, reason: str, where: str = "", count: int = 1) -> None:
        """Record ``count`` things of ``kind`` that were not converted, and why."""
        entry = self._entries.setdefault(
            (kind, reason), {"kind": kind, "reason": reason, "count": 0, "examples": []}
        )
        entry["count"] += count
        if where and where not in entry["examples"] and len(entry["examples"]) < self.MAX_EXAMPLES:
            entry["examples"].append(where)

    def extend(self, other: "LossLog") -> None:
        for e in other.entries():
            self.add(e["kind"], e["reason"], count=e["count"])
            for where in e["examples"]:
                self.add(e["kind"], e["reason"], where, count=0)

    def entries(self) -> list[dict[str, Any]]:
        """Entries, largest first."""
        return sorted(self._entries.values(), key=lambda e: (-e["count"], e["kind"], e["reason"]))

    def count(self, kind: str) -> int:
        return sum(e["count"] for e in self._entries.values() if e["kind"] == kind)

    def __len__(self) -> int:
        return len(self._entries)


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
    switch_names: dict[int, str] = field(default_factory=dict)
    variable_names: dict[int, str] = field(default_factory=dict)
    tool_names: tuple[str, ...] = ()  # Tool number N is tool_names[N - 1]
    max_level: int = 100
    item_respawn_ms: int = 0  # Map item respawn delay (0 = Intersect default)
    combat: CombatRules = DEFAULT_RULES
    regen_in_combat: bool = False
    menu_music: str = ""  # Track of the main menu, as the old client's settings name it
    # Sounds that belong to the engine, not to a record: a hit, a player who gets hurt, a door
    # that opens by itself, one that needs a key or a switch, a warp
    hit_sound: str = ""
    hurt_sound: str = ""
    door_sound: str = ""
    key_sound: str = ""
    warp_sound: str = ""
    weapon_sound_on_hit: bool = False  # A weapon's own sound plays with every hit
    # Who goes to a map's boot point: players who left the game on that map, when they come back,
    # and players who died on it
    boot_after_logout: bool = False
    boot_after_death: bool = False
    warnings: list[str] = field(default_factory=list)
    losses: LossLog = field(default_factory=lambda: LossLog())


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
    # What was found in the source but not carried over: {kind, reason, count, examples}
    not_converted: list[dict[str, Any]] = field(default_factory=list)
    verification_passed: bool = False
    converter_version: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_markdown(self) -> str:
        lines = [
            "# OpenEcliptic Conversion Report",
            "",
            f"- **Source:** `{self.source_dir}`",
            f"- **Output:** `{self.output_dir}`",
            f"- **Converter:** `OpenEcliptic {self.converter_version}`",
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
        lines.extend(["", "## Left for you to rebuild", ""])
        if self.engine_family == EngineFamily.UNKNOWN.value:
            lines.append(
                "Everything but the pictures and sounds, because the engine was not recognised."
            )
        elif self.not_converted:
            lines.append("Found in the source, but not carried over:")
            lines.append("")
            for e in self.not_converted:
                lines.append(f"- **{e['kind']}** ({e['count']}): {e['reason']}")
                if e["examples"]:
                    more = " …" if e["count"] > len(e["examples"]) else ""
                    lines.append(f"  - {'; '.join(e['examples'])}{more}")
        else:
            lines.append("Nothing: everything found in the source was carried over.")
        if self.warnings:
            lines.extend(["", f"## Warnings ({len(self.warnings)})"])
            for w in self.warnings:
                lines.append(f"- {w}")
        if self.errors:
            lines.extend(["", f"## Errors ({len(self.errors)})"])
            for error in self.errors:
                lines.append(f"- {error}")
        return "\n".join(lines) + "\n"
