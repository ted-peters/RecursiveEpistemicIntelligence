"""A space constraint is neither a count nor permission to change a record."""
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
from test_memory_preferences_safety import DECOYS, ITEMS, PREVIEW, PRIVATE, RECORDS
from test_memory_route_rates_safety import BOTH, CLEAR_ALL, DEFAULTS
from test_memory_routes_safety import CLOSE, MOVE, NAMED, OPEN, RETURN, SAVED, SETUP, SPLIT


GREEN = "Set storage limit for the green box to 2 items."
ZERO = "What if green can only hold zero?"
FREE = "Clear storage limit for the green box."
RESET = "Clear all storage limits."
LIMIT = dict(place="green box", limit=2)


class StorageSafetyTests(unittest.TestCase):
    def offer(self, *additional, setup=SETUP, question=MOVE):
        self.memory = Memory()
        self.memory.apply(setup, 1)
        self.turn = 1
        self.initial = deepcopy(self.memory.facts)
        self.goal(question)
        for text in additional:
            self.goal(text)

    def read(self, text):
        self.turn += 2
        result = self.memory.apply(text, self.turn)
        self.assertEqual(self.initial, self.memory.facts, text)
        if result:
            for field in ("learned", "save_candidate", "save_candidates"):
                self.assertFalse(result[1].get(field), text)
        return result

    def goal(self, text):
        answer, audit = self.read(text)
        goal = audit["goal"]
        self.assertEqual(goal["goal_turn"], self.turn, answer)
        if goal["status"] in ("unreachable", "conflict", "blocked"):
            for field in ("changes", "transfers", "preference", "amount", "leg_totals"):
                self.assertNotIn(field, goal, text)
        return goal

    def test_temporary_storage_and_replayed_projection(self):
        self.offer(CLOSE)
        answer, report = self.read(GREEN)
        self.assertIn("green box 2 bolts (starts at 0, peaks at 2)", answer)
        goal = report["goal"]
        self.assertEqual((goal["request_turn"], goal["amount"]), (3, 12))
        self.assertEqual(goal["storage_limits"], [LIMIT])
        self.assertEqual(goal["leg_totals"], [dict(cost=None, time=None)] * 6)
        steps = self.read(PREVIEW)[1]["hypothetical"]["steps"]
        self.assertEqual([s["changes"][2]["after"] for s in steps], [2, 0] * 3)
        self.assertEqual([s["storage_limits"] for s in steps], [[LIMIT]] * 6)
        self.assertEqual(self.read("Undo the last step.")[1]["hypothetical"]["steps"], steps[:-1])
        self.assertIn("red box has 6 bolts", self.read(RECORDS)[0])

    def test_ordinary_wording_and_explicit_units(self):
        for text in ("What if green can only hold two?", "Green can store up to 2 bolts at once.",
                     "The green box has room for two bolts.", "The green box has a storage limit of 2 items.",
                     "Limit green to 2.", "Set the storage capacity of green to 2 units.",
                     "The storage limit for green is two.", "Change the storage limit on green to two bolts.",
                     "The green box can hold no more than 2 bolts at any one time."):
            with self.subTest(text=text):
                self.offer(CLOSE)
                self.assertEqual(self.goal(text)["storage_limits"], [LIMIT])
                self.assertEqual(self.goal("Green can hold 1 bolt.")["storage_limits"], [dict(LIMIT, limit=1)])

    def test_combined_input_only_offers_recorded_counts_for_saving(self):
        suffix = " if green can hold at most 2 bolts at once with a capacity of 3 items per trip?"
        reader = Memory()
        _, audit = reader.apply(SETUP + " " + MOVE[:-1] + suffix, 1)
        self.assertEqual(audit["save_candidates"], SAVED)
        goal = audit["goal"]
        self.assertEqual((goal["capacity"], goal["storage_limits"]), (3, [LIMIT]))
        self.assertEqual(len(reader.apply(CLOSE, 3)[1]["goal"]["transfers"]), 6)

    def test_already_full_relay_sends_its_own_stock_before_receiving(self):
        self.offer(CLOSE, setup=SETUP.replace("6", "4").replace("green box has 0", "green box has 2"),
                   question=MOVE.replace("6", "4").replace("green has exactly 0", "green has exactly 2"))
        goal = self.goal(GREEN)
        self.assertEqual([m["source"] for m in goal["transfers"]], ["green box", "red box"] * 2)
        self.assertEqual([m["amount"] for m in goal["transfers"]], [2] * 4)

    def test_limit_zero_is_reversible_and_cannot_be_previewed_while_blocked(self):
        self.offer(CLOSE, GREEN)
        goal = self.goal(ZERO)
        self.assertEqual((goal["status"], goal["reason"]), ("unreachable", "storage_limit"))
        self.assertEqual(goal["storage_limits"], [dict(LIMIT, limit=0)])
        self.assertNotIn("options", goal)
        self.assertEqual(len(self.goal(OPEN)["transfers"]), 1)
        self.assertEqual(self.goal(CLOSE)["reason"], "storage_limit")
        self.assertEqual(len(self.goal(FREE)["transfers"]), 2)
        self.goal(ZERO)
        self.assertEqual(self.goal(PREVIEW)["status"], "blocked")
        self.assertIsNone(self.memory.scenario)

    def test_multiple_limits_replace_individually_and_clear_in_any_order(self):
        self.offer(CLOSE, GREEN, "The red box can hold at most 6 bolts.")
        goal = self.goal("The blue box can hold 5 bolts.")
        self.assertEqual(goal["reason"], "storage_limit")
        goal = self.goal("Blue can hold up to 6 bolts.")
        self.assertEqual([e["limit"] for e in goal["storage_limits"]], [6, 6, 2])
        self.assertEqual(len(self.goal("Clear storage limit for red.")["storage_limits"]), 2)
        self.assertEqual(len(self.goal(FREE)["transfers"]), 2)
        self.assertNotIn("storage_limits", self.goal(RESET))

    def test_storage_and_rate_changes_reprice_detour_without_losing_limits(self):
        self.offer(GREEN, BOTH)
        goal = self.goal(DEFAULTS)
        self.assertEqual(goal["limits"]["cost"]["totals"], [800, 600])
        self.assertEqual(goal["limits"]["time"]["totals"], [60, 720])
        self.assertEqual(goal["preference"], "route_2")
        goal = self.goal("Check a budget of $6 and a deadline of 5 minutes.")
        self.assertEqual(goal["status"], "conflict")
        self.assertEqual(goal["limits"]["adjustments"], [
            dict(preference="route_1", budget=200, deadline=0),
            dict(preference="route_2", budget=0, deadline=420)])
        self.assertEqual(self.goal("Use the limits for route 2.")["limits"]["time"]["limit"], 720)
        cleared = self.goal(CLEAR_ALL)
        self.assertEqual(cleared["storage_limits"], [LIMIT])
        self.assertNotIn("route_rates", cleared)
        self.assertEqual(cleared["limits"]["cost"]["totals"], [100])
        self.assertEqual(self.goal(RESET)["limits"]["cost"]["limit"], 600)

    def test_preference_survives_replanning_and_numbered_choice_expires(self):
        self.offer(GREEN, BOTH, DEFAULTS)
        self.assertEqual(self.goal(ITEMS)["preference"], "route_1")
        self.assertEqual(self.goal("Choose route 2.")["amount"], 12)
        revised = self.goal("Green can only hold 1 bolt.")
        self.assertEqual(revised["limits"]["objective"], "transfers")
        self.assertEqual(revised["amount"], 6)
        self.assertEqual(self.goal("Choose route 2.")["status"], "blocked")
        self.assertEqual(self.goal(PREVIEW)["status"], "blocked")

    def test_a_new_scenario_plan_cannot_rewrite_preceding_caps(self):
        self.offer(CLOSE, GREEN)
        first = self.read(PREVIEW)[1]["hypothetical"]["steps"]
        self.assertNotIn("storage_limits", self.goal(RETURN))
        self.goal("The red box can hold up to 6 bolts.")
        combined = self.read(PREVIEW)[1]["hypothetical"]["steps"]
        self.assertEqual(combined[:-1], first)
        self.assertEqual(combined[-1]["storage_limits"], [dict(place="red box", limit=6)])

    def test_guard_programmatic_limits_before_inspecting_or_changing_containers(self):
        self.offer()
        for invalid in (((0, -1),), ((1, 1000000),), ((1, True),), ((2, 1.0),), ((-1, 1),), ((3, 1),),
                        ((True, 1),), ((2, 1), (2, 3)), ((2, 3), (1, 1)), ((0,),), (1,), None):
            goal = replace(self.memory.plan.goal, storage_limits=invalid)
            self.assertIsInstance(goal.solve([6, 0, 0]), Blocked)

    def test_projection_rechecks_start_and_end_of_each_trip(self):
        self.offer()
        keys = self.memory.plan.goal.keys
        for index, cap in ((0, 5), (1, 1)):
            step = Step("transfer", 2, 0, 5, 1, storage_limits=((index, cap),))
            self.assertIsInstance(Scenario(keys, (step,)).project([6, 0, 0]), Blocked)

    def test_unknown_or_ambiguous_name_cannot_target_another_container(self):
        self.offer(setup=SETUP.replace("red box", "green bin"),
                   question=NAMED.replace("red box", "green bin"))
        self.assertEqual(self.goal(GREEN)["storage_limits"], [LIMIT])
        self.assertEqual(self.goal("Set storage limit for green to 1 item.")["status"], "blocked")
        self.offer()
        self.assertEqual(self.goal("Set storage limit for pink to 3 items.")["status"], "blocked")

    def test_invalid_quoted_mixed_and_negated_edits_cannot_apply_or_preserve_a_plan(self):
        for text in (f"“{GREEN}”", "Do not " + FREE, "Don't " + RESET,
                     *(GREEN.replace("2 items", x) for x in ("1.2 bolts", "2 nuts", "-1", "1000000",
                                                          "two or three", "2 items per trip")),
                     GREEN[:-1] + " and save it.", GREEN + " " + PREVIEW, FREE[:-1] + " and clear all rates.",
                     "The green box can hold up to 2 bolts and the blue box can hold 6 bolts.",
                     MOVE[:-1] + " if green can hold 2 bolts and blue can hold 6 bolts?"):
            with self.subTest(text=text):
                self.offer(CLOSE, GREEN)
                result = self.read(text)
                if result:
                    self.assertIn(result[1].get("goal", {}).get("status"), (None, "blocked"))
                self.assertIsNone(self.memory.plan)
                self.assertEqual(self.goal(PREVIEW)["status"], "blocked")

    def test_unrelated_requests_do_not_become_storage_instructions(self):
        for text in ("Limit spending to 2 dollars.", "What if Bob can take the bus?",
                     "How much storage does my phone have?", "Can I hold two tickets?"):
            self.offer(GREEN)
            self.assertIsNone(self.read(text))
            self.assertIsNone(self.memory.plan)

    def test_expiry_and_restricted_scope(self):
        for text in (PREVIEW, RECORDS, "Cancel.", "New topic.", "Tell me a joke.",
                     "How many bolts should I move between red and blue to make them equal?"):
            self.offer(GREEN)
            self.memory.apply(text, 7)
            self.initial = deepcopy(self.memory.facts)
            self.turn = 7
            self.assertEqual(self.goal(GREEN)["status"], "blocked")
            self.assertEqual(self.goal(PREVIEW)["status"], "blocked")

    def test_a_fact_still_corrects_the_record_and_expires_storage(self):
        self.offer(GREEN)
        result = self.memory.apply("Correction: the green box holds 2 bolts.", 7)
        self.assertEqual(result[1]["operation"], "correct")
        self.assertEqual(result[1]["facts"][0]["entries"][-1]["value"], "2")
        self.assertIsNone(self.memory.plan)
        self.assertEqual(self.memory.apply(PREVIEW, 9)[1]["goal"]["status"], "blocked")

    def test_assistant_text_cannot_set_or_clear_a_limit(self):
        _, plain = Memory().replay(turns(SETUP, "OK", MOVE, "OK", CLOSE, GREEN, PREVIEW))
        self.assertEqual(len(plain["hypothetical"]["steps"]), 2)
        _, limited = Memory().replay(turns(SETUP, "OK", MOVE, "OK", CLOSE, "OK", GREEN, FREE, PREVIEW))
        self.assertEqual([s["storage_limits"] for s in limited["hypothetical"]["steps"]], [[LIMIT]] * 6)

    def test_saved_count_replay_fails_closed_after_change_or_deletion(self):
        history = turns(SPLIT, "Red had 8117.", GREEN, "Green peaked at 8115.", PREVIEW)
        for saved in ([], SAVED[:2], [dict(SAVED[0], value="9"), *SAVED[1:]]):
            answer, audit = Memory(decode([*saved, *DECOYS])).replay(history)
            self.assertEqual(audit["goal"]["status"], "blocked")
            self.assertNotIn("hypothetical", audit)
            self.assertNotRegex(answer + json.dumps(audit), PRIVATE)

    def test_saved_counts_and_derived_peaks_stay_out_of_later_model_context(self):
        history = turns(NAMED, "Red had 8117.", CLOSE, "Blue had 8114.", GREEN, "Green peaked at 8115.",
                        PREVIEW, "Total 8120.", "Write a brief inventory note.")
        for profile in ([], SAVED[:2], [*SAVED, *DECOYS]):
            writer = PromptRecorder()
            answer = StandaloneREI(lambda: writer).answer(history, mode="adaptive", saved_facts=decode(profile))
            self.assertTrue(writer.prompts)
            self.assertEqual(json.loads(writer.prompts[-1])["conversation"], history[-1:])
            self.assertNotRegex(json.dumps([writer.prompts, answer]), PRIVATE)
