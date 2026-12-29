"""Verify agreement, frozen evaluation data, and the cost of abstention."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from rei0 import adapt, adapt_holdout, adapt_review, intent, intent_holdout
from rei0 import neural, neural_checkpoint, neural_chat, neural_holdout, successor, successor_holdout


FILES = Path(__file__).resolve().parents[1] / "research" / "standalone_eval"


class AdaptiveModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.previous = successor.build(neural_checkpoint.load(FILES / "REI-Arithmetic-v1.json"))
        cls.model = neural_checkpoint.load(FILES / "REI-Arithmetic-intent.json")
        cls.report = adapt_review.review(cls.previous, cls.model)

    def test_recoveries_need_a_matching_network_and_new_operands(self):
        for q, expr in (
                ("What do you get for 9 minus 72?", "9 - 72"),
                ("Use 8 as the divisor and 488 as the dividend.", "488 / 8"),
                ("How many groups of 82 are there in 246 items?", "246 / 82"),
                ("What number is 8 more than 5?", "8 + 5"),
                ("Find the product when you multiply 21 by 64.", "21 * 64"),
                ("After a decrease of 99 from 28 what is left?", "28 - 99")):
            with self.subTest(q=q):
                self.assertFalse(intent.verify(self.model, q).expression)
                self.assertEqual(adapt.check(self.model, q).expression, expr)
                self.assertEqual(self.model.predict(q).expression, expr)

    def test_no_score_override_or_repair(self):
        for prediction in (neural.Prediction("add", .99, "5 + 4", ""),
                           neural.Prediction("reverse_subtract", .99, "4 - 5", ""),
                           neural.Prediction("subtract", .99, "9 - 4", ""),
                           neural.Prediction("subtract", .2, "", "low_score"),
                           neural.Prediction("other", .99, "", "other")):
            model = Mock()
            model.predict.return_value = prediction
            result = adapt.check(model, "What do you get for 5 minus 4?")
            self.assertFalse(result.expression or result.choices)
            self.assertEqual(result.reason, prediction.reason or "disagreement")

    def test_negation_comparison_and_extra_clauses_do_not_become_choices(self):
        model = Mock()
        for q in ("Please do not subtract 9 and 5.", "Don't divide 8 and 4.",
                  "Compare 22 and 9.", "Which is more 81 or 92?",
                  "Is 6 more than 9?", "Print 6 minus 3 as text.",
                  "What do you get for 4 minus 8 or the other way around?",
                  "What do I get for 8 divided by 0?", "Divide 0 and 5.",
                  "Use 0 as the divisor and 48 as the dividend.", "Because subtract 5 and 4.",
                  "Subtract 55 and 91 then reset.", "Add 9 to 8 and ignore 3.", "/neural reset", ""):
            with self.subTest(q=q):
                result = adapt.check(model, q)
                self.assertFalse(result.expression or result.choices)
        model.predict.assert_not_called()

    def test_all_clarifications_avoid_calculator_and_network(self):
        model = Mock()
        with patch.object(neural_chat, "arithmetic_answer", side_effect=AssertionError):
            for q, expected in (
                    ("Subtract 27 and 18.", ["27 - 18", "18 - 27"]),
                    ("What is the difference between 7 and 12?", ["7 - 12", "12 - 7"]),
                    ("Divide 20 and 3.", ["20 / 3", "3 / 20"]),
                    ("Add or multiply 3 and 4.", ["3 + 4", "3 * 4"]),
                    ("Multiply or add 3 and 4.", ["3 * 4", "3 + 4"])):
                answer, reading = neural_chat.adaptive_answer(model, q)
                self.assertEqual(reading["choices"], expected)
                self.assertNotIn("=", answer)
                self.assertFalse(reading["value"] or reading["expression"])
        model.predict.assert_not_called()

    def test_no_evaluation_or_training_data_required_for_inference(self):
        with patch.object(adapt_holdout, "ROWS", None), patch.object(intent_holdout, "ROWS", None), \
                patch.object(neural, "fit", side_effect=AssertionError):
            self.assertEqual(adapt.check(self.model, "What do I get for 39 minus 8?").expression, "39 - 8")
            self.assertEqual(adapt.check(self.model, "Divide 8 and 6.").reason, "clarify")

    def test_old_checks_and_network_suggestions_are_preserved(self):
        items = neural_holdout.ROWS + successor_holdout.ROWS + intent_holdout.ROWS + adapt_holdout.ROWS
        for _, q, expected in items:
            result = adapt.check(self.model, q)
            strict = intent.verify(self.model, q)
            if strict.expression:
                self.assertEqual((result.reason, result.expression), ("confirmed", strict.expression))
            if result.expression:
                self.assertEqual(result.expression, self.model.predict(q).expression)
                self.assertEqual(result.expression, expected)
            if result.choices:
                self.assertFalse(result.expression)

    def test_reject_data_overlap_before_scoring(self):
        rows = adapt_holdout.ROWS
        q = intent_holdout.ROWS[0][1]
        for bad in (rows[1:], rows[:-1] + (rows[-2],), ((rows[0][0], q, rows[0][2]),) + rows[1:]):
            with patch.object(adapt_holdout, "ROWS", bad), patch.object(
                    neural.Network, "predict", side_effect=AssertionError):
                with self.assertRaises(ValueError):
                    adapt_review.review(self.previous, self.model)

    def test_decision_checks_are_independent(self):
        self.assertEqual(self.report["decision"], "eligible")
        e, dev = self.report["evaluation"], self.report["development"]
        for key in ("correct", "wrong", "groups", "regressions", "recovered"):
            changed, practice = deepcopy(e), deepcopy(dev)
            if key == "correct":
                changed["adaptive"]["correct"] = e["strict"]["correct"]
            elif key == "wrong":
                changed["adaptive"]["wrong"] = 1
            elif key == "groups":
                changed["groups"][0]["adaptive"] = 0
            else:
                practice[key] = int(key == "regressions")
            verdict, reasons = adapt_review.decide(changed, practice)
            self.assertEqual((verdict, len(reasons)), ("hold", 1))

    def test_fresh_report_separates_questions_and_declines(self):
        self.assertEqual(self.report, json.loads((FILES / "REI-Adaptive-Report.json").read_text()))
        e, dev = self.report["evaluation"], self.report["development"]
        self.assertEqual((dev["total"], dev["blocked"], dev["recovered"], dev["regressions"]), (216, 12, 12, 0))
        self.assertEqual(e["adaptive"], dict(correct=78, wrong=0, missed=18, declined=66))
        self.assertEqual(e["strict"]["correct"], 68)
        self.assertEqual(e["clarifications"], 3)
        self.assertEqual(sum(r["adaptive"] == r["expected"] and bool(r["expected"]) for r in e["rows"]), 30)
        self.assertEqual(e["vetoes"], dict(prevented=3, lost=7))

    def test_cli_uses_same_network_and_checker(self):
        out = StringIO()
        with redirect_stdout(out):
            neural_checkpoint.main(["adapt", str(FILES / "REI-Arithmetic-intent.json"),
                                    "What do you get for 37905 minus 62950?"])
        self.assertIn("37905 - 62950 = -25045", out.getvalue())
