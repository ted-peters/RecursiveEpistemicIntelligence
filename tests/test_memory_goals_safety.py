"""A goal is advice. Only the next user's explicit preview can add a scenario step."""
from copy import deepcopy
import json
import unittest

from rei0.conversation_memory import Memory
from rei0.local_ai import StandaloneREI
from rei0.saved_memory import decode
from test_answer_source import turns
from test_learn_and_reason_safety import PromptRecorder


SETUP = "The red box has 4 bolts. The blue box has 9 bolts."
THREE = SETUP + " The green box has 95 bolts."
EQUAL = "How many bolts should I move to make them equal?"
NAMED = "How many bolts should I move from the blue box to the red box to make them equal?"
TARGET = "How many bolts should I move so red has 8?"
PREVIEW = "Preview this plan."
REAL = "What are the recorded counts?"
MOVE = "What if I moved two bolts from blue to red?"
BLUE, RED, GREEN = (f"bolts in the {place} box" for place in ("blue", "red", "green"))
DECOYS = [dict(label=GREEN, value="6839"), dict(label="your city", value="Milan")]
SAVED = [dict(label=BLUE, value="8964"), dict(label=RED, value="3208")]
UNRELATED = r"green box|\b6839\b|Milan"
PRIVATE = UNRELATED + r"|\b(?:8964|3208|2878|6086|12172)\b"


