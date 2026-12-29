"""Keep directional carrying limits scoped to the current transfer offer."""
from copy import deepcopy
from dataclasses import replace
import json
import unittest

from rei0.conversation_memory import Memory
from rei0.local_ai import StandaloneREI
from rei0.memory_hypothetical import Blocked, Scenario, Step
from rei0.saved_memory import decode
from test_answer_source import turns
from test_learn_and_reason_safety import PromptRecorder
from test_memory_capacity_safety import ONE, THREE, REMOVE
from test_memory_preferences_safety import DECOYS, ITEMS, PREVIEW, PRIVATE, RECORDS, STEPS
from test_memory_route_rates_safety import BOTH, DEFAULTS, CLEAR_ALL
from test_memory_routes_safety import (
    BR, CLOSE, DIRECT, GB, MOVE, NAMED, OPEN, RB, RELAY, RETURN, RG, SAVED, SETUP,
)
from test_memory_storage_safety import GREEN, FREE


CAP = "Set route capacity from the red box to the blue box to 2 items per trip."
PAIR = "Set route capacity between red and blue to 3 items per trip."
LIMIT = "The route from red to blue can carry at most 1 bolt per trip."
CLEAR = "Clear route capacity from the red box to the blue box."
RESET = "Clear all route capacities."
RULE = dict(**RB, capacity=2)
TWO = [dict(**RB, amount=2)] * 3


