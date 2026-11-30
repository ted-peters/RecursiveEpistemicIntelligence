import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / "research/adaptive_rei"
with patch.object(sys, "path", [str(ROOT), *sys.path]):
    from source_dependency import decide


class ObservationTests(unittest.TestCase):
    question = "Was the bin empty? The clerk inspected it and found it full."

    def test_agreement_restores_only_in_reviewed_graph(self):
        for finding, answer in (("no", "no"), ("yes", "uncertain"), ("inconclusive", "uncertain")):
            graph = {"sources": [dict(line=1, parent=0, kind="original", usable=False, direction="no")]}
            with self.subTest(finding=finding), patch("source_dependency.predict", side_effect=[
                    (graph, 10), ({"finding": finding}, 3)]) as reader:
                result = decide("", "", self.question, review_discarded=True)
                self.assertEqual(result["answer"], answer)
                self.assertEqual(reader.call_count, 2)
                self.assertEqual(result["tokens"], 13)
                self.assertFalse(result["graph"]["sources"][0]["usable"])

    def test_supported_answer_skips_review(self):
        graph = {"sources": [dict(line=1, parent=0, kind="original", usable=True, direction="no")]}
        with patch("source_dependency.predict", return_value=(graph, 10)) as reader:
            self.assertEqual(decide("", "", self.question, review_discarded=True)["answer"], "no")
            reader.assert_called_once()
