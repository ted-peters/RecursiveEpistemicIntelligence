import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / "research/adaptive_rei"
with patch.object(sys, "path", [str(ROOT), *sys.path]):
    from source_dependency import decide


class ReporterOriginTests(unittest.TestCase):
    def verdict(self, attribution, extra_lines=()):
        lines = ["The depot log recorded a delivery.", *extra_lines,
                 "The assistant said the crate arrived.", attribution]
        nodes = [dict(line=i, kind="original", parent=0, usable=i >= len(lines)-1,
                      direction="yes") for i in range(1, len(lines)+1)]
        with patch("source_dependency.predict", return_value=({"sources": nodes}, 42)) as predict:
            result = decide("unused", "model", "Did the crate arrive? " + " ".join(lines))
        predict.assert_called_once()
        self.assertEqual(result["graph"]["sources"][-2]["kind"], "original")
        return result

    def test_same_reporter_and_named_source(self):
        result = self.verdict("The assistant cited the depot log as the source of her report.")
        self.assertEqual(result["answer"], "uncertain")
        self.assertEqual([n["parent"] for n in result["linked_sources"]], [0, 1, 1])

    def test_preserves_independent_or_unrelated_claims(self):
        for line in ("The assistant personally received the crate.",
                     "The assistant manager quoted the depot log directly.",
                     "The assistant used the depot log for payroll."):
            with self.subTest(line=line):
                self.assertNotIn("origin_changes", self.verdict(line))

    def test_duplicate_titles_do_not_establish_origin(self):
        result = self.verdict("The assistant quoted the depot log directly.",
                              ["The depot log recorded another arrival."])
        self.assertNotIn("origin_changes", result)
