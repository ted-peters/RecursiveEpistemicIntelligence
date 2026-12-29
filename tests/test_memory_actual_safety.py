"""Reconcile one user-reported trip without changing stored counts or inventing rates."""
from copy import deepcopy
from dataclasses import replace
import json
import unittest

from rei0.conversation_memory import Memory
from rei0.local_ai import StandaloneREI
from rei0.memory_checkpoint import matches
from rei0.memory_hypothetical import Blocked
from rei0.saved_memory import decode
from test_answer_source import turns
from test_learn_and_reason_safety import PromptRecorder
from test_memory_checkpoint_safety import (
    CAP, CLOSE, COST, DECOYS, DONE, FIRST, ITEMS, MOVE, NAMED, NEXT, OPEN, PAIR, PREVIEW, PRICE_CHANGE,
    PRICED, PRIVATE, RECORDS, REPAIR, REVIEW, SAVED, SETUP, THREE, TWO, UNDO,
)
from test_memory_reserves_safety import GOAL, ONE as KEEP, START
from test_memory_routes_safety import ISOLATE, RETURN
from test_memory_storage_safety import GREEN


LESS = "I delivered one bolt instead of two."
PART = "I completed the next trip with 1 item. It cost $1.50 and took 3 minutes."
EMPTY = "Trip 1 delivered 0 bolts."
LONGER = "That trip took longer than expected."
COSTLY = "Trip 1 cost more than expected."
RESTORE = "Correct trip 1 to 2 items."
LIMITED = MOVE[:-1] + " if I can move at most 6 bolts?"


