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

    def test_unresolved_evidence_skips_timestamp_estimation(self):
        for status in ("missing", "conflict"):
            with self.subTest(status=status), patch("shared_event_time.predict",
                    return_value=({"status": status}, 12)) as calls:
                result = read_event_time("", "", "the cart moved", "noon", "Two records disagree.", assess_evidence=True)
                self.assertEqual(result["answers"], ["uncertain", "uncertain"])
                self.assertEqual(result["assessment"]["status"], status)
                calls.assert_called_once()

    def test_supported_event_uses_original_reader_and_counts_both_calls(self):
        with patch("shared_event_time.predict", side_effect=[
                ({"status": "supported"}, 10), ({"time": "12:01", "line": 1}, 11)]):
            result = read_event_time("", "", "the cart moved", "noon", "It moved at 12:01.", assess_evidence=True)
            self.assertEqual(result["answers"], ["no", "yes"])
            self.assertEqual(result["tokens"], 21)

    def test_invalid_status_is_a_scored_error(self):
        with patch("shared_event_time.predict", return_value=({}, 8)) as calls:
            result = read_event_time("", "", "the cart moved", "noon", "No timestamp.", assess_evidence=True)
            self.assertIn("error", result)
            calls.assert_called_once()

    def test_rival_minutes_can_block_estimation(self):
        with patch("shared_event_time.predict", side_effect=[
                ({"status": "supported"}, 7), ({"comparison": "unresolved"}, 9)]) as calls:
            result = read_event_time("", "", "the cart moved", "noon",
                                     "Two clocks record 11:59 and 12:01.", assess_evidence=True)
            self.assertEqual(result["evidence_status"], "conflict")
            self.assertEqual(result["answers"], ["uncertain", "uncertain"])
            self.assertEqual(result["tokens"], 16)
            self.assertEqual(calls.call_count, 2)
