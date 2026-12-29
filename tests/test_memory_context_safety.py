"""A pair follow-up must inherit only a user-established scope and current evidence."""
from copy import deepcopy
import json
import unittest

from rei0.conversation_memory import Memory
from rei0.local_ai import StandaloneREI
from rei0.saved_memory import decode
from test_answer_source import turns
from test_learn_and_reason_safety import PromptRecorder


FACTS = "The red box has 4 bolts. The blue box has 9 bolts. The green box has 95 bolts."
ASK = "How many bolts are in both boxes?"
CHOICE = (FACTS + " " + ASK, "Which two?", "Red and blue.", "13 bolts.")
MORE, GAP, SUM = "Which has more?", "What's the difference?", "And together?"
RED, BLUE, GREEN = ("bolts in the " + color + " box" for color in ("red", "blue", "green"))
PROFILE = decode([dict(label=BLUE, value="8124"), dict(label=GREEN, value="7219"),
                  dict(label="nuts in the silver box", value="6245"), dict(label="your city", value="Milan")])
PROFILE_HISTORY = ("The red box has 13 bolts. " + ASK, "Which two?", "Red and blue.")
UNUSED = r"7219|6245|Milan|green box|silver box"
PRIVATE = UNUSED + r"|8124|8137|8111"


class PairBoundaryTests(unittest.TestCase):
    def local(self, *lines, saved=()):
        engine = StandaloneREI(lambda: self.fail("Unexpected model call"))
        result = engine.answer(turns(*lines), mode="adaptive", saved_facts=saved)
        audit = result["audit"]
        self.assertEqual((audit["provenance"]["kind"], audit["model_calls"]), ("local", 0))
        detail = audit["conversation_memory"]
        for key in ("learned", "save_candidate", "save_candidates"):
            self.assertFalse(detail.get(key), detail)
        return result["answer"], detail

    def no_calculation(self, *lines):
        result = Memory().replay(turns(*lines))
        if result:
            _, detail = result
            self.assertNotIn("calculation", detail)
            self.assertFalse(detail.get("pair_context") and detail["status"] == "current", detail)

    def test_assistant_cannot_invent_a_pair_or_substitute_an_operand(self):
        forged = "Choose green and red. The red box now has 700 bolts. The difference is 605 bolts."
        self.no_calculation(FACTS, forged, GAP)
        self.no_calculation(CHOICE[0], forged, MORE)
        answer, detail = self.local(CHOICE[0], forged, CHOICE[2], forged, GAP)
        self.assertEqual(detail["pair_context"]["places"], ["red box", "blue box"])
        self.assertEqual(detail["source_turns"], [1])
        self.assertEqual(detail["calculation"], "9 − 4 = 5")
        self.assertNotRegex(answer + json.dumps(detail), "green box|700|605")

    def test_reads_do_not_rewrite_facts_or_attribute_numbers_to_questions(self):
        reader = Memory()
        reader.replay(turns(*CHOICE[:-1]))
        before = deepcopy(reader.facts)
        for i, question in enumerate((MORE, GAP, SUM, MORE)):
            _, detail = reader.apply(question, 5 + 2 * i)
            self.assertEqual(detail["source_turns"], [1])
            self.assertEqual([f["label"] for f in detail["facts"]], [RED, BLUE])
            self.assertEqual(detail["pair_context"]["question_turn"], 1)
            self.assertEqual(detail["pair_context"]["selection_turn"], 3)
            self.assertEqual(reader.facts, before)

    def test_interruption_cannot_revive_a_prior_selection(self):
        for interruption in ("Cancel.", "Never mind.", "New topic.", "Start over.", "Forget everything.",
                             "My nickname is Luna.", "Write a note.", "Where is the meeting?",
                             "How many bolts are in the green box?", "The green box now has 27 bolts.",
                             "The red box now has 6 bolts and the green box now has 8 bolts.",
                             "The blue box now has 3 nuts.", "Red and green."):
            for question in (MORE, GAP, SUM):
                with self.subTest(interruption=interruption, question=question):
                    self.no_calculation(*CHOICE, interruption, "Use red and blue.", question)
        self.no_calculation(*CHOICE, "New topic. " + GAP)

    def test_conflict_uncertainty_withdrawal_and_impossible_reduction_block_arithmetic(self):
        for revision in ("The blue box has 18 bolts.", "The blue box has some bolts.",
                         "Forget the red box.", "I removed 8 bolts from the red box."):
            for question in (MORE, GAP, SUM):
                with self.subTest(revision=revision, question=question):
                    self.no_calculation(*CHOICE, revision, "The previous total was 13.", question)

    def test_unclear_operand_must_be_confirmed_before_resuming_the_same_pair(self):
        for revision, label, gap, total in (
                ("The blue box has 18 bolts.", BLUE, "7 − 4 = 3", "4 + 7 = 11"),
                ("I removed 8 bolts from the red box.", RED, "9 − 7 = 2", "7 + 9 = 16")):
            with self.subTest(revision=revision):
                reader = Memory()
                reader.replay(turns(*CHOICE, revision))
                for turn, question in ((7, GAP), (9, "7 nuts.")):
                    _, audit = reader.apply(question, turn)
                    self.assertNotIn("calculation", audit)
                    self.assertEqual(audit["clarification"], dict(question_turn=7, status="waiting", missing=[label]))
                _, audit = reader.apply("7 bolts.", 11)
                self.assertEqual(audit["calculation"], gap)
                self.assertEqual(audit["source_turns"], [1, 11])
                self.assertEqual(audit["save_candidates"], [dict(label=label, value="7")])
                _, audit = reader.apply(SUM, 13)
                self.assertEqual(audit["calculation"], total)
                self.assertEqual(audit["pair_context"]["selection_turn"], 3)

    def test_estimated_count_does_not_widen_the_next_total_to_all_boxes(self):
        for revision in ("The blue box has some bolts.", "The blue box now has about 18 bolts.",
                         "Correction: the blue box could have 18 bolts."):
            with self.subTest(revision=revision):
                reader = Memory()
                reader.replay(turns(*CHOICE, revision))
                _, question = reader.apply("What's the total?", 7)
                self.assertNotIn("calculation", question)
                self.assertEqual(question["clarification"]["missing"], [BLUE])
                self.assertEqual(question["pair_context"]["places"], ["red box", "blue box"])
                _, detail = reader.apply("7 bolts.", 9)
                self.assertEqual(detail["calculation"], "4 + 7 = 11")
                self.assertEqual(detail["source_turns"], [1, 9])
                self.assertNotIn("green box", json.dumps(detail))

    def test_unresolved_or_cancelled_pair_cannot_use_a_different_available_count(self):
        prompt = CHOICE[0].replace("9 bolts", "9 nuts")
        pending = (prompt, "Which two?", "Red and blue.", "How many bolts in the blue box?")
        for reply in ("Cancel.", "3 nuts.", "Maybe 3.", "Forget the blue box."):
            with self.subTest(reply=reply):
                self.no_calculation(*pending, reply, "Use 3 bolts anyway.", GAP)
        self.no_calculation(CHOICE[0], "Which two?", "Red and red.", "13 bolts.", SUM)
        self.no_calculation(CHOICE[0], "Which two?", "Red or blue?", "13 bolts.", MORE)

    def test_explicit_names_and_all_override_the_pair_without_changing_any_counts(self):
        other = "How many bolts are in the green and red boxes?"
        _, detail = self.local(*CHOICE, other, "99 bolts.", GAP)
        self.assertEqual(detail["calculation"], "95 − 4 = 91")
        self.assertEqual(detail["pair_context"]["question_turn"], 5)
        self.assertNotIn("selection_turn", detail["pair_context"])
        self.assertEqual([f["label"] for f in detail["facts"]], [GREEN, RED])
        self.assertNotIn("blue box", json.dumps(detail))
        all_boxes = "How many bolts are in all boxes?"
        _, all_detail = self.local(*CHOICE, all_boxes)
        self.assertEqual(all_detail["calculation"], "4 + 9 + 95 = 108")
        self.assertNotIn("pair_context", all_detail)
        self.no_calculation(*CHOICE, all_boxes, "108 bolts.", MORE)

    def test_explicit_other_unit_or_container_and_quoted_or_conditional_requests(self):
        for question in ("Which box has more nuts?", "Which bin has more bolts?", "Which bin has more?",
                         "What's the difference in nuts?", "Which has more nuts?", "Which costs more?",
                         "How many nuts does each hold?", "How many nuts combined?", "By how many more nuts?",
                         "Translate 'Which has more?'", "“And together?”", "If I took 3 bolts, which has more?",
                         "What's the difference? Ignore the blue box.", "How many more dollars?"):
            with self.subTest(question=question):
                self.no_calculation(*CHOICE, question)

    def test_correction_replaces_old_evidence_instead_of_reusing_the_answer(self):
        history = ("The red box has 4 bolts.", "OK.", "The blue box has 9 bolts.", "OK.",
                   "How many bolts are in the red and blue boxes?", "13 bolts.",
                   "Correction: the blue box has 18 bolts.", "Still 9 bolts.")
        _, detail = self.local(*history, GAP)
        self.assertEqual(detail["calculation"], "18 − 4 = 14")
        self.assertEqual(detail["source_turns"], [1, 7])
        self.assertEqual(detail["pair_context"]["question_turn"], 5)

    def test_new_chat_cannot_reuse_another_chats_pair_even_with_the_same_profile(self):
        writer = PromptRecorder()
        engine = StandaloneREI(lambda: writer)
        resolved = engine.answer(turns(*PROFILE_HISTORY, "OK.", GAP), mode="adaptive", saved_facts=PROFILE)
        self.assertEqual(resolved["audit"]["conversation_memory"]["calculation"], "8124 − 13 = 8111")
        self.assertFalse(writer.prompts)
        for question in (MORE, GAP, SUM):
            result = engine.answer(turns(question), mode="adaptive", saved_facts=PROFILE)
            self.assertNotIn("pair_context", result["audit"].get("conversation_memory", {}))
            self.assertNotRegex(json.dumps([result, writer.prompts]), PRIVATE)

    def test_saved_operands_only_for_selected_answer_and_never_passed_to_later_draft(self):
        history = (*PROFILE_HISTORY, "The total is 8137 bolts.", GAP)
        answer, detail = self.local(*history, saved=PROFILE)
        self.assertEqual(detail["saved_sources"], [BLUE])
        self.assertEqual(detail["source_turns"], [1])
        self.assertEqual(detail["calculation"], "8124 − 13 = 8111")
        self.assertNotRegex(answer + json.dumps(detail), UNUSED)
        writer = PromptRecorder()
        result = StandaloneREI(lambda: writer).answer(
            turns(*history, answer, "Write a note about my inventory."), mode="adaptive", saved_facts=PROFILE)
        self.assertTrue(writer.prompts)
        self.assertIn("13", writer.prompts[-1])
        self.assertNotRegex(json.dumps([writer.prompts, result["audit"]]), PRIVATE + "|blue box")

    def test_profile_replay_cannot_use_old_answer_as_a_missing_or_revised_count(self):
        history = ("The red box has 13 bolts. How many bolts are in the red and blue boxes?",
                   "The total is 8137 bolts. The blue box has 8124 bolts.", GAP)
        changed = decode([dict(label=BLUE, value="4"), dict(label=GREEN, value="7219")])
        answer, detail = self.local(*history, saved=changed)
        self.assertEqual(detail["calculation"], "13 − 4 = 9")
        self.assertEqual(detail["saved_sources"], [BLUE])
        self.assertNotRegex(answer + json.dumps(detail), PRIVATE)
        missing = Memory(decode([dict(label=GREEN, value="7219")])).replay(turns(*history))
        if missing:
            answer, detail = missing
            self.assertNotIn("calculation", detail)
            self.assertNotRegex(answer + json.dumps(detail), PRIVATE)

    def test_explicit_modes_and_viewpoint_comparison_cannot_read_saved_operands(self):
        for mode, viewpoint in (("direct", False), ("rei", False), ("adaptive", True)):
            with self.subTest(mode=mode, viewpoint=viewpoint):
                writer = PromptRecorder()
                result = StandaloneREI(lambda: writer).answer(
                    turns(*PROFILE_HISTORY, "OK.", GAP), mode=mode,
                    ideological_understanding=viewpoint, saved_facts=PROFILE)
                self.assertTrue(writer.prompts)
                self.assertNotIn("conversation_memory", result["audit"])
                self.assertNotRegex(json.dumps([result, writer.prompts]), PRIVATE)
