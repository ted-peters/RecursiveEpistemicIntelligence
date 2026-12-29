"""An unexpected drop-off replaces one leg, never the delivery's source records."""
from copy import deepcopy
from dataclasses import replace
import json
import unittest

from rei0.conversation_memory import Memory
from rei0.local_ai import StandaloneREI
from rei0.memory_checkpoint import matches
from rei0.memory_hypothetical import Blocked
from rei0.saved_memory import decode
import test_memory_actual_safety as actual
from test_answer_source import turns
from test_learn_and_reason_safety import PromptRecorder
from test_memory_checkpoint_safety import (
    CAP, CLOSE, COST, DECOYS, DONE, MOVE, NAMED, NEXT, OPEN, PAIR, PREVIEW, PRICE_CHANGE,
    PRICED, PRIVATE, RECORDS, REPAIR, REVIEW, SAVED, SETUP, TWO, UNDO,
)
from test_memory_reserves_safety import GOAL, ONE as KEEP, START
from test_memory_routes_safety import GB, ISOLATE, RB, RETURN
from test_memory_storage_safety import GREEN


WRONG = "I accidentally delivered the bolts to the green box instead of the blue box."
ASK = "I delivered the bolts to the wrong box."
DIVERT = "Trip 1 went to green."
RESTORE = "Trip 1 went to blue."
NEW = "I completed the next trip to the green box."
COMBINED = "I completed the next trip with 1 item to the green box. It cost $1.50 and took 3 minutes."
BLOCK = "Block the route from red to green."
RATES = "The route from red to green costs $3 and takes 1 minute per trip."


