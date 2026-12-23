"""Items, spells, monsters, shops, resources and classes after the conversion."""

from __future__ import annotations

import json
import unittest

from helpers import ConversionTestCase, make_game, make_manifest, make_map
from openecliptic import combat
from openecliptic.intersect import SQL_GUID_EMPTY
from openecliptic.ir import (
    EngineVariant,
    EquipSlot,
    ItemKind,
    LegacyClass,
    LegacyItem,
    LegacyNpc,
    LegacyNpcDrop,
    LegacyResource,
    LegacyShop,
    LegacyShopTrade,
    LegacySpell,
    SpellKind,
)

GOLD = LegacyItem(1, "Gold", kind=ItemKind.CURRENCY, stackable=True)
SWORD = LegacyItem(
    2, "Sword", kind=ItemKind.EQUIPMENT, equip_slot=EquipSlot.WEAPON, damage=8, price=50
)


class TestItems(ConversionTestCase):
    def test_weapon_keeps_its_numbers_and_its_speed(self) -> None:
        axe = LegacyItem(
            3, "Axe", kind=ItemKind.EQUIPMENT, equip_slot=EquipSlot.WEAPON, damage=12, speed=700,
            tool=2, animation=0,
        )
        game = self.convert(
            make_game(items={2: SWORD, 3: axe}, combat=combat.MIRAGE, tool_names=("Rod", "Hatchet"))
        )
        row = game.row("Items", "Axe")
        self.assertEqual((row["Damage"], row["Scaling"]), (12, 50))
        # "Speed" is a column the engine never reads
        self.assertEqual((row["AttackSpeedModifier"], row["AttackSpeedValue"]), (1, 700))
        self.assertEqual(row["Tool"], 1)
        self.assertEqual(game.config()["Equipment"]["ToolTypes"], ["Rod", "Hatchet"])
        self.assertEqual(game.row("Items", "Sword")["AttackSpeedValue"], 1000)
        self.assertEqual(game.row("Items", "Sword")["Tool"], -1)

    def test_armor_counts_as_much_as_before(self) -> None:
        mail = LegacyItem(
            4, "Mail", kind=ItemKind.EQUIPMENT, equip_slot=EquipSlot.ARMOR, defense=6,
            stat_bonuses={"strength": 2},
        )
        game = self.convert(make_game(items={4: mail}, combat=combat.MIRAGE))
        stats = json.loads(game.row("Items", "Mail")["StatsGiven"])
        self.assertEqual(stats[combat.DEFENSE], 6 * combat.MIRAGE.armor_to_defense)
        self.assertEqual(stats[combat.ATTACK], 2)

    def test_requirements_say_what_is_missing(self) -> None:
        blade = LegacyItem(
            5, "Blade", kind=ItemKind.EQUIPMENT, equip_slot=EquipSlot.WEAPON, damage=20,
            stat_reqs={"strength": 40}, level_req=3, class_req=2,
        )
        row = self.convert(make_game(items={5: blade})).row("Items", "Blade")
        self.assertEqual(
            row["CannotUseMessage"], "You need level 3, 40 Strength, the class Mage."
        )
        (alternative,) = json.loads(row["UsageRequirements"])
        self.assertEqual(len(alternative["Conditions"]), 3)

    def test_potion_that_restores_two_things(self) -> None:
        tonic = LegacyItem(6, "Tonic", kind=ItemKind.CONSUMABLE, add_hp=15, add_mp=5)
        game = self.convert(make_game(items={6: tonic}))
        row = game.row("Items", "Tonic")
        self.assertEqual((row["Consumable_Type"], row["Consumable_Value"]), (0, 15))
        self.assertIn("OnUse", json.loads(row["EventTriggers"]))
        event = game.event("Used: Tonic")
        self.assertEqual(event.kinds(), ["RestoreMp"])
        self.assertEqual(event.commands()[0]["Amount"], 5)

    def test_spell_book_teaches_once_and_checks_the_spell(self) -> None:
        fire = LegacySpell(1, "Fire", vital_delta=10, level_req=7)
        book = LegacyItem(7, "Book", kind=ItemKind.SPELL, teach_spell=1)
        row = self.convert(make_game(items={7: book}, spells={1: fire})).row("Items", "Book")
        self.assertEqual((row["ItemType"], row["DestroySpell"], row["QuickCast"]), (4, 1, 0))
        self.assertEqual(row["CannotUseMessage"], "You need level 7.")


