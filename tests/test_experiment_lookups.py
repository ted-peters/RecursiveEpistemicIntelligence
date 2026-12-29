"""Exercise fresh lookup problems through Independent with one isolated lesson."""
import unittest
from unittest.mock import Mock, patch

from rei0.experiment_lookups import cases
from rei0.language import compile_rule, NeedsExample
from rei0.local_ai import StandaloneREI


def lesson(*pairs):
    return compile_rule([dict(phrase=p, meaning=m) for p, m in pairs])


class LookupCases(unittest.TestCase):
    def run_lesson(self, rule, number=1):
        provider = Mock(side_effect=AssertionError("Practice attempted a model call"))
        checks = cases(rule, number)
        self.assertEqual(len(checks), 4)
        self.assertEqual([c.status for c in checks], ["answered"] * 3 + ["needs_input"])
        for case in checks:
            with self.subTest(prompt=case.prompt, facts=case.facts):
                engine, history = StandaloneREI(provider), []
                for text in (*case.facts, case.prompt):
                    history.append(dict(role="user", content=text))
                    result = engine.answer(history, mode="independent", language_rules=(rule,))
                    self.assertEqual(result["audit"]["model_calls"], 0)
                    history.append(dict(role="assistant", content=result["answer"]))
                audit, answer = result["audit"], result["answer"]
                self.assertEqual(audit["language"]["action"], "applied")
                self.assertEqual(audit["language"]["interpretation"], case.interpretation)
                self.assertEqual(audit["independent"]["status"], case.status)
                if case.exact:
                    self.assertEqual(answer, case.expected)
                else:
                    self.assertTrue(case.required)
                    for term in case.required:
                        self.assertIn(term.lower(), answer.lower())
        provider.assert_not_called()
        return checks

    def test_schedule_word_varies_question_and_corrects_old_day(self):
        rule = lesson(("huddle", "meeting"))
        checks = self.run_lesson(rule)
        self.assertEqual(checks[0].prompt, "when is the huddle?")
        self.assertEqual(checks[0].expected, "The meeting day is Monday. The meeting time is noon.")
        self.assertEqual(checks[1].expected, "The meeting location is Birch.")
        self.assertEqual(checks[2].facts, ("The meeting is Tuesday.", "Actually, the meeting is Wednesday."))
        self.assertEqual(checks[2].expected, "The meeting day is Wednesday.")
        self.assertEqual(checks[3].facts, ())
        self.assertEqual(checks, cases(rule, 1))
        self.assertEqual(self.run_lesson(rule, 2)[1].expected, "The meeting location is Oak.")

    def test_fixed_questions_reuse_the_prompt_and_change_the_facts(self):
        for query, expected in (
                ("when is my appointment?", "Your appointment day is Monday. Your appointment time is noon."),
                ("what time is the meeting?", "The meeting time is noon."),
                ("which room is our workshop in?", "Our workshop room is Cedar."),
                ("when is the project due?", "The project deadline is Monday."),
                ("who is the project lead?", "The project lead is Mira."),
                ("where is the project lead's office?", "The project lead is Mira. Mira's office is Cedar."),
                ("where is mira's office?", "Mira's office is Cedar."),
                ("what is my favorite color?", "Your favorite color is green."),
                ("what is my name?", "Your name is Mira.")):
            with self.subTest(query=query):
                checks = self.run_lesson(lesson(("what did we say?", query)))
                self.assertEqual({case.prompt for case in checks}, {"what did we say?"})
                self.assertEqual(checks[0].expected, expected)
                self.assertEqual(len({case.expected for case in checks[:3]}), 3)

    def test_role_and_inventory_words(self):
        for phrase, term in (("skipper", "project lead"), ("workspace", "office"), ("visit", "appointment"),
                             ("crate", "box"), ("fasteners", "bolts"), ("chips", "tokens"), ("shade", "color")):
            with self.subTest(phrase=phrase):
                checks = self.run_lesson(lesson((phrase, term)))
                self.assertTrue(all(phrase in c.prompt and term in c.interpretation for c in checks))

    def test_total_uses_the_corrected_count_and_keeps_zero(self):
        for scope in ("both boxes", "all boxes", "the red and blue boxes"):
            with self.subTest(scope=scope):
                checks = self.run_lesson(lesson(("what is our supply total?", f"how many bolts are in {scope}?")))
                self.assertEqual([c.expected for c in checks[:3]], [
                    "The recorded total is 10 bolts.", "The recorded total is 4 bolts.",
                    "The recorded total is 14 bolts."])
                self.assertEqual(checks[2].facts, ("The red box has 15 bolts.", "The blue box has 5 bolts.",
                                                  "Actually, the red box has 9 bolts."))

    def test_color_changes_both_sides_and_holds_out_training_values(self):
        rule = lesson(("how full is red?", "how many clips are in the red jar?"),
                      ("how full is blue?", "how many clips are in the blue jar?"))
        first, second = self.run_lesson(rule), self.run_lesson(rule, 2)
        colors = [c.prompt.split()[-1].rstrip("?") for c in first + second]
        self.assertEqual(len(set(colors)), 8)
        self.assertFalse({"red", "blue"}.intersection(colors))
        self.assertEqual(first[1].interpretation, "how many clips are in the gold jar?")
        self.assertEqual(first[1].expected, "The gold jar has 0 clips.")
        self.assertEqual(first[3].facts, ("The green jar has 6 clips.",))
        for check in first + second:
            self.assertFalse({"red", "blue"}.intersection(" ".join(check.facts).split()))
        # A regression in compiled templates must not teach the oracle its own error.
        with patch("rei0.language.expand", side_effect=AssertionError("Used the solver")):
            self.assertEqual(cases(dict(rule, phrase="bogus", meaning="bogus"), 1), first)

    def test_unsupported_pending_or_ambiguous_targets_have_no_synthetic_answer(self):
        with self.assertRaises(NeedsExample) as pending:
            lesson(("how full is red?", "how many bolts are in the red box?"))
        for rule in (pending.exception.rule, lesson(("venue", "location")),
                     lesson(("total please?", "how many bolts are in the red and red boxes?")),
                     lesson(("where to?", "where is someoneelse's room?")),
                     lesson(("tally 4 and 5", "4 + 5"), ("tally 7 and 3", "7 + 3"))):
            self.assertEqual(cases(rule, 1), [])


if __name__ == "__main__":
    unittest.main()