class RouteCapacitySafetyTests(unittest.TestCase):
    def read(self, text):
        self.turn += 2
        result = self.memory.apply(text, self.turn)
        self.assertEqual(self.facts, self.memory.facts, text)
        if result:
            for field in ("learned", "save_candidate", "save_candidates"):
                self.assertFalse(result[1].get(field), text)
        return result

    def goal(self, text):
        answer, audit = self.read(text)
        goal = audit["goal"]
        self.assertEqual(goal["goal_turn"], self.turn, answer)
        if goal["status"] in ("unreachable", "blocked", "conflict"):
            for field in ("changes", "transfers", "preference", "amount", "leg_totals"):
                self.assertNotIn(field, goal, text)
        return goal

    def offer(self, *edits, setup=SETUP, question=MOVE):
        self.memory = Memory()
        self.memory.apply(setup, 1)
        self.facts = deepcopy(self.memory.facts)
        self.turn = 1
        result = self.goal(question)
        for text in edits:
            result = self.goal(text)
        return result

    def test_relay_reduces_trips_while_direct_minimizes_movement(self):
        self.offer()
        answer, audit = self.read(CAP)
        self.assertIn("red box → blue box 2 bolts", answer)
        goal = audit["goal"]
        self.assertEqual(goal["route_capacities"], [RULE])
        self.assertNotIn("capacity", goal)
        self.assertEqual([r["transfers"] for r in goal["options"]], [RELAY, TWO])
        self.assertEqual(goal["transfers"], RELAY)
        self.assertEqual(self.goal(ITEMS)["transfers"], TWO)
        self.assertEqual(self.goal(STEPS)["transfers"], RELAY)
        self.assertEqual(self.goal("Choose route 2.")["amount"], 6)

    def test_direct_and_relay_can_work_together(self):
        goal = self.offer(LIMIT, THREE)
        self.assertEqual([(r["steps"], r["amount"]) for r in goal["options"]], [(4, 12), (5, 9), (6, 6)])
        chosen = self.goal("Choose route 2.")
        self.assertEqual(chosen["transfers"], [dict(**RB, amount=1)] * 3 +
                         [dict(**RG, amount=3), dict(**GB, amount=3)])
        self.assertEqual(chosen["capacity"], 3)
        steps = self.read(PREVIEW)[1]["hypothetical"]["steps"]
        for step in steps:
            self.assertEqual(step["capacity"], 3)
            self.assertEqual(step["route_capacities"], [dict(RULE, capacity=1)])
        self.assertEqual(self.read("Undo the last step.")[1]["hypothetical"]["steps"], steps[:-1])
        self.assertIn("red box has 6 bolts", self.read(RECORDS)[0])

    def test_apply_the_smaller_limit_and_remove_independently(self):
        global_only = self.offer(CAP, ONE)
        self.assertEqual(global_only["route_capacities"], [RULE])
        self.assertEqual(global_only["transfers"], [dict(**RB, amount=1)] * 6)
        self.assertNotIn("capacity", self.goal(REMOVE))
        self.assertEqual(self.goal(THREE)["transfers"], TWO)
        result = self.goal(CLEAR)
        self.assertEqual(result["capacity"], 3)
        self.assertNotIn("route_capacities", result)
        self.assertEqual(result["transfers"], [dict(**RB, amount=3)] * 2)

    def test_edit_pair_order_overwrite_and_clear_one_direction(self):
        self.offer(PAIR)
        reverse = dict(**BR, capacity=3)
        self.assertEqual(self.goal(CAP)["route_capacities"], [RULE, reverse])
        self.assertEqual(self.goal(CLEAR)["route_capacities"], [reverse])
        goal = self.goal("Set route capacity between red and green to 2 items per trip.")
        self.assertEqual(goal["route_capacities"], [dict(**RG, capacity=2), reverse,
                                                    dict(source="green box", destination="red box", capacity=2)])
        self.assertEqual(self.goal("Clear route capacity between green and red.")["route_capacities"], [reverse])
        self.assertNotIn("route_capacities", self.goal(RESET))
        self.assertEqual(self.goal(RESET)["status"], "blocked")

    def test_closure_keeps_rule_for_reopening(self):
        self.assertEqual(self.offer(CAP, CLOSE)["transfers"], RELAY)
        self.assertEqual(self.goal(LIMIT)["route_capacities"], [dict(RULE, capacity=1)])
        self.goal(OPEN)
        self.assertEqual(len(self.goal(ITEMS)["transfers"]), 6)
        self.goal(CLOSE)
        self.assertEqual(self.goal(RESET)["blocked_routes"], [RB])

    def test_active_price_deadline_budget_and_storage_can_require_a_mixed_route(self):
        cap = CAP.replace("2 items", "3 items")
        self.offer(cap, "Green can hold 3 bolts.", BOTH, DEFAULTS)
        goal = self.goal("Check a budget of $10 and a deadline of 5 minutes.")
        report = goal["limits"]
        self.assertEqual(report["cost"]["totals"], [1600, 1000, 400])
        self.assertEqual(report["time"]["totals"], [120, 300, 480])
        self.assertEqual(report["fits"], [False, True, False])
        self.assertEqual(goal["transfers"], [dict(**edge, amount=3) for edge in (RB, RG, GB)])
        self.assertEqual(self.goal(CAP)["status"], "conflict")
        self.assertEqual(self.goal(cap)["preference"], "route_2")
        unpriced = self.goal(CLEAR_ALL)
        self.assertEqual(unpriced["route_capacities"], [dict(RULE, capacity=3)])
        self.assertNotIn("route_rates", unpriced)
        self.assertEqual(self.goal(RESET)["limits"]["cost"]["limit"], 1000)

    def test_adjustments_do_not_silently_increase_a_load(self):
        self.offer(CAP, "Check a budget of $6 and a deadline of 6 minutes.")
        goal = self.goal("$3 per transfer and $0 per item, 0 seconds per transfer and 1 minute per item.")
        self.assertEqual(goal["status"], "conflict")
        self.assertEqual(goal["limits"]["adjustments"], [
            dict(preference="route_1", budget=0, deadline=360),
            dict(preference="route_2", budget=300, deadline=0)])
        revised = self.goal("Use the limits for route 2.")
        self.assertEqual(revised["route_capacities"], [RULE])
        self.assertEqual(revised["transfers"], TWO)

    def test_tightening_a_relay_invalidates_a_specific_route_number(self):
        self.offer(CAP, "Choose route 2.")
        new = self.goal("Set capacity from red to green to 2 bolts.")
        self.assertEqual(new["limits"]["objective"], "transfers")
        self.assertEqual(len(new["options"]), 1)
        self.assertEqual(self.goal("Choose route 2.")["status"], "blocked")
        self.assertEqual(self.goal(PREVIEW)["status"], "blocked")

    def test_natural_load_phrases_do_not_set_global_capacity(self):
        for text in ("The route from red to blue can only carry two bolts.",
                     "The link from red to blue has a capacity of 2 bolts.",
                     "What if the connection from red to blue can take up to 2 bolts at a time?",
                     "The route capacity from red to blue is 2.", "Limit the route from red to blue to 2.",
                     "I can carry 2 bolts per trip from red to blue.",
                     "What if I can only carry two bolts from red to blue per trip?",
                     "Set the capacity on the route from red to blue to 2 items per trip.",
                     "Change the load limit from the red box to the blue box to 2 units."):
            with self.subTest(text=text):
                goal = self.offer(text)
                self.assertEqual(goal["route_capacities"], [RULE])
                self.assertNotIn("capacity", goal)

    def test_combined_message_preserves_all_limits_and_only_offers_real_counts_for_saving(self):
        for wording in ("the route from red to blue can carry at most two bolts per trip",
                        "the capacity from red to blue is 2", "I can carry 2 bolts from red to blue per trip"):
            text = (SETUP + " " + MOVE[:-1] + " if " + wording +
                    " if green can hold 3 bolts with a capacity of 4 items per trip"
                    " while keeping 0 bolts in the green box at all times?")
            _, report = Memory().apply(text, 1)
            self.assertEqual(report["save_candidates"], SAVED)
            goal = report["goal"]
            self.assertEqual(goal["route_capacities"], [RULE])
            self.assertEqual(goal["capacity"], 4)
            self.assertEqual(goal["storage_limits"], [dict(place="green box", limit=3)])
            self.assertEqual(goal["reserves"], [dict(place="green box", minimum=0)])

    def test_reverse_trips_and_new_rules_do_not_rewrite_an_earlier_preview(self):
        self.offer(CAP, ITEMS)
        steps = self.read(PREVIEW)[1]["hypothetical"]["steps"]
        self.assertNotIn("route_capacities", self.goal(RETURN))
        self.assertEqual(self.goal(LIMIT)["transfers"], [dict(**BR, amount=6)])
        combined = self.read(PREVIEW)[1]["hypothetical"]["steps"]
        self.assertEqual(combined[:-1], steps)
        self.assertEqual(combined[-1]["route_capacities"], [dict(RULE, capacity=1)])
        self.assertEqual(steps[0]["route_capacities"], [RULE])

    def test_trip_boundary_recovers_with_larger_load(self):
        goal = self.offer(GREEN, "Green can hold 0 bolts.", LIMIT,
                          setup=SETUP.replace("6", "25"), question=MOVE.replace("6", "25"))
        self.assertEqual(goal["reason"], "trip_limit")
        self.assertNotIn("options", goal)
        self.assertEqual(len(self.goal(CAP)["transfers"]), 13)
        self.assertEqual(self.goal(FREE)["transfers"], [dict(**RG, amount=25), dict(**GB, amount=25)])

    def test_invalid_route_tables_rejected_before_solving_or_projecting(self):
        self.offer()
        for rules in (None, [], ((0, 1),), ((0, 0, 1),), ((-1, 2, 3),), ((0, 3, 2),),
                      ((True, 0, 1),), ((0, 1, True),), ((0, 1, 1.5),), ((0, 1, 0),),
                      ((0, 1, 1000000),), ((0, 1, 1), (0, 1, 3)), ((1, 0, 1), (0, 1, 1))):
            goal = replace(self.memory.plan.goal, route_capacities=rules)
            self.assertIsInstance(goal.solve([6, 0, 0]), Blocked)
            step = Step("transfer", 1, 0, 5, 1, route_capacities=rules)
            self.assertIsInstance(Scenario(goal.keys, (step,)).project([6, 0, 0]), Blocked)

    def test_replay_independently_rechecks_both_load_limits_and_closed_edges(self):
        self.offer()
        keys = self.memory.plan.goal.keys
        trip = Step("transfer", 3, 0, 5, 1, capacity=3, route_capacities=((0, 1, 3), (1, 0, 1)))
        self.assertEqual(Scenario(keys, (trip,)).project([6, 0, 0])[-1], [3, 3, 0])
        for invalid in (replace(trip, capacity=2), replace(trip, route_capacities=((0, 1, 2),)),
                        replace(trip, blocked_routes=((0, 1),))):
            self.assertIsInstance(Scenario(keys, (invalid,)).project([6, 0, 0]), Blocked)

    def test_unknown_ambiguous_and_identical_endpoints_are_blocked(self):
        for route in ("pink to blue", "red to red", "red to the red box", "the pink box to blue"):
            self.offer()
            self.assertEqual(self.goal(f"Set route capacity from {route} to 1 item.")["status"], "blocked")
        self.offer(setup=SETUP.replace("green box", "red bin"), question=NAMED.replace("green box", "red bin"))
        self.assertEqual(self.goal(CAP)["route_capacities"], [RULE])
        self.assertEqual(self.goal("Set route capacity from red to blue to 1 item.")["status"], "blocked")

    def test_malformed_double_negated_and_quoted_edits_cannot_apply(self):
        for text in (f"“{CAP}”", "Don't " + RESET, "Do not " + CLEAR, CAP + " " + PREVIEW,
                     CAP[:-1] + " and save it.", CLEAR[:-1] + " and clear all rates.",
                     *(CAP.replace("2 items", x) for x in ("-2", "0", "1000000", "2.5", "two or three",
                                                          "2 nuts", "2 items per hour", "2 items and 1 bolt")),
                     "The route from red to blue can carry 1 bolt and the route from blue to green can carry 2.",
                     MOVE[:-1] + " if the route from red to blue can carry 1 bolt"
                     " if the route from red to green can carry 2 bolts?"):
            with self.subTest(text=text):
                self.offer(CAP)
                result = self.read(text)
                if result:
                    self.assertIn(result[1].get("goal", {}).get("status"), (None, "blocked"))
                self.assertIsNone(self.memory.plan)
                self.assertEqual(self.goal(PREVIEW)["status"], "blocked")

    def test_geographic_questions_are_unrelated(self):
        for text in ("The route from Boston to Miami can take many hours.",
                     "What if the route from Paris to Rome can carry 2 passengers per trip?",
                     "How much luggage can I carry on the train?"):
            self.offer(CAP)
            self.assertIsNone(self.read(text))
            self.assertIsNone(self.memory.plan)

    def test_expired_rule_is_never_a_count_and_cannot_recover_old_plan(self):
        for text in (PREVIEW, RECORDS, "Cancel.", "Tell me a joke.", "Correction: the red box holds 3 bolts."):
            self.offer(CAP)
            result = self.memory.apply(text, 7)
            if text.startswith("Correction"):
                self.assertEqual(result[1]["operation"], "correct")
            self.facts = deepcopy(self.memory.facts)
            self.turn = 7
            self.assertEqual(self.goal(CAP)["status"], "blocked")
            self.assertEqual(self.goal(PREVIEW)["status"], "blocked")

    def test_assistant_text_cannot_set_or_clear_a_load_limit(self):
        plain = turns(SETUP, "OK", MOVE, CAP, PREVIEW)
        self.assertEqual(len(Memory().replay(plain)[1]["hypothetical"]["steps"]), 1)
        limited = turns(SETUP, "OK", MOVE, "OK", CAP, CLEAR, PREVIEW)
        steps = Memory().replay(limited)[1]["hypothetical"]["steps"]
        self.assertEqual([s["route_capacities"] for s in steps], [[RULE]] * 2)

    def test_deletion_or_change_of_saved_inputs_invalidates_preview(self):
        history = turns(NAMED, "Red had 8117.", CAP, "Blue had 8114.", ITEMS, "Green had 8115.", PREVIEW)
        self.assertEqual(len(Memory(decode(SAVED)).replay(history)[1]["hypothetical"]["steps"]), 3)
        for saved in ([], SAVED[:2], [dict(SAVED[0], value="9"), *SAVED[1:]]):
            answer, audit = Memory(decode([*saved, *DECOYS])).replay(history)
            self.assertEqual(audit["goal"]["status"], "blocked")
            self.assertNotIn("hypothetical", audit)
            self.assertNotRegex(answer + json.dumps(audit), PRIVATE)

    def test_private_routes_never_enter_later_model_context(self):
        history = turns(NAMED, "Red had 8117.", CAP, "Blue had 8114.", ITEMS, "Green had 8115.",
                        PREVIEW, "Total 8120.", "Write a brief inventory note.")
        for profile in ([], SAVED[:2], [*SAVED, *DECOYS]):
            writer = PromptRecorder()
            answer = StandaloneREI(lambda: writer).answer(history, mode="adaptive", saved_facts=decode(profile))
            self.assertTrue(writer.prompts)
            self.assertEqual(json.loads(writer.prompts[-1])["conversation"], history[-1:])
            self.assertNotRegex(json.dumps([writer.prompts, answer]), PRIVATE)
