"""Report delivery progress without turning planned counts into saved facts."""
from copy import deepcopy
from dataclasses import replace
import json
import unittest

from rei0.conversation_memory import Memory
from rei0.local_ai import StandaloneREI
from rei0.memory_checkpoint import Charge, Checkpoint, Completion, matches
from rei0.memory_hypothetical import Blocked, Scenario, Step
from rei0.saved_memory import decode
from test_answer_source import turns
from test_learn_and_reason_safety import PromptRecorder
from test_memory_capacity_safety import ONE, TWO, THREE
from test_memory_preferences_safety import DECOYS, ITEMS, PREVIEW, PRIVATE, RECORDS
from test_memory_rates_safety import COST, PRICE_CHANGE
from test_memory_route_capacities_safety import CAP, LIMIT
from test_memory_route_rates_safety import BOTH, CLEAR_ALL, DEFAULTS
from test_memory_routes_safety import CLOSE, MOVE, NAMED, OPEN, RB, RETURN, SAVED, SETUP


NEXT = "I completed the next trip."
FIRST = "I completed the first trip."
PAIR = "I completed the next 2 trips."
DONE = "I completed all remaining trips."
REVIEW = "Replan the rest."
UNDO = "Undo the last step."
REPAIR = "Use the limits for route 1."
BUDGET = "Check a budget of $3 and a deadline of 6 minutes."
PRICED = (TWO, BUDGET, DEFAULTS)
MIXED = (CAP.replace("2 items", "3 items"), "Green can hold 3 bolts.", BOTH, DEFAULTS,
         "Check a budget of $10 and a deadline of 5 minutes.")


