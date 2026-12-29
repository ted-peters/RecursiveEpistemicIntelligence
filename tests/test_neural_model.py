"""Numerical and behavioral checks for the local classifier and weight file."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
import math
from pathlib import Path
import random
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from rei0 import neural, neural_chat, neural_checkpoint, neural_examples, neural_holdout


ARCHIVED = Path(__file__).resolve().parents[1] / "research/standalone_eval/REI-Arithmetic-v1.json"


class NetworkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.samples = neural_examples.examples()
        cls.net, cls.summary = neural.fit(cls.samples)

    def test_gradient_of_each_layer_and_bias_matches_numeric_derivative(self):
        inputs = [(0, 0.6), (2, 0.8)]
        layers = ([[0.03, -0.09], [0.1, 0.2], [-0.3, 0.4]], [0.12, -0.2],
                  [[-0.4, 0.2], [0.7, 0.6], [-0.3, 0.2]], [0.5, -0.5, 0.3])
        after = deepcopy(layers)
        neural._update(inputs, 1, 0.1, *after)

        def loss():
            return -math.log(neural._forward(inputs, *layers)[1][1])

        for group, updated in zip(layers, after):
            vectors = zip(group, updated) if isinstance(group[0], list) else [(group, updated)]
            for vector, new in vectors:
                for i, value in enumerate(vector):
                    vector[i] = value + 1e-6
                    plus = loss()
                    vector[i] = value - 1e-6
                    minus = loss()
                    vector[i] = value
                    self.assertAlmostEqual((plus - minus) / 2e-6, (value - new[i]) / 0.1, places=7)

    def test_parameters_are_learned_and_reproducible(self):
        with patch.object(neural_holdout, "ROWS", None), patch.object(
                neural_chat, "arithmetic_answer", side_effect=AssertionError("Calculator label leak")):
            state = random.getstate()
            actual = neural.fit(self.samples)
            self.assertEqual(state, random.getstate())
        self.assertEqual((self.net, self.summary), actual)
        s = self.summary
        self.assertEqual(s["examples"], 152)
        self.assertGreater(s["correct"], s["initial_correct"])
        self.assertLess(s["final_loss"], s["initial_loss"] * 0.1)
        self.assertEqual(s["parameters"], len(self.net.weights)*len(self.net.bias) +
                         len(self.net.bias) + len(self.net.output)*(1+len(self.net.bias)))

    def test_label_permutation_changes_the_actual_prediction(self):
        # A keyword-to-operation lookup could not pass this intervention.
        labels = {"add": "multiply", "multiply": "add"}
        changed, _ = neural.fit([(q, labels.get(y, y)) for q, y in self.samples])
        text = "please combine 14 and 9"
        self.assertEqual(self.net.predict(text).expression, "14 + 9")
        self.assertEqual(changed.predict(text).expression, "14 * 9")

    def test_training_and_evaluation_share_no_normalized_prompts(self):
        training = {neural.parse(q)[0] for q, _ in self.samples}
        holdout = {neural.parse(q)[0] for _, q, _ in neural_holdout.ROWS}
        self.assertEqual(len(training), len(self.samples))
        self.assertTrue(holdout.isdisjoint(training))
        self.assertEqual(len(holdout), 48)

    def test_operands_are_copied_after_inference(self):
        for text, expected in [
            ("combine 14 with 9", "14 + 9"), ("take 51 from 400", "400 - 51"),
            ("how many batches of 20 in 90", "90 / 20"), ("divide 12 by 0", "12 / 0"),
            ("what is 1234 times 1234", "1234 * 1234"), ("999999 minus 31", "999999 - 31"),
        ]:
            self.assertEqual(self.net.predict(text).expression, expected)
        a, b = self.net.predict("take 21 from 45"), self.net.predict("TAKE 0 FROM 999999?")
        self.assertEqual(a.score, b.score)
        self.assertEqual((a.expression, b.expression), ("45 - 21", "999999 - 0"))

    def test_abstention_and_limits(self):
        for text in (None, "14", "combine 3", "1 + 2 + 3", "-12 plus 4", "1.0 times 8",
                     "01 minus 2", "2 plus 1000000", "3 ÷ 2", "3 * 4\n/forget", "x " * 80 + "1 + 2"):
            self.assertEqual(self.net.predict(text).reason, "format")
        self.assertEqual(self.net.predict("combine 14 and 9").reason, "low_score")
        self.assertEqual(self.net.predict("please combine 14 with 9 quokka").reason, "unknown_word")
        self.assertEqual(self.net.predict("choose between 24 and 18").reason, "other")

    def test_real_mistakes_remain_visible_in_results(self):
        e = neural_chat.evaluate(self.net)
        correct = sum(r["neural"] == r["expected"] for r in e["rows"])
        self.assertEqual((correct, e["neural_correct"], e["rules_correct"]), (38, 38, 24))
        self.assertEqual((e["neural_wrong"], e["missed"], e["neural_abstained"]), (2, 8, 19))
        self.assertEqual({(r["neural"], r["expected"]) for r in e["rows"] if r["neural"] and not r["neural_ok"]},
                         {("81 - 156", "156 - 81"), ("112 - 88", "")})

    def test_reusable_checkpoint_predicts_without_fitting(self):
        with TemporaryDirectory() as temp, patch.object(neural, "fit", side_effect=AssertionError):
            file = Path(temp) / "own.json"
            neural_checkpoint.save(self.net, file)
            with self.assertRaises(FileExistsError):
                neural_checkpoint.save(self.net, file)
            self.assertEqual(neural_checkpoint.load(file), self.net)
            archived = neural_checkpoint.load(ARCHIVED)
            self.assertEqual(neural_chat.evaluate(archived), neural_chat.evaluate(self.net))
            output = io.StringIO()
            with redirect_stdout(output):
                neural_checkpoint.main(["predict", str(ARCHIVED), "combine 14 with 9"])
            self.assertIn("14 + 9", output.getvalue())

    def test_checkpoints_reject_bad_shapes_and_nonfinite_values(self):
        with TemporaryDirectory() as temp:
            file = Path(temp) / "model.json"
            for change in ({"unknown": 0}, {"threshold": 0.25}, {"features": ["#1", "#1"]},
                           {"labels": list(reversed(neural.LABELS))}, {"weights": []},
                           {"bias": [float("nan")] * neural.HIDDEN}, {"offset": [True]*7},
                           {"offset": [1e50]*7}, {"output": [0]*7}):
                data = json.loads(ARCHIVED.read_text())
                file.write_text(json.dumps(data | change))
                with self.assertRaises(ValueError):
                    neural_checkpoint.load(file)
            file.write_bytes(b"0"*1_000_001)
            with self.assertRaises(ValueError):
                neural_checkpoint.load(file)
