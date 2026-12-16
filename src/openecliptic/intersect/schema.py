"""Exact Intersect Engine v0.8.0-beta.583 SQLite `gamedata.db` schema and helpers.

Audited directly against `AscensionGameDev/Intersect-Engine` commit
`6c9d8853309d54f2ab80b01e00e666a7e0d1e3d1` (`v0.8.0-beta.583`, EF Core Sqlite `8.0.11`):
- 21 game tables matching `SqliteGameContextModelSnapshot.cs` 100%
- `__EFMigrationsHistory` pre-populated with all 65 applied schema migrations so
  Intersect Server loads directly without prompting or running `SqliteNetCoreGuidPatch`
- Uppercase hyphenated UUID `TEXT` convention for SQLite `Guid` columns vs lowercase
  hyphenated UUID strings inside Newtonsoft JSON payloads.
"""

from __future__ import annotations

import sqlite3
import time
import uuid
from pathlib import Path

INTERSECT_UPSTREAM_TAG = "v0.8.0-beta.583"
INTERSECT_UPSTREAM_SHA = "6c9d8853309d54f2ab80b01e00e666a7e0d1e3d1"
EF_PRODUCT_VERSION = "8.0.11"

SQL_GUID_EMPTY = "00000000-0000-0000-0000-000000000000"
JSON_GUID_EMPTY = "00000000-0000-0000-0000-000000000000"

# Reserved placeholder GUIDs that DbInterface.ValidateResourceStates() regenerates on boot.
RESERVED_RESOURCE_STATE_GUIDS: frozenset[str] = frozenset(
    {
        "00000000-0000-0000-0000-000000000001",
        "00000000-0000-0000-0000-000000000002",
    }
)

# .NET DateTime ticks at 1970-01-01T00:00:00Z
_DOTNET_UNIX_EPOCH_TICKS = 621_355_968_000_000_000


def sql_guid(value: uuid.UUID | str | None) -> str:
    """Format a GUID for SQLite `TEXT` columns (UPPERCASE hyphenated, per Microsoft.Data.Sqlite)."""
    if value is None:
        return SQL_GUID_EMPTY
    if isinstance(value, uuid.UUID):
        return str(value).upper()
    s = str(value).strip()
    if not s:
        return SQL_GUID_EMPTY
    return str(uuid.UUID(s)).upper()


def json_guid(value: uuid.UUID | str | None) -> str:
    """Format a GUID for Newtonsoft.Json serialized payloads (lowercase hyphenated)."""
    if value is None:
        return JSON_GUID_EMPTY
    if isinstance(value, uuid.UUID):
        return str(value).lower()
    s = str(value).strip()
    if not s:
        return JSON_GUID_EMPTY
    return str(uuid.UUID(s)).lower()


def dotnet_time_binary(unix_seconds: float | None = None, offset_ticks: int = 0) -> int:
    """Return a positive signed int64 matching .NET `DateTime.UtcNow.ToBinary()`."""
    ts = time.time() if unix_seconds is None else unix_seconds
    ticks = _DOTNET_UNIX_EPOCH_TICKS + int(ts * 10_000_000) + offset_ticks
    return (1 << 62) | ticks


