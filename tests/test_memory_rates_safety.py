"""Quoted time and cost rates belong only to the active group plan."""
from copy import deepcopy
import json
import unittest

from rei0.conversation_memory import Memory
from rei0.local_ai import StandaloneREI
from rei0.saved_memory import decode
from test_answer_source import turns
from test_learn_and_reason_safety import PromptRecorder
from test_memory_preferences_safety import (
    COMPARE, DECOYS, NAMED, PREVIEW, PRIVATE, QUESTION, RECORDS, SAVED, SETUP, STEPS, UNRELATED,
)


COST = "Which plan is cheaper at $1 per transfer and $2 per item?"
TIME = "Which plan is faster at 2 minutes per transfer and 30 seconds per item?"
PRICE_CHANGE = "What if each transfer costs $3?"
TIME_CHANGE = "What if each item takes 5 minutes?"


class RateSafetyTests(unittest.TestCase):
    def read(self, reader, message, turn):
        before = deepcopy(reader.facts)
        result = reader.apply(message, turn)
        self.assertEqual(reader.facts, before, message)
        if result:
            for field in ("learned", "save_candidate", "save_candidates"):
                self.assertFalse(result[1].get(field), message)
        return result

    def offer(self, question=QUESTION, setup=SETUP):
        reader = Memory()
        reader.apply(setup, 1)
        _, audit = self.read(reader, question, 3)
        self.assertIn("options", audit["goal"])
        return reader

    def reject(self, reader, message, turn, *, local=True):
        result = self.read(reader, message, turn)
        self.assertIsNone(reader.plan, message)
        if local:
            self.assertTrue(result, message)
            self.assertEqual(result[1]["goal"]["status"], "blocked", message)
        if result:
            for field in ("estimate", "options", "amount", "transfers", "changes"):
                self.assertNotIn(field, result[1].get("goal", {}), message)

    def test_exact_units_zeroes_and_single_cent_or_second_change(self):
        for request, unit, a, b, totals, best in (
                ("Which plan is cheaper at $0.29 per transfer and 30 cents per item?",
                 "cents", 29, 30, [208, 207], "items"),
                ("Which plan is cheaper at $0.30 per transfer and 29 cents per item?",
                 "cents", 30, 29, [205, 206], "transfers"),
                ("Which plan is faster at 0.01 hours per transfer and 37 seconds per item?",
                 "seconds", 36, 37, [257, 256], "items"),
                ("Which plan is faster at 0.05 minutes per transfer and 3 seconds per item?",
                 "seconds", 3, 3, [21, 21], "tie"),
                ("Which plan is cheaper at $0 per transfer and $0.00 per item?",
                 "cents", 0, 0, [0, 0], "tie"),
                ("Which plan is faster at 0 seconds per transfer and 1 second per item?",
                 "seconds", 0, 1, [5, 4], "items")):
            with self.subTest(request=request):
                reader = self.offer()
                _, audit = self.read(reader, request, 5)
                goal = audit["goal"]
                self.assertEqual(goal["estimate"], dict(unit=unit, per_transfer=a, per_item=b,
                                 totals=totals, best=best, savings=abs(totals[1] - totals[0])))
                self.assertEqual(goal["preference"], "items" if best == "items" else "transfers")
                self.assertIsNone(reader.scenario)

    def test_maximum_rate_and_large_counts_remain_exact_in_json(self):
        reader = self.offer("How can I balance all three bins?",
                            "Bin A has 999999 clips. Bin B has 0 clips. Bin C has 0 clips.")
        for i, rate in enumerate(("$9999999.99", "999999999 seconds")):
            adjective = "faster" if i else "cheaper"
            text = f"Which plan is {adjective} at {rate} per transfer and {rate} per item?"
            _, audit = self.read(reader, text, 5 + 2 * i)
            estimate = json.loads(json.dumps(audit))["goal"]["estimate"]
            self.assertEqual(estimate["totals"], [666668 * 999999999] * 2)
            self.assertTrue(all(type(v) is int and v < 2**53 for v in estimate["totals"]))

    def test_repricing_replaces_only_one_rate_and_never_reuses_an_old_unit(self):
        reader = self.offer()
        for turn, message, unit, rates, selected in (
                (5, COST, "cents", (100, 200), "items"),
                (7, PRICE_CHANGE, "cents", (300, 200), "transfers"),
                (9, TIME, "seconds", (120, 30), "transfers"),
                (11, TIME_CHANGE, "seconds", (120, 300), "items"),
                (13, COMPARE, "seconds", (120, 300), "items")):
            _, audit = self.read(reader, message, turn)
            goal = audit["goal"]
            self.assertEqual((goal["request_turn"], goal["goal_turn"]), (3, turn))
            self.assertEqual(goal["preference"], selected)
            estimate = goal["estimate"]
            self.assertEqual((estimate["unit"], estimate["per_transfer"], estimate["per_item"]), (unit, *rates))
            self.assertEqual(audit["source_turns"], [1])
        self.reject(reader, PRICE_CHANGE, 15)
        self.reject(reader, PREVIEW, 17)

    def test_an_explicit_priority_or_new_plan_retires_the_estimate(self):
        for request in (STEPS, QUESTION):
            reader = self.offer()
            self.read(reader, COST, 5)
            _, audit = self.read(reader, request, 7)
            self.assertEqual(audit["goal"]["preference"], "transfers")
            self.assertNotIn("estimate", audit["goal"])
            self.reject(reader, PRICE_CHANGE, 9)

    def test_never_guess_missing_rates_or_use_invalid_values(self):
        for rates in ("$1 per transfer", "$2 per item", "$1 per transfer and $2 per transfer",
                      "$1 per item and $2 per item", "$1 per transfer or $2 per item",
                      "$1 per transfer and 2 seconds per item", "1 hour per transfer and 2 minutes per item",
                      "$1 per transfer and $2 per nut", "$1 per transfer and 0.2 cents per item",
                      "$1 per transfer and $2 per item plus an extra $1"):
            with self.subTest(rates=rates):
                self.reject(self.offer(), f"Which plan is cheaper at {rates}?", 5)
        for rate in ("$-1", "-$1", "$2.001", "$10000000", "€4", "$1e3", "$NaN"):
            with self.subTest(rate=rate):
                self.reject(self.offer(), COST.replace("$1", rate), 5)
        for rate in ("0.1 seconds", "0.01 minutes", "-2 minutes", "1000000000 seconds"):
            with self.subTest(rate=rate):
                self.reject(self.offer(), TIME.replace("2 minutes", rate), 5)

    def test_no_partial_read_or_real_correction_from_malformed_quote(self):
        for text in (f"“{COST}”", "Don't use " + TIME, COST[:-1] + " and preview it?",
                     COST[:-1] + " assuming the blue box now has 3 bolts.",
                     "What if each item takes 5 minutes and the blue box has 3 bolts?",
                     QUESTION[:-1] + " at $1 per transfer and $2 per item while ignoring the cap?",
                     "At $1 per transfer and $2 per item, " + QUESTION[:-1] + " at $2 per transfer and $1 per item?"):
            with self.subTest(text=text):
                reader = self.offer()
                self.reject(reader, text, 5, local=False)
                self.reject(reader, PREVIEW, 7)
                self.assertIsNone(reader.scenario)

    def test_cap_survives_initial_pricing_and_subsequent_rate_changes(self):
        rates = "$3 per transfer and $1 per item"
        cap = "if I can move at most 4 bolts"
        base = QUESTION[:-1]
        for question in (f"At {rates}, {base} {cap}?", f"{base} {cap} at {rates}?", f"{base} at {rates} {cap}?"):
            with self.subTest(question=question):
                reader = self.offer(question)
                for turn, request in ((5, COMPARE), (7, TIME), (9, TIME_CHANGE)):
                    _, audit = self.read(reader, request, turn)
                    goal = audit["goal"]
                    self.assertEqual((goal["limit"], len(goal["transfers"]), goal["amount"]), (4, 3, 4))
                    self.assertEqual(goal["estimate"]["best"], "tie")
                    self.assertEqual(goal["estimate"]["savings"], 0)
                self.reject(reader, question.replace("4 bolts", "3 bolts"), 11)
                self.reject(reader, COST, 13)

    def test_no_movement_has_no_cost_and_no_preview(self):
        reader = self.offer("How can I balance all three bins?",
                            "Bin A has 3 clips. Bin B has 3 clips. Bin C has 3 clips.")
        for turn, message in ((5, COST), (7, TIME)):
            _, audit = self.read(reader, message, turn)
            self.assertEqual(audit["goal"]["estimate"]["totals"], [0, 0])
            self.assertEqual(audit["goal"]["status"], "already")
        self.reject(reader, PREVIEW, 9)

    def test_a_pair_or_a_conflict_cannot_turn_into_a_group_estimate(self):
        for question in ("How many bolts should I move between red and blue to make them equal?",
                         "How many bolts should I move so red has at least 3 and blue has at least 4?"):
            with self.subTest(question=question):
                reader = Memory()
                reader.apply(SETUP, 1)
                _, audit = self.read(reader, question, 3)
                self.assertNotIn("options", audit["goal"])
                self.reject(reader, COST, 5)
                self.reject(reader, PREVIEW, 7)

    def test_estimates_expire_after_a_read_record_change_or_topic_switch(self):
        for text in (RECORDS, "The blue box now has 6 bolts.", "Forget the blue box.", "Cancel.",
                     "New topic.", "Write a story."):
            with self.subTest(text=text):
                reader = self.offer()
                self.read(reader, COST, 5)
                reader.apply(text, 7)
                self.reject(reader, PRICE_CHANGE, 9)
                self.reject(reader, TIME, 11)
                self.reject(reader, PREVIEW, 13)
                self.assertIsNone(reader.scenario)

    def test_a_late_price_change_cannot_rewrite_a_preview(self):
        reader = self.offer()
        _, priced = self.read(reader, COST, 5)
        _, preview = self.read(reader, PREVIEW, 7)
        self.assertEqual(preview["hypothetical"]["changes"], priced["goal"]["changes"])
        self.reject(reader, PRICE_CHANGE, 9)
        _, result = self.read(reader, "How many are in each?", 11)
        self.assertEqual(result["hypothetical"]["steps"], preview["hypothetical"]["steps"])
        _, actual = self.read(reader, RECORDS, 13)
        self.assertEqual(actual["facts"], priced["facts"])

    def test_combined_setup_can_only_offer_original_counts_for_saving(self):
        reader = Memory()
        _, audit = reader.apply(SETUP + " " + QUESTION[:-1] + " at $1 per transfer and $2 per item?", 1)
        self.assertEqual(audit["goal"]["estimate"]["best"], "items")
        self.assertEqual({c["label"]: c["value"] for c in audit["save_candidates"]}, {
            "bolts in the red box": "0", "bolts in the blue box": "5",
            "bolts in the green box": "2", "bolts in the gold box": "1"})

    def test_unrelated_rates_belong_to_general_chat(self):
        for text in ("Which plan is cheaper?", "What if each item costs $2?", "Is this a good hourly rate?",
                     "Which plan is faster for home internet?", "How much does my gym membership cost per month?"):
            with self.subTest(text=text):
                reader = Memory(decode(SAVED))
                reader.apply("I am comparing subscriptions.", 1)
                self.assertIsNone(self.read(reader, text, 3))

    def test_a_trip_or_transfer_alone_is_not_a_rate_request(self):
        for text in ("What if I take a trip to Boston?", "What if I make a transfer between banks?",
                     "What if I make a move?", "One trip to the store should be enough.",
                     "Each transfer was approved by the registrar.", "Each item has a label.",
                     "Which option costs less if I take a trip to Maine?", "Which is faster at 100 mph?",
                     "Which plan is cheaper at the dentist?"):
            for active in (False, True):
                with self.subTest(text=text, active=active):
                    reader = self.offer() if active else Memory()
                    self.assertIsNone(self.read(reader, text, 5))
                    self.assertIsNone(reader.plan)

    def test_assistant_cannot_invent_rates_or_override_the_user(self):
        reader = Memory()
        _, audit = reader.replay(turns(SETUP, "OK", QUESTION, COST, PRICE_CHANGE))
        self.assertEqual(audit["goal"]["status"], "blocked")
        _, audit = Memory().replay(turns(SETUP, TIME, QUESTION, "OK", COST, PRICE_CHANGE, PREVIEW))
        self.assertEqual(len(audit["hypothetical"]["steps"]), 3)

    def test_saved_counts_and_estimates_are_recomputed_without_replaying_private_echoes(self):
        transcript = turns(NAMED, "Blue ends at 8114.", COST, "Blue ends at 8115.", PRICE_CHANGE,
                           "Blue returns to 8114.", "Write a note on inventory.")
        for profile in ([*SAVED, *DECOYS], [*SAVED[:2], SAVED[3], *DECOYS], []):
            with self.subTest(saved=len(profile)):
                saved = decode(profile)
                reader = Memory(saved)
                answer, audit = reader.replay(transcript[:5])
                self.assertNotRegex(answer + json.dumps(audit), UNRELATED)
                if len(profile) == len(SAVED) + len(DECOYS):
                    self.assertEqual(audit["goal"]["estimate"]["totals"], [1600, 1700])
                else:
                    self.assertEqual(audit["goal"]["status"], "blocked")
                    self.assertNotRegex(answer + json.dumps(audit), PRIVATE)
                writer = PromptRecorder()
                reply = StandaloneREI(lambda: writer).answer(transcript, mode="adaptive", saved_facts=saved)
                self.assertTrue(writer.prompts)
                self.assertNotRegex(json.dumps([writer.prompts, reply["audit"]]), PRIVATE)

    def test_item_only_followup_does_not_expose_a_plan_after_saved_facts_are_deleted(self):
        self.assertNotRegex("a" * 30 + "6809" + "b" * 30, PRIVATE)
        self.assertRegex('{"value": "6809"}', PRIVATE)
        transcript = turns(NAMED, "Blue ends at 8114.", TIME, "Blue still has 8114.",
                           TIME_CHANGE, "Blue ends at 8115.", PREVIEW, "The total was 8120.",
                           "Write a short note about inventory.")
        for profile in ([], [*SAVED[:2], SAVED[3]]):
            with self.subTest(saved=len(profile)):
                writer = PromptRecorder()
                reply = StandaloneREI(lambda: writer).answer(
                    transcript, mode="adaptive", saved_facts=decode(profile))
                self.assertTrue(writer.prompts)
                self.assertEqual(json.loads(writer.prompts[-1])["conversation"], transcript[-1:])
                self.assertEqual(reply["audit"]["conversation_memory"]["facts"], [])
                self.assertNotRegex(json.dumps([writer.prompts, reply["audit"]]), PRIVATE)
