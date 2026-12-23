"""Eclipse Origins events: what a page does, and in which order."""

from __future__ import annotations

import unittest

from helpers import ConversionTestCase, Converted, Event, kind, make_game, make_manifest, make_map
from openecliptic.ir import (
    EngineVariant,
    EventCommandKind as K,
    ItemKind,
    LegacyAnimation,
    LegacyEvent,
    LegacyEventCommand,
    LegacyEventPage,
    LegacyItem,
    LegacyMoveStep,
)

GOLD = LegacyItem(1, "Gold", kind=ItemKind.CURRENCY, stackable=True)


def do(kind_: K, *data: int, text: tuple[str, ...] = (), **fields: object) -> LegacyEventCommand:
    return LegacyEventCommand(
        kind_, data=(*data, 0, 0, 0, 0, 0, 0)[:6], text=(*text, "", "", "", "", "")[:5], **fields
    )


def one_page(*commands: LegacyEventCommand, **fields: object) -> LegacyEventPage:
    return LegacyEventPage(lists={1: list(commands)}, **fields)


class EventTestCase(ConversionTestCase):
    def play(self, *pages: LegacyEventPage, **options: bool) -> tuple[Converted, Event]:
        town = make_map(1, "Town")
        town.events = [LegacyEvent(1, "Wizard", 5, 5, pages=list(pages))]
        game = self.convert(
            make_game(
                EngineVariant.ECLIPSE_ORIGINS_30, [town, make_map(2, "Forest")], items={1: GOLD}
            ),
            make_manifest(faces={3: "3.png"}),
            **options,
        )
        return game, game.event_at("Town", 5, 5)


class TestCommands(EventTestCase):
    def test_question_with_answers(self) -> None:
        page = one_page(
            do(K.SHOW_CHOICES, 2, 3, text=("Shall I open it?", "Yes", "No")),
            do(K.ADD_TEXT, 15, text=("Bye, /name.",)),
        )
        page.lists |= {
            2: [do(K.WARP_PLAYER, 2, 7, 8, 2)], 3: [do(K.SHOW_TEXT, 3, text=("As you wish.",))]
        }
        game, event = self.play(page)
        self.assertEqual(event.kinds(), ["ShowOptions", "AddChatboxText"])
        question, goodbye = event.commands()
        self.assertEqual(question["Options"], ["Yes", "No", "", ""])
        (warp,) = event.commands(branch=question["BranchIds"][0])
        self.assertEqual(game.name("Maps", warp["MapId"]), "Forest")
        self.assertEqual((warp["X"], warp["Y"], warp["Direction"]), (7, 8, 2))
        (answer,) = event.commands(branch=question["BranchIds"][1])
        self.assertEqual((answer["Text"], answer["Face"]), ("As you wish.", "3.png"))
        self.assertEqual((goodbye["Text"], goodbye["Color"]), (r"Bye, \pn.", "White"))

    def test_giving_items_never_points_at_a_missing_list(self) -> None:
        """Without its two lists, this command takes the whole Intersect server down."""
        _, event = self.play(one_page(do(K.CHANGE_ITEMS, 1, 1, 50)))
        (give,) = event.commands()
        self.assertEqual((give["Add"], give["Quantity"]), (True, 50))
        for branch in give["BranchIds"]:
            self.assertEqual(event.commands(branch=branch), [])

    def test_command_that_switches_the_page_comes_last(self) -> None:
        """Intersect stops an event the moment its page no longer applies."""
        warp, flag = do(K.WARP_PLAYER, 2, 1, 1), do(K.SELF_SWITCH, 0, 0)
        _, event = self.play(
            one_page(flag, do(K.ADD_TEXT, text=("Off you go!",)), warp),
            one_page(self_switch=(0, True)),
        )
        self.assertEqual(event.kinds(0), ["AddChatboxText", "Warp", "SetSelfSwitch"])

    def test_order_stays_where_it_does_not_matter(self) -> None:
        _, event = self.play(
            one_page(do(K.PLAYER_SWITCH, 9, 0), do(K.ADD_TEXT, text=("Hello",)))
        )
        self.assertEqual(event.kinds(), ["SetVariable", "AddChatboxText"])

    def test_admin_rights_are_not_handed_out(self) -> None:
        game, event = self.play(
            one_page(do(K.SET_ACCESS, 4), do(K.ADD_TEXT, text=("You are staff now",)))
        )
        self.assertEqual(event.kinds(), ["AddChatboxText"])
        self.assertEqual(game.losses()["Event that makes players staff"], 1)
        _, taking_away = self.play(one_page(do(K.SET_ACCESS, 0)))
        self.assertEqual(taking_away.commands()[0]["Access"], 0)

    def test_admin_rights_on_request(self) -> None:
        """Monitor becomes moderator. Mapper, developer and creator edit the game: admin."""
        ranks = one_page(*(do(K.SET_ACCESS, level) for level in range(5)))
        game, event = self.play(ranks, keep_staff_events=True)
        self.assertEqual([c["Access"] for c in event.commands()], [0, 1, 2, 2, 2])
        self.assertNotIn("Event that makes players staff", game.losses())
        (warning,) = [w for w in game.report.warnings if "staff" in w]
        self.assertEqual(warning.count("Town, event 1 (Wizard)"), 1)

    def test_flash_in_which_someone_appears(self) -> None:
        """Intersect plays nothing on an event that is not there yet. Its tile works always."""
        flash = [do(K.PLAY_ANIMATION, 1, 1, target) for target in (2, 3, 88)]
        bow = do(K.PLAY_ANIMATION, 1, 1, 2)
        town = make_map(1, "Town")
        town.events = [
            LegacyEvent(1, "Door", 5, 5, pages=[one_page(*flash, do(K.PLAY_ANIMATION, 1, 0))]),
            LegacyEvent(2, "Wizard", 7, 3, pages=[one_page(bow, switch=(1, True))]),
            LegacyEvent(3, "Guard", 9, 4, pages=[one_page(), one_page(switch=(1, True))]),
        ]
        game = self.convert(
            make_game(
                EngineVariant.ECLIPSE_ORIGINS_30, [town],
                animations={1: LegacyAnimation(1, "Flash")},
            )
        )
        nobody = "00000000-0000-0000-0000-000000000000"
        wizard, guard, player = game.event_at("Town", 5, 5).commands()
        self.assertEqual(game.name("Maps", wizard["MapId"]), "Town")
        self.assertEqual((wizard["X"], wizard["Y"], wizard["EntityId"]), (7, 3, nobody))
        self.assertEqual(game.name("Events", guard["EntityId"]), "Guard")
        self.assertEqual((guard["MapId"], player["MapId"], player["EntityId"]), (nobody,) * 3)
        self.assertTrue(wizard["InstanceToPlayer"])  # Others may not be in that part of the story
        (own,) = game.event_at("Town", 7, 3).commands()
        self.assertEqual(game.name("Events", own["EntityId"]), "Wizard")  # He may have walked on
        self.assertEqual(game.losses()["Event command"], 1)  # Event 88 does not exist

    def test_what_cannot_be_done_is_reported(self) -> None:
        game, event = self.play(
            one_page(
                do(K.CHANGE_ITEMS, 1, 0, 5),
                do(K.CUSTOM_SCRIPT, 3),
                do(K.BEGIN_QUEST, 1),
                do(K.SET_MOVE_ROUTE, 88),
            )
        )
        self.assertEqual(event.kinds(), [])
        self.assertEqual(game.losses()["Event command"], 4)

    def test_amounts_stay_within_what_the_editor_opens(self) -> None:
        game, event = self.play(one_page(do(K.CHANGE_ITEMS, 1, 1, 250_000)))
        self.assertEqual(event.commands()[0]["Quantity"], 100_000)
        self.assertEqual(game.losses()["Amount"], 1)

    def test_move_route_targets_the_right_event(self) -> None:
        steps = [LegacyMoveStep(1), LegacyMoveStep(12)]
        game, event = self.play(one_page(do(K.SET_MOVE_ROUTE, 1, 0, 1, route=steps)))
        route = event.commands()[0]["Route"]
        self.assertEqual(route["Target"], game.row("Events", "Wizard")["Id"].lower())
        self.assertEqual([step["Type"] for step in route["Actions"]], [1, 43])  # Up, wait 1 s
        self.assertTrue(route["RepeatRoute"])