class TestSpells(ConversionTestCase):
    def spell(self, **fields: object) -> dict:
        game = self.convert(
            make_game(spells={1: LegacySpell(1, "Spell", **fields)}, combat=combat.MIRAGE)
        )
        return dict(game.row("Spells", "Spell"))

    def test_healing_ignores_magic_resistance(self) -> None:
        """Healing runs through a damage formula. As magic damage, resistance would cut it."""
        heal = self.spell(kind=SpellKind.HEAL_HP, vital_delta=30, range=5)
        self.assertEqual((heal["VitalDiff"], heal["Combat_DamageType"]), ("[-30,0]", 2))
        self.assertEqual((heal["Combat_Friendly"], heal["Combat_TargetType"]), (1, 1))

    def test_targets(self) -> None:
        self.assertEqual(self.spell(kind=SpellKind.HEAL_HP, vital_delta=9)["Combat_TargetType"], 0)
        around_me = self.spell(vital_delta=9, is_aoe=True, aoe_radius=3)
        self.assertEqual((around_me["Combat_TargetType"], around_me["Combat_HitRadius"]), (2, 3))
        around_it = self.spell(vital_delta=9, is_aoe=True, aoe_radius=3, range=6)
        self.assertEqual((around_it["Combat_TargetType"], around_it["Combat_CastRange"]), (1, 6))

    def test_stun_does_not_hurt(self) -> None:
        stun = self.spell(kind=SpellKind.DAMAGE_HP, vital_delta=0, stun_ms=2000, range=5)
        self.assertEqual((stun["Combat_Effect"], stun["Combat_Duration"]), (2, 2000))
        self.assertEqual((stun["VitalDiff"], stun["Combat_Scaling"]), ("[0,0]", 0))

    def test_numbers_stay_within_what_the_editor_opens(self) -> None:
        huge = self.spell(vital_delta=50_000, range=90, mp_cost=99_999, aoe_radius=400)
        self.assertEqual(json.loads(huge["VitalDiff"]), [10_000, 0])
        self.assertEqual((huge["Combat_CastRange"], huge["Combat_HitRadius"]), (20, 100))

    def test_scripted_spell_leaves_a_marked_gap(self) -> None:
        game = self.convert(make_game(spells={1: LegacySpell(1, "Rift", kind=SpellKind.SCRIPTED)}))
        event = game.row("Events", "Spell: Rift")
        self.assertEqual(event["Folder"], "To rebuild")
        self.assertEqual(game.row("Spells", "Rift")["Event"], event["Id"])
        self.assertEqual(game.losses()["Scripted spell"], 1)


