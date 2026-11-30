import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / "research/adaptive_rei"
with patch.object(sys, "path", [str(ROOT), *sys.path]):
    from shared_contents import read_contents


class SharedContentsTests(unittest.TestCase):
    def test_one_extraction_supplies_both_answers(self):
        for state, passage, answers in (
            ("empty", "At noon the tin was bare.", ("yes", "no")),
            ("occupied", "At noon one coin was inside.", ("no", "yes")),
            ("unknown", "No one opened it.", ("uncertain", "uncertain")),
        ):
            with self.subTest(state=state), patch("shared_contents.predict",
                    return_value=({"state": state, "quote": passage}, 10)) as reader:
                result = read_contents("local", "model", "tin", "at noon", passage)
                reader.assert_called_once()
                self.assertEqual((result["empty"], result["contains_anything"]), answers)

    def test_missing_evidence_or_invalid_state_is_an_error(self):
        for extraction in ({"state": "empty", "quote": ""}, {"state": "occupied", "quote": "three coins"},
                           {"state": "other", "quote": ""}):
            with self.subTest(extraction=extraction), patch("shared_contents.predict", return_value=(extraction, 10)):
                result = read_contents("local", "model", "tin", "at noon", "Nobody checked.")
                self.assertIsNone(result["state"])
                self.assertIn("error", result)