class TestPages(EventTestCase):
    def test_conditions_and_variables(self) -> None:
        game, event = self.play(
            one_page(),
            one_page(switch=(4, True), variable=(7, 1, 20), has_item=(1, 5), self_switch=(1, True)),
        )
        ((variable, switch, item, own),) = event.conditions(1)
        self.assertEqual(kind(variable["Comparison"]), "IntegerVariableComparison")
        test = variable["Comparison"]
        self.assertEqual((test["Comparator"], test["Value"]), (1, 20))
        self.assertTrue(switch["Comparison"]["Value"])
        self.assertEqual((item["Quantity"], own["SwitchIndex"]), (5, 1))
        names = {row["Name"] for row in game.rows("PlayerVariables")}
        self.assertEqual(names, {"Switch 4", "Variable 7"})

    def test_condition_on_a_missing_item_never_holds(self) -> None:
        _, event = self.play(one_page(has_item=(88, 1)))
        ((condition,),) = event.conditions()
        self.assertEqual((kind(condition), condition["Value"]), ("LevelOrStatCondition", 1))

    def test_touching_a_solid_event_means_bumping_into_it(self) -> None:
        _, event = self.play(
            one_page(trigger=1), one_page(trigger=1, walk_through=True), one_page(trigger=2)
        )
        self.assertEqual([page["Trigger"] for page in event.pages], [3, 1, 2])

    def test_branch_runs_either_side(self) -> None:
        page = one_page(
            do(K.CONDITION, condition=1, condition_data=(4, 0, 0), then_list=2, else_list=3)
        )
        page.lists |= {2: [do(K.RESTORE_HP)], 3: [do(K.OPEN_BANK)]}
        _, event = self.play(page)
        (test,) = event.commands()
        self.assertEqual(event.kinds(branch=test["BranchIds"][0]), ["RestoreHp"])
        self.assertEqual(event.kinds(branch=test["BranchIds"][1]), ["OpenBank"])


if __name__ == "__main__":
    unittest.main()
