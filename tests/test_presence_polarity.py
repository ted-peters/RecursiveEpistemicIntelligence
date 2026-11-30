import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / "research/adaptive_rei"
with patch.object(sys, "path", [str(ROOT), *sys.path]):
    from source_dependency import CORRECTION_SCOPE, INSPECTION_PROMPT, PROMPT, decide


class PresencePolarityTests(unittest.TestCase):
    def run_reader(self, question, direction="yes", usable=True, **options):
        graph = {"sources": [dict(line=1, parent=0, kind="original",
                                  usable=usable, direction=direction)]}
        with patch("source_dependency.predict", return_value=(graph, 12)) as reader:
            result = decide("local", "model", question + " The clerk inspected the box.", **options)
        reader.assert_called_once()
        return result, reader.call_args.args[3].splitlines()[0]

    def test_reader_prompts_are_opt_in_and_composable(self):
        for question, options, expected_prompt in (
            ("Was the map present at noon?", {}, PROMPT),
            ("Was the map present at noon?", {"inspect_direction": True}, PROMPT + INSPECTION_PROMPT),
            ("Did the clerk open the box?", {"inspect_direction": True}, PROMPT),
            ("Was the bin empty?", {"scope_corrections": True}, PROMPT + CORRECTION_SCOPE),
            ("Was the map present at noon?", {"scope_corrections": True, "inspect_direction": True},
             PROMPT + INSPECTION_PROMPT + CORRECTION_SCOPE),
        ):
            with self.subTest(question=question, options=options):
                with patch("source_dependency.predict", return_value=({"sources": []}, 8)) as reader:
                    decide("local", "model", question + " The clerk inspected the box.", **options)
                reader.assert_called_once()
                self.assertEqual(reader.call_args.args[2], expected_prompt)

    def test_directions_and_raw_trace(self):
        for raw, expected in (("yes", "no"), ("no", "yes"), ("unknown", "uncertain")):
            result, question = self.run_reader("Was the blue seal missing at noon?", raw, normalize_presence=True)
            self.assertEqual(question, "Was the blue seal present at noon?")
            self.assertEqual(result["answer"], expected)
            self.assertEqual(result["graph"]["sources"][0]["direction"], raw)

    def test_invalid_source_still_leaves_gap(self):
        result, question = self.run_reader("Were the tickets absent at opening?", usable=False, normalize_presence=True)
        self.assertEqual(question, "Were the tickets present at opening?")
        self.assertEqual(result["answer"], "uncertain")

    def test_default_uses_original_question(self):
        q = "Was the stamp absent at noon?"
        result, actual = self.run_reader(q)
        self.assertEqual(actual, q)
        self.assertEqual(result["answer"], "yes")

    def test_unmatched_questions_pass_through(self):
        for q in ("Was the blue seal present at noon?", "Was the pin missing a clasp at noon?",
                  "Was the seal missing from the list?", "Was the plate still missing at noon?",
                  "Was the handle not missing at noon?"):
            with self.subTest(question=q):
                result, actual = self.run_reader(q, normalize_presence=True)
                self.assertEqual(actual, q)
                self.assertEqual(result["answer"], "yes")
