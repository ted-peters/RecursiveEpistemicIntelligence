"""Exercise the boundaries between practice, checking and frozen evaluation."""
from collections import Counter
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from research.standalone_eval.intent_trial import same_network
from rei0 import adapt, adapt_holdout, intent, neural, neural_checkpoint as checkpoint, successor
from rei0 import uncertainty as learning, uncertainty_holdout, uncertainty_review as review


FILES = Path(__file__).resolve().parents[1] / "research" / "standalone_eval"


class LearningModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.previous = successor.build(checkpoint.load(FILES / "REI-Arithmetic-v1.json"))
        cls.parent = checkpoint.load(FILES / "REI-Arithmetic-intent.json")
        cls.result = learning.train(cls.previous, cls.parent)
        cls.model = cls.result.model
        cls.report = review.review(cls.previous, cls.parent, cls.result)

    def test_only_missed_labelled_calculations_can_teach(self):
        self.assertIsNone(learning.diagnose(self.parent, "Subtract 9 and 3.", ""))
        self.assertIsNone(learning.diagnose(self.parent, "Subtract 9 from 3.", "3 - 9"))
        with self.assertRaises(ValueError):
            learning.diagnose(self.parent, "Subtract 9 from 3.", "3 - 4")
        sources = self.result.diagnoses
        self.assertEqual(Counter(d["kind"] for d in sources), dict(missing=9, misread=2, blocked=7))
        self.assertEqual({d["prompt"] for d in sources},
                         {q for _, q, e in adapt_holdout.ROWS if e and not adapt.check(self.parent, q).expression})
        for d in sources:
            self.assertEqual(d["raw"], self.parent.predict(d["prompt"]).expression)
            self.assertEqual(d["kind"], "missing" if not d["raw"] else
                             "blocked" if d["raw"] == d["expected"] else "misread")
            self.assertEqual(learning.check(self.model, d["prompt"]).expression, d["expected"])

    def test_each_lesson_is_distinct_and_respects_its_label(self):
        samples = intent.samples(self.previous)
        seen = {neural.parse(q)[0] for q, _ in samples}
        seen.update(neural.parse(q)[0] for _, q, _ in learning.development() + uncertainty_holdout.ROWS)
        self.assertEqual(len(learning.examples(self.result.diagnoses)), 78)
        for d in self.result.diagnoses:
            labels = {e["label"] for e in d["examples"]}
            self.assertIn(successor.target(d["prompt"], d["expected"]), labels)
            if d["kind"] == "misread":
                self.assertIn(successor.target(d["prompt"], d["raw"]), labels)
            if d["kind"] == "blocked":
                self.assertIn("other", labels)
            self.assertTrue(1 <= len(d["examples"]) <= learning.MAX_LESSONS)
            for e in d["examples"]:
                q, label = e["prompt"], e["label"]
                shape = neural.parse(q)[0]
                self.assertNotIn(shape, seen)
                seen.add(shape)
                reading = learning.check(self.model, q)
                self.assertEqual(successor.target(q, reading.expression), label)
                if label == "other":
                    self.assertEqual(reading.reason, "negation")

    def test_training_and_prediction_need_no_fresh_examples(self):
        with patch.object(uncertainty_holdout, "ROWS", None):
            result = learning.train(self.previous, self.parent)
            self.assertEqual(result.model, self.model)
            same_network(result.model, checkpoint.load(FILES / "REI-Arithmetic-learning.json"))
            self.assertEqual(self.parent, checkpoint.load(FILES / "REI-Arithmetic-intent.json"))
            with patch.object(adapt_holdout, "ROWS", None), patch.object(neural, "fit", side_effect=AssertionError):
                self.assertEqual(learning.check(result.model, "What number is 12 less than 75?").expression, "75 - 12")

    def test_refuse_to_fill_a_gap_or_reverse_a_prediction(self):
        for prediction in (neural.Prediction("subtract", .99, "12 - 75", ""),
                           neural.Prediction("reverse_subtract", .99, "75 - 11", ""),
                           neural.Prediction("other", .99, "", "other"),
                           neural.Prediction("reverse_subtract", .69, "", "low_score")):
            model = Mock()
            model.predict.return_value = prediction
            reply = learning.check(model, "What number is 12 less than 75?")
            self.assertFalse(reply.expression or reply.choices)
            self.assertEqual(reply.reason, prediction.reason or "disagreement")

    def test_protect_nonquestions_and_inconsistent_units(self):
        model = Mock()
        for prompt in ("Is 11 less than 25?", "Never tell me what number is 11 less than 25.",
                       "What number is 11 less than 25 or more?", "What number is 11 less than 25 then reset.",
                       "What is the quotient if the divisor is 0 and the dividend is 25?",
                       "At 8 units per day how many hours will it take to make 32 units?",
                       "If 4 boxes hold 32 items equally how many books are in each box?",
                       "If I packed 12 books into boxes of 3 items each how many boxes did I fill?",
                       "What number is 11 less than 25 plus 4?", "11 less than 25"):
            self.assertFalse(learning.check(model, prompt).expression, prompt)
        model.predict.assert_not_called()

    def test_reject_overlapping_exercises_before_reading_answers(self):
        rows = uncertainty_holdout.ROWS
        sample = self.result.diagnoses[0]["examples"][0]["prompt"]
        overlap = ((rows[0][0], sample.replace("24", "409112").replace(" 4 ", " 127717 "), rows[0][2]),)
        with patch.object(uncertainty_holdout, "ROWS", overlap + rows[1:]), \
                patch.object(review, "_read", side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError, "wording and numbers"):
                review.review(self.previous, self.parent, self.result)

    def test_cross_both_networks_with_both_checks(self):
        e, d = self.report["evaluation"], self.report["development"]
        self.assertEqual((d["baseline"], d["candidate"], d["regressions"]), (279, 303, 0))
        self.assertEqual(d["fixed"], dict(missing=9, misread=2, blocked=7))
        self.assertEqual([v["correct"] for v in e["ablation"].values()], [77, 77, 77, 78])
        self.assertEqual(e["vetoes"], dict(prevented=4, lost=8))
        for row in e["rows"]:
            q = row["prompt"]
            self.assertEqual(row["old_expanded"], learning.check(self.parent, q).expression)
            self.assertEqual(row["new_adaptive"], adapt.check(self.model, q).expression)
            self.assertIn(row["candidate"], ("", row["raw"]))
        self.assertEqual(self.report, json.loads((FILES / "REI-Learning-Report.json").read_text()))

    def test_every_review_condition_can_force_a_hold(self):
        self.assertEqual(self.report["decision"], "eligible")
        for key in ("overall", "wrong", "group", "regressions", *learning.KINDS):
            e, d = deepcopy(self.report["evaluation"]), deepcopy(self.report["development"])
            if key == "overall":
                e["candidate"]["correct"] = e["baseline"]["correct"]
            elif key == "wrong":
                e["candidate"]["wrong"] = 1
            elif key == "group":
                e["groups"][0]["candidate"] = 0
            elif key == "regressions":
                d["regressions"] = 1
            else:
                d["fixed"][key] = 0
            decision, reasons = review.decide(e, d)
            self.assertEqual((decision, len(reasons)), ("hold", 1), key)

    def test_offline_command_rebuilds_the_weights_and_report(self):
        with TemporaryDirectory() as directory:
            path = str(Path(directory) / "candidate.json")
            out = StringIO()
            with redirect_stdout(out):
                checkpoint.main(["learn", path])
            self.assertEqual(json.loads(out.getvalue()), self.report)
            same_network(checkpoint.load(path), self.model)
            with self.assertRaises(FileExistsError):
                checkpoint.save(self.parent, path)
            answer = StringIO()
            with redirect_stdout(answer):
                checkpoint.main(["learned", path, "What number is 12 less than 75?"])
            self.assertIn("75 - 12 = 63", answer.getvalue())
