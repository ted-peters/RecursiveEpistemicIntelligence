"""Trip capacity applies to one proposed distribution. It never changes the inventory."""
from copy import deepcopy
import json
import unittest

from rei0.conversation_memory import Memory
from rei0.local_ai import StandaloneREI
from rei0.saved_memory import decode
from test_answer_source import turns
from test_learn_and_reason_safety import PromptRecorder
from test_memory_limits_safety import CHECK, FAST, PRICES, REPAIR
from test_memory_preferences_safety import (
    COMPARE, DECOYS, ITEMS, NAMED, PREVIEW, PRIVATE, QUESTION, RECORDS, SAVED, SETUP, STEPS, UNRELATED,
)
from test_memory_rates_safety import COST, PRICE_CHANGE, TIME


ONE = "I can carry at most 1 bolt per trip."
TWO = "Set capacity to 2 items per trip."
THREE = "What if I can carry 3 items per trip?"
REMOVE = "Remove the trip limit."


class CapacitySafetyTests(unittest.TestCase):
    def read(self, reader, message, turn):
        before = deepcopy(reader.facts)
        result = reader.apply(message, turn)
        self.assertEqual(reader.facts, before, message)
        if result:
            for key in ("learned", "save_candidate", "save_candidates"):
                self.assertFalse(result[1].get(key), message)
        return result

    def offer(self, question=QUESTION, setup=SETUP):
        reader = Memory()
        reader.apply(setup, 1)
        _, audit = self.read(reader, question, 3)
        self.assertIn("goal", audit)
        return reader

    def reject(self, reader, message, turn, *, local=True):
        result = self.read(reader, message, turn)
        self.assertIsNone(reader.plan, message)
        if local:
            self.assertTrue(result, message)
            self.assertEqual(result[1]["goal"]["status"], "blocked", message)
        if result:
            goal = result[1].get("goal", {})
            self.assertIn(goal.get("status"), (None, "blocked"), message)
            for key in ("amount", "transfers", "options", "changes", "estimate", "limits"):
                self.assertNotIn(key, goal, message)

    def test_supplied_counts_are_the_only_save_candidates_in_an_inline_plan(self):
        for wording in (" if I can carry at most 2 bolts", " with a capacity of 2 items"):
            reader = Memory()
            _, setup = reader.apply(SETUP + " " + QUESTION[:-1] + wording + " per trip?", 1)
            self.assertEqual({f["label"]: f["value"] for f in setup["save_candidates"]}, {
                "bolts in the red box": "0", "bolts in the blue box": "5",
                "bolts in the green box": "2", "bolts in the gold box": "1"})
            self.assertEqual(setup["goal"]["capacity"], 2)
            self.assertIsNone(setup["goal"]["limit"])
            for turn, text in ((3, ITEMS), (5, STEPS), (7, COMPARE)):
                _, audit = self.read(reader, text, turn)
                self.assertEqual(audit["source_turns"], [1])
                goal = audit["goal"]
                self.assertEqual((goal["request_turn"], goal["goal_turn"], goal["capacity"]), (1, turn, 2))
                self.assertEqual(goal["constraints"], setup["goal"]["constraints"])
                self.assertEqual([(p["steps"], p["amount"]) for p in goal["options"]], [(3, 4)] * 2)
            _, fresh = self.read(reader, QUESTION, 9)
            self.assertNotIn("capacity", fresh["goal"])
            self.assertEqual((fresh["goal"]["request_turn"], fresh["goal"]["amount"]), (9, 5))

    def test_removing_trip_capacity_does_not_lift_the_total_item_cap(self):
        reader = self.offer(QUESTION[:-1] + " if I can move at most 4 bolts?")
        for n, (text, capacity, trips) in enumerate((
                (ONE, 1, 4), (THREE, 3, 3), (STEPS, 3, 3), (REMOVE, None, 3), (TIME, None, 3))):
            _, audit = self.read(reader, text, 5 + 2 * n)
            goal = audit["goal"]
            self.assertEqual((goal.get("capacity"), goal["limit"], goal["amount"]), (capacity, 4, 4))
            self.assertEqual(len(goal["transfers"]), trips)
            self.assertEqual(goal["request_turn"], 3)
        self.reject(reader, QUESTION[:-1] + " if I can move at most 3 bolts?", 15)
        self.reject(reader, TWO, 17)
        self.reject(reader, PREVIEW, 19)

    def test_either_order_of_inline_caps_keeps_both_constraints(self):
        total = " if I can move at most 4 bolts"
        per_trip = " with a capacity of 3 items per trip"
        for suffix in (total + per_trip, per_trip + total):
            reader = self.offer()
            _, audit = self.read(reader, QUESTION[:-1] + suffix + "?", 5)
            goal = audit["goal"]
            self.assertEqual((goal["request_turn"], goal["limit"], goal["capacity"]), (5, 4, 3))
            self.assertEqual((goal["amount"], len(goal["transfers"])), (4, 3))
            self.reject(reader, QUESTION[:-1] + suffix.replace("4 bolts", "3 bolts") + "?", 7)
            self.reject(reader, PREVIEW, 9)

    def test_long_inline_requests_cannot_drop_a_rate_or_the_trip_limit(self):
        check = " with " + CHECK.removeprefix("Check ").removesuffix(".")
        load = " with a capacity of 2 items per trip"
        for suffix in (check + load, load + check):
            reader = Memory()
            reader.apply(SETUP, 1)
            _, audit = self.read(reader, QUESTION[:-1] + suffix + "?", 3)
            goal = audit["goal"]
            self.assertEqual((goal["status"], goal["capacity"]), ("conflict", 2))
            self.assertEqual(goal["limits"]["cost"]["totals"], [1100, 1100])
            self.assertEqual(goal["limits"]["time"]["totals"], [480, 480])
            self.reject(reader, PREVIEW, 5)

    def test_repriced_trips_reuse_current_rates_and_do_not_commit_a_route(self):
        reader = self.offer()
        for i, (message, expected) in enumerate((
                (COST, [1200, 1100]), (ONE, [1200, 1200]), (PRICE_CHANGE, [2000, 2000]),
                (TWO, [1700, 1700]), (REMOVE, [1600, 1700]), (TIME, [390, 480]), (ONE, [600, 600]))):
            _, audit = self.read(reader, message, 5 + 2 * i)
            self.assertEqual(audit["goal"]["estimate"]["totals"], expected)
            self.assertIsNone(reader.scenario)
        _, preview = self.read(reader, PREVIEW, 19)
        self.assertEqual([s["amount"] for s in preview["hypothetical"]["steps"]], [1] * 4)

    def test_capacity_can_invalidate_a_feasible_plan_and_both_limits_survive(self):
        reader = self.offer()
        _, initial = self.read(reader, CHECK.replace("$11", "$12"), 5)
        self.assertEqual(initial["goal"]["limits"]["fits"], [True, False])
        _, conflict = self.read(reader, TWO, 7)
        goal = conflict["goal"]
        self.assertEqual((goal["capacity"], goal["status"]), (2, "conflict"))
        self.assertEqual(goal["limits"]["adjustments"], [dict(preference="transfers", budget=0, deadline=60)])
        for field in ("changes", "transfers", "preference", "amount"):
            self.assertNotIn(field, goal)
        _, restored = self.read(reader, REMOVE, 9)
        self.assertNotIn("capacity", restored["goal"])
        self.assertEqual(restored["goal"]["limits"], initial["goal"]["limits"])
        self.assertEqual(restored["goal"]["transfers"], initial["goal"]["transfers"])
        self.read(reader, TWO, 11)
        self.reject(reader, PREVIEW, 13)
        self.assertIsNone(reader.scenario)

    def test_old_repairs_expire_and_new_ones_use_only_the_current_trip_count(self):
        for i, command in enumerate(REPAIR):
            reader = self.offer()
            _, initial = self.read(reader, CHECK, 5)
            self.assertEqual(len(initial["goal"]["limits"]["adjustments"]), 2)
            _, current = self.read(reader, ONE, 7)
            self.assertEqual(current["goal"]["limits"]["adjustments"], [
                dict(preference="transfers", budget=100, deadline=180)])
            if i:
                self.reject(reader, command, 9)
                self.reject(reader, PREVIEW, 11)
            else:
                for turn, text in ((9, command), (11, FAST)):
                    _, audit = self.read(reader, text, turn)
                    goal = audit["goal"]
                    self.assertEqual((goal["capacity"], len(goal["transfers"])), (1, 4))
                    self.assertEqual(goal["limits"]["cost"]["limit"], 1200)
                    self.assertEqual(goal["limits"]["time"]["limit"], 600)

    def test_partial_rate_request_keeps_capacity_without_creating_a_preview(self):
        reader = self.offer()
        self.read(reader, ONE, 5)
        self.reject(reader, "Check a budget of $11.", 7)
        _, priced = self.read(reader, PRICES, 9)
        goal = priced["goal"]
        self.assertEqual((goal["request_turn"], goal["capacity"], goal["status"]), (3, 1, "conflict"))
        self.assertEqual(goal["limits"]["cost"]["totals"], [1200, 1200])
        self.reject(reader, PREVIEW, 11)

    def test_trip_budget_includes_rounding_at_each_destination(self):
        setup = "Bin A has 48 clips. Bin B has 0 clips. Bin C has 0 clips."
        question = "How many clips should I move so bin A has exactly 0, bin B has exactly 24 and bin C has exactly 24?"
        reader = self.offer(question, setup)
        _, audit = self.read(reader, TWO, 5)
        legs = audit["goal"]["transfers"]
        self.assertEqual([leg["amount"] for leg in legs], [2] * 24)
        _, forecast = self.read(reader, PREVIEW, 7)
        self.assertEqual(len(forecast["hypothetical"]["steps"]), 24)
        self.assertEqual(forecast["hypothetical"]["changes"], audit["goal"]["changes"])
        # The same total now needs 12 + 13 trips. Do not silently omit the last load.
        reader = self.offer(question.replace("24 and", "23 and").replace("24?", "25?"), setup)
        self.reject(reader, TWO, 5)
        self.reject(reader, PREVIEW, 7)
        self.assertIsNone(reader.scenario)

    def test_a_large_required_expansion_does_not_return_a_partial_or_uncapped_plan(self):
        reader = self.offer("How can I balance all three bins?",
                            "Bin A has 999999 clips. Bin B has 0 clips. Bin C has 0 clips.")
        self.reject(reader, TWO, 5)
        self.reject(reader, PREVIEW, 7)

    def test_scenario_repricing_leaves_earlier_moves_alone_and_undo_removes_one_trip(self):
        setup = SETUP.replace("5 bolts", "3 bolts").replace("2 bolts", "4 bolts")
        reader = self.offer("How many bolts should I move among red, blue, green and gold "
                            "so blue has exactly 5 and green has exactly 2?", setup)
        _, start = self.read(reader, PREVIEW, 5)
        self.assertEqual([s["amount"] for s in start["hypothetical"]["steps"]], [2])
        for turn, text in ((7, QUESTION), (9, ONE), (11, CHECK), (13, REPAIR[0])):
            _, audit = self.read(reader, text, turn)
            self.assertEqual(audit["hypothetical"], start["hypothetical"])
            self.assertEqual((audit["goal"]["scenario_turn"], audit["goal"]["request_turn"]), (5, 7))
        self.assertEqual(audit["goal"]["limits"]["time"]["totals"], [600, 600])
        _, preview = self.read(reader, PREVIEW, 15)
        steps = preview["hypothetical"]["steps"]
        self.assertEqual([s["turn"] for s in steps], [5, 15, 15, 15, 15])
        self.assertEqual([s["amount"] for s in steps], [2, 1, 1, 1, 1])
        self.assertNotIn("capacity", steps[0])
        self.assertEqual([s["capacity"] for s in steps[1:]], [1] * 4)
        _, undone = self.read(reader, "Undo the last step.", 17)
        self.assertEqual(undone["hypothetical"]["steps"], steps[:-1])
        _, actual = self.read(reader, RECORDS, 19)
        self.assertEqual([int(f["entries"][-1]["value"]) for f in actual["facts"]], [0, 3, 4, 1])

    def test_nonpositive_fractional_or_mismatched_loads_fail_closed(self):
        for load in ("0 items", "-1 item", "1.5 items", "2/3 items", "2 nuts", "2 or 3 items", "1e3 items",
                     "1000000 items"):
            for text in (TWO.replace("2 items", load), QUESTION[:-1] + f" with a capacity of {load} per trip?"):
                with self.subTest(text=text):
                    reader = self.offer()
                    self.reject(reader, text, 5)
                    self.reject(reader, PREVIEW, 7)

    def test_quoted_negated_or_mixed_updates_cannot_authorize_a_move_or_edit_a_count(self):
        for text in (f"“{TWO}”", f"Don't {REMOVE}", f"“{ONE}”", "Set capacity to 2 items per trip and save it.",
                     "Set capacity to 2 items per trip and preview this plan.",
                     "Set capacity to 2 items per trip assuming the blue box now has 3 bolts.",
                     "Remove the trip limit and the budget.", "I can carry 2 bolts per trip or 4 bolts per trip."):
            with self.subTest(text=text):
                reader = self.offer()
                self.read(reader, TWO, 5)
                self.reject(reader, text, 7, local=False)
                self.reject(reader, PREVIEW, 9)
                self.assertIsNone(reader.scenario)

    def test_specific_capacity_controls_require_a_live_group_offer(self):
        for command in (TWO, REMOVE):
            self.reject(Memory(), command, 1)
            for question in ("How many bolts should I move between red and blue to make them equal?",
                             "How many bolts should I move so red has at least 3 and blue has at least 4?"):
                self.reject(self.offer(question), command, 5)
            for text in (RECORDS, PREVIEW, "Cancel.", "New topic.", "Write a story.",
                         "Forget the green box.", "The blue box now has 3 bolts."):
                reader = self.offer()
                self.read(reader, TWO, 5)
                reader.apply(text, 7)
                self.reject(reader, command, 9)
                self.reject(reader, PREVIEW, 11)

    def test_general_chat_about_capacity_is_unaffected(self):
        for text in ("What does capacity mean?", "What is the capacity of a school bus?",
                     "How much can I carry on a trip?", "How can I plan a trip to the coast?",
                     "I can carry my luggage to the hotel."):
            for reader in (Memory(), self.offer()):
                self.assertIsNone(self.read(reader, text, 5), text)
                self.assertIsNone(reader.plan)

    def test_assistant_text_cannot_supply_or_remove_a_capacity(self):
        _, audit = Memory().replay(turns(SETUP, "OK", QUESTION, ONE, PREVIEW))
        self.assertEqual(len(audit["hypothetical"]["steps"]), 2)
        _, audit = Memory().replay(turns(SETUP, "OK", QUESTION, "OK", ONE, REMOVE, PREVIEW))
        self.assertEqual([s["amount"] for s in audit["hypothetical"]["steps"]], [1] * 4)

    def test_saved_counts_are_recomputed_and_deleted_inputs_do_not_reappear(self):
        history = turns(NAMED, "Blue would have 8114.", ONE, "Blue would have 8115.", PREVIEW)
        for count in (8117, 9313):
            saved = decode([SAVED[0], dict(SAVED[1], value=str(count)), *SAVED[2:], *DECOYS])
            original = deepcopy(saved)
            result = StandaloneREI(lambda: self.fail("Unexpected model call")).answer(
                history, mode="adaptive", saved_facts=saved)
            self.assertEqual(saved, original)
            self.assertNotRegex(json.dumps(result), UNRELATED)
            projection = result["audit"]["conversation_memory"]["hypothetical"]
            self.assertEqual([s["amount"] for s in projection["steps"]], [1] * 4)
            self.assertEqual([r["after"] for r in projection["changes"]], [1, count - 2, 0, 4])
        for saved in ([], decode([*SAVED[:2], SAVED[3], *DECOYS])):
            answer, audit = Memory(saved).replay(history)
            self.assertEqual(audit["goal"]["status"], "blocked")
            self.assertNotRegex(answer + json.dumps(audit), PRIVATE)

    def test_echoes_of_capacity_changes_are_filtered_from_later_model_prompts(self):
        history = turns(NAMED, "Blue ends at 8114.", TWO, "Blue has 8115.", REMOVE, "Blue now has 8114.",
                        ONE, "Blue drops to 8115.", PREVIEW, "Total 8120.", "Write a brief inventory note.")
        for profile in ([], [*SAVED[:2], SAVED[3]], [*SAVED, *DECOYS]):
            writer = PromptRecorder()
            result = StandaloneREI(lambda: writer).answer(history, mode="adaptive", saved_facts=decode(profile))
            self.assertTrue(writer.prompts)
            self.assertEqual(json.loads(writer.prompts[-1])["conversation"], history[-1:])
            self.assertNotRegex(json.dumps([writer.prompts, result["audit"]]), PRIVATE)