class CheckpointTests(unittest.TestCase):
    def read(self, text):
        self.turn += 2
        result = self.reader.apply(text, self.turn)
        self.assertEqual(self.facts, self.reader.facts, text)
        if result:
            for field in ("learned", "save_candidate", "save_candidates"):
                self.assertFalse(result[1].get(field), text)
        return result

    def goal(self, text):
        answer, audit = self.read(text)
        self.answer = answer
        self.trail = audit.get("hypothetical", {}).get("steps", [])
        goal = audit["goal"]
        self.assertEqual(goal["goal_turn"], self.turn)
        if goal["status"] in ("conflict", "unreachable", "blocked"):
            for field in ("changes", "preference", "transfers", "leg_totals", "amount"):
                self.assertNotIn(field, goal, text)
        return goal

    def offer(self, *edits, setup=SETUP, question=MOVE):
        self.reader = Memory()
        self.reader.apply(setup, 1)
        self.turn = 1
        self.facts = deepcopy(self.reader.facts)
        result = self.goal(question)
        for text in edits:
            result = self.goal(text)
        return result

    def test_closed_after_one_paid_load_repair_includes_the_completed_part(self):
        first = self.offer(*PRICED, NEXT)
        self.assertEqual(first["checkpoint"], dict(trips=1, amount=2, cost=100, time=120, limit=None))
        self.assertEqual([v["before"] for v in first["changes"]], [4, 2, 0])
        self.assertEqual((first["request_turn"], first["scenario_turn"]), (3, self.turn))
        self.assertIn("2–3. Move 2 bolts", self.answer)
        snapshot = deepcopy(self.trail)
        blocked = self.goal(CLOSE)
        self.assertEqual(self.trail, snapshot)
        self.assertNotIn("blocked_routes", self.trail[0])
        self.assertEqual(blocked["status"], "conflict")
        self.assertEqual(blocked["limits"]["adjustments"], [dict(preference="route_1", budget=200, deadline=240)])
        self.assertEqual(blocked["limits"]["cost"]["totals"], [500])
        self.assertEqual(blocked["limits"]["time"]["totals"], [600])
        self.assertEqual(self.goal(NEXT)["status"], "blocked")
        repaired = self.goal(REPAIR)
        self.assertEqual(repaired["leg_totals"], [dict(cost=100, time=120)] * 4)
        self.assertEqual(repaired["checkpoint"], first["checkpoint"])
        receipt = self.goal(DONE)
        self.assertEqual(receipt["status"], "already")
        self.assertEqual(receipt["checkpoint"], dict(trips=5, amount=10, cost=500, time=600, limit=None))
        self.assertEqual(receipt["transfers"], [])
        self.assertIn("Delivery complete. No trips remain.", self.answer)
        self.assertNotIn("I recommend route", self.answer)
        self.assertEqual(self.trail[:1], snapshot)
        self.assertTrue(all(step["blocked_routes"] == [RB] for step in self.trail[1:]))
        self.assertIn("red box has 6 bolts", self.read(RECORDS)[0])

    def test_new_price_applies_only_to_the_unfinished_legs(self):
        first = self.offer(*MIXED, FIRST)
        self.assertEqual(first["checkpoint"], dict(trips=1, amount=3, cost=800, time=60, limit=None))
        self.assertEqual(first["limits"]["fits"], [False, True])
        self.assertIn("Cost so far $8.00 ($2.00 left)", self.answer)
        self.assertIn("Time so far 1 minute (4 minutes left)", self.answer)
        changed = self.goal("The route from red to blue costs $2 and takes 1 minute per trip.")
        self.assertEqual(changed["transfers"], [dict(**RB, amount=3)])
        self.assertEqual(changed["leg_totals"], [dict(cost=200, time=60)])
        self.assertEqual(changed["limits"]["cost"]["totals"][0], 1000)
        final = self.goal(NEXT)
        self.assertEqual(final["checkpoint"], dict(trips=2, amount=6, cost=1000, time=120, limit=None))
        self.assertEqual([t["completed"]["cost"]["total"] for t in self.trail], [800, 200])

    def test_single_price_and_per_item_charges_survive_rate_changes(self):
        goal = self.offer(TWO, COST, FIRST)
        self.assertEqual(goal["checkpoint"]["cost"], 500)
        self.assertIsNone(goal["checkpoint"]["time"])
        self.assertEqual(self.goal(PRICE_CHANGE)["limits"]["cost"]["totals"], [1900])
        self.assertEqual(self.goal(NEXT)["checkpoint"]["cost"], 1200)
        self.assertEqual(self.trail[1]["completed"]["cost"], dict(per_transfer=300, per_item=200, total=700))
        self.assertEqual(self.goal(NEXT)["checkpoint"]["cost"], 1900)

    def test_unknown_is_distinct_from_a_zero_fee_and_can_retry(self):
        missing = self.offer(TWO, FIRST)
        self.assertIsNone(missing["checkpoint"]["cost"])
        for request in (COST, BUDGET, BOTH):
            self.assertEqual(self.goal(request)["status"], "blocked")
            self.assertEqual(self.goal(REVIEW)["checkpoint"], missing["checkpoint"])
        goal = self.offer(TWO, COST, "The route from red to blue costs $0 per trip.", FIRST)
        self.assertEqual(goal["checkpoint"]["cost"], 400)
        self.assertEqual(self.trail[0]["completed"]["cost"]["per_transfer"], 0)
        self.assertEqual(self.goal(CLEAR_ALL)["limits"]["cost"]["totals"], [1400])

    def test_spending_above_a_new_limit_is_not_rounded_down_to_zero(self):
        self.offer(*PRICED, PAIR)
        result = self.goal("Check a budget of $1 and a deadline of 1 minute.")
        self.assertEqual(result["status"], "conflict")
        self.assertIn("$1.00 over the limit", self.answer)
        self.assertIn("3 minutes over the limit", self.answer)
        self.assertEqual(result["limits"]["adjustments"], [dict(preference="route_1", budget=200, deadline=300)])
        self.assertEqual(self.goal(REPAIR)["limits"]["time"]["limit"], 360)

    def test_ordinal_and_first_reports_cannot_duplicate_or_skip_a_trip(self):
        self.offer(ONE, FIRST)
        for bad in (FIRST, "I completed trip 1.", "I completed trip 3.", "I completed the next 6 trips."):
            self.assertEqual(self.goal(bad)["status"], "blocked")
            self.assertEqual(self.goal(REVIEW)["checkpoint"]["trips"], 1)
        self.assertEqual(self.goal("I completed trip 2.")["checkpoint"]["trips"], 2)
        self.assertEqual(self.goal(PAIR)["checkpoint"]["trips"], 4)
        self.assertEqual(self.goal(PAIR)["status"], "already")
        self.assertEqual(self.goal(NEXT)["status"], "blocked")

    def test_readable_progress_wording(self):
        for text in ("I've completed the first two trips.", "We finished the next two trips. Replan the rest.",
                     "I completed two trips.", "Mark the next two trips as done.",
                     "I completed the first 2 trips. What's left?", "Complete the next 2 steps."):
            with self.subTest(text=text):
                self.assertEqual(self.offer(TWO, text)["checkpoint"]["amount"], 4)
                self.assertEqual(self.goal("Show current progress.")["checkpoint"]["trips"], 2)
                self.assertIn("3. Move 2 bolts", self.answer)

    def test_the_selected_route_determines_which_inventory_changes(self):
        relay = self.offer(CAP, FIRST)
        self.assertEqual([r["before"] for r in relay["changes"]], [0, 0, 6])
        self.assertEqual(relay["checkpoint"]["amount"], 6)
        direct = self.offer(CAP, "Choose route 2.", FIRST)
        self.assertEqual([r["before"] for r in direct["changes"]], [4, 2, 0])
        self.assertEqual(direct["checkpoint"]["amount"], 2)
        self.assertEqual(direct["limits"]["objective"], "transfers")
        self.assertEqual(self.offer(CAP, ITEMS, FIRST)["limits"]["objective"], "items")

    def test_directional_rules_freeze_and_can_be_replaced_for_future_trips(self):
        self.offer(CAP, ITEMS, FIRST)
        updated = self.goal(LIMIT)
        self.assertEqual(self.trail[0]["route_capacities"], [dict(**RB, capacity=2)])
        self.assertEqual(updated["route_capacities"], [dict(**RB, capacity=1)])
        self.assertEqual(self.goal(NEXT)["checkpoint"]["amount"], 3)
        self.assertEqual([s["route_capacities"][0]["capacity"] for s in self.trail], [2, 1])

    def test_recover_from_unreachable_state_and_do_not_apply_retroactive_closures(self):
        self.offer(TWO, FIRST, CLOSE)
        blocked = self.goal("Block the route from green to blue.")
        self.assertEqual(blocked["reason"], "disconnected")
        self.assertEqual(self.goal(NEXT)["status"], "blocked")
        restored = self.goal(OPEN)
        self.assertEqual(restored["checkpoint"], blocked["checkpoint"])
        self.assertEqual(len(restored["transfers"]), 2)
        self.assertNotIn("blocked_routes", self.trail[0])

    def test_preview_and_undo_stop_at_the_completion_boundary(self):
        self.offer(TWO, PAIR)
        original = deepcopy(self.trail)
        trail = self.read(PREVIEW)[1]["hypothetical"]["steps"]
        self.assertEqual(trail[:-1], original)
        self.assertNotIn("completed", trail[-1])
        self.assertEqual(self.read(UNDO)[1]["hypothetical"]["steps"], original)
        self.assertEqual(self.read(UNDO)[1]["hypothetical"]["status"], "blocked")
        self.assertEqual(list(self.reader.scenario.steps)[-1].amount, 2)
        self.assertIn("red box has 6 bolts", self.read(RECORDS)[0])

    def test_cannot_undo_or_advance_past_completed_trip_by_mistake(self):
        self.offer(TWO, FIRST)
        self.assertEqual(self.read(UNDO)[1]["hypothetical"]["status"], "blocked")
        self.assertEqual(self.goal(NEXT)["checkpoint"]["trips"], 2)

    def test_a_new_delivery_counts_only_trips_after_its_own_request(self):
        self.offer(*PRICED, DONE)
        prior = deepcopy(self.trail)
        self.assertNotIn("checkpoint", self.goal(RETURN))
        self.goal(THREE)
        new = self.goal(NEXT)
        self.assertEqual(self.trail[:-1], prior)
        self.assertEqual(new["checkpoint"], dict(trips=1, amount=3, cost=None, time=None, limit=None))
        self.assertEqual(new["request_turn"], self.turn - 4)

    def test_no_plan_conflict_expiry_or_pair_cannot_supply_progress(self):
        for expired in (RECORDS, "Cancel.", "Tell me something about birds.", PREVIEW,
                        "How many bolts should I move between red and blue to make them equal?"):
            self.offer(TWO)
            self.read(expired)
            self.assertEqual(self.goal(NEXT)["status"], "blocked")
        self.offer(*PRICED, "Check a budget of $1.")
        self.assertEqual(self.goal(NEXT)["status"], "blocked")
        self.assertEqual(self.trail, [])

    def test_nonreports_cannot_create_a_completed_trip(self):
        for text in ("I completed the next 0 trips.", "I completed the next 1.5 trips.",
                     "I completed the next -2 trips.", "I completed trip 2.", f"“{NEXT}”",
                     "I didn't complete the next trip.", "What if I completed the next trip?",
                     "I completed the next trip and save it.", NEXT + " " + CLOSE):
            with self.subTest(text=text):
                self.offer(TWO)
                result = self.read(text)
                if result:
                    self.assertNotIn("checkpoint", result[1].get("goal", {}))
                self.assertIsNone(self.reader.scenario)

    def test_server_rechecks_frozen_charge_and_history_total(self):
        self.offer(*MIXED, FIRST)
        scenario = self.reader.scenario
        goal = self.reader.plan.goal
        trip = scenario.steps[0]
        self.assertTrue(matches(goal, scenario))
        self.assertFalse(matches(replace(goal, checkpoint=replace(goal.checkpoint, cost=0)), scenario))
        for bad in (Charge(0, 0, 0), Charge(800, 2, 800), Charge(800, 0, True), None):
            altered = replace(trip, completed=Completion(bad, trip.completed.time))
            self.assertIsInstance(Scenario(scenario.keys, (altered,)).project([6, 0, 0]), Blocked)
        for point in (Checkpoint(25, 25, 800, 60, None), Checkpoint(True, 3, 800, 60, None),
                      Checkpoint(1, 3, -1, 60, None), Checkpoint(2, 1, 0, 60, None),
                      Checkpoint(1, 3, None, 60, None), Checkpoint(1, 3, 800, 60, 12)):
            self.assertIsInstance(replace(goal, checkpoint=point).solve([3, 3, 0]), Blocked)

    def test_assistant_claims_cannot_create_or_advance_a_checkpoint(self):
        history = turns(SETUP, "OK", MOVE, "OK", TWO, NEXT, PREVIEW)
        self.assertTrue(all("completed" not in t for t in Memory().replay(history)[1]["hypothetical"]["steps"]))
        updated = turns(SETUP, "OK", MOVE, "OK", TWO, "OK", NEXT, DONE, REVIEW)
        self.assertEqual(Memory().replay(updated)[1]["goal"]["checkpoint"]["trips"], 1)

    def test_deleted_or_inconsistent_saved_counts_cannot_supply_completed_trips(self):
        history = turns(NAMED, "Red had 8117.", TWO, "Blue had 8114.", NEXT, "Green had 8115.", PAIR)
        self.assertEqual(Memory(decode(SAVED)).replay(history)[1]["goal"]["checkpoint"]["trips"], 3)
        for saved in ([], SAVED[:2], [dict(SAVED[0], value="9"), *SAVED[1:]]):
            answer, audit = Memory(decode([*saved, *DECOYS])).replay(history)
            self.assertEqual(audit["goal"]["status"], "blocked")
            self.assertNotIn("hypothetical", audit)
            self.assertNotRegex(answer + json.dumps(audit), PRIVATE)

    def test_later_model_request_does_not_inherit_saved_stock_or_trip_history(self):
        history = turns(NAMED, "Red had 8117.", TWO, "Blue had 8114.", NEXT, "Green had 8115.",
                        PREVIEW, "Total 8120.", "Write a brief inventory note.")
        for profile in ([], SAVED[:2], [*SAVED, *DECOYS]):
            writer = PromptRecorder()
            answer = StandaloneREI(lambda: writer).answer(history, mode="adaptive", saved_facts=decode(profile))
            self.assertTrue(writer.prompts)
            self.assertEqual(json.loads(writer.prompts[-1])["conversation"], history[-1:])
            self.assertNotRegex(json.dumps([writer.prompts, answer]), PRIVATE)
