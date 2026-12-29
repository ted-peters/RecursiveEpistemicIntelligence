"""A minimum applies during a delivery without changing its recorded inputs."""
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
from test_memory_preferences_safety import DECOYS, PREVIEW, PRIVATE, RECORDS
from test_memory_route_rates_safety import BOTH, DEFAULTS
from test_memory_routes_safety import CLOSE, MOVE, NAMED, OPEN, SAVED, SETUP
from test_memory_storage_safety import GREEN, FREE, LIMIT, RESET


START = SETUP.replace("6", "4").replace("green box has 0", "green box has 2")
GOAL = MOVE.replace("6", "4").replace("green has exactly 0", "green has exactly 2")
QUESTION = NAMED.replace("6", "4").replace("green box has exactly 0", "green box has exactly 2")
PROFILE = [dict(f, value=v) for f, v in zip(SAVED, ("4", "0", "2"))]
ONE = "Set reserve for the green box to 1 item."
TWO = "What if green must always keep 2 bolts?"
CLEAR = "Clear reserve for the green box."
ALL = "Clear all reserves."
RULE = dict(place="green box", minimum=1)


class ReserveSafetyTests(unittest.TestCase):
    def offer(self, *edits, setup=START, goal=GOAL):
        self.memory = Memory()
        self.memory.apply(setup, 1)
        self.facts = deepcopy(self.memory.facts)
        self.turn = 1
        result = self.goal(goal)
        for text in edits:
            result = self.goal(text)
        return result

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

    def test_full_relay_needs_smaller_loads_and_keeps_its_reserve(self):
        self.assertEqual(len(self.offer(CLOSE, GREEN)["transfers"]), 4)
        answer, audit = self.read(ONE)
        self.assertIn("green box 1 bolt (starts at 2, lowest 1)", answer)
        goal = audit["goal"]
        self.assertEqual((goal["request_turn"], goal["amount"]), (3, 8))
        self.assertEqual([t["source"] for t in goal["transfers"]], ["green box", "red box"] * 4)
        steps = self.read(PREVIEW)[1]["hypothetical"]["steps"]
        self.assertEqual([s["changes"][2]["after"] for s in steps], [1, 2] * 4)
        for step in steps:
            self.assertEqual(step["reserves"], [RULE])
            self.assertEqual(step["storage_limits"], [LIMIT])
        self.assertEqual(self.read("Undo the last step.")[1]["hypothetical"]["steps"], steps[:-1])
        self.assertIn("red box has 4 bolts", self.read(RECORDS)[0])

    def test_full_reserve_locks_relay_until_new_route_or_more_space(self):
        blocked = self.offer(CLOSE, GREEN, TWO)
        self.assertEqual((blocked["status"], blocked["reason"]), ("unreachable", "reserve_limit"))
        self.assertNotIn("options", blocked)
        direct = self.goal(OPEN)
        self.assertEqual(direct["reserves"], [dict(RULE, minimum=2)])
        self.assertEqual(len(direct["transfers"]), 1)
        self.assertEqual(self.goal(CLOSE)["reason"], "reserve_limit")
        trips = self.goal("Green can hold up to 3 bolts.")["transfers"]
        self.assertEqual([t["source"] for t in trips], ["red box", "green box"] * 4)
        self.goal(GREEN)
        self.assertEqual(self.goal(PREVIEW)["status"], "blocked")
        self.assertIsNone(self.memory.scenario)

    def test_reasons_distinguish_start_finish_and_incompatible_bounds(self):
        for edits, wording in (((ONE.replace("green", "blue"),), "starts with 0"),
                               ((ONE.replace("green", "red"),), "finish with at most 0"),
                               ((GREEN, ONE.replace("1 item", "3 items")), "can hold only 2")):
            self.offer(*edits[:-1])
            answer, report = self.read(edits[-1])
            self.assertIn(wording, answer)
            self.assertEqual(report["goal"]["reason"], "reserve_limit")

    def test_final_minimum_is_not_a_permanent_reserve(self):
        goal = self.offer(CLOSE, GREEN, goal=GOAL.replace("green has exactly", "green has at least"))
        self.assertNotIn("reserves", goal)
        self.assertEqual(goal["transfers"][0]["amount"], 2)
        self.assertEqual(self.goal(TWO)["reason"], "reserve_limit")
        self.assertEqual(self.goal(CLEAR)["transfers"], goal["transfers"])

    def test_ordinary_wording_and_aliases(self):
        for text in ("Keep at least one bolt in the green box at all times.", "Reserve one bolt in green.",
                     "Green must never drop below one bolt.", "Green must always retain at least 1 bolt.",
                     "The reserve in green is one.", "Change the minimum reserve for green to 1 unit.",
                     "What if we keep 1 bolt in reserve in the green box?", "Always keep 1 bolt in green."):
            with self.subTest(text=text):
                self.assertEqual(self.offer(CLOSE, GREEN, text)["reserves"], [RULE])

    def test_inline_bounds_and_load_leave_only_actual_counts_for_saving(self):
        for suffix in (" if green can hold at most 2 bolts at once with a capacity of 3 items per trip"
                       " while keeping at least 1 bolt in the green box at all times?",
                       " if green must always keep one bolt if green can hold 2 bolts with a capacity of 3 per trip?",
                       " with a reserve of 1 bolt in green if green can hold 2 bolts with a capacity of 3 per trip?"):
            reader = Memory()
            _, report = reader.apply(START + " " + GOAL[:-1] + suffix, 1)
            self.assertEqual(report["save_candidates"], PROFILE)
            goal = report["goal"]
            self.assertEqual((goal["capacity"], goal["storage_limits"], goal["reserves"]), (3, [LIMIT], [RULE]))
            self.assertEqual(len(reader.apply(CLOSE, 3)[1]["goal"]["transfers"]), 8)

    def test_rules_replace_and_clear_independently_including_zero(self):
        self.offer(CLOSE, GREEN, ONE, "Set reserve for red to 0.")
        all_rules = self.goal("Set reserve for blue to 0.")
        self.assertEqual([r["minimum"] for r in all_rules["reserves"]], [0, 0, 1])
        self.assertEqual(len(self.goal("Set reserve for green to zero.")["transfers"]), 4)
        self.assertEqual(len(self.goal(CLEAR)["reserves"]), 2)
        self.assertEqual(self.goal(ALL)["storage_limits"], [LIMIT])
        self.goal(ONE)
        self.assertEqual(self.goal(FREE)["reserves"], [RULE])
        self.goal(GREEN)
        self.assertEqual(self.goal(RESET)["reserves"], [RULE])
        self.assertNotIn("reserves", self.goal(CLEAR))

    def test_limit_adjustments_use_only_feasible_shipments(self):
        offer = self.offer(GREEN, BOTH.replace("$8", "$10"), DEFAULTS, ONE)
        self.assertEqual(offer["limits"]["cost"]["totals"], [1000, 800])
        self.assertEqual(offer["limits"]["time"]["totals"], [60, 960])
        conflict = self.goal("Check a budget of $8 and a deadline of 5 minutes.")
        self.assertEqual(conflict["status"], "conflict")
        self.assertEqual(conflict["limits"]["adjustments"], [
            dict(preference="route_1", budget=200, deadline=0),
            dict(preference="route_2", budget=0, deadline=660)])
        chosen = self.goal("Use the limits for route 2.")
        self.assertEqual(chosen["reserves"], [RULE])
        self.assertEqual(chosen["limits"]["time"]["limit"], 960)
        self.assertEqual(self.goal(TWO)["status"], "conflict")
        self.assertEqual(self.goal("Choose route 2.")["status"], "blocked")

    def test_a_new_scenario_cannot_retroactively_change_prior_minima(self):
        self.offer(CLOSE, GREEN, ONE)
        steps = self.read(PREVIEW)[1]["hypothetical"]["steps"]
        back = GOAL.replace("red has exactly 0", "red has exactly 4").replace("blue has exactly 4", "blue has exactly 0")
        self.assertNotIn("reserves", self.goal(back))
        self.goal(TWO)
        combined = self.read(PREVIEW)[1]["hypothetical"]["steps"]
        self.assertEqual(combined[:-1], steps)
        self.assertEqual(combined[-1]["reserves"], [dict(RULE, minimum=2)])

    def test_programmatic_reserves_require_unique_sorted_container_indices_and_whole_counts(self):
        self.offer()
        for bad in (((0, -1),), ((1, 1000000),), ((1, True),), ((2, 1.0),), ((-1, 1),), ((3, 1),),
                    ((True, 1),), ((2, 1), (2, 3)), ((2, 3), (1, 1)), ((0,),), (1,), None):
            goal = replace(self.memory.plan.goal, reserves=bad)
            self.assertIsInstance(goal.solve([4, 0, 2]), Blocked)

    def test_projection_rechecks_source_and_destination_before_and_after_each_trip(self):
        self.offer()
        keys = self.memory.plan.goal.keys
        for index, minimum in ((0, 3), (1, 1), (2, 3)):
            step = Step("transfer", 2, 0, 5, 1, reserves=((index, minimum),))
            self.assertIsInstance(Scenario(keys, (step,)).project([4, 0, 2]), Blocked)

    def test_wrong_ambiguous_or_unknown_place_cannot_target_another_container(self):
        self.offer(setup=START.replace("red box", "green bin"), goal=QUESTION.replace("red box", "green bin"))
        self.assertEqual(self.goal(ONE)["reserves"], [RULE])
        self.assertEqual(self.goal("Set reserve for green to 1 item.")["status"], "blocked")
        self.offer()
        self.assertEqual(self.goal("Set reserve for pink to 1 item.")["status"], "blocked")

    def test_malformed_quoted_negated_or_double_edits_expire_offer(self):
        for text in (f"“{ONE}”", "Do not " + CLEAR, "Don't " + ALL,
                     *(ONE.replace("1 item", x) for x in ("-1", "1000000", "two or three", "1.5 bolts",
                                                          "2 nuts", "two per trip")),
                     ONE[:-1] + " and save it.", ONE + " " + PREVIEW, CLEAR[:-1] + " and clear all rates.",
                     "Keep 1 bolt in green and keep 1 bolt in red.",
                     GOAL[:-1] + " if green must always keep one bolt if red must always keep 1 bolt?"):
            with self.subTest(text=text):
                self.offer(CLOSE, GREEN, ONE)
                result = self.read(text)
                if result:
                    self.assertIn(result[1].get("goal", {}).get("status"), (None, "blocked"))
                self.assertIsNone(self.memory.plan)
                self.assertEqual(self.goal(PREVIEW)["status"], "blocked")

    def test_unrelated_questions_are_not_reserve_commands(self):
        for text in ("Reserve a table in Boston.", "Reserve two seats in Boston.", "Keep calm in Boston.",
                     "The bank must always have two tellers.", "What is a reserve currency?"):
            self.offer(GREEN)
            self.assertIsNone(self.read(text))
            self.assertIsNone(self.memory.plan)

    def test_expiry_and_fact_correction(self):
        for text in (PREVIEW, RECORDS, "Cancel.", "Tell me a joke.", "Correction: the green box holds 3 bolts."):
            self.offer(ONE)
            result = self.memory.apply(text, 7)
            if text.startswith("Correction"):
                self.assertEqual(result[1]["operation"], "correct")
            self.facts = deepcopy(self.memory.facts)
            self.turn = 7
            self.assertEqual(self.goal(ONE)["status"], "blocked")
            self.assertEqual(self.goal(PREVIEW)["status"], "blocked")

    def test_only_user_commands_constrain_the_plan(self):
        history = turns(START, "OK", GOAL, "OK", CLOSE, "OK", GREEN, ONE, PREVIEW)
        self.assertEqual(len(Memory().replay(history)[1]["hypothetical"]["steps"]), 4)
        history = turns(*[m["content"] for m in history[:-2]], "OK", ONE, CLEAR, PREVIEW)
        self.assertEqual(len(Memory().replay(history)[1]["hypothetical"]["steps"]), 8)

    def test_saved_counts_are_rechecked_after_deletion_or_change(self):
        history = turns(QUESTION, "Red had 8117.", CLOSE, "OK", GREEN, "OK", ONE, "Green had 8115.", PREVIEW)
        self.assertEqual(len(Memory(decode(PROFILE)).replay(history)[1]["hypothetical"]["steps"]), 8)
        for saved in ([], PROFILE[:2], [dict(PROFILE[0], value="9"), *PROFILE[1:]]):
            answer, audit = Memory(decode([*saved, *DECOYS])).replay(history)
            self.assertEqual(audit["goal"]["status"], "blocked")
            self.assertNotIn("hypothetical", audit)
            self.assertNotRegex(answer + json.dumps(audit), PRIVATE)

    def test_recorded_and_derived_counts_stay_out_of_later_model_context(self):
        history = turns(QUESTION, "Red had 8117.", CLOSE, "OK", GREEN, "Blue had 8114.", ONE, "Green kept 8115.",
                        PREVIEW, "Total 8120.", "Write a brief inventory note.")
        for profile in ([], PROFILE[:2], [*PROFILE, *DECOYS]):
            writer = PromptRecorder()
            answer = StandaloneREI(lambda: writer).answer(history, mode="adaptive", saved_facts=decode(profile))
            self.assertTrue(writer.prompts)
            self.assertEqual(json.loads(writer.prompts[-1])["conversation"], history[-1:])
            self.assertNotRegex(json.dumps([writer.prompts, answer]), PRIVATE)