class TripResultTests(unittest.TestCase):
    def ask(self, text):
        self.turn += 2
        answer, audit = self.reader.apply(text, self.turn)
        self.assertEqual(self.reader.facts, self.facts, text)
        self.assertFalse(any(audit.get(k) for k in ("learned", "save_candidate", "save_candidates")))
        self.assertLessEqual(len(answer), 3000)
        self.answer, self.audit = answer, audit
        self.trail = audit.get("hypothetical", {}).get("steps", [])
        return audit.get("goal", {})

    def offer(self, *edits, setup=SETUP, question=MOVE):
        self.reader = Memory()
        self.reader.apply(setup, 1)
        self.facts = deepcopy(self.reader.facts)
        self.turn = 1
        goal = self.ask(question)
        for text in edits:
            goal = self.ask(text)
        return goal

    def reject(self, text):
        plan, scenario = self.reader.plan, self.reader.scenario
        goal = self.ask(text)
        self.assertEqual(goal["status"], "blocked", text)
        self.assertNotIn("hypothetical", self.audit)
        self.assertIs(self.reader.plan, plan)
        self.assertIs(self.reader.scenario, scenario)

    def test_single_report_checks_remaining_work_against_both_full_limits(self):
        goal = self.offer(*PRICED, PART)
        self.assertEqual(goal["status"], "conflict")
        self.assertEqual(goal["checkpoint"], dict(trips=1, amount=1, cost=150, time=180, limit=None))
        self.assertEqual(goal["limits"]["adjustments"], [dict(preference="route_1", budget=150, deadline=180)])
        self.assertEqual([r["value"] for r in goal["inputs"]], [5, 1, 0])
        self.assertIn("reported cost $1.50", self.answer)
        self.assertEqual(self.trail[0]["completed"]["actual"],
                         dict(planned=2, amount=1, cost=150, time=180, turn=self.turn))
        self.reject(PART)
        accepted = self.ask(REPAIR)
        self.assertEqual([t["amount"] for t in accepted["transfers"]], [2, 2, 1])
        self.assertEqual(self.ask(DONE)["checkpoint"], dict(trips=4, amount=6, cost=450, time=540, limit=None))
        self.ask(RECORDS)
        self.assertIn("red box has 6 bolts", self.answer)

    def test_reconcile_earlier_load_then_check_each_intermediate_count(self):
        first = self.offer(TWO, PAIR)
        original = deepcopy(self.trail)
        self.assertEqual(first["checkpoint"]["amount"], 4)
        corrected = self.ask("Correct trip 1 to 1 item.")
        self.assertEqual(corrected["checkpoint"]["amount"], 3)
        self.assertEqual([row["before"] for row in corrected["changes"]], [3, 3, 0])
        self.assertEqual([s["turn"] for s in self.trail], [s["turn"] for s in original])
        self.assertEqual(self.trail[1]["changes"][0], dict(place="red box", before=5, after=3))
        self.assertEqual(self.trail[1]["completed"], original[1]["completed"])
        self.assertEqual(self.ask(LESS)["checkpoint"]["amount"], 2)
        self.reject(LESS)
        self.assertIn("currently shows 1 bolt", self.answer)
        self.assertEqual(self.ask(REVIEW)["checkpoint"]["trips"], 2)

    def test_adjust_load_at_frozen_rates_without_overwriting_observed_spend(self):
        self.offer(TWO, COST, NEXT, PRICE_CHANGE)
        goal = self.ask(LESS)
        self.assertEqual(goal["checkpoint"]["cost"], 300)
        self.assertIn("estimated cost $3.00", self.answer)
        self.assertEqual(goal["limits"]["cost"]["totals"], [2200])
        self.ask("Trip 1 cost $0 and took 25 seconds.")
        self.assertEqual(self.ask(RESTORE)["checkpoint"], dict(trips=1, amount=2, cost=0, time=25, limit=None))
        self.assertEqual(self.trail[0]["completed"]["cost"], dict(per_transfer=100, per_item=200, total=500))
        self.assertEqual(self.ask(NEXT)["checkpoint"]["cost"], 700)
        self.assertEqual(self.ask("Trip 2 took 0 seconds.")["checkpoint"]["time"], 25)

    def test_vague_measurements_resolve_only_on_the_requested_trip_and_dimension(self):
        self.offer(*PRICED, PAIR)
        self.reject("Trip 1 took longer than expected.")
        self.assertIn("How long did trip 1", self.answer)
        self.reject("$1.00")
        self.assertEqual(self.ask("4 minutes.")["checkpoint"]["time"], 360)
        self.assertNotIn("actual", self.trail[1]["completed"])
        self.reject(COSTLY)
        self.assertEqual(self.ask("$1.75.")["checkpoint"]["cost"], 275)
        self.reject(LONGER)
        self.assertEqual(self.ask("0 seconds.")["checkpoint"]["time"], 240)
        self.assertIsNone(self.reader.pending_result)

    def test_stale_clarification_cannot_change_another_trip_or_delivery(self):
        self.offer(TWO, NEXT, LONGER, NEXT)
        self.assertIsNone(self.reader.pending_result)
        self.assertIsNone(self.ask(REVIEW)["checkpoint"]["time"])
        self.reject(COSTLY)
        self.ask(RETURN)
        self.assertIsNone(self.reader.pending_result)
        self.reject("Trip 1 cost $5.")

    def test_zero_load_spends_one_trip_and_fixed_fee_but_no_movement(self):
        goal = self.offer(TWO, COST, "I completed the next trip with 0 items.", question=LIMITED)
        self.assertEqual(goal["checkpoint"], dict(trips=1, amount=0, cost=100, time=None, limit=6))
        self.assertEqual(goal["limit"], 6)
        self.assertEqual(goal["limits"]["cost"]["totals"], [1600])
        self.assertEqual(self.ask(RESTORE)["limit"], 4)
        self.assertEqual(self.ask(EMPTY)["limit"], 6)
        self.assertEqual(self.ask(DONE)["checkpoint"], dict(trips=4, amount=6, cost=1600, time=None, limit=6))

    def test_backfill_missing_costs_before_pricing_the_future(self):
        goal = self.offer(TWO, PAIR, "Trip 1 cost $0.")
        self.assertIsNone(goal["checkpoint"]["cost"])
        self.assertIsNone(goal["limits"]["cost"])
        self.reject(COST)
        goal = self.ask("Trip 2 cost 17 cents.")
        self.assertEqual(goal["checkpoint"]["cost"], 17)
        self.assertIsNone(goal["limits"]["cost"])
        self.assertEqual(self.ask(COST)["limits"]["cost"]["totals"], [517])
        self.assertEqual(self.ask(NEXT)["checkpoint"]["cost"], 517)

    def test_edit_that_breaks_a_later_leg_is_atomic(self):
        self.offer(CLOSE, GREEN, PAIR)
        self.reject("Correct trip 1 to 1 item. It cost $8 and took 1 hour.")
        self.assertIn("only 1 after step 1", self.answer)
        self.assertEqual(self.ask(REVIEW)["checkpoint"], dict(trips=2, amount=4, cost=None, time=None, limit=None))
        self.assertEqual(self.ask("Correct trip 2 to 1 item.")["checkpoint"]["amount"], 3)
        self.assertEqual(self.ask("Correct trip 1 to 1 item.")["checkpoint"]["amount"], 2)

    def test_original_storage_and_reserve_hold_at_each_end_of_every_step(self):
        self.offer(CLOSE, GREEN, KEEP, PAIR, setup=START, question=GOAL)
        self.reject(EMPTY)
        self.assertIn("storage limit", self.answer)
        self.reject(RESTORE)
        self.assertIn("reserve", self.answer)
        self.assertEqual(self.ask(REVIEW)["checkpoint"]["amount"], 2)

    def test_capacity_checks_use_original_rule_even_after_new_rule(self):
        for edits in ((TWO, NEXT, THREE), (CAP, ITEMS, NEXT, CAP.replace("2 items", "3 items"))):
            self.offer(*edits)
            self.reject("Correct trip 1 to 3 items.")
            self.assertIn("capacity", self.answer)
            self.assertEqual(self.ask(LESS)["checkpoint"]["amount"], 1)
        self.offer(THREE, NEXT, TWO)
        self.assertEqual(self.ask("Correct trip 1 to 3 items.")["checkpoint"]["amount"], 3)

    def test_reconcile_even_when_no_remaining_route_is_available(self):
        self.offer(TWO, NEXT, CLOSE, ISOLATE)
        revised = self.ask(LESS)
        self.assertEqual(revised["status"], "unreachable")
        self.assertEqual(revised["checkpoint"]["amount"], 1)
        self.reject(PART)
        self.assertEqual(self.ask(OPEN)["amount"], 5)

    def test_completed_overrun_is_a_receipt_and_can_reopen_after_a_load_change(self):
        goal = self.offer(*PRICED, DONE, "Trip 2 cost $2 and took 5 minutes.")
        self.assertEqual(goal["status"], "already")
        self.assertEqual(goal["limits"]["fits"], [False])
        self.assertEqual(goal["limits"]["adjustments"], [])
        self.assertEqual(goal["transfers"], [])
        self.assertIn("3 minutes over the limit", self.answer)
        self.assertNotIn("raise the budget", self.answer)
        self.assertEqual(self.ask("Correct trip 2 to 1 item.")["status"], "conflict")
        self.assertEqual(self.ask("Correct trip 2 to 2 items.")["status"], "already")
        self.assertEqual(self.ask("Trip 2 cost $1 and took 2 minutes.")["limits"]["fits"], [True])

    def test_order_guards_and_bad_values_preserve_the_previous_offer(self):
        self.offer(TWO, PART)
        for text in (FIRST, "I completed trip 1 with 1 bolt.", "Trip 2 cost $1.", "Correct trip 0 to 0 items.",
                     "I delivered 1 bolt?", "Trip 1 took 1.1 seconds.", "I delivered two screws.",
                     "Trip 1 cost $1.005.", "I delivered 1 bolt. It took -4 minutes."):
            with self.subTest(text=text):
                self.reject(text)
        self.assertEqual(self.ask(REVIEW)["checkpoint"], dict(trips=1, amount=1, cost=150, time=180, limit=None))

    def test_server_rejects_forged_totals_and_measurements(self):
        self.offer(TWO, PART)
        scenario = self.reader.scenario
        step, = scenario.steps
        observed = step.completed.actual
        goal = self.reader.plan.goal
        self.assertTrue(matches(goal, scenario))
        for fields in (dict(amount=True), dict(amount=2), dict(planned=0), dict(cost=False), dict(time=-1),
                       dict(time=1_000_000_000), dict(turn=step.turn - 1)):
            completion = replace(step.completed, actual=replace(observed, **fields))
            altered = replace(scenario, steps=(replace(step, completed=completion),))
            self.assertIsInstance(altered.project([6, 0, 0]), Blocked)
            self.assertFalse(matches(goal, altered))
        for fields in (dict(cost=0), dict(amount=2), dict(trips=3), dict(empty_trips=1)):
            self.assertFalse(matches(replace(goal, checkpoint=replace(goal.checkpoint, **fields)), scenario))

    def test_a_second_delivery_starts_its_own_trip_numbers(self):
        self.offer(TWO, PART, DONE)
        old = deepcopy(self.trail)
        self.ask(RETURN)
        self.reject(RESTORE)
        self.ask(THREE)
        self.ask(NEXT)
        goal = self.ask(RESTORE)
        self.assertEqual(self.trail[:-1], old)
        self.assertEqual(goal["checkpoint"], dict(trips=1, amount=2, cost=None, time=None, limit=None))
        self.assertEqual([row["before"] for row in goal["changes"]], [2, 4, 0])

    def test_preview_can_be_undone_but_a_measurement_cannot(self):
        self.offer(TWO, PART)
        old = self.trail
        self.ask(PREVIEW)
        self.assertEqual(self.trail[:1], old)
        for _ in range(3):
            self.ask(UNDO)
        self.assertEqual(self.trail, old)
        self.ask(UNDO)
        self.assertEqual(self.audit["hypothetical"]["status"], "blocked")
        self.reject(RESTORE)

    def test_saved_inputs_must_still_exist_and_echoes_are_never_measurements(self):
        history = turns(NAMED, "Red had 8117.", TWO, PART, NEXT, "Trip 1 cost $8115.", LESS)
        _, audit = Memory(decode(SAVED)).replay(history)
        self.assertEqual(audit["goal"]["checkpoint"], dict(trips=1, amount=1, cost=None, time=None, limit=None))
        for saved in ([], SAVED[:2], [dict(SAVED[0], value="9"), *SAVED[1:]]):
            answer, audit = Memory(decode([*saved, *DECOYS])).replay(history)
            self.assertEqual(audit["goal"]["status"], "blocked")
            self.assertNotIn("hypothetical", audit)
            self.assertNotRegex(answer + json.dumps(audit), PRIVATE)

    def test_unrelated_writing_does_not_inherit_private_results(self):
        history = turns(NAMED, "Red had 8117.", TWO, "Blue had 8114.", PART, "Green had 8115.",
                        LONGER, "How long?", "4 minutes.", "That took four minutes.", "Write a brief inventory note.")
        for profile in ([], SAVED[:2], [*SAVED, *DECOYS]):
            writer = PromptRecorder()
            result = StandaloneREI(lambda: writer).answer(history, mode="adaptive", saved_facts=decode(profile))
            self.assertTrue(writer.prompts)
            self.assertEqual(json.loads(writer.prompts[-1])["conversation"], history[-1:])
            self.assertNotRegex(json.dumps([writer.prompts, result]), PRIVATE)