GAME_MIGRATION_IDS: tuple[str, ...] = (
    "20180905042857_Initial",
    "20190303234637_SpellUpgrades_OnHit_Shields",
    "20190306224847_BoundSpells",
    "20190320233655_ItemRarityAndSpellQuickCast",
    "20190530000628_AddingCraftingQuantities",
    "20190611170819_CombiningSwitchesVariables",
    "20190615010038_AddingExpOveridesToClasses",
    "20190618013705_AddingFoldersToGameObjects",
    "20190618014158_AddingFoldersToVaraibles",
    "20190712220904_AddingAnimationSoundCompletionOpt",
    "20190726203949_SpellUpgrades_Percentage_Buffs",
    "20190727120303_ItemUpgrades_Percentage_Based_Stats",
    "20191030214236_Spell_Upgrades_Traps_Item_Upgrades_Effects_Event_Upgrades_Labels",
    "20200216143942_MoreGraularAttackSpeedOptions",
    "20201001163344_ItemAndSpellCooldownImprovements",
    "20201004032158_EnablingCerasVersionTolerance",
    "20201016122614_AddItemAndNpcColors",
    "20201222164741_NpcResetRadius",
    "20210423131813_AddItemSpellIgnoreCdrOptions",
    "20210423141451_AddIndividualizedLootOptionToNpcs",
    "20210509070229_AddingQuestCategoriesAndOrderValues",
    "20210512071349_BoundItemExtension",
    "20210513080440_AddItemStackCaps",
    "20210607115442_AddedCanGuildBankOptionToItems",
    "20210611154131_AddingGuildVariables",
    "20210622051409_AddingRequirementNotMetMessages",
    "20210630114724_CraftingCommonEvents",
    "20210703145618_AddingShopSoundEffects",
    "20210815153451_TickAnimationMigration",
    "20211026130945_NpcImmunityMigration",
    "20211031200145_FixQuestTaskCompletionEvents",
    "20220415212418_BlockProperties",
    "20220417193749_RandomCrafting",
    "20220624102443_AddingHideEquipmentMapProperty",
    "20220708174300_GrappleOptions",
    "20220831194419_AddedCraftRequirements",
    "20220925050711_CustomAnimations",
    "20220926042726_AddedConfigurableItemDespawnTimes",
    "20221016001123_MultipleBonusEffectsMigration",
    "20221016173617_AddUserVariables",
    "20221017220000_DropColumns",
    "20221018220000_PatchTables",
    "20230930000000_Net7Upgrade",
    "20231119210128_StatRangeMigration",
    "20240330154744_ItemEventTriggerMigration",
    "20240607105636_HomingProjectile",
    "20240608185758_ParallelEvents",
    "20250116185256_FixVariables",
    "20250116192413_RenameVariableDescriptorTypes",
    "20250226212851_RenameAnimationDescriptor",
    "20250227163447_RenameClassDescriptor",
    "20250227164136_RenameCraftingDescriptors",
    "20250227170657_RenameEventDescriptor",
    "20250227174130_RenameItemDescriptor",
    "20250227180137_RenameNPCDescriptor",
    "20250227182428_RenameProjectileDescriptor",
    "20250227183343_RenameQuestDescriptor",
    "20250227184021_RenameResourceDescriptor",
    "20250227185931_RenameShopDescriptor",
    "20250227190524_RenameSpellDescriptor",
    "20250227192506_RenameTilesetDescriptor",
    "20250227193231_RenameDaylightCycleDescriptor",
    "20250227194211_RenameLightDescriptor",
    "20250227194424_ChangeGameObjectNamespaces",
    "20250326125418_ResourceStates",
)

GAME_TABLES: frozenset[str] = frozenset(
    {
        "Animations",
        "Classes",
        "CraftingTables",
        "Crafts",
        "Events",
        "GuildVariables",
        "Items",
        "Items_EquipmentProperties",
        "MapFolders",
        "Maps",
        "Npcs",
        "PlayerVariables",
        "Projectiles",
        "Quests",
        "Resources",
        "ServerVariables",
        "Shops",
        "Spells",
        "Tilesets",
        "Time",
        "UserVariables",
    }
)

# SQLite GUID columns per table (every non-NULL value must be uppercase hyphenated UUID).
GUID_COLUMNS_BY_TABLE: dict[str, tuple[str, ...]] = {
    "Animations": ("Id",),
    "Classes": ("Id", "AttackAnimation", "SpawnMap"),
    "CraftingTables": ("Id",),
    "Crafts": ("Id", "Event", "ItemId"),
    "Events": ("Id", "MapId"),
    "GuildVariables": ("Id",),
    "Items": (
        "Id",
        "Animation",
        "AttackAnimation",
        "EquipmentAnimation",
        "Event",
        "Projectile",
        "Spell",
    ),
    "Items_EquipmentProperties": ("DescriptorId",),
    "MapFolders": ("Id",),
    "Maps": ("Id", "Up", "Down", "Left", "Right", "WeatherAnimation"),
    "Npcs": ("Id", "AttackAnimation", "OnDeathEvent", "OnDeathPartyEvent"),
    "PlayerVariables": ("Id",),
    "Projectiles": ("Id", "Ammo", "Spell"),
    "Quests": ("Id", "StartEvent", "EndEvent"),
    "Resources": ("Id", "DeathAnimation", "Event"),
    "ServerVariables": ("Id",),
    "Shops": ("Id", "DefaultCurrency"),
    "Spells": (
        "Id",
        "CastAnimation",
        "Event",
        "HitAnimation",
        "TickAnimation",
        "Projectile",
        "Warp_MapId",
    ),
    "Tilesets": ("Id",),
    "Time": ("Id",),
    "UserVariables": ("Id",),
}

