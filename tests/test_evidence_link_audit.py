import sys
import unittest
from pathlib import Path
from unittest.mock import patch

EXPERIMENT = Path(__file__).resolve().parents[1] / "research" / "adaptive_rei"
with patch.object(sys, "path", [str(EXPERIMENT), *sys.path]):
    import evidence_link_audit


class LinkAuditTests(unittest.TestCase):
    def test_applicability_gates_observation(self):
        for status, direction, expected in (("verified", "yes", "yes"), ("verified", "no", "no"),
                                             ("missing", "yes", "uncertain"), ("disputed", "no", "uncertain"),
                                             ("verified", "unknown", "uncertain")):
            with self.subTest(status=status, direction=direction):
                output = dict(line=2, status=status, direction=direction)
                with patch.object(evidence_link_audit, "predict", return_value=(output, 10)):
                    result = evidence_link_audit.decide("", "", "Was it present? A report arrived. An inspector checked.")
                self.assertEqual(result["answer"], expected)
                self.assertEqual(result["citation"], "An inspector checked.")

    def test_invalid_citation_counts_as_missing_verdict(self):
        with patch.object(evidence_link_audit, "predict", return_value=(dict(line=9, status="verified", direction="yes"), 7)):
            result = evidence_link_audit.decide("", "", "Was it present? Someone checked.")
        self.assertIsNone(result["answer"])
