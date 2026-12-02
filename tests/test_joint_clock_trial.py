import sys
import unittest
from pathlib import Path
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "research/adaptive_rei"), *sys.path]):
    from joint_clock_trial import joint


class JointClockTests(unittest.TestCase):
    def test_decisions_and_bad_references(self):
        candidates = {"candidates": {"repaired": "12:01", "unrepaired": "11:56"}}
        for order, line, expected in (("repair_first", 2, "12:01"), ("event_first", 1, "11:56"),
                                      ("undetermined", 0, "unknown"), ("repair_first", 0, "unknown"),
                                      ("event_first", 3, None), ("repair_first", True, None)):
            with self.subTest(order=order, line=line), patch(
                    "joint_clock_trial.predict", return_value=({"order": order, "line": line}, 7)):
                self.assertEqual(joint("Test event", "Reading recorded. Repair completed.", candidates)["time"], expected)

    def test_shared_reader_failure(self):
        with patch("joint_clock_trial.predict") as predict:
            self.assertIsNone(joint("event", "text", {"error": "failed"})["time"])
            predict.assert_not_called()
