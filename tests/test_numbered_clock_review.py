import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / "research/adaptive_rei"
with patch.object(sys, "path", [str(ROOT), *sys.path]):
    from clock_relevance import review


class NumberedCitationTests(unittest.TestCase):
    def run_review(self, first, second):
        with patch("clock_relevance.predict", side_effect=[(first, 2), (second, 3)]):
            return review("", "", "lamp lit", "Clock serviced. Lamp lit.",
                          {"candidates": {"repaired": "10:00", "unrepaired": "10:05"}}, numbered=True)

    def test_lookup_and_zero(self):
        result = self.run_review({"line": 0, "possible": True}, {"line": 2, "possible": False})
        self.assertEqual(result["time"], "10:00")
        self.assertEqual(result["checks"][1]["citation"], "Lamp lit.")
        self.assertEqual(result["tokens"], 5)

    def test_invalid_refs_are_errors(self):
        for value in (True, -1, 3, "2"):
            with self.subTest(value=value):
                result = self.run_review({"line": value, "possible": False}, {})
                self.assertIn("error", result)

    def test_no_evidence_or_two_exclusions(self):
        for line in (0, 1):
            reply = {"line": line, "possible": False}
            self.assertEqual(self.run_review(reply, reply)["time"], "unknown")
