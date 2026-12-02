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

    def test_review_uses_selected_passage_text_and_preserves_extraction(self):
        original = {"state": "occupied", "quote": "A label called the jar empty."}
        passage = original["quote"] + " The clerk saw a ring inside."
        for selection, relation, state in (
                (2, "inside_item", "occupied"), (2, "outside_only", "unknown"),
                (0, "inside_item", "unknown"), (True, "inside_item", None),
                (3, "inside_item", None), (1, "bad", None)):

            with self.subTest(selection=selection), patch("shared_contents.predict", side_effect=[
                    (original, 10), ({"line": selection, "relation": relation}, 12)]) as reader:
                result = read_contents("local", "model", "jar", "at noon", passage, verify=True)
                self.assertEqual(result["state"], state)
                self.assertEqual(result["tokens"], 22)
                self.assertEqual(result["extraction"], original)
                self.assertEqual(reader.call_count, 2)
                if selection == 2:
                    self.assertEqual(result["verification"]["quote"], "The clerk saw a ring inside.")

    def test_unknown_does_not_start_a_second_read(self):
        with patch("shared_contents.predict", return_value=({"state": "unknown", "quote": ""}, 8)) as reader:
            result = read_contents("local", "model", "jar", "at noon", "No one checked it.", verify=True)
            self.assertEqual(result["state"], "unknown")
            reader.assert_called_once()