# EF Core [Owned] value-type columns that must never be NULL when rows are present.
OWNED_NON_NULL_COLUMNS: dict[str, tuple[str, ...]] = {
    "Animations": (
        "Lower_AlternateRenderLayer",
        "Lower_DisableRotations",
        "Lower_FrameCount",
        "Lower_FrameSpeed",
        "Lower_LoopCount",
        "Lower_XFrames",
        "Lower_YFrames",
        "Upper_AlternateRenderLayer",
        "Upper_DisableRotations",
        "Upper_FrameCount",
        "Upper_FrameSpeed",
        "Upper_LoopCount",
        "Upper_XFrames",
        "Upper_YFrames",
    ),
    "Items": (
        "Consumable_Percentage",
        "Consumable_Type",
        "Consumable_Value",
    ),
    "Spells": (
        "Combat_CastRange",
        "Combat_CritChance",
        "Combat_CritMultiplier",
        "Combat_DamageType",
        "Combat_Duration",
        "Combat_Effect",
        "Combat_Friendly",
        "Combat_HitRadius",
        "Combat_HoTDoT",
        "Combat_HotDotInterval",
        "OnHit",
        "Projectile",
        "Combat_Scaling",
        "Combat_ScalingStat",
        "Combat_TargetType",
        "Trap",
        "Dash_IgnoreActiveResources",
        "Dash_IgnoreInactiveResources",
        "Dash_IgnoreMapBlocks",
        "Dash_IgnoreZDimensionAttributes",
        "Warp_Dir",
        "Warp_MapId",
        "Warp_X",
        "Warp_Y",
    ),
    "Items_EquipmentProperties": (
        "StatRange_Attack_LowRange",
        "StatRange_Attack_HighRange",
        "StatRange_AbilityPower_LowRange",
        "StatRange_AbilityPower_HighRange",
        "StatRange_Defense_LowRange",
        "StatRange_Defense_HighRange",
        "StatRange_MagicResist_LowRange",
        "StatRange_MagicResist_HighRange",
        "StatRange_Speed_LowRange",
        "StatRange_Speed_HighRange",
    ),
}