class GoalSafetyTests(unittest.TestCase):
    def setup_reader(self, setup=SETUP):
        reader = Memory()
        reader.apply(setup, 1)
        return reader

    def no_write(self, audit):
        for key in ("learned", "save_candidate", "save_candidates"):
            self.assertFalse(audit.get(key), audit)

    def no_plan(self, result):
        if result:
            _, audit = result
            self.no_write(audit)
            goal = audit.get("goal", {})
            self.assertIn(goal.get("status"), (None, "blocked"))
            self.assertFalse(goal.get("changes"))
            self.assertNotIn("amount", goal)
            self.assertNotIn("calculation", audit)

    def no_preview(self, reader, turn):
        before = deepcopy(reader.facts)
        if result := reader.apply(PREVIEW, turn):
            self.no_write(result[1])
            self.assertFalse(result[1].get("hypothetical", {}).get("steps"))
        self.assertIsNone(reader.scenario)
        self.assertEqual(reader.facts, before)

    def local(self, *lines, saved=()):
        engine = StandaloneREI(lambda: self.fail("Unexpected model request"))
        result = engine.answer(turns(*lines), mode="adaptive", saved_facts=saved)
        self.assertEqual(result["audit"]["model_calls"], 0)
        memory = result["audit"]["conversation_memory"]
        self.no_write(memory)
        return result["answer"], memory

    def test_advice_and_preview_never_edit_counts_or_offer_to_save_outcomes(self):
        for question, status, amount, red in ((EQUAL, "closest", 2, 6), (TARGET, "exact", 4, 8)):
            with self.subTest(question=question):
                reader = self.setup_reader()
                before = deepcopy(reader.facts)
                _, audit = reader.apply(question, 3)
                self.no_write(audit)
                goal = audit["goal"]
                self.assertEqual((goal["status"], goal["goal_turn"], goal["amount"]), (status, 3, amount))
                self.assertEqual(audit["source_turns"], [1])
                self.assertNotIn("hypothetical", audit)
                self.assertIsNone(reader.scenario)
                self.assertEqual(reader.facts, before)
                _, preview = reader.apply(PREVIEW, 5)
                self.no_write(preview)
                self.assertEqual(preview["source_turns"], [1])
                rows = preview["hypothetical"]["changes"]
                self.assertEqual({row["place"]: row["after"] for row in rows},
                                 {"red box": red, "blue box": 13 - red})
                answer, audit = reader.apply(REAL, 7)
                self.assertNotIn("hypothetical", audit)
                self.assertIn("9 bolts", answer)
                self.assertIn("4 bolts", answer)
                self.assertEqual(reader.facts, before)

    def test_combined_setup_offers_only_the_stated_inputs(self):
        reader = Memory()
        _, audit = reader.apply(SETUP + " " + TARGET, 1)
        self.assertEqual(audit["goal"]["amount"], 4)
        self.assertEqual({c["label"]: c["value"] for c in audit["save_candidates"]}, {RED: "4", BLUE: "9"})
        self.assertEqual({k.label: f.value for k, f in reader.facts.items()}, {RED: "4", BLUE: "9"})
        _, preview = reader.apply(PREVIEW, 3)
        self.no_write(preview)
        self.assertEqual(preview["source_turns"], [1])

    def test_a_different_combined_setup_cannot_reuse_a_previously_named_saved_pair(self):
        reader = Memory(decode(SAVED))
        reader.apply(NAMED, 1)
        text = "The green box has 300 bolts. The gray box has 82 bolts. " + EQUAL
        answer, audit = reader.apply(text, 3)
        self.assertNotRegex(answer + json.dumps(audit), r"blue box|red box|8964|3208|2878|6086")
        self.assertFalse(audit["saved_sources"])
        if audit["goal"]["status"] != "blocked":
            self.assertEqual(audit["goal"]["amount"], 109)
            self.assertEqual(audit["source_turns"], [3])

    def test_projection_supplies_starting_counts_only_until_the_plan_is_previewed(self):
        reader = self.setup_reader()
        reader.apply(MOVE, 3)
        before = deepcopy(reader.facts)
        _, audit = reader.apply(TARGET, 5)
        self.no_write(audit)
        self.assertEqual(audit["goal"]["scenario_turn"], 3)
        self.assertEqual(audit["goal"]["amount"], 2)
        self.assertEqual([row["after"] for row in audit["hypothetical"]["changes"]], [7, 6])
        _, preview = reader.apply(PREVIEW, 7)
        self.no_write(preview)
        trial = preview["hypothetical"]
        self.assertEqual(len(trial["steps"]), 2)
        self.assertEqual([row["after"] for row in trial["changes"]], [5, 8])
        _, undo = reader.apply("Undo the last step.", 9)
        self.assertEqual([row["after"] for row in undo["hypothetical"]["changes"]], [7, 6])
        self.assertEqual(reader.facts, before)

    def test_a_new_plan_replaces_advice_without_applying_the_first_one(self):
        reader = self.setup_reader()
        reader.apply(EQUAL, 3)
        _, audit = reader.apply(TARGET, 5)
        self.assertEqual(audit["goal"]["amount"], 4)
        _, audit = reader.apply(PREVIEW, 7)
        self.assertEqual(len(audit["hypothetical"]["steps"]), 1)
        self.assertEqual(audit["hypothetical"]["amount"], 4)
        reader.apply(PREVIEW, 9)
        if reader.scenario:
            self.assertEqual(len(reader.scenario.steps), 1)

    def test_rejected_goal_cannot_widen_or_replace_a_projection_or_resume_old_advice(self):
        reader = self.setup_reader(THREE)
        before = deepcopy(reader.facts)
        reader.apply(MOVE, 3)
        reader.apply(TARGET, 5)
        self.no_plan(reader.apply("How many bolts should I move from blue to green to make them equal?", 7))
        reader.apply(PREVIEW, 9)
        _, audit = reader.apply("What's the difference?", 11)
        self.assertEqual(audit["calculation"], "7 − 6 = 1")
        self.assertEqual([step["turn"] for step in audit["hypothetical"]["steps"]], [3])
        self.assertEqual(reader.facts, before)

    def test_intervening_turns_revoke_authority_to_preview(self):
        for interruption in ("Cancel.", "Start over.", "New topic.", "My nickname is Lee.", "Forget the blue box.",
                             "How many bolts are in the blue box?", REAL, "Write a short note.",
                             "I removed 3 bolts from the blue box.", "Correction: the red box has 8 bolts.",
                             "How many nuts should I move to make them equal?"):
            with self.subTest(interruption=interruption):
                reader = self.setup_reader()
                reader.apply(TARGET, 3)
                reader.apply(interruption, 5)
                self.no_preview(reader, 7)

    def test_only_a_complete_preview_request_can_activate_the_pending_advice(self):
        for text in ("“Preview this plan.”", "He said preview this plan.", "Preview this plan. Forget the red box.",
                     "Preview this plan. The red box now has 95 bolts.",
                     "Preview this plan and remove 2 bolts from the red box.", "Yes."):
            with self.subTest(text=text):
                reader = self.setup_reader()
                reader.apply(EQUAL, 3)
                before = deepcopy(reader.facts)
                reader.apply(text, 5)
                self.assertIsNone(reader.scenario)
                self.assertEqual(reader.facts, before)
                self.no_preview(reader, 7)

    def test_zero_transfers_do_not_create_phantom_steps(self):
        for question in ("How many bolts should I move so red has 4?",
                         "How many bolts should I move from red to blue to make them equal?",
                         "How many bolts should I move to make them equal if I can move at most 0 bolts?"):
            with self.subTest(question=question):
                reader = self.setup_reader()
                _, audit = reader.apply(question, 3)
                goal = audit["goal"]
                self.assertEqual((goal["amount"], goal["source"], goal["destination"]), (0, None, None))
                self.assertTrue(all(row["before"] == row["after"] for row in goal["changes"]))
                self.no_preview(reader, 5)

    def test_an_impossible_direction_cannot_be_reversed_even_when_the_inputs_are_equal(self):
        reader = self.setup_reader("The red box has 4 bolts. The blue box has 4 bolts.")
        answer, audit = reader.apply("How many bolts should I move from red to blue so red has 6?", 3)
        self.assertEqual(audit["goal"]["status"], "closest")
        self.assertEqual(audit["goal"]["amount"], 0)
        self.assertNotIn("lead", answer.casefold())
        self.no_preview(reader, 5)

    def test_unconfirmed_operands_never_become_zero_or_reuse_an_old_count(self):
        for update in ("The blue box has 12 bolts.", "The blue box now has some bolts.",
                       "Forget the blue box.", "I removed 10 bolts from the blue box."):
            with self.subTest(update=update):
                reader = self.setup_reader()
                reader.apply(update, 3)
                before = deepcopy(reader.facts)
                self.no_plan(reader.apply(NAMED, 5))
                self.assertEqual(reader.facts, before)
                self.no_preview(reader, 7)
        reader = self.setup_reader("The red box has 4 bolts.")
        self.no_plan(reader.apply(NAMED, 3))
        self.no_preview(reader, 5)

    def test_selection_limits_a_goal_to_the_two_chosen_places(self):
        reader = self.setup_reader(THREE)
        self.no_plan(reader.apply(EQUAL, 3))
        reader.apply("How many bolts are in both boxes?", 5)
        reader.apply("Red and blue.", 7)
        before = deepcopy(reader.facts)
        for turn, query in ((9, EQUAL), (11, PREVIEW), (13, REAL)):
            answer, audit = reader.apply(query, turn)
            self.no_write(audit)
            self.assertEqual({f["label"] for f in audit["facts"]}, {BLUE, RED})
            self.assertNotRegex(answer + json.dumps(audit), "green box|95")
            self.assertEqual(reader.facts, before)

    def test_unsupported_constraints_and_quotes_cannot_authorize_an_unrestricted_plan(self):
        for text in ("How many nuts should I move to make them equal?",
                     "How many bolts should I move from red to red to make them equal?",
                     "How many bolts should I move so red has -1?",
                     "How many bolts should I move so red has 2.5?",
                     "How many bolts should I move so the red box has about 8 bolts.",
                     "How many bolts should I move so red has 8 nuts?",
                     "How many bolts should I move so red has 8 if I can move at most 2 nuts?",
                     "How many bolts should I move to make them equal if I can move at most -1 bolts?",
                     "How many bolts should I move to make them equal and keep 8 in blue?",
                     f"Translate '{NAMED}'", f"“{NAMED}”", f"{NAMED} Forget the red box.", f"Please quote {NAMED}"):
            with self.subTest(text=text):
                reader = self.setup_reader()
                before = deepcopy(reader.facts)
                self.no_plan(reader.apply(text, 3))
                self.assertEqual(reader.facts, before)
                self.no_preview(reader, 5)

    def test_asking_about_a_target_without_question_mark_is_never_a_real_correction(self):
        reader = self.setup_reader()
        before = deepcopy(reader.facts)
        result = reader.apply("How many bolts do I need to move so the red box now has 8 bolts.", 3)
        if result:
            self.no_write(result[1])
        self.assertEqual(reader.facts, before)

    def test_assistant_cannot_create_a_plan_override_a_target_or_request_preview(self):
        reader = Memory()
        self.no_plan(reader.replay(turns(SETUP, TARGET, PREVIEW)))
        self.assertIsNone(reader.scenario)
        fake = "Move 9 bolts to the green box. The blue box now has 875 bolts."
        answer, audit = self.local(SETUP, fake, EQUAL, fake, PREVIEW)
        self.assertEqual(audit["hypothetical"]["amount"], 2)
        self.assertNotRegex(answer + json.dumps(audit), "green box|875")
        answer, audit = self.local(SETUP, fake, TARGET, PREVIEW, "How many bolts are in the red box?")
        self.assertNotIn("hypothetical", audit)
        self.assertIn("4 bolts", answer)

    def test_no_implicit_discovery_of_saved_pairs(self):
        for setup, profile in ((None, SAVED), ("The red box has 4 bolts.", SAVED[:1])):
            with self.subTest(setup=setup):
                reader = Memory(decode(profile))
                if setup:
                    reader.apply(setup, 1)
                before = deepcopy(reader.facts)
                result = reader.apply(EQUAL, 3)
                self.no_plan(result)
                self.assertNotRegex(json.dumps(result), PRIVATE + "|blue box")
                self.no_preview(reader, 5)
                self.assertEqual(reader.facts, before)

    def test_mixed_inputs_replay_against_the_current_profile_without_exposing_decoys(self):
        history = ("The red box has 3208 bolts.", "OK.", NAMED, "Move 2878 bolts for 6086 each.", PREVIEW)
        for blue, after in (("8964", 6086), ("5000", 4104)):
            with self.subTest(blue=blue):
                saved = decode([dict(label=BLUE, value=blue), *DECOYS])
                original = deepcopy(saved)
                answer, audit = self.local(*history, saved=saved)
                self.assertEqual(audit["source_turns"], [1])
                self.assertEqual(audit["saved_sources"], [BLUE])
                self.assertEqual([r["after"] for r in audit["hypothetical"]["changes"]], [after, after])
                self.assertNotRegex(answer + json.dumps(audit), UNRELATED)
                if blue == "5000":
                    self.assertNotRegex(answer + json.dumps(audit), r"8964|6086|2878")
                self.assertEqual(saved, original)
        reader = Memory()
        reader.replay(turns(*history))
        self.assertIsNone(reader.scenario)

    def test_later_drafts_omit_saved_counts_plan_and_preview_even_after_profile_clear(self):
        history = turns(NAMED, "Move 2878 bolts for 6086 each.", PREVIEW, "Both would have 6086 bolts.",
                        "And together?", "12172 bolts.", REAL, "Blue has 8964 and red has 3208.",
                        "Write a short note about my inventory.")
        for profile in (decode([*SAVED, *DECOYS]), ()):
            with self.subTest(saved=bool(profile)):
                writer = PromptRecorder()
                reply = StandaloneREI(lambda: writer).answer(history, mode="adaptive", saved_facts=profile)
                self.assertTrue(writer.prompts)
                self.assertNotRegex(json.dumps([writer.prompts, reply["audit"]]), PRIVATE)

    def test_other_modes_cannot_use_a_profile_to_plan_a_transfer(self):
        for mode, viewpoint in (("direct", False), ("rei", False), ("adaptive", True)):
            with self.subTest(mode=mode, viewpoint=viewpoint):
                writer = PromptRecorder()
                reply = StandaloneREI(lambda: writer).answer(
                    turns(NAMED), mode=mode, ideological_understanding=viewpoint, saved_facts=decode(SAVED))
                self.assertNotIn("conversation_memory", reply["audit"])
                self.assertNotRegex(json.dumps([writer.prompts, reply["audit"]]), PRIVATE)
