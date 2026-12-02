import sys
import unittest
from pathlib import Path
from unittest.mock import patch

EXPERIMENT = Path(__file__).resolve().parents[1] / "research" / "adaptive_rei"
with patch.object(sys, "path", [str(EXPERIMENT), *sys.path]):
    from source_dispute_review import review


class SourceDisputeTests(unittest.TestCase):
    def test_confirm_requires_grounded_agreement(self):
        original = dict(answer="no", state="substantiated", tokens=12)
        text = "Was it present? The shelf was empty."
        for situation, verdict, quote, expected in (
            ("independent_evidence", "no", "shelf was empty", "no"),
            ("usable_original", "no", "shelf was empty", "no"),
            ("unresolved", "no", "shelf was empty", "uncertain"),
            ("independent_evidence", "yes", "shelf was empty", "uncertain"),
            ("independent_evidence", "no", "unseen words", "uncertain"),
        ):
            with self.subTest(situation=situation, verdict=verdict, quote=quote):
                audit = dict(situation=situation, verdict=verdict, quote=quote)
                with patch("source_dispute_review.predict", return_value=(audit, 9)):
                    result = review("", "", text, original)
                self.assertEqual(result["answer"], expected)
                self.assertEqual(result["tokens"], 21)

    def test_uncertain_first_read_needs_no_review(self):
        with patch("source_dispute_review.predict") as predict:
            result = review("", "", "Test?", {"answer": "uncertain", "tokens": 8})
            predict.assert_not_called()
            self.assertEqual(result["answer"], "uncertain")
