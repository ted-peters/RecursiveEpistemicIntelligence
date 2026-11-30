import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / "research/adaptive_rei"
with patch.object(sys, "path", [str(ROOT), *sys.path]):
    from shared_event_time import read_event_time


class SharedEventTimeTests(unittest.TestCase):
    def run_finding(self, moment, line):
        with patch("shared_event_time.predict", return_value=({"time": moment, "line": line}, 11)) as call:
            result = read_event_time("", "", "the bell rang", "noon", "The bell rang. The log was saved.")
            call.assert_called_once()
            return result

    def test_cutoff_and_unknown(self):
        for moment, line, answers in (("11:59", 1, ["yes", "no"]), ("12:00", 1, ["no", "yes"]),
                                      ("12:08", 1, ["no", "yes"]), ("unknown", 0, ["uncertain", "uncertain"])):
            with self.subTest(moment=moment):
                self.assertEqual(self.run_finding(moment, line)["answers"], answers)

    def test_invalid_extractions_are_errors(self):
        for minute, line in (("24:09", 1), ("13:75", 1), ("11:59", 3), ("12:00", True), ("unknown", 1)):
            with self.subTest(minute=minute, line=line):
                self.assertIn("error", self.run_finding(minute, line))
