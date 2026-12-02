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

    def test_later_filing_does_not_compete_with_observed_stop(self):
        with patch("shared_event_time.predict", side_effect=[
                ({"status": "supported"}, 7), ({"time": "14:30", "line": 1}, 8)]) as calls:
            result = read_event_time("", "", "the press stopped", "14:30",
                                     "The press stopped at 14:30. The ticket was filed at 14:47.",
                                     timestamp_roles=True)
            self.assertEqual(result["answers"], ["no", "yes"])
            self.assertEqual(result["filing_times"][0]["time"], "14:47")
            self.assertEqual(calls.call_count, 2)

    def test_separate_mentions_of_same_minute_keep_the_observation(self):
        with patch("shared_event_time.predict", side_effect=[
                ({"status": "supported"}, 7), ({"comparison": "unresolved"}, 8)]):
            result = read_event_time("", "", "the lift stopped", "noon",
                                     "Witnesses gave 11:58 and 12:04. The report was filed at 12:04.",
                                     timestamp_roles=True)
            self.assertEqual(result["evidence_status"], "conflict")

    def test_filing_can_be_requested_event(self):
        with patch("shared_event_time.predict", side_effect=[
                ({"status": "supported"}, 7), ({"comparison": "distinguishable"}, 8),
                ({"time": "12:02", "line": 2}, 8)]):
            result = read_event_time("", "", "the form was submitted", "noon",
                                     "A draft was saved at 11:55. The form was submitted at 12:02.",
                                     timestamp_roles=True)
            self.assertEqual(result["filing_times"], [])
            self.assertEqual(result["finding"]["time"], "12:02")

    def test_clock_digits_in_citation_require_one_matching_event_line(self):
        for passage, repaired in (
                ("The line stopped at 16:58. The log was filed at 17:07.", True),
                ("The log was filed at 16:58. Nothing else was timed.", False),
                ("The line stopped at 16:58. A note also said 16:58.", False)):
            with self.subTest(passage=passage), patch("shared_event_time.predict", side_effect=[
                    ({"status": "supported"}, 7), ({"time": "16:58", "line": 1658}, 8)]):
                result = read_event_time("", "", "the line stopped", "17:00", passage, timestamp_roles=True)
                if repaired:
                    self.assertEqual(result["finding"]["line"], 1)
                    self.assertEqual(result["raw_finding"]["line"], 1658)
                else:
                    self.assertIn("error", result)

    def test_equal_observers_straddling_cutoff(self):
        with patch("shared_event_time.predict") as calls:
            result = read_event_time("", "", "the gong sounded", "noon",
                                     "Two observers timed the gong at 11:59 and 12:01. "
                                     "Both were equally credible. The report was filed at 12:30.",
                                     compare_observations=True)
        calls.assert_not_called()
        self.assertEqual(result["rivalry"]["readings"], ["11:59", "12:01"])
        self.assertEqual(result["answers"], ["uncertain", "uncertain"])

    def test_rivalry_guard_defers_to_other_evidence(self):
        from shared_event_time import explicit_rivalry
        parity = "Both were equally reliable."
        report = "Two observers timed the gong at 11:58 and 12:03."
        for lines in ([report, parity, "An audit found the first clock was slow."],
                      ["One sensor timed a bell at 11:59 and a siren at 12:03.", parity],
                      ["Two observers timed the gong at 11:58 and 11:59.", parity]):
            self.assertIsNone(explicit_rivalry(lines, "the gong sounded", "12:00"))

    def test_calibration_uses_signed_minutes_and_keeps_offset_citation(self):
        with patch("shared_event_time.predict", return_value=({"status": "supported"}, 7)), \
             patch("clock_calibration.predict", return_value=({"reading": "09:29"}, 8)):
            result = read_event_time("", "", "the gong rang", "09:32",
                                     "The clock showed 09:29 when the gong rang. Its clock was three minutes slow.",
                                     calibrate=True)
        self.assertEqual(result["finding"], {"time": "09:32", "line": 2})
        self.assertEqual(result["answers"], ["no", "yes"])
        self.assertEqual(result["tokens"], 15)

    def test_calibration_defers_on_incompatible_or_ambiguous_readings(self):
        from clock_calibration import calibrated_minute
        for sentence, readings in (
                ("The clock was five minutes slow.", {"23:59"}),
                ("The clock was five minutes slow.", {"09:29", "09:35"}),
                ("The clock was twenty-five minutes slow.", {"09:29"}),
                ("The clock was 1.5 minutes slow.", {"09:29"}),
                ("Before repair the clock was five minutes slow.", {"09:29"}),
                ("The clock was five minutes fast. Its clock was seven minutes slow.", {"09:29"})):
            with self.subTest(sentence=sentence, readings=readings), patch("clock_calibration.predict",
                    return_value=({"reading": min(readings)}, 7)):
                self.assertIsNone(calibrated_minute("", "", "", [sentence], readings)[0])

    def test_clock_condition_changes_effective_offset(self):
        for relation, state, minute in (
                ("The reset happened before the closure.", "accurate", "09:03"),
                ("The reset happened after the closure.", "offset_active", "08:57"),
                ("Nobody knows whether the reset preceded or followed closure.", "indeterminate", "unknown")):
            with self.subTest(state=state), patch("shared_event_time.predict", return_value=({"status": "supported"}, 7)):
                result = read_event_time("", "", "the gate closed", "09:00",
                                         "The clock was six minutes fast before repair. "
                                         "It read 09:03 when the gate closed. " + relation, repair_order=True)
                self.assertEqual(result["finding"]["time"], minute)
                self.assertEqual(result["calibration"]["condition"], state)
                self.assertEqual(result["tokens"], 7)

    def test_other_event_order_does_not_select_a_clock_state(self):
        from clock_calibration import repair_condition
        self.assertIsNone(repair_condition(["The repair took place before the bell sounded."],
                                           "the gate closed", "09:03"))

    def test_note_needs_a_distinct_sequence_statement(self):
        from clock_calibration import note_order
        base = ["The clock read 09:02.", "It was five minutes fast until reset."]
        self.assertIsNone(note_order(base, 2, "09:02"))
        accurate = "When the bell rang, its clock was already back on reference time."
        late = "At the sound, it was still awaiting the reset."
        self.assertEqual(note_order(base + [accurate], 2, "09:02"), ("accurate", 3))
        self.assertEqual(note_order(base + [late], 2, "09:02"), ("offset_active", 3))
        self.assertIsNone(note_order(base + [accurate, late], 2, "09:02"))
        self.assertIsNone(note_order(base + ["The note concerned a different clock.", late], 2, "09:02"))
        self.assertIsNone(note_order(base + ["When the bell rang it was not already back on reference time."], 2, "09:02"))

    def test_completion_matches_the_event_and_clock(self):
        from clock_calibration import note_order
        base = ["The press clock showed 14:01.", "It was four minutes fast until repair."]
        for progress, expected in (("finished", "accurate"), ("not begun", "offset_active"),
                                   ("begun but not finished", "indeterminate")):
            note = f"The technician had {progress} synchronizing the press clock by the time the press halted."
            with self.subTest(progress=progress):
                self.assertEqual(note_order(base + [note], 2, "14:01", "the press halted"), (expected, 3))
                self.assertIsNone(note_order(base + [note.replace("press clock", "pump clock")],
                                             2, "14:01", "the press halted"))
                self.assertIsNone(note_order(base + [note], 2, "14:01", "the press started"))

    def test_candidate_times_require_cited_exclusion(self):
        text = "The clock read 09:03 at the bell. It was six minutes fast until the repair. Then the mechanic put it right."
        for order, line, want in (("either", 0, "unknown"), ("event_first", 3, "08:57"),
                                  ("repair_first", 3, "09:03"), ("bad", 1, "unknown"),
                                  ("event_first", 8, "unknown")):
            with self.subTest(order=order, line=line), patch("shared_event_time.predict", return_value=({"status":"supported"}, 7)), patch(
                    "clock_candidates.predict", side_effect=[({"clock": "fast"}, 4),
                                                             ({"order": order, "line": line}, 5)]):
                result = read_event_time("", "", "the bell rang", "09:00", text, test_candidates=True)
                self.assertEqual(result["finding"]["time"], want)
                self.assertEqual(result["candidates"], {"repaired": "09:03", "unrepaired": "08:57"})
                self.assertEqual(result["tokens"], 16)

    def test_action_order_needs_a_quote_and_explanation(self):
        text = "The clock read 09:03. It was six minutes fast until repair. The bell released the repair crew."
        for quote, link, expected in (("The bell released the repair crew.", "They could start work only afterward.", "08:57"),
                                      ("An invented quote.", "They needed permission.", "unknown"),
                                      ("The bell released the repair crew.", "", "unknown")):
            with self.subTest(quote=quote, link=link), patch("shared_event_time.predict",
                    return_value=({"status":"supported"}, 7)), patch("clock_candidates.predict", side_effect=[
                    ({"clock":"fast"}, 4), ({"order":"event_first","quote":quote,"link":link}, 9)]):
                result = read_event_time("", "", "the bell rang", "09:00", text, action_order=True)
                self.assertEqual(result["finding"]["time"], expected)
                self.assertEqual(result["tokens"], 20)

    def test_stated_lead_and_lag_have_opposite_signs(self):
        from clock_candidates import clock_candidates
        for noun, expected in (("lead", "09:06"), ("lag", "09:22")):
            lines = ["The dial showed 09:14.", f"The mechanic corrected its eight-minute {noun}."]
            check = {"quote": "The dial showed 09:14.", "link": "event_first", "order": "event_first"}
            with self.subTest(noun=noun), patch("clock_candidates.predict", return_value=(check, 7)) as calls:
                result, cost = clock_candidates("", "", " ".join(lines), lines, {"09:14"}, "09:10", action_order=True)
                calls.assert_called_once()
                self.assertEqual(cost, 7)
                self.assertEqual(result["candidates"]["unrepaired"], expected)
                self.assertEqual(result["finding"]["time"], "unknown")

    def test_action_evidence_is_separate_from_correct_time(self):
        with patch.object(sys, "path", [str(ROOT), *sys.path]):
            from action_citation_trial import grade
        passage = "The clock was six minutes slow. He fixed it and handed her the key. She opened the gate with it."
        anchors = [["fixed it and handed her the key", "opened the gate with it"]]
        result = {"finding": {"time": "09:01"}, "checks": {"order": "repair_first", "quote": "six minutes slow"}}
        score = grade(result, "09:01", "accurate", anchors, passage)
        self.assertTrue(score["exact"])
        self.assertFalse(score["evidence"])
        result["checks"]["citations"] = passage.split(". ")[1:]
        self.assertTrue(grade(result, "09:01", "accurate", anchors, passage)["supported_time"])
        result["checks"]["order"] = "event_first"
        self.assertFalse(grade(result, "09:01", "accurate", anchors, passage)["supported_order"])
