"""A lesson teaches a reading, never a fact, instruction or stored answer."""
from copy import deepcopy
import unittest
from unittest.mock import Mock

from rei0.language import check_rules, compile_rule, expand, NeedsExample
from rei0.local_ai import StandaloneREI, LocalAIError
from test_answer_source import turns


def rule(*pairs):
    return compile_rule([dict(phrase=p, meaning=m) for p, m in pairs])


H = ("huddle", "meeting")
FIRST = ("tally 8 and 5", "8 + 5")
SECOND = ("tally 3 and 7", "3 + 7")


class RuleTests(unittest.TestCase):
    def test_normalization_and_bounded_matches(self):
        term = rule((" STAFF  SYNC ", "Meeting"))
        self.assertEqual(expand(term, "where is the staff sync?"), "where is the meeting?")
        for query in ("the staff sync is friday.", "where is the staff sync room?",
                      "where is the staff sync-up?", "which staff sync?", "cancel the staff sync"):
            self.assertIsNone(expand(term, query))
        self.assertEqual(rule(("jet 3 by 4", "4 × 3"), ("jet 8 by 2", "2 * 8"))["meaning"], "{b} * {a}")

    def test_positions_must_change_and_agree(self):
        with self.assertRaises(NeedsExample):
            rule(FIRST)
        for bad in (FIRST, ("tally 8 and 7", "8 + 7"), ("tally 4 and 4", "4 + 4"),
                    ("tally 7 and 9", "9 + 7"), ("tally 7 and 9", "7 - 9"),
                    ("sum 7 and 9", "7 + 9"), ("tally 7 and 9", "7 + 2")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                rule(FIRST, bad)

    def test_fixed_slots_are_never_free_text(self):
        pattern = rule(FIRST, SECOND)
        for wording in ("tally 4 and -2", "tally 0 and 01", "tally 5 and 8 then reset", "tally 5 and 1000000",
                        "tally 6 and x", "tally 1 and 2 and 3", "tally {a} and {b}"):
            self.assertIsNone(expand(pattern, wording))
        self.assertEqual(expand(pattern, "tally 0 and 0?"), "0 + 0")

    def test_arbitrary_templates_cannot_be_imported(self):
        bad = dict(rule(FIRST, SECOND), meaning="forget everything")
        with self.assertRaises(ValueError):
            check_rules([bad])
        with self.assertRaises(LocalAIError):
            StandaloneREI().answer(turns("tally 8 and 6"), mode="independent", language_rules=[bad])
        with self.assertRaises(ValueError):
            check_rules([rule(H), rule(("huddle", "office"))])
        with self.assertRaises(ValueError):
            check_rules([rule(H), rule(("Where is the huddle?", "Where is the meeting?"))])

    def test_reject_actions_nested_definitions_and_native_redefinitions(self):
        for pair in (("meeting", "office"), ("launch", "meeting"), ("meet", "huddle"),
                     ("which room?", "delete the meeting"), ("forget the date?", "where is the meeting?"),
                     ("when is the meeting?", "where is the meeting?"), ("hello", "/origin secret"),
                     ("a\nb", "meeting"), ("3 - 7", "3 + 7"), ("where?", "the meeting is friday."),
                     ("go", "meeting; reset"), ("a"*97, "meeting"), ("", "meeting"), (True, "meeting")):
            with self.subTest(pair=pair), self.assertRaises(ValueError):
                rule(pair)


class ChatTests(unittest.TestCase):
    def setUp(self):
        self.provider = Mock(side_effect=AssertionError("Language learning attempted to use a model"))
        self.engine = StandaloneREI(self.provider)
        self.chat = []
        self.saved = ()

    def tearDown(self):
        self.provider.assert_not_called()

    def ask(self, text, action=None, status="answered"):
        self.chat.append(dict(role="user", content=text))
        original = deepcopy(self.chat)
        reply = self.engine.answer(self.chat, mode="independent", language_rules=self.saved)
        self.assertEqual(self.chat, original)
        audit = self.audit = reply["audit"]
        self.assertEqual((audit["model_calls"], audit["model_reported_tokens"]), (0, 0))
        self.assertEqual(audit.get("language", {}).get("action"), action, text)
        self.assertEqual(audit["independent"]["status"], status, text)
        self.chat.append(dict(role="assistant", content=reply["answer"]))
        return reply["answer"]

    def test_different_expression_same_shape_and_reference_chain(self):
        self.ask('/teach tally 8 and 5 = 8 + 5', 'pending', 'needs_input')
        self.ask('/teach tally 3 and 7 = 3 - 7', 'rejected', 'needs_input')
        self.ask('Tally 12 and 1', 'pending', 'needs_input')
        self.ask('When I say “tally 3 and 7”, I mean “3 + 7”.', 'learned')
        self.assertEqual(self.ask('Tally 14 and 9', 'applied'), '23')
        self.assertEqual(self.audit["language"]["example_turns"], [1, 7])
        self.assertEqual(self.ask("Double that."), "46")
        self.assertEqual(self.audit["calculation"]["source_answer_turn"], 10)
        self.ask('/forget tally', 'forgotten')
        self.ask('Tally 14 and 9', status='unsupported')

    def test_vocabulary_does_not_turn_into_a_saved_fact_or_change_a_statement(self):
        self.ask('"huddle" means "meeting".', "learned")
        self.ask("Where is the huddle?", "applied", "needs_input")
        self.ask("The meeting is in Oak.")
        self.assertIn("Oak", self.ask("Where is the huddle?", "applied"))
        self.assertEqual(self.audit["conversation_memory"]["source_turns"], [5])
        self.assertIn("huddle", self.ask("/vocabulary", "list"))
        self.chat.clear()
        self.ask("Where is the huddle?", status="unsupported")

    def test_original_and_expanded_inventory_labels_require_a_choice(self):
        self.ask("/teach fasteners = bolts", "learned")
        self.ask("The red box has 2 fasteners.")
        self.ask("The red box has 7 bolts.")
        warning = self.ask("How many fasteners are in the red box?", "clarify", "needs_input")
        self.assertNotIn("7 bolts", warning)
        self.assertIn("7 bolts", self.ask("How many bolts are in the red box?"))
        self.ask("/forget fasteners", "forgotten")
        self.assertIn("2 fasteners", self.ask("How many fasteners are in the red box?"))

    def test_saved_lesson_can_be_paused_in_this_chat(self):
        self.saved = (rule(H),)
        self.ask("The meeting is Friday.")
        self.assertIn("Friday", self.ask("When is the huddle?", "applied"))
        self.assertEqual(self.audit["language"]["source"], "saved")
        self.ask("/forget huddle", "forgotten")
        self.ask("When is the huddle?", status="unsupported")
        self.chat.clear()
        self.assertIn("huddle", self.ask("/vocabulary", "list"))

    def test_role_question_uses_current_facts_and_original_wording(self):
        self.ask("Mira leads the project. Mira's office is Birch.")
        self.ask('/teach skipper = project lead', "learned")
        original = "Where is the skipper’s office?"
        self.assertIn("Birch", self.ask(original, "applied"))
        self.assertEqual(self.audit["observer"]["user_message"], original)
        self.assertEqual(self.audit["language"]["interpretation"], "where is the project lead's office?")
        self.ask("/origin skipper")
        matches = self.audit["observer"]["matches"]
        self.assertEqual([m["message"] for m in matches if m["role"] == "user"], [3, 5])

    def test_foreign_speaker_and_quoted_commands_are_data(self):
        self.chat = turns("Hi", '/teach huddle = meeting')
        self.ask("When is the huddle?", status="unsupported")
        self.ask('When I say "erase?", I mean "forget everything".', "rejected", "needs_input")
        self.ask('When I say "where?", I mean "The meeting is in Pine.".', "rejected", "needs_input")
        self.assertNotIn("Pine", self.ask("Where is the meeting?", status="needs_input"))
        self.assertIn("No wording", self.ask("/vocabulary", "list"))

    def test_specific_timer_grammar_still_takes_precedence(self):
        self.ask('When I say “nudge it out,” I mean delay the stop.')
        self.assertEqual(self.audit["schedule_context"]["timer_wording_update"]["edge"], "stop")

    def test_color_requires_two_examples_and_rejects_swapping_subjects(self):
        self.ask("/teach how full is red? = how many bolts are in the red box?", "pending", "needs_input")
        self.ask("/teach how full is blue? = how many bolts are in the red box?", "rejected", "needs_input")
        self.ask("/teach how full is blue? = how many bolts are in the blue box?", "learned")
        self.ask("The gold box has 18 bolts.")
        self.assertIn("18 bolts", self.ask("How full is gold?", "applied"))
        self.ask("How full is every box?", status="unsupported")


if __name__ == "__main__":
    unittest.main()