class DestinationTests(unittest.TestCase):
    ask = actual.TripResultTests.ask
    offer = actual.TripResultTests.offer
    reject = actual.TripResultTests.reject

    def test_wrong_box_charges_both_legs_and_seeks_approval_for_new_limits(self):
        goal = self.offer(*PRICED, WRONG)
        self.assertEqual(goal["status"], "conflict")
        self.assertEqual(goal["checkpoint"], dict(trips=1, amount=2, cost=100, time=120, limit=None))
        self.assertEqual([r["value"] for r in goal["inputs"]], [4, 0, 2])
        self.assertEqual(goal["limits"]["adjustments"], [dict(preference="route_1", budget=100, deadline=120)])
        self.assertIn("to the green box", self.answer)
        self.assertIn("the blue box", self.answer)
        self.assertEqual(self.trail[0]["completed"]["actual"],
                         dict(planned=2, amount=None, cost=None, time=None, turn=self.turn,
                              planned_destination="blue box", destination="green box"))
        self.reject(NEW)
        accepted = self.ask(REPAIR)
        self.assertEqual(accepted["transfers"], [dict(**RB, amount=2)] * 2 + [dict(**GB, amount=2)])
        self.assertEqual(self.ask(DONE)["checkpoint"], dict(trips=4, amount=8, cost=400, time=480, limit=None))
        self.ask(RECORDS)
        self.assertIn("red box has 6 bolts", self.answer)

    def test_destination_correction_never_debits_the_source_twice(self):
        goal = self.offer(TWO, PAIR, DIVERT)
        self.assertEqual(goal["checkpoint"]["trips"], 2)
        self.assertEqual([v["before"] for v in goal["changes"]], [2, 2, 2])
        self.assertEqual(self.trail[1]["changes"][2], dict(place="green box", before=2, after=2))
        self.assertEqual(self.trail[1]["destination"], "blue box")
        self.reject("Trip 1 went to green instead of blue.")
        self.assertEqual(self.ask("Trip 1 went to blue instead of green.")["amount"], 2)
        self.assertEqual(self.trail[0]["completed"]["actual"]["planned_destination"], "blue box")
        self.assertEqual(self.trail[0]["destination"], "blue box")

    def test_earlier_destination_can_reopen_a_finished_delivery(self):
        initial = self.offer(TWO, DONE)
        self.assertEqual(initial["status"], "already")
        edited = self.ask("Trip 2 went to green.")
        self.assertEqual(edited["transfers"], [dict(**GB, amount=2)])
        self.assertEqual([s["turn"] for s in self.trail], [self.turn - 2] * 3)
        self.assertEqual(self.ask(NEXT)["status"], "already")
        self.reject("Trip 2 went to blue.")
        self.assertIn("green box has only 0", self.answer)
        self.assertEqual(self.ask(REVIEW)["checkpoint"]["amount"], 8)

    def test_quote_for_actual_direction_uses_default_from_original_offer(self):
        self.offer(TWO, COST, "The route from red to blue costs $0 per trip.", NEXT, PRICE_CHANGE)
        self.assertEqual(self.ask(DIVERT)["checkpoint"]["cost"], 500)
        self.assertEqual(self.trail[0]["completed"]["cost"], dict(per_transfer=100, per_item=200, total=500))
        self.assertEqual(self.ask(RESTORE)["checkpoint"]["cost"], 400)
        self.assertEqual(self.trail[0]["completed"]["cost"]["per_transfer"], 0)

    def test_override_is_frozen_for_both_dimensions_and_measured_totals_win(self):
        self.offer(*PRICED, RATES, NEXT, "The route from red to green costs $6 and takes 8 minutes per trip.")
        g = self.ask(DIVERT)
        self.assertEqual(g["checkpoint"], dict(trips=1, amount=2, cost=300, time=60, limit=None))
        self.assertEqual(self.ask("Trip 1 cost $0 and took 75 seconds.")["checkpoint"]["cost"], 0)
        self.assertEqual(self.ask(RESTORE)["checkpoint"], dict(trips=1, amount=2, cost=0, time=75, limit=None))
        self.assertEqual(self.trail[0]["completed"]["time"]["total"], 120)
        self.assertEqual(self.ask(DIVERT)["checkpoint"]["time"], 75)

    def test_one_report_can_change_all_fields_then_preserve_them_independently(self):
        g = self.offer(TWO, COMBINED)
        self.assertEqual(g["checkpoint"], dict(trips=1, amount=1, cost=150, time=180, limit=None))
        self.assertEqual([s["before"] for s in g["changes"]], [5, 0, 1])
        self.ask("Trip 1 took 0 seconds.")
        self.assertEqual(self.trail[0]["destination"], "green box")
        g = self.ask("Trip 1 delivered 2 items to the blue box.")
        self.assertEqual(g["checkpoint"], dict(trips=1, amount=2, cost=150, time=0, limit=None))
        self.assertEqual(self.trail[0]["completed"]["actual"]["planned_destination"], "blue box")

    def test_unknown_destination_clarifies_before_debiting_even_the_first_trip(self):
        self.offer(TWO)
        self.reject("I delivered 1 bolt to the wrong box. It cost $2 and took 1 minute.")
        self.assertIn("Which container", self.answer)
        self.assertIsNone(self.reader.scenario)
        g = self.ask("The green box.")
        self.assertEqual(g["checkpoint"], dict(trips=1, amount=1, cost=200, time=60, limit=None))
        self.reject("That trip went to the wrong box.")
        self.assertEqual(self.ask("To the blue box.")["checkpoint"], g["checkpoint"])
        self.assertEqual(self.trail[0]["destination"], "blue box")

    def test_duplicate_names_require_full_place_and_source_cannot_be_recipient(self):
        self.offer(TWO, NEXT, setup=SETUP.replace("green box", "blue bin"),
                   question=NAMED.replace("green box", "blue bin"))
        for text in ("Trip 1 went to blue.", "Trip 1 went to red.", "Trip 1 went to the purple box.",
                     "Trip 1 went to the blue bin instead of blue."):
            self.reject(text)
        self.assertEqual(self.ask("Trip 1 went to the blue bin instead of the blue box.")["amount"], 6)
        self.assertEqual(self.trail[0]["destination"], "blue bin")

    def test_displayed_destination_is_scoped_to_the_active_request(self):
        self.offer(TWO, WRONG, DONE)
        history = deepcopy(self.trail)
        self.ask(RETURN)
        self.reject(DIVERT)
        goal = self.ask(NEW)
        self.assertEqual(goal["checkpoint"]["trips"], 1)
        self.assertEqual(history, self.trail[:-1])
        self.assertEqual(self.trail[-1]["place"], "blue box")
        self.assertEqual(self.trail[-1]["completed"]["actual"]["planned_destination"], "red box")

    def test_new_rules_cannot_override_original_directional_closures_or_load_caps(self):
        self.offer(TWO, BLOCK, NEXT, "Reopen all routes.")
        self.reject(DIVERT)
        self.assertIn("blocked route", self.answer)
        self.offer(TWO, CAP.replace("blue", "green").replace("2 items", "1 item"), NEXT,
                   "Clear all route capacities.")
        self.reject(DIVERT)
        self.assertIn("route capacity", self.answer)
        self.assertEqual(self.ask("Trip 1 delivered 1 item to green.")["checkpoint"]["amount"], 1)
        self.offer(TWO, NEXT, BLOCK)
        self.assertEqual(self.ask(DIVERT)["checkpoint"]["trips"], 1)

    def test_preserve_later_stock_and_reserve_checks_or_roll_back_all_fields(self):
        self.offer(CLOSE, GREEN, PAIR)
        self.reject("Trip 1 delivered 1 bolt to blue. It cost $3 and took 1 minute.")
        self.assertIn("blocked route", self.answer)
        self.offer(GREEN, KEEP, CLOSE, PAIR, setup=START, question=GOAL)
        self.reject("Trip 1 delivered 2 bolts to red. It cost $4.")
        self.assertIn("reserve", self.answer)
        self.assertIsNone(self.ask(REVIEW)["checkpoint"]["cost"])
        self.offer(TWO, GREEN, PAIR, DIVERT)
        self.reject("Trip 2 went to green.")
        self.assertIn("storage limit", self.answer)
        self.assertEqual(self.trail, [])
        self.ask(REVIEW)
        self.assertEqual([s["destination"] for s in self.trail], ["green box", "blue box"])

    def test_movement_limit_and_no_route_keep_valid_progress_available(self):
        g = self.offer(TWO, WRONG, question=actual.LIMITED)
        self.assertEqual((g["status"], g["reason"], g["minimum_movement"]), ("unreachable", "movement_limit", 6))
        self.assertEqual(self.ask(REVIEW)["checkpoint"], g["checkpoint"])
        self.assertEqual(self.ask(RESTORE)["limit"], 4)
        self.offer(TWO, NEXT, CLOSE, ISOLATE)
        g = self.ask(DIVERT)
        self.assertEqual(g["reason"], "disconnected")
        self.assertEqual(self.ask("Show current progress.")["inputs"], g["inputs"])
        self.assertEqual(self.ask(OPEN)["status"], "exact")

    def test_ui_preview_undo_and_next_after_an_empty_run(self):
        g = self.offer(TWO, COST, "I completed the next trip with 0 items to green.")
        self.assertEqual(g["checkpoint"], dict(trips=1, amount=0, cost=100, time=None, limit=None))
        self.assertEqual([r["before"] for r in g["changes"]], [6, 0, 0])
        self.ask(NEXT)
        original = deepcopy(self.trail)
        self.ask(PREVIEW)
        self.assertEqual(self.trail[:2], original)
        self.ask(UNDO)
        self.ask(UNDO)
        self.assertEqual(self.trail, original)
        self.reject(RESTORE)

    def test_replay_requires_current_records_and_ignores_assistant_directions(self):
        history = turns(NAMED, "Red had 8117.", TWO, "Go to green.", NEXT, DIVERT, REVIEW)
        _, audit = Memory(decode(SAVED)).replay(history)
        self.assertEqual(audit["hypothetical"]["steps"][0]["destination"], "blue box")
        changed = turns(NAMED, "Red had 8117.", TWO, "Green had 8118.", NEXT, "Blue had 8119.", WRONG)
        _, audit = Memory(decode(SAVED)).replay(changed)
        self.assertEqual(audit["hypothetical"]["steps"][0]["destination"], "green box")
        for saved in ([], SAVED[:2], [dict(SAVED[0], value="9"), *SAVED[1:]]):
            answer, audit = Memory(decode([*saved, *DECOYS])).replay(changed)
            self.assertEqual(audit["goal"]["status"], "blocked")
            self.assertNotIn("hypothetical", audit)
            self.assertNotRegex(answer + json.dumps(audit), PRIVATE)

    def test_unrelated_writing_excludes_destination_clarifications_and_deleted_counts(self):
        for question, response in ((ASK, "green"), ("That trip went to the wrong box.", "The green box.")):
            history = turns(NAMED, "Red had 8117.", TWO, "Blue had 8114.", NEXT, "Green had 8115.",
                            question, "Which box?", response, "Green now has 8118.", "Write a brief inventory note.")
            for profile in ([], SAVED[:2], [*SAVED, *DECOYS]):
                writer = PromptRecorder()
                result = StandaloneREI(lambda: writer).answer(history, mode="adaptive", saved_facts=decode(profile))
                self.assertTrue(writer.prompts)
                self.assertEqual(json.loads(writer.prompts[-1])["conversation"], history[-1:])
                self.assertNotRegex(json.dumps([writer.prompts, result]), PRIVATE)

    def test_block_malformed_or_expired_messages_without_spending_a_trip(self):
        self.offer(TWO, NEXT)
        for text in ("Trip 1 went to green?", "Trip 1 went to green and blue.",
                     "I delivered two nuts to green.", "I completed trip 1 to green.",
                     "Trip 1 went to green. It cost $0.001.", "Trip 1 went to green instead of green.",
                     "Trip 1 delivered 1 bolt instead of 3 to green instead of blue."):
            self.reject(text)
        self.assertEqual(self.ask(REVIEW)["checkpoint"]["trips"], 1)
        self.reject(ASK)
        self.ask(RECORDS)
        self.assertIsNone(self.reader.pending_result)
        self.reject(DIVERT)

    def test_history_validation_detects_forged_recipient_source_load_or_quote(self):
        self.offer(TWO, COST, "The route from red to green costs $3 per trip.", WRONG)
        plan = self.reader.plan
        scenario = self.reader.scenario
        step, = scenario.steps
        bill = step.completed
        self.assertTrue(matches(plan.goal, scenario))
        for bad in (replace(step, destination=1), replace(step, index=1), replace(step, destination=7),
                    replace(step, completed=replace(bill, actual=replace(bill.actual, destination=None))),
                    replace(step, completed=replace(bill, actual=replace(bill.actual, destination=True))),
                    replace(step, completed=replace(bill, actual=replace(bill.actual, planned=5))),
                    replace(step, completed=replace(bill, cost=replace(bill.cost, per_transfer=100, total=500)))):
            altered = replace(scenario, steps=(bad,))
            self.assertFalse(matches(plan.goal, altered))
            self.assertIsInstance(altered.project([6, 0, 0]), Blocked)

    def test_recipient_index_zero_is_distinct_from_an_omitted_destination(self):
        setup = SETUP.replace("6 bolts", "0 bolts").replace("blue box has 0", "blue box has 6")
        goal = self.offer(TWO, setup=setup, question=RETURN)
        self.assertEqual(goal["transfers"][0]["source"], "blue box")
        self.ask(NEW)
        self.ask("Trip 1 went to the red box.")
        self.assertEqual(self.trail[0]["completed"]["actual"]["destination"], "red box")
        self.assertEqual(self.trail[0]["destination"], "red box")
