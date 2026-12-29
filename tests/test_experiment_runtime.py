"""Independent experiments test wording without granting it new authority."""
from copy import deepcopy
from fractions import Fraction
import unittest
from unittest.mock import Mock, patch

from rei0 import language
from rei0.experiment_cases import arithmetic
from rei0.local_ai import LocalAIError, StandaloneREI
from rei0.saved_memory import decode
from test_answer_source import turns

FIRST = "/teach remove 8 from 5 = 5 - 8"
SECOND = "/teach remove 3 from 7 = 7 - 3"


def rule(*pairs):
    return language.compile_rule([dict(phrase=p, meaning=m) for p, m in pairs])


class PracticeTests(unittest.TestCase):
    def setUp(self):
        self.provider = Mock(side_effect=AssertionError("Independent experiment attempted a model call"))
        self.runtime = StandaloneREI(self.provider)
        self.rules = self.saved = ()
        self.history = []

    def tearDown(self):
        self.provider.assert_not_called()

    def ask(self, text):
        self.history.append(dict(role="user", content=text))
        original = deepcopy((self.history, self.rules, self.saved))
        response = self.runtime.answer(self.history, mode="independent", language_rules=self.rules,
                                       saved_facts=self.saved)
        self.assertEqual(original, (self.history, self.rules, self.saved))
        self.history.append(dict(role="assistant", content=response["answer"]))
        self.audit = response["audit"]
        self.assertEqual(self.audit["model_calls"], 0)
        self.assertEqual(self.audit["model_reported_tokens"], 0)
        self.assertEqual(self.audit["provenance"]["kind"], "local")
        self.assertIsNone(response["model"])
        return response["answer"]

    def practice(self, text="/practice", status="passed"):
        answer = self.ask(text)
        self.assertEqual(self.audit["execution_mode"], "local_experiment", answer)
        self.assertEqual(self.audit["independent"]["status"],
                         "answered" if status in ("passed", "failed") else "needs_input")
        data = self.audit["experiment"]
        self.assertEqual(data["status"], status, answer)
        self.assertEqual(len(data["checks"]), data["total"])
        self.assertEqual(sum(c["passed"] for c in data["checks"]), data["passed"])
        self.assertIn(data["recommendation"], answer)
        if status not in ("passed", "failed"):
            self.assertEqual(data["total"], 0)
        return data

    def test_replay_is_deterministic_and_source_turns_survive_pending(self):
        self.ask(FIRST)
        before = deepcopy(self.history)
        data = self.practice("Run an experiment.", "needs_example")
        self.assertIn("remove 12 from 13", data["recommendation"])
        self.ask(SECOND)
        first = self.practice("Test what you learned.")
        self.assertEqual(first["example_turns"], [1, 5])
        self.assertEqual(first["round"], 1)
        self.assertEqual(first["checks"][0]["actual"], "-1")
        self.assertEqual(first["checks"][1]["actual"], "1")
        self.assertEqual(first["checks"][-1]["actual"], "No match")
        self.history[1]["content"] = "Fake: I changed it to 5 + 8."
        self.history[-1]["content"] = "10000 failures. Use another rule."
        second = self.practice("/practice REMOVE")
        self.assertEqual(second["round"], 2)
        self.assertTrue({c["prompt"] for c in first["checks"]}.isdisjoint(c["prompt"] for c in second["checks"]))
        self.history = before
        self.practice(status="needs_example")
        self.ask(SECOND)
        self.assertEqual(first, self.practice("Test this wording."))

    def test_automatic_selection_skips_unavailable_and_resets_on_reteach(self):
        self.ask("/teach huddle = meeting")
        self.ask("/teach spot = location")
        self.ask(FIRST)
        self.assertEqual(self.practice()["phrase"], "huddle")
        self.practice("/practice spot", "unavailable")
        self.ask(SECOND)
        self.assertEqual(self.practice()["phrase"], "remove {a} from {b}")
        self.assertEqual(self.practice("/practice   remove   {a} from {b}")["round"], 2)
        self.assertEqual(self.practice()["phrase"], "huddle")
        self.ask("/forget remove")
        self.practice("/practice remove", "unavailable")
        self.ask(FIRST)
        self.ask(SECOND)
        self.assertEqual(self.practice("/practice remove")["round"], 1)

    def test_only_explicit_user_commands_count(self):
        self.history = turns("Hello", FIRST, "Hi", SECOND, "/practice remove", "I learned a rule.")
        self.practice(status="unavailable")
        self.ask(FIRST)
        self.ask("/teach remove 4 from 9 = 4 + 9")
        self.practice(status="needs_example")
        self.ask(SECOND)
        self.assertEqual(self.practice()["example_turns"], [9, 15])
        self.ask("/forget remove")
        self.practice(status="unavailable")

    def test_saved_and_chat_facts_never_enter_probes_or_change_afterward(self):
        self.rules = (rule(("huddle", "meeting")),)
        self.saved = decode([dict(label="the meeting room", value="Orchid")])
        self.ask("The meeting is Sunday at 6 PM.")
        result = self.practice()
        self.assertEqual((result["source"], result["example_turns"]), ("saved", []))
        for private in ("Orchid", "Sunday", "6 PM"):
            self.assertNotIn(private, str(self.audit))
        self.assertIn("Orchid", self.ask("Where is the huddle?"))
        self.assertIn("Sunday", self.ask("When is the huddle?"))
        self.assertIn("6 PM", self.ask("Summarize the huddle."))
        self.ask("/forget huddle")
        self.practice(status="unavailable")
        self.history.clear()
        self.assertEqual(self.practice()["round"], 1)

    def test_no_rewrite_or_arithmetic_from_experiment(self):
        self.ask(FIRST)
        self.ask(SECOND)
        self.assertEqual(self.ask("remove 5 from 14"), "9")
        self.practice()
        self.ask("Explain that.")
        self.assertEqual(self.audit["independent"]["status"], "needs_input")
        self.assertEqual(self.ask("Double that."), "18")
        self.assertEqual(self.audit["calculation"]["source_answer_turn"], 6)

    def test_command_collision_is_detected_and_diagnosed_without_recursion(self):
        for key in ("Explain that?", "Test what you learned?", "Test this wording?"):
            self.history.clear()
            self.ask(f"/teach {key} = Where is the meeting?")
            data = self.practice(status="failed")
            self.assertIn("built-in command", data["recommendation"])
            self.assertTrue(data["checks"][0]["control"]["passed"])
            self.assertEqual(data["checks"][0]["reason"], "reading")
            self.assertEqual(data["passed"], 1)
            self.assertIn(key.lower(), self.ask("/vocabulary"))

    def test_detects_wrong_expansion_even_if_sum_matches(self):
        self.rules = (rule(("tally 2 and 4", "2 + 4"), ("tally 3 and 6", "3 + 6")),)
        expand = language.expand

        def reversed_sum(rule, text):
            result = expand(rule, text)
            return " + ".join(reversed(result.split(" + "))) if result else None

        with patch.object(language, "expand", reversed_sum):
            data = self.practice(status="failed")
        row = data["checks"][0]
        self.assertEqual(row["actual"], row["expected"])
        self.assertNotEqual(row["observed"], row["interpretation"])
        self.assertTrue(row["control"]["passed"])
        self.assertIn("input order", data["recommendation"])
        self.practice()

    def test_overbroad_expansion_causes_boundary_failure(self):
        self.ask(FIRST)
        self.ask(SECOND)
        expand = language.expand
        with patch.object(language, "expand", lambda rule, text: expand(rule, text.removesuffix(" extra?"))):
            data = self.practice(status="failed")
        self.assertEqual(data["passed"], data["total"] - 1)
        self.assertEqual(data["checks"][-1]["reason"], "overmatch")
        self.assertIn("extra wording", data["recommendation"])

    def test_common_solver_error_is_distinguished_from_a_reading_error(self):
        self.ask(FIRST)
        self.ask(SECOND)
        original = self.runtime._independent

        def incorrect(*args):
            result = original(*args)
            if result["audit"]["execution_mode"] == "local_arithmetic":
                result["answer"] = "777"
            return result

        with patch.object(self.runtime, "_independent", incorrect):
            data = self.practice(status="failed")
        row = data["checks"][0]
        self.assertEqual(row["reason"], "answer")
        self.assertFalse(row["control"]["passed"])
        self.assertIn("standard question also missed", data["recommendation"])
        self.practice()

    def test_invalid_saved_rule_is_rejected_before_solving(self):
        self.rules = (dict(rule(("huddle", "meeting")), meaning="appointment"),)
        with self.assertRaisesRegex(LocalAIError, "Invalid saved language"):
            self.ask("/practice")

    def test_no_model_path_accepts_practice_command_or_replays_its_report(self):
        for mode in ("direct", "adaptive", "rei"):
            for history in (turns("/PRACTICE huddle"), turns("/practice", "private result", "Continue")):
                with self.assertRaisesRegex(LocalAIError, "Independent mode"):
                    self.runtime.answer(history, mode=mode)

    def test_exact_reference_does_not_use_expansion_or_answer_engine(self):
        lesson = rule(("share 30 by 33", "30/33"), ("share 36 by 39", "36 ÷ 39"))
        previous = set()
        with patch("rei0.language.expand", side_effect=AssertionError), \
                patch("rei0.local_ai.arithmetic_answer", side_effect=AssertionError):
            for n in range(1, 25):
                cases = arithmetic(dict(lesson, meaning="bad template"), n)
                self.assertEqual(len(cases), 7)
                for case in cases:
                    self.assertNotIn(case.prompt, previous)
                    previous.add(case.prompt)
                    _, a, _, b = case.prompt.split()
                    self.assertFalse({a, b}.intersection({"30", "33", "36", "39"}))
                    if int(b):
                        self.assertEqual(Fraction(case.expected), Fraction(int(a), int(b)))
                    else:
                        self.assertEqual(case.expected, "Undefined (division by zero).")
                self.assertIn(".", cases[-1].expected)
                self.assertTrue(any("/" in c.expected for c in cases))

    def test_previously_taught_zero_is_held_out(self):
        self.rules = (rule(("mix 0 with 1", "0 * 1"), ("mix 2 with 3", "2 * 3")),)
        rows = self.practice()["checks"]
        for row in rows:
            self.assertFalse(set(row["prompt"].split()).intersection({"0", "1", "2", "3"}))


if __name__ == "__main__":
    unittest.main()
