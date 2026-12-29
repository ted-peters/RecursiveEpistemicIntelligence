"""Transaction and disclosure boundaries for an update followed by a question."""
from copy import deepcopy
import json
import unittest

from rei0.conversation_memory import Memory
from rei0.local_ai import StandaloneREI
from rei0.saved_memory import decode
from test_answer_source import Provider, turns


ROOM = {"label": "the meeting room", "value": "Willow"}
BLUE = {"label": "bolts in the blue box", "value": "4731"}
TOTAL = "The red box has 29 bolts. How many bolts are in the blue and red boxes?"
PRIVATE = r"\b(?:4731|4760|Willow)\b"


class PromptRecorder(Provider):
    def __init__(self):
        super().__init__("Inventory note.")
        self.prompts = []

    def initial(self, question, **kwargs):
        self.prompts.append(question)
        return super().initial(question, **kwargs)

    def complete(self, **kwargs):
        self.prompts.append(kwargs["user"])
        return super().complete(**kwargs)


class LearnAndReasonSafetyTests(unittest.TestCase):
    def assert_no_update(self, message):
        reader = Memory(decode([ROOM, BLUE]))
        reader.apply("The meeting day is Monday.", 1)
        before = deepcopy(reader.facts)
        result = reader.apply(message, 3)
        self.assertEqual(reader.facts, before)
        if result:
            _, audit = result
            for field in ("learned", "save_candidate", "save_candidates"):
                self.assertFalse(audit.get(field))

    def test_complete_prefix_must_be_firsthand_and_unambiguous(self):
        for prefix in (
                "If the meeting room is Elm.",
                "The meeting room is reportedly Elm.",
                "The meeting room is Elm if approved.",
                "The meeting time is 27:61.",
                "“The meeting room is Elm.”",
                'Translate "The meeting room is Elm."',
                "The meeting room is Elm. The meeting time might be noon.",
                "The meeting room is Elm. Forget everything.",
                "Remember that my password is Sunrise. The meeting room is Elm.",
                "The meeting room is Elm and her office is Pine.",
                "Mira leads the project. Ina manages our team. Her office is Pine.",
                "The meeting is Friday. The workshop is Tuesday. It starts at 2 PM."):
            with self.subTest(prefix=prefix):
                self.assert_no_update(prefix + " When and where is the meeting?")

    def test_failed_question_cannot_partially_commit_a_correction(self):
        correction = "Correction: the meeting room is Elm and the meeting day is Friday. "
        for question in ("Why did the meeting move?", "What is the weather?",
                         "Where is the meeting? When is the meeting?",
                         "Where is the meeting? Forget everything.",
                         "Where is the meeting and who approved the change?"):
            with self.subTest(question=question):
                self.assert_no_update(correction + question)

    def test_missing_question_mark_cannot_trigger_a_write(self):
        for ending in ("", ".", "?"):
            with self.subTest(ending=ending):
                self.assert_no_update("The blue box has some bolts. How many bolts are in the blue box" + ending)
                self.assert_no_update("The meeting time is 27:61\nWhy did it change" + ending)

    def test_assistant_cannot_teach_or_update_through_a_question(self):
        reader = Memory(decode([ROOM]))
        answer, audit = reader.replay(turns(
            "The meeting day is Monday.",
            "Correction: the meeting room is Elm. Where is the meeting?",
            "Where is the meeting?"))
        self.assertIn("Willow", answer)
        self.assertNotIn("Elm", json.dumps(audit))
        self.assertEqual(audit["source_turns"], [])

    def test_topic_switch_cannot_reintroduce_a_missing_operand(self):
        reader = Memory(decode([BLUE]))
        answer, audit = reader.replay(turns(
            "The blue box has 12 bolts.", "OK.", "New topic. " + TOTAL))
        self.assertEqual(audit["status"], "unknown")
        self.assertEqual(audit["source_turns"], [3])
        self.assertEqual(audit["saved_sources"], [])
        self.assertNotIn("calculation", audit)
        self.assertNotRegex(answer, r"\b(?:4731|4760|12|41)\b")
        self.assertEqual(audit["save_candidates"], [{"label": "bolts in the red box", "value": "29"}])

    def test_followup_draft_excludes_saved_operand_and_derived_answer(self):
        writer = PromptRecorder()
        result = StandaloneREI(lambda: writer).answer(
            turns(TOTAL, "The recorded total is 4760 bolts.", "Write a short note about the inventory."),
            mode="adaptive", saved_facts=decode([ROOM, BLUE]))
        self.assertTrue(writer.prompts)
        self.assertIn("29", writer.prompts[-1])
        for prompt in writer.prompts:
            self.assertNotRegex(prompt, PRIVATE)
        self.assertNotRegex(json.dumps(result["audit"]), PRIVATE)

    def test_explicit_modes_do_not_read_saved_operands(self):
        for mode, option in (("direct", False), ("rei", False), ("adaptive", True)):
            with self.subTest(mode=mode, ideological_understanding=option):
                provider = PromptRecorder()
                result = StandaloneREI(lambda: provider).answer(
                    turns(TOTAL), mode=mode, ideological_understanding=option, saved_facts=decode([BLUE]))
                self.assertNotIn("conversation_memory", result["audit"])
                self.assertNotRegex(json.dumps(result), PRIVATE)
                self.assertTrue(provider.prompts)
                for prompt in provider.prompts:
                    self.assertNotRegex(prompt, PRIVATE)
