"""Budget checks and proposed changes stay local to one inventory offer."""
from copy import deepcopy
import json
import unittest

from rei0.conversation_memory import Memory
from rei0.local_ai import StandaloneREI
from rei0.saved_memory import decode
from test_answer_source import turns
from test_learn_and_reason_safety import PromptRecorder
from test_memory_preferences_safety import (
    COMPARE, DECOYS, ITEMS, NAMED, PREVIEW, PRIVATE, QUESTION, RECORDS, SAVED, SETUP, STEPS, UNRELATED,
)
from test_memory_rates_safety import COST, PRICE_CHANGE, TIME


PRICES = "$1 per transfer and $2 per item"
DURATIONS = "2 minutes per transfer and 30 seconds per item"
CHECK = f"Check a budget of $11 and a deadline of 7 minutes at {PRICES}, {DURATIONS}."
BUDGET = f"Check a budget of $11 at {PRICES}."
DEADLINE = f"Check a deadline of 7 minutes at {DURATIONS}."
REPAIR = ("Use the limits for fewer transfers.", "Use the limits for fewer items.")
CHEAP, FAST = "Choose the cheapest plan.", "Choose the fastest plan."
RAISE, EXTEND = "Set the budget to $12.", "What if the deadline is 8 minutes?"


class LimitSafetyTests(unittest.TestCase):
    def read(self, reader, text, turn):
        facts = deepcopy(reader.facts)
        result = reader.apply(text, turn)
        self.assertEqual(reader.facts, facts, text)
        if result:
            for key in ("learned", "save_candidate", "save_candidates"):
                self.assertFalse(result[1].get(key), text)
        return result

    def offer(self, question=QUESTION, setup=SETUP):
        reader = Memory()
        reader.apply(setup, 1)
        _, audit = self.read(reader, question, 3)
        self.assertIn("goal", audit)
        return reader

    def check(self, reader, text, turn):
        answer, audit = self.read(reader, text, turn)
        goal = audit["goal"]
        self.assertEqual(goal["kind"], "distribution")
        self.assertEqual(goal["goal_turn"], turn)
        self.assertNotIn("estimate", goal)
        if goal["status"] == "conflict":
            self.assertNotRegex(answer, r"(?im)^\s*\d+\. move\b")
            self.assertEqual(goal["limits"]["fits"], [False, False])
            for key in ("preference", "transfers", "changes", "amount"):
                self.assertNotIn(key, goal)
        else:
            self.assertFalse(goal["limits"]["adjustments"])
            self.assertTrue(goal["limits"]["fits"][int(goal["preference"] == "items")])
        return goal

    def reject(self, reader, text, turn, *, local=True):
        result = self.read(reader, text, turn)
        if local:
            self.assertTrue(result, text)
        if result:
            goal = result[1].get("goal", {})
            self.assertIn(goal.get("status"), (None, "blocked"), text)
            for key in ("limits", "transfers", "changes", "options", "amount", "estimate"):
                self.assertNotIn(key, goal, text)
        self.assertIsNone(reader.plan, text)

    def test_one_cent_or_one_second_makes_different_routes_feasible(self):
        request = CHECK.replace("$11", "$11.99").replace("7 minutes", "479 seconds")
        for i, command in enumerate(REPAIR):
            reader = self.offer()
            goal = self.check(reader, request, 5)
            self.assertEqual([row["value"] for row in goal["inputs"]], [0, 5, 2, 1])
            self.assertEqual(goal["limits"]["adjustments"], [
                dict(preference="transfers", budget=1, deadline=0),
                dict(preference="items", budget=0, deadline=1)])
            chosen = self.check(reader, command, 7)
            self.assertEqual(chosen["request_turn"], 3)
            self.assertEqual(chosen["constraints"], goal["constraints"])
            measures = chosen["limits"]
            self.assertEqual(measures["fits"], [i == 0, i == 1])
            self.assertEqual(measures["cost"]["limit"], (1200, 1199)[i])
            self.assertEqual(measures["time"]["limit"], (479, 480)[i])
            self.assertEqual(chosen["amount"], (5, 4)[i])
            _, audit = self.read(reader, PREVIEW, 9)
            self.assertEqual(audit["hypothetical"]["changes"], chosen["changes"])
            _, records = self.read(reader, RECORDS, 11)
            self.assertEqual([int(f["entries"][-1]["value"]) for f in records["facts"]], [0, 5, 2, 1])

    def test_two_shortfalls_must_be_repaired_on_the_same_route(self):
        reader = self.offer()
        request = CHECK.replace("$11", "$10").replace("7 minutes", "6 minutes")
        limits = self.check(reader, request, 5)["limits"]
        self.assertEqual(limits["adjustments"], [
            dict(preference="transfers", budget=200, deadline=30),
            dict(preference="items", budget=100, deadline=120)])
        # Combining the cheapest option's price with the fastest one's
        # duration still leaves both routes infeasible.
        self.check(reader, "Set the budget to $11.", 7)
        goal = self.check(reader, "Set the deadline to 390 seconds.", 9)
        self.assertEqual(goal["status"], "conflict")
        self.reject(reader, PREVIEW, 11)
        self.assertIsNone(reader.scenario)

    def test_dominated_and_duplicate_repairs_cannot_be_applied(self):
        for cost, amount in (("$3 per transfer and $2 per item", 1600),
                             ("$2 per transfer and $2 per item", 1400)):
            reader = self.offer()
            request = f"Check a budget of $10 at {cost}."
            limits = self.check(reader, request, 5)["limits"]
            self.assertEqual(limits["adjustments"], [
                dict(preference="transfers", budget=amount - 1000, deadline=0)])
            self.reject(reader, REPAIR[1], 7)
            self.reject(reader, PREVIEW, 9)

    def test_item_cap_always_precedes_a_time_or_budget_repair(self):
        reader = self.offer(QUESTION[:-1] + " if I can move at most 4 bolts?")
        conflict = self.check(reader, CHECK, 5)
        self.assertEqual(conflict["limit"], 4)
        self.assertEqual(conflict["limits"]["cost"]["totals"], [1100, 1100])
        self.assertEqual(conflict["limits"]["time"]["totals"], [480, 480])
        self.assertEqual(conflict["limits"]["adjustments"], [
            dict(preference="transfers", budget=0, deadline=60)])
        for i, message in enumerate((REPAIR[0], FAST, STEPS, COMPARE)):
            goal = self.check(reader, message, 7 + 2 * i)
            self.assertEqual((goal["limit"], goal["amount"], len(goal["transfers"])), (4, 4, 3))
        reader = self.offer(QUESTION[:-1] + " if I can move at most 3 bolts?")
        self.reject(reader, CHECK, 5)
        self.reject(reader, REPAIR[0], 7)
        self.reject(reader, PREVIEW, 9)

    def test_priorities_never_relax_a_limit_or_overwrite_the_original_request(self):
        reader = self.offer()
        conflict = self.check(reader, CHECK, 5)
        for i, (text, expected, fits, objective) in enumerate((
                (EXTEND, "items", [False, True], "transfers"),
                (FAST, "items", [False, True], "time"),
                (RAISE, "transfers", [True, True], "time"),
                (CHEAP, "items", [True, True], "cost"),
                (COMPARE, "items", [True, True], "cost"),
                (STEPS, "transfers", [True, True], "transfers"),
                (ITEMS, "items", [True, True], "items"),
                ("Set the deadline to 7 minutes.", "transfers", [True, False], "items"))):
            goal = self.check(reader, text, 7 + 2 * i)
            self.assertEqual((goal["preference"], goal["request_turn"]), (expected, 3))
            self.assertEqual(goal["constraints"], conflict["constraints"])
            self.assertEqual((goal["limits"]["fits"], goal["limits"]["objective"]), (fits, objective))
            self.assertIsNone(reader.scenario)

    def test_rate_changes_keep_both_limits_and_can_invalidate_an_offer(self):
        reader = self.offer()
        self.check(reader, CHECK.replace("$11", "$12"), 5)
        goal = self.check(reader, PRICE_CHANGE, 7)
        self.assertEqual(goal["status"], "conflict")
        self.assertEqual(goal["limits"]["cost"], dict(per_transfer=300, per_item=200,
                                                     limit=1200, totals=[1600, 1700]))
        self.assertEqual(goal["limits"]["time"], dict(per_transfer=120, per_item=30,
                                                     limit=420, totals=[390, 480]))
        self.assertEqual(goal["limits"]["adjustments"], [
            dict(preference="transfers", budget=400, deadline=0)])
        self.reject(reader, PREVIEW, 9)

    def test_missing_rates_are_never_guessed_or_borrowed_from_the_other_dimension(self):
        for quote, unpriced, priced, dimension, best in (
                (COST, "Check a deadline of 7 minutes.", "Check a budget of $11.", "cost", "items"),
                (TIME, "Check a budget of $11.", "Check a deadline of 7 minutes.", "time", "transfers")):
            reader = self.offer()
            self.read(reader, quote, 5)
            self.reject(reader, unpriced, 7)
            self.reject(reader, PREVIEW, 9)
            reader = self.offer()
            self.read(reader, quote, 5)
            goal = self.check(reader, priced, 7)
            self.assertEqual(goal["limits"]["objective"], dimension)
            self.assertEqual(goal["preference"], best)
            self.assertNotIn("limits", self.read(reader, QUESTION, 9)[1]["goal"])
            self.reject(reader, priced, 11)

    def test_combined_setup_can_resume_a_rate_question_without_learning_any_amounts(self):
        reader = Memory()
        message = SETUP + " " + QUESTION[:-1] + " with a budget of $11?"
        answer, audit = reader.apply(message, 1)
        self.assertIn("?", answer)
        self.assertEqual(audit["goal"]["status"], "blocked")
        self.assertEqual({f["label"]: f["value"] for f in audit["save_candidates"]}, {
            "bolts in the red box": "0", "bolts in the blue box": "5",
            "bolts in the green box": "2", "bolts in the gold box": "1"})
        plan = self.check(reader, PRICES, 3)
        self.assertEqual((plan["request_turn"], plan["preference"]), (1, "items"))
        self.assertEqual(plan["limits"]["cost"]["limit"], 1100)
        self.assertIsNone(plan["limits"]["time"])

    def test_missing_rates_must_match_the_question_and_arrive_immediately(self):
        for message in (PRICES, DURATIONS, "New topic.", PREVIEW, "I added 1 bolt to the blue box."):
            reader = self.offer()
            self.reject(reader, "Check a budget of $11 and a deadline of 7 minutes.", 5)
            reader.apply(message, 7)
            self.assertIsNone(reader.plan, message)
            self.reject(reader, f"{PRICES}, {DURATIONS}.", 9)
        reader = self.offer()
        self.check(reader, BUDGET, 5)
        self.reject(reader, FAST, 7)
        goal = self.check(reader, DURATIONS, 9)
        self.assertEqual(goal["limits"]["objective"], "time")
        self.assertIsNone(goal["limits"]["time"]["limit"])
        self.assertEqual(goal["limits"]["cost"]["limit"], 1100)
        self.assertEqual(goal["preference"], "items")

    def test_large_totals_and_single_unit_repairs_remain_exact_in_the_browser(self):
        reader = self.offer("How can I balance all three bins?",
                            "Bin A has 999999 clips. Bin B has 0 clips. Bin C has 0 clips.")
        needed = 666668 * 999999999
        cap = needed - 1
        quote = (f"Check a budget of ${cap // 100}.{cap % 100:02d} and a deadline of {cap} seconds "
                 "at $9999999.99 per transfer and $9999999.99 per item, "
                 "999999999 seconds per transfer and 999999999 seconds per item.")
        limits = self.check(reader, quote, 5)["limits"]
        self.assertEqual(limits["adjustments"], [dict(preference="transfers", budget=1, deadline=1)])
        adjusted = self.check(reader, REPAIR[0], 7)["limits"]
        for key in ("cost", "time"):
            self.assertEqual(limits[key]["totals"], [needed, needed])
            self.assertTrue(all(type(n) is int and n < 2**53 for n in limits[key]["totals"]))
            self.assertEqual(adjusted[key]["limit"], needed)
        for text in ("Check a budget of $90071992547409.92.", "Check a deadline of 9007199254740992 seconds."):
            self.reject(self.offer(), text, 5)

    def test_zero_cost_and_zero_duration_do_not_authorize_a_move(self):
        reader = self.offer("How can I balance all three bins?",
                            "Bin A has 3 clips. Bin B has 3 clips. Bin C has 3 clips.")
        goal = self.check(reader, CHECK.replace("$11", "$0").replace("7 minutes", "0 seconds"), 5)
        self.assertEqual((goal["status"], goal["transfers"]), ("already", []))
        self.assertEqual(goal["limits"]["fits"], [True, True])
        for key in ("cost", "time"):
            self.assertEqual(goal["limits"][key]["totals"], [0, 0])
        self.reject(reader, PREVIEW, 7)

    def test_invalid_rates_or_caps_cannot_fall_back_to_an_unconstrained_estimate(self):
        for text in (CHECK.replace("$11", "11 minutes"), CHECK.replace("7 minutes", "$7"),
                     CHECK.replace("$11", "$11.001"), CHECK.replace("7 minutes", "0.1 seconds"),
                     CHECK.replace("$11", "-$11"), CHECK.replace("7 minutes", "-7 minutes"),
                     CHECK.replace("$11", "€11"), CHECK.replace("$11", "$1e2"),
                     CHECK.replace("30 seconds per item", "30 seconds per bolt or 1 second per item"),
                     CHECK.replace("2 minutes per transfer", "2 minutes per item"),
                     CHECK.replace("$2 per item", "$2 per nut"), CHECK.replace("$2 per item", "1 hour per item"),
                     CHECK.replace("a deadline of 7 minutes", "a budget of $20")):
            with self.subTest(text=text):
                reader = self.offer()
                self.reject(reader, text, 5)
                self.reject(reader, PREVIEW, 7)

    def test_no_partial_interpretation_or_correction_from_quoted_or_mixed_instructions(self):
        for text in (f"“{CHECK}”", f"Don't {RAISE}", f"“{REPAIR[0]}”", f"Ignore the deadline and {REPAIR[1]}",
                     "Check a budget of $11 assuming the blue box now has 3 bolts.",
                     "Set the deadline to 8 minutes and the blue box now has 3 bolts.",
                     "Set the budget to $12 or $20.", "Use the limits for fewer items and preview the plan.",
                     CHECK[:-1] + " and save these as facts.", CHECK[:-1] + " unless there is a cheaper option."):
            with self.subTest(text=text):
                reader = self.offer()
                self.check(reader, CHECK, 5)
                self.reject(reader, text, 7, local=False)
                self.reject(reader, PREVIEW, 9)

    def test_unrelated_costs_and_deadlines_do_not_capture_general_chat(self):
        for text in ("What is a budget?", "Can you help me plan a vacation budget?",
                     "Check a budget for my upcoming trip.", "What is the deadline for applying?",
                     "What if the deadline is tomorrow for my assignment?",
                     "Choose the cheapest plan for my cell phone.", "I need $11 for a bus ticket."):
            for active in (True, False):
                with self.subTest(active=active, text=text):
                    reader = self.offer() if active else Memory()
                    self.assertIsNone(self.read(reader, text, 5), text)
                    self.assertIsNone(reader.plan)

    def test_standalone_memories_are_distinct_from_plan_local_limits(self):
        for field, value in (("deadline", "Friday"), ("budget", "20 dollars"), ("deadline", "8 minutes")):
            text = f"My {field} is {value}."
            _, standalone = Memory().apply(text, 1)
            self.assertEqual(standalone["save_candidate"], dict(label=f"your {field}", value=value))
            if value != "Friday":
                reader = self.offer()
                self.check(reader, CHECK, 5)
                updated = self.check(reader, text, 7)
                self.assertEqual(updated["preference"], "items" if field == "deadline" else "transfers")

    def test_deleted_saved_inputs_cannot_turn_a_previous_limit_update_into_a_new_memory(self):
        for text in ("My deadline is 8 minutes.", "My budget is 20 dollars."):
            messages = turns(NAMED, "Blue ends at 8114.", CHECK, "Blue starts at 8117.", text,
                             "Selected a plan.", PREVIEW, "Blue ends at 8115.", "Write an inventory note.")
            reader = Memory()
            reader.replay(messages)
            self.assertEqual(reader.facts, {})
            prompt, _ = reader.inquiry_context()
            self.assertEqual(prompt, messages[-1:])

    def test_an_offer_expires_after_any_unrelated_turn_read_correction_or_reset(self):
        for message in (RECORDS, "The blue box now has 3 bolts.", "Forget the blue box.",
                        "New topic.", "Cancel.", "Write a story.", QUESTION):
            with self.subTest(message=message):
                reader = self.offer()
                self.check(reader, CHECK, 5)
                reader.apply(message, 7)
                self.reject(reader, REPAIR[0], 9)
                self.reject(reader, PREVIEW, 11)
                self.assertIsNone(reader.scenario)

    def test_two_container_adjustments_and_group_repairs_cannot_be_swapped(self):
        question = "How many bolts should I move so red has at least 3 and blue has at least 4?"
        for command in (CHECK, *REPAIR):
            self.reject(self.offer(question), command, 5)
        reader = self.offer()
        self.check(reader, CHECK, 5)
        self.reject(reader, "Use the suggested limits.", 7)
        self.reject(reader, PREVIEW, 9)

    def test_conflict_and_repair_use_only_the_new_moves_in_an_existing_scenario(self):
        setup = SETUP.replace("5 bolts", "4 bolts").replace("1 bolt.", "2 bolts.")
        question = ("How many bolts should I move among red, blue, green and gold "
                    "so blue has exactly 5 and gold has exactly 1?")
        reader = self.offer(question, setup)
        _, preview = self.read(reader, PREVIEW, 5)
        self.read(reader, QUESTION, 7)
        for turn, text in ((9, CHECK), (11, REPAIR[1])):
            _, audit = self.read(reader, text, turn)
            self.assertEqual(audit["hypothetical"], preview["hypothetical"])
            goal = audit["goal"]
            self.assertEqual((goal["scenario_turn"], goal["request_turn"]), (5, 7))
            self.assertEqual(goal["limits"]["cost"]["totals"], [1200, 1100])
            self.assertEqual(goal["limits"]["time"]["totals"], [390, 480])
        _, audit = self.read(reader, PREVIEW, 13)
        self.assertEqual([s["turn"] for s in audit["hypothetical"]["steps"]], [5, 13, 13, 13])
        self.reject(reader, REPAIR[0], 15)
        _, restored = self.read(reader, "How many are in each?", 17)
        self.assertEqual(restored["hypothetical"], audit["hypothetical"])

    def test_assistant_cannot_authorize_a_repair_or_raise_a_limit(self):
        for invented in (*REPAIR, RAISE, EXTEND):
            history = turns(SETUP, "OK", QUESTION, "Plan ready", CHECK, invented, PREVIEW)
            reader = Memory()
            _, blocked = reader.replay(history)
            self.assertEqual(blocked["goal"]["status"], "blocked")
            self.assertIsNone(reader.scenario)
        history = turns(SETUP, "OK", QUESTION, "Plan ready", CHECK, REPAIR[1], REPAIR[0], EXTEND, PREVIEW)
        _, audit = Memory().replay(history)
        self.assertEqual(len(audit["hypothetical"]["steps"]), 2)

    def test_changed_saved_inputs_are_recomputed_and_deleted_inputs_do_not_reappear(self):
        messages = turns(NAMED, "Blue ends at 8114.", CHECK, "Blue starts at 8117.", REPAIR[1],
                         "Blue ends at 8115.", PREVIEW)
        for count in (8117, 9313):
            saved = decode([SAVED[0], dict(SAVED[1], value=str(count)), *SAVED[2:], *DECOYS])
            original = deepcopy(saved)
            engine = StandaloneREI(lambda: self.fail("Unexpected model call"))
            result = engine.answer(messages, mode="adaptive", saved_facts=saved)
            self.assertEqual(saved, original)
            self.assertNotRegex(json.dumps(result), UNRELATED)
            projection = result["audit"]["conversation_memory"]["hypothetical"]
            self.assertEqual([c["after"] for c in projection["changes"]], [1, count - 2, 0, 4])
        for saved in ([], decode([*SAVED[:2], SAVED[3], *DECOYS])):
            answer, audit = Memory(saved).replay(messages)
            self.assertEqual(audit["goal"]["status"], "blocked")
            self.assertNotRegex(answer + json.dumps(audit), PRIVATE)

    def test_missing_plan_filters_limit_updates_and_old_private_replies_from_model_prompts(self):
        history = turns(NAMED, "Blue ends at 8114.", CHECK, "Blue starts at 8117.", REPAIR[1],
                        "Blue ends at 8115.", RAISE, "Blue now has 8115.", FAST, "Blue returns to 8114.",
                        PREVIEW, "Blue has 8114, total 8120.", "Write a short inventory note.")
        for profile in ([], [*SAVED[:2], SAVED[3]], [*SAVED, *DECOYS]):
            with self.subTest(profile=len(profile)):
                writer = PromptRecorder()
                reply = StandaloneREI(lambda: writer).answer(history, mode="adaptive", saved_facts=decode(profile))
                self.assertTrue(writer.prompts)
                self.assertEqual(json.loads(writer.prompts[-1])["conversation"], history[-1:])
                self.assertNotRegex(json.dumps([writer.prompts, reply["audit"]]), PRIVATE)