class TestMonsters(ConversionTestCase):
    def test_loot_pace_and_strength(self) -> None:
        rat = LegacyNpc(
            1, "Rat", sprite=1, behavior=0, range=40, max_hp=40, exp=10, spawn_secs=15,
            stats={"strength": 12, "defense": 6}, drops=[LegacyNpcDrop(1, 7, 12.5)],
        )
        game = self.convert(make_game(npcs={1: rat}, items={1: GOLD}, combat=combat.MIRAGE))
        row = game.row("Npcs", "Rat")
        (drop,) = json.loads(row["Drops"])
        self.assertEqual((drop["Chance"], drop["MinQuantity"], drop["MaxQuantity"]), (12.5, 7, 7))
        self.assertEqual((row["Damage"], row["Scaling"]), (12, 0))  # It hits with its strength
        self.assertEqual(json.loads(row["MaxVital"])[0], 40)
        self.assertEqual((row["Aggressive"], row["SpawnDuration"]), (1, 15_000))
        self.assertEqual(row["SightRange"], 20)  # The editor's limit
        # Two tiles a second, not the one that Intersect's lowest speed gives
        self.assertEqual(json.loads(row["Stats"])[combat.SPEED], combat.PACE_NPC_500_MS)

    def test_amount_of_loot_that_varies(self) -> None:
        """The Final Frontier: RandCurrency with 5, 10 or 20 percent."""
        thief = LegacyNpc(1, "Thief", drops=[LegacyNpcDrop(1, 14, 50, spread=0.2)])
        game = self.convert(make_game(npcs={1: thief}, items={1: GOLD}))
        (drop,) = json.loads(game.row("Npcs", "Thief")["Drops"])
        self.assertEqual((drop["MinQuantity"], drop["MaxQuantity"]), (11, 17))

    def test_damaged_numbers_stay_within_what_the_editor_opens(self) -> None:
        """``convert`` checks the database, so an impossible stat would fail here."""
        wreck = LegacyNpc(1, "Wreck", max_hp=5, stats={"strength": -65536, "defense": -1})
        sabre = LegacyItem(
            2, "Sabre", kind=ItemKind.EQUIPMENT, equip_slot=EquipSlot.WEAPON, level_req=2**31 - 1,
            stat_reqs={"strength": 2**31 - 1},
        )
        self.convert(make_game(npcs={1: wreck}, items={2: sabre}, combat=combat.MIRAGE))

    def test_what_has_no_rule_is_reported(self) -> None:
        slime = LegacyNpc(1, "Slime", lost=[("Monster that picks up items", "It does not.", "")])
        axe = LegacyItem(2, "Axe", lost=[("Combat skill", "There are none.", "skill 4")])
        report = self.convert(make_game(npcs={1: slime}, items={2: axe})).report
        found = {entry["kind"]: entry["examples"] for entry in report.not_converted}
        self.assertEqual(found["Monster that picks up items"], ["Slime"])
        self.assertEqual(found["Combat skill"], ["Axe (skill 4)"])

    def test_townsfolk_cannot_be_attacked(self) -> None:
        baker = LegacyNpc(1, "Baker", sprite=1, behavior=2, max_hp=10)
        row = self.convert(make_game(npcs={1: baker})).row("Npcs", "Baker")
        self.assertNotEqual(row["PlayerCanAttackConditions"], "[]")


class TestShops(ConversionTestCase):
    def shop(self, **fields: object):
        game = self.convert(
            make_game(items={1: GOLD, 2: SWORD}, shops={1: LegacyShop(1, "Smithy", **fields)})
        )
        row = game.row("Shops", "Smithy")
        return game, row, json.loads(row["SellingItems"]), json.loads(row["BuyingItems"])

    def test_row_that_hands_out_money_is_a_purchase(self) -> None:
        """Mirage shops are lists of swaps. "28 Gold for 1 Sword" must not sell gold."""
        game, row, selling, buying = self.shop(
            buys_items=False, trades=[LegacyShopTrade(2, 1, 1, 60), LegacyShopTrade(1, 28, 2, 1)]
        )
        self.assertEqual([game.name("Items", s["ItemId"]) for s in selling], ["Sword"])
        self.assertEqual(selling[0]["CostItemQuantity"], 60)
        self.assertEqual([game.name("Items", b["ItemId"]) for b in buying], ["Sword"])
        self.assertEqual(buying[0]["CostItemQuantity"], 28)
        self.assertEqual(row["BuyingWhitelist"], 1)
        self.assertEqual(game.row("Items", "Sword")["CanSell"], 1)

    def test_shop_that_buys_nothing(self) -> None:
        _, row, _, buying = self.shop(buys_items=False, trades=[LegacyShopTrade(2, 1, 1, 60)])
        self.assertEqual((row["BuyingWhitelist"], buying), (1, []))

    def test_common_buy_rate_goes_into_the_item_price(self) -> None:
        game, row, _, _ = self.shop(buy_rate=40, trades=[LegacyShopTrade(2, 1, 1, 60)])
        self.assertEqual(row["BuyingWhitelist"], 0)
        self.assertEqual(game.row("Items", "Sword")["Price"], 20)

    def test_bundle_is_never_cheaper_by_the_piece(self) -> None:
        game, _, selling, _ = self.shop(trades=[LegacyShopTrade(2, 3, 1, 10)])
        self.assertEqual(selling[0]["CostItemQuantity"], 4)
        self.assertEqual(game.losses()["Bundle in a shop"], 1)