GAMEDATA_DDL = """
PRAGMA foreign_keys = ON;

CREATE TABLE "__EFMigrationsHistory" (
    "MigrationId" TEXT NOT NULL CONSTRAINT "PK___EFMigrationsHistory" PRIMARY KEY,
    "ProductVersion" TEXT NOT NULL
);

CREATE TABLE "Animations" (
    "Id" TEXT NOT NULL CONSTRAINT "PK_Animations" PRIMARY KEY,
    "Name" TEXT NULL,
    "CompleteSound" INTEGER NOT NULL DEFAULT 0,
    "Folder" TEXT NULL,
    "Sound" TEXT NULL,
    "TimeCreated" INTEGER NOT NULL,
    "Lower_AlternateRenderLayer" INTEGER NULL,
    "Lower_DisableRotations" INTEGER NULL,
    "Lower_FrameCount" INTEGER NULL,
    "Lower_FrameSpeed" INTEGER NULL,
    "Lower_Light" TEXT NULL,
    "Lower_LoopCount" INTEGER NULL,
    "Lower_Sprite" TEXT NULL,
    "Lower_XFrames" INTEGER NULL,
    "Lower_YFrames" INTEGER NULL,
    "Upper_AlternateRenderLayer" INTEGER NULL,
    "Upper_DisableRotations" INTEGER NULL,
    "Upper_FrameCount" INTEGER NULL,
    "Upper_FrameSpeed" INTEGER NULL,
    "Upper_Light" TEXT NULL,
    "Upper_LoopCount" INTEGER NULL,
    "Upper_Sprite" TEXT NULL,
    "Upper_XFrames" INTEGER NULL,
    "Upper_YFrames" INTEGER NULL
);

CREATE TABLE "Classes" (
    "Id" TEXT NOT NULL CONSTRAINT "PK_Classes" PRIMARY KEY,
    "Name" TEXT NULL,
    "AttackAnimation" TEXT NOT NULL,
    "AttackSpeedModifier" INTEGER NOT NULL,
    "AttackSpeedValue" INTEGER NOT NULL,
    "AttackSpriteOverride" TEXT NULL,
    "BaseExp" INTEGER NOT NULL,
    "BasePoints" INTEGER NOT NULL,
    "CritChance" INTEGER NOT NULL,
    "CritMultiplier" REAL NOT NULL,
    "Damage" INTEGER NOT NULL,
    "DamageType" INTEGER NOT NULL,
    "ExpIncrease" INTEGER NOT NULL,
    "ExperienceOverrides" TEXT NULL,
    "Folder" TEXT NULL,
    "IncreasePercentage" INTEGER NOT NULL,
    "BaseStats" TEXT NULL,
    "BaseVitals" TEXT NULL,
    "Items" TEXT NULL,
    "Spells" TEXT NULL,
    "Sprites" TEXT NULL,
    "Locked" INTEGER NOT NULL,
    "PointIncrease" INTEGER NOT NULL,
    "VitalRegen" TEXT NULL,
    "Scaling" INTEGER NOT NULL,
    "ScalingStat" INTEGER NOT NULL,
    "SpawnDir" INTEGER NOT NULL,
    "SpawnMap" TEXT NOT NULL,
    "SpawnX" INTEGER NOT NULL,
    "SpawnY" INTEGER NOT NULL,
    "StatIncreases" TEXT NULL,
    "TimeCreated" INTEGER NOT NULL,
    "VitalIncreases" TEXT NULL
);

CREATE TABLE "CraftingTables" (
    "Id" TEXT NOT NULL CONSTRAINT "PK_CraftingTables" PRIMARY KEY,
    "Name" TEXT NULL,
    "Crafts" TEXT NULL,
    "Folder" TEXT NULL,
    "TimeCreated" INTEGER NOT NULL
);

CREATE TABLE "Crafts" (
    "Id" TEXT NOT NULL CONSTRAINT "PK_Crafts" PRIMARY KEY,
    "Name" TEXT NULL,
    "Event" TEXT NOT NULL,
    "FailureChance" INTEGER NOT NULL,
    "Folder" TEXT NULL,
    "Ingredients" TEXT NULL,
    "ItemId" TEXT NOT NULL,
    "ItemLossChance" INTEGER NOT NULL,
    "CraftingRequirements" TEXT NULL,
    "Quantity" INTEGER NOT NULL,
    "Time" INTEGER NOT NULL,
    "TimeCreated" INTEGER NOT NULL
);

CREATE TABLE "Events" (
    "Id" TEXT NOT NULL CONSTRAINT "PK_Events" PRIMARY KEY,
    "Name" TEXT NULL,
    "CanRunInParallel" INTEGER NOT NULL,
    "CommonEvent" INTEGER NOT NULL,
    "Folder" TEXT NULL,
    "Global" INTEGER NOT NULL,
    "MapId" TEXT NOT NULL,
    "Pages" TEXT NULL,
    "SpawnX" INTEGER NOT NULL,
    "SpawnY" INTEGER NOT NULL,
    "TimeCreated" INTEGER NOT NULL
);

CREATE TABLE "GuildVariables" (
    "Id" TEXT NOT NULL CONSTRAINT "PK_GuildVariables" PRIMARY KEY,
    "Name" TEXT NULL,
    "DataType" INTEGER NOT NULL,
    "Folder" TEXT NULL,
    "TextId" TEXT NULL,
    "TimeCreated" INTEGER NOT NULL
);

CREATE TABLE "Items" (
    "Id" TEXT NOT NULL CONSTRAINT "PK_Items" PRIMARY KEY,
    "Name" TEXT NULL,
    "Animation" TEXT NOT NULL,
    "AttackAnimation" TEXT NOT NULL,
    "AttackSpeedModifier" INTEGER NOT NULL,
    "AttackSpeedValue" INTEGER NOT NULL,
    "BlockAbsorption" INTEGER NOT NULL,
    "BlockAmount" INTEGER NOT NULL,
    "BlockChance" INTEGER NOT NULL,
    "CanBag" INTEGER NOT NULL,
    "CanBank" INTEGER NOT NULL,
    "Bound" INTEGER NOT NULL,
    "CanGuildBank" INTEGER NOT NULL,
    "CanSell" INTEGER NOT NULL,
    "CanTrade" INTEGER NOT NULL,
    "CannotUseMessage" TEXT NULL,
    "Cooldown" INTEGER NOT NULL,
    "CooldownGroup" TEXT NULL,
    "CritChance" INTEGER NOT NULL,
    "CritMultiplier" REAL NOT NULL,
    "Damage" INTEGER NOT NULL,
    "DamageType" INTEGER NOT NULL,
    "Description" TEXT NULL,
    "DespawnTime" INTEGER NOT NULL,
    "DropChanceOnDeath" INTEGER NOT NULL,
    "Effects" TEXT NULL,
    "EquipmentAnimation" TEXT NOT NULL,
    "EquipmentSlot" INTEGER NOT NULL,
    "Event" TEXT NOT NULL,
    "EventTriggers" TEXT NULL,
    "FemalePaperdoll" TEXT NULL,
    "Folder" TEXT NULL,
    "Icon" TEXT NULL,
    "IgnoreCooldownReduction" INTEGER NOT NULL,
    "IgnoreGlobalCooldown" INTEGER NOT NULL,
    "ItemType" INTEGER NOT NULL,
    "Color" TEXT NULL,
    "UsageRequirements" TEXT NULL,
    "MalePaperdoll" TEXT NULL,
    "MaxBankStack" INTEGER NOT NULL,
    "MaxInventoryStack" INTEGER NOT NULL,
    "PercentageStatsGiven" TEXT NULL,
    "PercentageVitalsGiven" TEXT NULL,
    "Price" INTEGER NOT NULL,
    "Projectile" TEXT NOT NULL,
    "QuickCast" INTEGER NOT NULL,
    "Rarity" INTEGER NOT NULL,
    "Scaling" INTEGER NOT NULL,
    "ScalingStat" INTEGER NOT NULL,
    "DestroySpell" INTEGER NOT NULL,
    "SlotCount" INTEGER NOT NULL,
    "Speed" INTEGER NOT NULL,
    "Spell" TEXT NOT NULL,
    "Stackable" INTEGER NOT NULL,
    "StatsGiven" TEXT NULL,
    "TimeCreated" INTEGER NOT NULL,
    "Tool" INTEGER NOT NULL,
    "TwoHanded" INTEGER NOT NULL,
    "VitalsGiven" TEXT NULL,
    "VitalsRegen" TEXT NULL,
    "WeaponSpriteOverride" TEXT NULL,
    "Consumable_Percentage" INTEGER NULL,
    "Consumable_Type" INTEGER NULL,
    "Consumable_Value" INTEGER NULL
);

CREATE TABLE "Items_EquipmentProperties" (
    "DescriptorId" TEXT NOT NULL CONSTRAINT "PK_Items_EquipmentProperties" PRIMARY KEY,
    "StatRange_Attack_LowRange" INTEGER NULL,
    "StatRange_Attack_HighRange" INTEGER NULL,
    "StatRange_AbilityPower_LowRange" INTEGER NULL,
    "StatRange_AbilityPower_HighRange" INTEGER NULL,
    "StatRange_Defense_LowRange" INTEGER NULL,
    "StatRange_Defense_HighRange" INTEGER NULL,
    "StatRange_MagicResist_LowRange" INTEGER NULL,
    "StatRange_MagicResist_HighRange" INTEGER NULL,
    "StatRange_Speed_LowRange" INTEGER NULL,
    "StatRange_Speed_HighRange" INTEGER NULL,
    "Seed" INTEGER NULL,
    CONSTRAINT "FK_Items_EquipmentProperties_Items_DescriptorId"
        FOREIGN KEY ("DescriptorId") REFERENCES "Items" ("Id") ON DELETE CASCADE
);

CREATE TABLE "MapFolders" (
    "Id" TEXT NOT NULL CONSTRAINT "PK_MapFolders" PRIMARY KEY,
    "JsonData" TEXT NULL
);

CREATE TABLE "Maps" (
    "Id" TEXT NOT NULL CONSTRAINT "PK_Maps" PRIMARY KEY,
    "Name" TEXT NULL,
    "AHue" INTEGER NOT NULL,
    "Attributes" BLOB NULL,
    "BHue" INTEGER NOT NULL,
    "Brightness" INTEGER NOT NULL,
    "Down" TEXT NOT NULL,
    "Events" TEXT NULL,
    "Fog" TEXT NULL,
    "FogTransparency" INTEGER NOT NULL,
    "FogXSpeed" INTEGER NOT NULL,
    "FogYSpeed" INTEGER NOT NULL,
    "GHue" INTEGER NOT NULL,
    "HideEquipment" INTEGER NOT NULL,
    "IsIndoors" INTEGER NOT NULL,
    "Left" TEXT NOT NULL,
    "Lights" TEXT NULL,
    "Music" TEXT NULL,
    "NpcSpawns" TEXT NULL,
    "OverlayGraphic" TEXT NULL,
    "Panorama" TEXT NULL,
    "PlayerLightColor" TEXT NULL,
    "PlayerLightExpand" REAL NOT NULL,
    "PlayerLightIntensity" INTEGER NOT NULL,
    "PlayerLightSize" INTEGER NOT NULL,
    "RHue" INTEGER NOT NULL,
    "Revision" INTEGER NOT NULL,
    "Right" TEXT NOT NULL,
    "Sound" TEXT NULL,
    "TileData" BLOB NULL,
    "TimeCreated" INTEGER NOT NULL,
    "Up" TEXT NOT NULL,
    "WeatherAnimation" TEXT NOT NULL,
    "WeatherIntensity" INTEGER NOT NULL,
    "WeatherXSpeed" INTEGER NOT NULL,
    "WeatherYSpeed" INTEGER NOT NULL,
    "ZoneType" INTEGER NOT NULL
);

CREATE TABLE "Npcs" (
    "Id" TEXT NOT NULL CONSTRAINT "PK_Npcs" PRIMARY KEY,
    "Name" TEXT NULL,
    "Aggressive" INTEGER NOT NULL,
    "AttackAllies" INTEGER NOT NULL,
    "AttackAnimation" TEXT NOT NULL,
    "AttackOnSightConditions" TEXT NULL,
    "AttackSpeedModifier" INTEGER NOT NULL,
    "AttackSpeedValue" INTEGER NOT NULL,
    "Spells" TEXT NULL,
    "CritChance" INTEGER NOT NULL,
    "CritMultiplier" REAL NOT NULL,
    "Damage" INTEGER NOT NULL,
    "DamageType" INTEGER NOT NULL,
    "Experience" INTEGER NOT NULL,
    "FleeHealthPercentage" INTEGER NOT NULL,
    "FocusHighestDamageDealer" INTEGER NOT NULL,
    "Folder" TEXT NULL,
    "Immunities" TEXT NULL,
    "IndividualizedLoot" INTEGER NOT NULL,
    "AggroList" TEXT NULL,
    "Color" TEXT NULL,
    "Drops" TEXT NULL,
    "MaxVital" TEXT NULL,
    "Stats" TEXT NULL,
    "Level" INTEGER NOT NULL,
    "Movement" INTEGER NOT NULL,
    "NpcVsNpcEnabled" INTEGER NOT NULL,
    "OnDeathEvent" TEXT NOT NULL,
    "OnDeathPartyEvent" TEXT NOT NULL,
    "PlayerCanAttackConditions" TEXT NULL,
    "PlayerFriendConditions" TEXT NULL,
    "VitalRegen" TEXT NULL,
    "ResetRadius" INTEGER NOT NULL,
    "Scaling" INTEGER NOT NULL,
    "ScalingStat" INTEGER NOT NULL,
    "SightRange" INTEGER NOT NULL,
    "SpawnDuration" INTEGER NOT NULL,
    "SpellFrequency" INTEGER NOT NULL,
    "Sprite" TEXT NULL,
    "Swarm" INTEGER NOT NULL,
    "Tenacity" REAL NOT NULL,
    "TimeCreated" INTEGER NOT NULL
);

CREATE TABLE "PlayerVariables" (
    "Id" TEXT NOT NULL CONSTRAINT "PK_PlayerVariables" PRIMARY KEY,
    "Name" TEXT NULL,
    "DataType" INTEGER NOT NULL,
    "Folder" TEXT NULL,
    "TextId" TEXT NULL,
    "TimeCreated" INTEGER NOT NULL
);

CREATE TABLE "Projectiles" (
    "Id" TEXT NOT NULL CONSTRAINT "PK_Projectiles" PRIMARY KEY,
    "Name" TEXT NULL,
    "Ammo" TEXT NOT NULL,
    "AmmoRequired" INTEGER NOT NULL,
    "Animations" TEXT NULL,
    "Delay" INTEGER NOT NULL,
    "DirectShotBehavior" INTEGER NOT NULL,
    "Folder" TEXT NULL,
    "GrappleHook" INTEGER NOT NULL,
    "GrappleHookOptions" TEXT NULL,
    "HomingBehavior" INTEGER NOT NULL,
    "IgnoreActiveResources" INTEGER NOT NULL,
    "IgnoreExhaustedResources" INTEGER NOT NULL,
    "IgnoreMapBlocks" INTEGER NOT NULL,
    "IgnoreZDimension" INTEGER NOT NULL,
    "Knockback" INTEGER NOT NULL,
    "PierceTarget" INTEGER NOT NULL,
    "Quantity" INTEGER NOT NULL,
    "Range" INTEGER NOT NULL,
    "SpawnLocations" TEXT NULL,
    "Speed" INTEGER NOT NULL,
    "Spell" TEXT NOT NULL,
    "TimeCreated" INTEGER NOT NULL
);

CREATE TABLE "Quests" (
    "Id" TEXT NOT NULL CONSTRAINT "PK_Quests" PRIMARY KEY,
    "Name" TEXT NULL,
    "BeforeDescription" TEXT NULL,
    "CompletedCategory" TEXT NULL,
    "DoNotShowUnlessRequirementsMet" INTEGER NOT NULL,
    "EndDescription" TEXT NULL,
    "EndEvent" TEXT NOT NULL,
    "Folder" TEXT NULL,
    "InProgressCategory" TEXT NULL,
    "InProgressDescription" TEXT NULL,
    "Requirements" TEXT NULL,
    "LogAfterComplete" INTEGER NOT NULL,
    "LogBeforeOffer" INTEGER NOT NULL,
    "OrderValue" INTEGER NOT NULL,
    "Quitable" INTEGER NOT NULL,
    "Repeatable" INTEGER NOT NULL,
    "StartDescription" TEXT NULL,
    "StartEvent" TEXT NOT NULL,
    "Tasks" TEXT NULL,
    "TimeCreated" INTEGER NOT NULL,
    "UnstartedCategory" TEXT NULL
);

CREATE TABLE "Resources" (
    "Id" TEXT NOT NULL CONSTRAINT "PK_Resources" PRIMARY KEY,
    "Name" TEXT NULL,
    "CannotHarvestMessage" TEXT NULL,
    "DeathAnimation" TEXT NOT NULL,
    "Event" TEXT NOT NULL,
    "Folder" TEXT NULL,
    "Drops" TEXT NULL,
    "HarvestingRequirements" TEXT NULL,
    "States" TEXT NULL,
    "MaxHp" INTEGER NOT NULL,
    "MinHp" INTEGER NOT NULL,
    "SpawnDuration" INTEGER NOT NULL,
    "TimeCreated" INTEGER NOT NULL,
    "Tool" INTEGER NOT NULL,
    "UseExplicitMaxHealthForResourceStates" INTEGER NOT NULL,
    "VitalRegen" INTEGER NOT NULL,
    "WalkableAfter" INTEGER NOT NULL,
    "WalkableBefore" INTEGER NOT NULL
);

CREATE TABLE "ServerVariables" (
    "Id" TEXT NOT NULL CONSTRAINT "PK_ServerVariables" PRIMARY KEY,
    "Name" TEXT NULL,
    "DataType" INTEGER NOT NULL,
    "Folder" TEXT NULL,
    "Value" TEXT NULL,
    "TextId" TEXT NULL,
    "TimeCreated" INTEGER NOT NULL
);

CREATE TABLE "Shops" (
    "Id" TEXT NOT NULL CONSTRAINT "PK_Shops" PRIMARY KEY,
    "Name" TEXT NULL,
    "BuySound" TEXT NULL,
    "BuyingWhitelist" INTEGER NOT NULL,
    "DefaultCurrency" TEXT NOT NULL,
    "Folder" TEXT NULL,
    "BuyingItems" TEXT NULL,
    "SellingItems" TEXT NULL,
    "SellSound" TEXT NULL,
    "TimeCreated" INTEGER NOT NULL
);

CREATE TABLE "Spells" (
    "Id" TEXT NOT NULL CONSTRAINT "PK_Spells" PRIMARY KEY,
    "Name" TEXT NULL,
    "Bound" INTEGER NOT NULL,
    "CannotCastMessage" TEXT NULL,
    "CastAnimation" TEXT NOT NULL,
    "CastDuration" INTEGER NOT NULL,
    "CastSpriteOverride" TEXT NULL,
    "CooldownDuration" INTEGER NOT NULL,
    "CooldownGroup" TEXT NULL,
    "Description" TEXT NULL,
    "Event" TEXT NOT NULL,
    "Folder" TEXT NULL,
    "HitAnimation" TEXT NOT NULL,
    "Icon" TEXT NULL,
    "IgnoreCooldownReduction" INTEGER NOT NULL,
    "IgnoreGlobalCooldown" INTEGER NOT NULL,
    "CastRequirements" TEXT NULL,
    "SpellType" INTEGER NOT NULL,
    "TickAnimation" TEXT NOT NULL,
    "TimeCreated" INTEGER NOT NULL,
    "VitalCost" TEXT NULL,
    "Combat_CastRange" INTEGER NULL,
    "Combat_CritChance" INTEGER NULL,
    "Combat_CritMultiplier" REAL NULL,
    "Combat_DamageType" INTEGER NULL,
    "Combat_Duration" INTEGER NULL,
    "Combat_Effect" INTEGER NULL,
    "Combat_Friendly" INTEGER NULL,
    "Combat_HitRadius" INTEGER NULL,
    "Combat_HoTDoT" INTEGER NULL,
    "Combat_HotDotInterval" INTEGER NULL,
    "OnHit" INTEGER NULL,
    "PercentageStatDiff" TEXT NULL,
    "Projectile" TEXT NULL,
    "Combat_Scaling" INTEGER NULL,
    "Combat_ScalingStat" INTEGER NULL,
    "StatDiff" TEXT NULL,
    "Combat_TargetType" INTEGER NULL,
    "Combat_TransformSprite" TEXT NULL,
    "Trap" INTEGER NULL,
    "VitalDiff" TEXT NULL,
    "Dash_IgnoreActiveResources" INTEGER NULL,
    "Dash_IgnoreInactiveResources" INTEGER NULL,
    "Dash_IgnoreMapBlocks" INTEGER NULL,
    "Dash_IgnoreZDimensionAttributes" INTEGER NULL,
    "Warp_Dir" INTEGER NULL,
    "Warp_MapId" TEXT NULL,
    "Warp_X" INTEGER NULL,
    "Warp_Y" INTEGER NULL
);

CREATE TABLE "Tilesets" (
    "Id" TEXT NOT NULL CONSTRAINT "PK_Tilesets" PRIMARY KEY,
    "Name" TEXT NULL,
    "TimeCreated" INTEGER NOT NULL
);

CREATE TABLE "Time" (
    "Id" TEXT NOT NULL CONSTRAINT "PK_Time" PRIMARY KEY,
    "DaylightHues" TEXT NULL,
    "RangeInterval" INTEGER NOT NULL,
    "Rate" REAL NOT NULL,
    "SyncTime" INTEGER NOT NULL
);

CREATE TABLE "UserVariables" (
    "Id" TEXT NOT NULL CONSTRAINT "PK_UserVariables" PRIMARY KEY,
    "Name" TEXT NULL,
    "DataType" INTEGER NOT NULL,
    "Folder" TEXT NULL,
    "TextId" TEXT NULL,
    "TimeCreated" INTEGER NOT NULL
);
"""


def init_gamedata_db(db_path: Path | str, *, overwrite: bool = True) -> sqlite3.Connection:
    """Create and initialize a fresh Intersect v0.8.0-beta SQLite `gamedata.db`.

    Creates all 21 game tables + `__EFMigrationsHistory` populated with all 65
    applied schema migrations (`ProductVersion = '8.0.11'`).
    """
    if str(db_path) != ":memory:":
        path = Path(db_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        if overwrite and path.exists():
            path.unlink()
        conn = sqlite3.connect(str(path))
    else:
        conn = sqlite3.connect(":memory:")

    conn.execute("PRAGMA foreign_keys = ON;")
    conn.executescript(GAMEDATA_DDL)
    conn.executemany(
        'INSERT INTO "__EFMigrationsHistory" ("MigrationId", "ProductVersion") VALUES (?, ?)',
        [(migration_id, EF_PRODUCT_VERSION) for migration_id in GAME_MIGRATION_IDS],
    )
    conn.commit()
    return conn
