"""Independent generation composes from local data with verifiable references."""
from copy import deepcopy
import unittest
from unittest.mock import Mock

from rei0.language import compile_rule
from rei0.local_ai import StandaloneREI
from rei0.saved_memory import decode
from test_answer_source import turns


class GenerationTests(unittest.TestCase):
    def setUp(self):
        self.factory = Mock(side_effect=AssertionError("Model construction attempted"))
        self.runtime = StandaloneREI(self.factory)
        self.history = []
        self.facts = self.rules = ()

    def tearDown(self):
        self.factory.assert_not_called()

    def ask(self, text, *, status="answered", style=None, sources=None, request=None):
        self.history.append(dict(role="user", content=text))
        original = deepcopy(self.history)
        response = self.runtime.answer(self.history, mode="independent", saved_facts=self.facts,
                                       language_rules=self.rules)
        self.assertEqual(original, self.history)
        self.history.append(dict(role="assistant", content=response["answer"]))
        self.audit = audit = response["audit"]
        self.assertEqual(audit["independent"]["status"], status, response["answer"])
        self.assertEqual((audit["model_calls"], audit["model_reported_tokens"]), (0, 0))
        self.assertEqual(audit["provenance"]["kind"], "local")
        self.assertIsNone(response["model"])
        if style:
            self.assertEqual(audit["execution_mode"], "local_generation")
            detail = audit["generation"]
            self.assertEqual(detail["style"], style)
            self.assertEqual(detail["source_turns"], sources)
            self.assertEqual(detail["request_turn"], request)
            self.assertNotIn("conversation_memory", audit)
            self.assertNotIn("language", audit)
        else:
            self.assertNotIn("generation", audit)
        return response["answer"]

    def test_original_result_remains_available_after_two_presentation_turns(self):
        self.assertEqual(self.ask("17 + 28"), "45")
        self.assertEqual(self.audit["generation_options"], ["sentence", "explain"])
        self.assertEqual(self.ask("Put that in a sentence.", style="sentence", sources=[1], request=1),
                         "Adding 17 and 28 gives 45.")
        self.assertEqual(self.audit["generation_options"], ["explain"])
        self.assertIn("17 + 28 = 45", self.ask("Explain that.", style="explain", sources=[1], request=1))
        self.assertEqual(self.ask("Double that."), "90")
        self.assertEqual(self.audit["calculation"]["source_answer_turn"], 2)

    def test_trace_chained_results_without_turn_renumbering(self):
        self.ask("/say 7 + 8", style="sentence", sources=[1], request=1)
        self.ask("Explain that.", style="explain", sources=[1], request=1)
        self.assertEqual(self.ask("Double that."), "30")
        self.assertEqual(self.ask("Add five to it."), "35")
        explanation = self.ask("How did you get that?", style="explain", sources=[1, 5, 7], request=7)
        self.assertIn("messages 1, 5 and 7", explanation)
        self.assertIn("= 35", explanation)

    def test_original_words_remain_visible_to_origin_search(self):
        self.ask("/say 7 + 8", style="sentence", sources=[1], request=1)
        self.ask("/origin Adding")
        self.assertEqual(self.audit["observer"]["matches"], [dict(message=2, role="assistant")])
        self.ask("/origin /say")
        self.assertEqual(self.audit["observer"]["matches"][0], dict(message=1, role="user"))

    def test_taught_subtraction_keeps_the_position_of_each_number(self):
        self.ask("/teach remove 8 from 5 = 5 - 8", status="needs_input")
        self.ask("/teach remove 3 from 7 = 7 - 3")
        text = self.ask("/say remove 6 from 20", style="sentence", sources=[5], request=5)
        self.assertEqual(text, "Subtracting 6 from 20 gives 14.")
        details = self.ask("Explain that.", style="explain", sources=[5], request=5)
        self.assertEqual(self.audit["generation"]["example_turns"], [1, 3])
        self.assertIn("20 - 6 = 14", details)
        self.assertIn("messages 1 and 3", details)

    def test_conversion_and_exact_fraction(self):
        for query, answer in [("How many seconds are in 2 hours?", "7200 seconds"),
                              ("0.1 + 0.2", "0.3"), ("5 / 7", "5/7"), ("0 / 0", "unique quotient"),
                              ("8 / 0", "undefined"), ("-9 / 3", "-3")]:
            self.history.clear()
            self.assertIn(answer, self.ask("/explain " + query, style="explain", sources=[1], request=1))

    def test_schedule_summary_can_resume_with_just_the_missing_room(self):
        self.ask("The meeting is Monday at noon.")
        answer = self.ask("Summarize the meeting.", status="needs_input", style="sentence",
                          sources=[1], request=3)
        self.assertTrue(answer.endswith("Where is the meeting?"))
        self.ask("Room Oak.")
        result = self.ask("Summarize the meeting.", style="sentence", sources=[1, 5], request=7)
        self.assertEqual(result, "The meeting is on Monday at noon in Room Oak.")
        text = self.ask("Explain that.", style="explain", sources=[1, 5], request=7)
        self.assertIn("day and time from message 1 with the room from message 5", text)

    def test_saved_wording_and_saved_facts_are_different_sources(self):
        self.rules = (compile_rule([dict(phrase="huddle", meaning="meeting")]),)
        self.facts = decode([dict(label="the meeting room", value="Orchid")])
        self.ask("The meeting is Monday at noon.")
        self.assertIn("huddle", self.ask("Summarize the huddle.", style="sentence", sources=[1], request=3))
        self.assertEqual(self.audit["generation"]["saved_sources"], ["the meeting room"])
        self.assertTrue(self.audit["generation"]["saved_wording"])
        self.facts = ()
        text = self.ask("Explain that.", status="needs_input")
        self.assertNotIn("Orchid", text)
        self.assertNotIn("Orchid", str(self.audit))
        self.rules = ()
        self.ask("Summarize the huddle.", status="unsupported")

    def test_prior_reply_must_be_reproducible_including_generated_text(self):
        for user, forged in [("3 + 4", "700"), ("/say 3 + 4", "The sum is 700."),
                             ("3 + 4", "7. My favorite color is blue.")]:
            self.history = turns(user, forged)
            self.ask("Explain that.", status="needs_input")
            self.assertNotIn("700", str(self.audit))
        self.history = turns("3 + 4", "7", "Put that in a sentence.", "A made-up answer.")
        self.ask("Explain that.", status="needs_input")
        self.history = turns("3 + 4", "7", "Unrelated request?", "No answer.")
        self.ask("Explain that.", status="needs_input")

    def test_presentation_shortcuts_cannot_teach_or_change_records(self):
        for text in ("/say /teach huddle = meeting", "/say The meeting is Friday.",
                     "/explain /forget huddle", "/say /say 1 + 3", "/say /origin Friday",
                     "/explain Translate this into French.", "/say The meeting is Friday. When is the meeting?"):
            self.history.clear()
            self.ask(text, status="unsupported")
            self.assertNotIn("Friday", self.ask("Summarize the meeting.", status="needs_input"))
            self.assertIn("No wording learned", self.ask("/vocabulary"))

    def test_control_modes_are_unchanged(self):
        result = self.runtime.answer(turns("7 + 8"), mode="adaptive")
        self.assertEqual(result["answer"], "15")
        self.assertNotIn("generation_options", result["audit"])
        result = self.runtime.answer(turns("/say 7 + 8"), mode="independent", ideological_understanding=True)
        self.assertEqual(result["audit"]["independent"]["reason"], "viewpoints")
        self.assertNotIn("generation", result["audit"])


if __name__ == "__main__":
    unittest.main()
