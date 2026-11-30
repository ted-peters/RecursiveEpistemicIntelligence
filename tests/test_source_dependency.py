import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / "research/adaptive_rei"
with patch.object(sys, "path", [str(ROOT), *sys.path]):
    from source_dependency import resolve


class SourceDependencyTests(unittest.TestCase):
    def test_copies_inherit_invalidity_and_rehabilitation(self):
        original = dict(line=1, kind="original", parent=0, usable=False, direction="yes")
        second = dict(line=2, kind="copy", parent=1, usable=True, direction="yes")
        third = dict(second, line=3, parent=2)
        sources = [original, second, third]
        lines = ["record", "bulletin", "memo", "inspection"]
        self.assertEqual(resolve(sources, lines)["answer"], "uncertain")
        independent = dict(original, line=4, usable=True, direction="no")
        self.assertEqual(resolve([*sources, independent], lines)["answer"], "no")
        original["usable"] = True
        self.assertEqual(resolve(sources, lines)["answer"], "yes")
        self.assertEqual(resolve([*sources, independent], lines)["answer"], "uncertain")

    def test_invalid_parent_and_bad_reference(self):
        node = dict(line=1, kind="copy", parent=1, usable=True, direction="yes")
        with self.assertRaises(ValueError):
            resolve([node], ["text"])
        with self.assertRaises(ValueError):
            resolve([dict(node, line=0, kind="original", parent=0)], ["text"])

    def test_copy_cannot_supply_missing_or_opposite_direction(self):
        root = dict(line=1, kind="original", parent=0, usable=True, direction="unknown")
        copy = dict(line=2, kind="copy", parent=1, usable=True, direction="yes")
        self.assertEqual(resolve([root, copy], ["source", "copy"])["answer"], "uncertain")
        self.assertEqual(resolve([dict(root, direction="no"), copy], ["source", "copy"])["answer"], "no")

    def test_reliable_record_can_contradict_event(self):
        from source_dependency import decide
        data = dict(sources=[dict(line=1, kind="original", parent=0, usable=True,
                                  relation="contradicts_claim")])
        with patch("source_dependency.predict", return_value=(data, 15)):
            result = decide("", "", "Did the lift run? The video shows it under repair.", event_relation=True)
        self.assertEqual(result["answer"], "no")
        self.assertEqual(result["graph"], data)

    def test_missing_record_does_not_vote_no(self):
        from source_dependency import decide
        data = dict(sources=[dict(line=1, kind="original", parent=0, usable=True,
                                  relation="does_not_settle")])
        with patch("source_dependency.predict", return_value=(data, 10)):
            result = decide("", "", "Was the gate shut? The footage is missing.", event_relation=True)
        self.assertEqual(result["answer"], "uncertain")
