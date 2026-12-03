import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / "research/adaptive_rei"
with patch.object(sys, "path", [str(ROOT), *sys.path]):
    from source_dependency import resolve


def source(line, parent=0, *, usable=True, kind="original"):
    return dict(line=line, parent=parent, kind=kind, usable=usable, direction="yes")


class LinkRecoveryTests(unittest.TestCase):
    def test_named_link_preserves_unusable_parent(self):
        lines = ["The depot log listed a delivery.", "The bulletin copied the depot log."]
        nodes = [source(1, usable=False), source(2, 2, kind="copy")]
        result = resolve(nodes, lines, recover_links=True)
        self.assertEqual(result["answer"], "uncertain")
        self.assertEqual(result["link_recoveries"], [
            dict(node=2, invalid_parent=2, parent=1, action="linked")])
        self.assertEqual(nodes[1]["parent"], 2)

    def test_quarantined_copy_cannot_support_descendants(self):
        nodes = [source(1, 9, usable=False, kind="copy"), source(2, 1, kind="copy")]
        result = resolve(nodes, ["A bulletin", "A copy"], recover_links=True)
        self.assertEqual(result["answer"], "uncertain")
        self.assertEqual(result["link_recoveries"][0]["action"], "ignored_unusable")

    def test_ambiguous_or_unsubstantiated_link_fails_closed(self):
        for lines in (["The depot log listed a delivery.", "The depot log recorded another.", "The bulletin copied the depot log."],
                      ["The depot log listed a delivery.", "The bulletin never copied the depot log."],
                      ["The depot log listed a delivery.", "The bulletin copied the port log."]):
            nodes = [source(i) for i in range(1, len(lines))]
            nodes.append(source(len(lines), len(lines), kind="copy"))
            with self.subTest(lines=lines), self.assertRaises(ValueError):
                resolve(nodes, lines, recover_links=True)

    def test_unrelated_validation_errors_still_fail(self):
        for changes in (dict(parent=-1), dict(parent=True), dict(line=9), dict(direction="maybe"),
                        dict(kind="original"), dict(usable=None)):
            node = dict(source(1, 1, kind="copy", usable=False), **changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                resolve([node], ["A bulletin"], recover_links=True)
