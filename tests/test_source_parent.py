import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / "research/adaptive_rei"
with patch.object(sys, "path", [str(ROOT), *sys.path]):
    from source_parent import explicit_parent, identify_typed


class ParentTests(unittest.TestCase):
    def test_guarded_links_in_both_orders(self):
        for a, b, target, expected in json.loads((ROOT / "source_copy_controls.json").read_text()):
            with self.subTest(target=target):
                self.assertEqual(explicit_parent([a, b], target), expected)
                reverse = str(3 - int(expected)) if expected else None
                self.assertEqual(explicit_parent([b, a], target), reverse)

    def test_copy_rule_bypasses_model(self):
        with patch("source_parent.predict") as predict:
            actual = identify_typed("", "", ["The diary listed the time."], "He copied his note from the diary.")
            self.assertEqual(actual["parent"], "1")
            self.assertEqual(actual["tokens"], 0)
            predict.assert_not_called()

    def test_duplicate_title_defers(self):
        self.assertIsNone(explicit_parent(["The note listed A.", "The note listed B."], "He copied his words from the note."))