class TestResources(ConversionTestCase):
    def test_tree_needs_its_tool_and_blocks_the_way(self) -> None:
        tree = LegacyResource(
            1, "Tree", alive_image=1, exhausted_image=2, item_reward=1, tool_required=1, health=5,
            respawn_ms=30_000, walkthrough=True, empty_message="Only a stump.",
            success_message="You get a log!",
        )
        game = self.convert(
            make_game(resources={1: tree}, items={1: GOLD}),
            make_manifest(resources={1: "1.png", 2: "2.png"}),
        )
        row = game.row("Resources", "Tree")
        self.assertEqual((row["Tool"], row["MaxHp"], row["SpawnDuration"]), (0, 5, 30_000))
        # The old servers never read "Walkthrough"
        self.assertEqual((row["WalkableBefore"], row["WalkableAfter"]), (0, 0))
        (thanks,) = game.event("Harvested: Tree").commands()
        self.assertEqual(thanks["Text"], "You get a log!")
        self.assertEqual(row["Event"], game.row("Events", "Harvested: Tree")["Id"])
        self.assertEqual(game.losses()["Message of a resource that is used up"], 1)


class TestClasses(ConversionTestCase):
    def test_class_values_and_experience_curve(self) -> None:
        mage = LegacyClass(
            1, "Mage", female_sprites=[2], stats={"strength": 3, "magic": 9}, base_hp=70,
            base_mp=115, hp_per_level=2, mp_per_level=15, points_per_level=3, hp_regen_percent=4,
            spawn_map=1, spawn_x=5, spawn_y=6, start_items=[(1, 100)],
            experience_to_next={1: 100, 2: 250},
        )
        game = self.convert(
            make_game(classes={1: mage}, items={1: GOLD}, combat=combat.MIRAGE, max_level=50)
        )
        row = game.row("Classes", "Mage")
        self.assertEqual((row["BaseVitals"], row["VitalIncreases"]), ("[70,115]", "[2,15]"))
        self.assertEqual((row["SpawnX"], row["SpawnY"], row["PointIncrease"]), (5, 6, 3))
        self.assertEqual(json.loads(row["ExperienceOverrides"]), {"1": 100, "2": 250})
        self.assertEqual(json.loads(row["VitalRegen"])[0], 4)
        self.assertEqual(game.config()["Player"]["MaxLevel"], 50)
        self.assertEqual(json.loads(row["Sprites"]), [{"Face": "", "Gender": 1, "Sprite": "2.png"}])

    def test_game_without_maps_or_classes_still_starts(self) -> None:
        game = make_game()
        game.maps, game.classes = {}, {}
        converted = self.convert(game)
        start = converted.row("Classes", "Adventurer")
        self.assertNotEqual(start["SpawnMap"], SQL_GUID_EMPTY)
        self.assertEqual(len(converted.report.warnings), 2)


class TestFormulasFile(ConversionTestCase):
    def test_formulas_and_settings_follow_the_engine(self) -> None:
        game = self.convert(make_game(combat=combat.MIRAGE, regen_in_combat=True))
        self.assertEqual(game.config("formulas.json"), combat.MIRAGE.formulas())
        self.assertEqual(game.config()["Player"]["ExpLossOnDeathPercent"], 33)
        self.assertTrue(game.config()["Combat"]["RegenVitalsInCombat"])

    def test_an_unknown_engine_keeps_intersects_own_formulas(self) -> None:
        game = self.convert(make_game(EngineVariant.UNKNOWN, [make_map(1, "Town")]))
        self.assertFalse((game.path.parent / "formulas.json").exists())


if __name__ == "__main__":
    unittest.main()
