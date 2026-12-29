"""Intent verification must be independent, conservative and reproducible."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from rei0 import intent, intent_holdout, intent_review, neural, neural_chat, neural_checkpoint, successor
from rei0 import neural_holdout, successor_holdout


FILES = Path(__file__).resolve().parents[1] / "research" / "standalone_eval"


class IntentModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = neural_checkpoint.load(FILES / "REI-Arithmetic-v1.json")
        cls.previous = successor.build(cls.original)
        cls.model, cls.training = intent.train(cls.previous)
        cls.report = intent_review.review(cls.original, cls.previous, cls.model, cls.training)

    def test_frozen_weights_replay_without_evaluation_material(self):
        with patch.object(intent_holdout, "ROWS", None):
            self.assertEqual(intent.train(self.previous), (self.model, self.training))
            self.assertEqual(intent.verify(self.model, "Take 724 out of 1155.").expression, "1155 - 724")
        # The archived weights were trained on macOS. Replaying tanh and exp
        # on Linux can shift the last few bits. Keep exact same-host replay
        # above and require identical decisions on every prior example.
        prompts = [p for p, _ in intent.samples(self.previous)]
        prompts.extend(p for _, p, _ in neural_holdout.ROWS + successor_holdout.ROWS + intent_holdout.ROWS)
        for name, trained in (("intent", self.model), ("candidate", self.previous.model)):
            frozen = neural_checkpoint.load(FILES / f"REI-Arithmetic-{name}.json")
            self.assertEqual(trained.vocabulary, frozen.vocabulary)
            def arrays(m):
                return (*m.weights, m.bias, *m.output, m.offset)
            for left, right in zip(arrays(frozen), arrays(trained), strict=True):
                for a, b in zip(left, right, strict=True):
                    self.assertAlmostEqual(a, b, delta=1e-12)
            for prompt in prompts:
                old, new = frozen.predict(prompt), trained.predict(prompt)
                self.assertEqual((old.expression, old.label, old.reason), (new.expression, new.label, new.reason))
                self.assertAlmostEqual(old.score, new.score, delta=1e-12)
        self.assertEqual(self.original, neural_checkpoint.load(FILES / "REI-Arithmetic-v1.json"))

    def test_minimal_pairs_differ_by_negation_and_keep_original_operation(self):
        by_prompt = dict(intent.lessons())
        count = 0
        for q, label in by_prompt.items():
            if q.startswith("please do not "):
                self.assertEqual(label, "other")
                self.assertNotEqual(by_prompt[q.replace("do not ", "")], "other")
                self.assertFalse(intent.verify(self.model, q).expression)
                count += 1
        self.assertEqual(count, 34)
        samples = intent.samples(self.previous)
        self.assertEqual(len({neural.parse(p)[0] for p, _ in samples}), len(samples))
        self.assertEqual(len(samples), self.training["examples"])

    def test_magnitude_does_not_choose_the_start_or_dividend(self):
        for a, b in ((1, 7), (7, 1), (23, 23), (999999, 100000)):
            for phrase, expected in (
                    (f"From {a} subtract {b}.", f"{a} - {b}"),
                    (f"Subtract {a} from {b}.", f"{b} - {a}"),
                    (f"Take {a} out of {b}.", f"{b} - {a}"),
                    (f"Divide {a} by {b}.", f"{a} / {b}"),
                    (f"Divide {a} into {b}.", f"{b} / {a}")):
                with self.subTest(phrase=phrase):
                    self.assertEqual(intent.verify(self.model, phrase).expression, expected)

    def test_early_refusal_skips_predictions_and_calculator(self):
        model = Mock()
        with patch.object(neural_chat, "arithmetic_answer", side_effect=AssertionError):
            for prompt, reason in (
                    ("Please do not subtract 1088 from 1578.", "negation"),
                    ("DON'T DIVIDE 1 BY 8", "negation"), ("Don’t add 9 and 4", "negation"),
                    ("From 8 never subtract 7", "negation"), ("Is 14 less than 19?", "comparison"),
                    ("Compare 3 and 4.", "comparison"), ("Multiply or divide 3 by 4", "unclear"),
                    ("Subtract 7 and 2", "order"), ("Divide 3 and 6", "order"),
                    ("Divide 4 by 0", "zero_divisor"), ("Divide 0 into 4", "zero_divisor"),
                    ("", "format"), ("3 + 4 + 7", "format"), ("-4 + 7", "format"),
                    ("9" * 10000, "format"), ("Add 4 and 3 then leave", "unclear")):
                with self.subTest(prompt=prompt[:80]):
                    _, data = neural_chat.checked_answer(model, prompt)
                    self.assertEqual((data["reason"], data["expression"], data["value"]), (reason, "", ""))
                    self.assertNotIn("raw", data)
        model.predict.assert_not_called()

    def test_valid_zero_numerator_and_exact_fraction(self):
        for q, v in (("Divide 0 by 24", "0"), ("Divide 24 into 0", "0"),
                     ("Divide 3 into 1.", "1/3"), ("Take 8 out of 1", "-7")):
            self.assertEqual(neural_chat.checked_answer(self.model, q)[1]["value"], v)

    def test_no_rewriting_empty_inconsistent_or_wrong_predictions(self):
        model = Mock()
        for label, expr, reason in (("subtract", "4 - 7", ""), ("add", "4 + 7", ""),
                                    ("reverse_subtract", "7 - 3", ""), ("other", "", "other"),
                                    ("reverse_subtract", "", "low_score"), ("subtract", "", "unknown_word")):
            model.predict.return_value = neural.Prediction(label, 0.99, expr, reason)
            result = intent.verify(model, "Subtract 4 from 7")
            self.assertEqual(result.expression, "")
            self.assertEqual(result.reason, reason or "disagreement")

    def test_equal_values_do_not_hide_wrong_order(self):
        model = Mock()
        model.predict.return_value = neural.Prediction("divide", 1, "9 / 9", "")
        self.assertEqual(intent.verify(model, "Divide 9 into 9").reason, "disagreement")

    def test_report_reproduces_and_separates_abstentions_from_calculations(self):
        self.assertEqual(self.report, json.loads((FILES / "REI-Intent-Report.json").read_text()))
        self.assertEqual(self.report["decision"], "hold")
        self.assertEqual(self.report["development"]["regressions"], 0)
        e = self.report["evaluation"]
        self.assertEqual([e[k]["correct"] for k in intent_review.VERSIONS], [69, 73, 82, 72])
        self.assertEqual(e["verified"], dict(correct=72, wrong=0, missed=24, declined=72))
        self.assertEqual(e["vetoes"], dict(prevented=2, lost=12))
        self.assertEqual(sum(bool(r["verified"]) for r in e["rows"]), 24)
        for r in e["rows"]:
            self.assertIn(r["verified"], ("", r["raw"]))
            self.assertEqual(bool(r["verified"]), r["reason"] == "confirmed")
            if not r["expected"]:
                self.assertFalse(r["verified"])

    def test_eligibility_requires_all_four_checks(self):
        development = dict(regressions=0)
        test = dict(verified=dict(correct=77, wrong=0), original=dict(correct=68), previous=dict(correct=75),
                    groups=[dict(group="division", original=8, previous=9, verified=10)])
        self.assertEqual(intent_review.decide(test, development), ("eligible", []))
        for changes in ({"verified": dict(correct=75, wrong=0)}, {"verified": dict(correct=77, wrong=1)},
                        {"original": dict(correct=78)},
                        {"groups": [dict(group="division", original=9, previous=7, verified=8)]}):
            self.assertEqual(intent_review.decide(test | changes, development)[0], "hold")
        self.assertEqual(intent_review.decide(test, dict(regressions=1))[0], "hold")

    def test_corrupt_split_fails_before_prediction(self):
        rows = intent_holdout.ROWS
        name, prompt, label = rows[0]
        x, _, y = label.split()
        cases = [rows[1:], (rows[1],) + rows[1:],
                 ((name, intent.lessons()[0][0], label),) + rows[1:],
                 ((name, prompt, f"{y} - {x}"),) + rows[1:],
                 ((name, prompt, f"{x} + {y}"),) + rows[1:],
                 ((name, prompt.replace(x, "13"), f"13 - {y}"),) + rows[1:]]
        for case in cases:
            with patch.object(intent_holdout, "ROWS", case), patch.object(
                    neural.Network, "predict", side_effect=AssertionError):
                with self.assertRaises(ValueError):
                    intent_review.review(self.original, self.previous, self.model, self.training)

    def test_cli_exports_separately_and_checks_before_evaluating(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "weights.json"
            output = StringIO()
            with redirect_stdout(output):
                neural_checkpoint.main(["verify", str(path)])
            self.assertEqual(json.loads(output.getvalue()), self.report)
            before = path.read_bytes()
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                neural_checkpoint.main(["verify", str(path)])
            self.assertEqual(path.read_bytes(), before)
            for prompt, answer in (("Take 724 out of 1155.", "1155 - 724 = 431"),
                                   ("Do not subtract 3 from 9.", "I declined to calculate.")):
                output = StringIO()
                with redirect_stdout(output):
                    neural_checkpoint.main(["check", str(path), prompt])
                self.assertIn(answer, output.getvalue())
