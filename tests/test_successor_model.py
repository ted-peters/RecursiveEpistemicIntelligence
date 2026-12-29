"""Check learning, data separation, scored differences and the review rule."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from rei0 import neural, neural_checkpoint, neural_examples, neural_holdout
from rei0 import successor, successor_holdout, successor_review


FILES = Path(__file__).resolve().parents[1] / "research/standalone_eval"


class ImprovementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = neural_checkpoint.load(FILES / "REI-Arithmetic-v1.json")
        cls.trial = successor.build(cls.original)
        cls.report = successor_review.review(cls.original, cls.trial)

    def test_parent_preserved_and_new_features_start_at_zero(self):
        samples = list(neural_examples.examples()) + [("aardvark 7 plus 2", "add")]
        before = deepcopy(self.original)
        child, _ = neural.fit(samples, initial=self.original, epochs=0)
        self.assertEqual(self.original, before)
        self.assertIsNot(child.vocabulary, self.original.vocabulary)
        for key, i in child.vocabulary.items():
            old = before.vocabulary.get(key)
            self.assertEqual(child.weights[i], before.weights[old] if old is not None else (0.0,)*neural.HIDDEN)
        self.assertEqual(child.output, before.output)
        self.assertEqual(child.offset, before.offset)
        self.assertEqual(child.bias, before.bias)
        self.assertNotEqual(self.trial.model.output, before.output)
        self.assertEqual(before, neural_checkpoint.load(FILES / "REI-Arithmetic-v1.json"))

    def test_cannot_lose_parent_vocabulary(self):
        rows = neural_examples.examples()
        with self.assertRaisesRegex(ValueError, "retain"):
            neural.fit(rows[5:], initial=self.original)

    def test_build_has_no_access_to_fresh_labels(self):
        with patch.object(successor_holdout, "ROWS", None):
            repeated = successor.build(self.original)
        self.assertEqual(repeated, self.trial)

    def test_known_reference_supplies_direction_instead_of_incorrect_guess(self):
        for prompt, expected, label in (
                ("Take 3 from 7", "7 - 3", "reverse_subtract"),
                ("From 7 subtract 3", "7 - 3", "subtract"),
                ("groups of 3 in 6", "6 / 3", "reverse_divide"),
                ("Is 3 less than 6?", "", "other")):
            self.assertEqual(successor.target(prompt, expected), label)
        for text, target in (("add 1 to 1", "1 + 1"), ("subtract 3 from 8", "8 - 4"),
                             ("take 2 from 3", "3 ; 2"), ("add 3 to 7", "7 + 3")):
            with self.assertRaises(ValueError):
                successor.target(text, target)

    def test_rounds_follow_the_current_candidates_mistakes(self):
        model = self.original
        samples = list(neural_examples.examples())
        seen = {neural.parse(p)[0] for p, _ in samples}
        seen.update(neural.parse(p)[0] for _, p, _ in neural_holdout.ROWS)
        sources = []
        for row in self.trial.rounds:
            mistakes = {p: e for _, p, e in neural_holdout.ROWS if model.predict(p).expression != e}
            self.assertEqual(len(mistakes), row["errors"])
            self.assertEqual(len(row["examples"]), row["added"])
            self.assertLessEqual(row["added"], successor.MAX_ADDED)
            sources.append(set())
            for example in row["examples"]:
                q, label, source = (example[k] for k in ("prompt", "label", "source"))
                self.assertIn(source, mistakes)
                sources[-1].add(source)
                self.assertEqual(label, successor.target(source, mistakes[source]))
                shape = neural.parse(q)[0]
                self.assertNotIn(shape, seen)
                seen.add(shape)
                samples.append((q, label))
            model, _ = neural.fit(samples, initial=model, epochs=row["training"]["epochs"])
        self.assertEqual(model, self.trial.model)
        self.assertEqual(len(sources), 2)
        self.assertTrue(sources[1] - sources[0])
        self.assertEqual(self.trial.development, dict(before=38, after=48, total=48, regressions=0))
        self.assertEqual([r["after"] for r in self.trial.rounds], [43, 48])

    def test_loop_stops_without_mistakes(self):
        with patch.object(neural, "fit", side_effect=AssertionError("Unexpected update")):
            result = successor.build(self.trial.model)
        self.assertFalse(result.rounds)
        self.assertIs(result.model, self.trial.model)

    def test_overlap_and_incomplete_split_rejected_before_fresh_scoring(self):
        rows = successor_holdout.ROWS
        duplicate = self.trial.rounds[0]["examples"][0]["prompt"].upper()
        for bad in (rows[1:], rows[:-1] + rows[-2:-1],
                    ((rows[0][0], duplicate, rows[0][2]),) + rows[1:],
                    ((rows[0][0], rows[0][1], "3 - 7"),) + rows[1:]):
            with patch.object(successor_holdout, "ROWS", bad), patch.object(
                    neural.Network, "predict", side_effect=AssertionError("Used an invalid split")):
                with self.assertRaises(ValueError):
                    successor_review.review(self.original, self.trial)

    def test_actual_hold_includes_new_wrong_even_as_total_wrong_falls(self):
        self.assertEqual(self.report["decision"], "hold")
        e = self.report["evaluation"]
        self.assertEqual((e["fixes"], e["regressions"], e["new_wrong"]), (9, 2, 1))
        self.assertEqual(e["original"], dict(correct=46, wrong=4, missed=22, declined=44))
        self.assertEqual(e["candidate"], dict(correct=53, wrong=2, missed=17, declined=40))
        self.assertEqual(e["candidate"]["correct"] - e["original"]["correct"], e["fixes"] - e["regressions"])
        for r in e["rows"]:
            if r["original_ok"] and not r["candidate_ok"]:
                self.assertFalse(r["candidate"])
        self.assertEqual(self.report, json.loads((FILES / "REI-Successor-Report.json").read_text()))

    def test_each_review_condition_holds_independently(self):
        base = deepcopy(self.report["evaluation"])
        base["new_wrong"] = 0
        development = self.report["development"]
        self.assertEqual(successor_review.decide(base, development)[0], "eligible")
        for change in ({"candidate": {"correct": 46, "wrong": 0}},
                       {"candidate": {"correct": 54, "wrong": 5}},
                       {"new_wrong": 1}, {"groups": [dict(group="standard", original=7, candidate=6)]}):
            self.assertEqual(successor_review.decide(base | change, development)[0], "hold")
        self.assertEqual(successor_review.decide(base, development | {"regressions": 1})[0], "hold")

    def test_cli_reproduces_both_archived_predictions_and_decision(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "candidate.json"
            output = io.StringIO()
            with redirect_stdout(output):
                neural_checkpoint.main(["improve", str(path)])
            report = json.loads(output.getvalue())
            self.assertEqual(report["decision"], "hold")
            model = neural_checkpoint.load(path)
            archived = neural_checkpoint.load(FILES / "REI-Arithmetic-candidate.json")
            for _, p, _ in successor_holdout.ROWS:
                self.assertEqual(model.predict(p).expression, archived.predict(p).expression)
            with self.assertRaises(FileExistsError):
                neural_checkpoint.save(model, path)
