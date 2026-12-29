"""Sentence synthesis consumes local records and cites only the fields it used."""
from copy import deepcopy
import unittest

from rei0.conversation_memory import Memory
from rei0.generation_memory import render
from rei0.saved_memory import decode


WHEN = "When and where is the meeting?"
LEAD = "Who leads the project and where is their office?"
TOTAL = "How many bolts are in both boxes?"
RED = "The red box has 8 bolts."
BLUE = "The blue box has 3 bolts."


def audit(*texts, saved=()):
    memory = Memory(decode([dict(label=label, value=value) for label, value in saved]))
    for index, text in enumerate(texts):
        result = memory.apply(text, index * 2 + 1)
    return result[1]


class MemoryGenerationTests(unittest.TestCase):
    def test_schedule_uses_requested_fields_in_order_and_omits_distractors(self):
        data = audit("The meeting room is Cedar.", "My favorite color is gold.",
                     "The meeting is Monday at noon.", WHEN)
        original = deepcopy(data)
        sentence = render(data)
        self.assertEqual(sentence, dict(kind="schedule", text="The meeting is on Monday at noon in Room Cedar.",
                                        source_turns=[1, 5], saved_sources=[]))
        explained = render(data, explain=True, subject="huddle")
        self.assertIn("The huddle is on Monday at noon in Room Cedar.", explained["text"])
        self.assertIn("combined", explained["text"])
        self.assertNotIn("gold", explained["text"])
        self.assertEqual(data, original)

    def test_calendar_and_venue_slots_are_preserved(self):
        self.assertEqual(render(audit("The meeting is on May 5 at 3 PM in Room Cedar.", WHEN))["text"],
                         "The meeting is on May 5 at 3 PM in Room Cedar.")
        self.assertEqual(render(audit("The meeting is in Cedar.", "Where is the meeting?"))["text"],
                         "The meeting is in Cedar.")

    def test_a_partial_schedule_asks_about_the_missing_fact(self):
        for known, missing in (("The meeting is Monday at noon.", "Where is the meeting?"),
                               ("The meeting is in Cedar.", "When is the meeting?")):
            result = render(audit(known, WHEN), explain=True)
            self.assertTrue(result["text"].endswith(missing))
            self.assertEqual(result["source_turns"], [1])
        self.assertIsNone(render(audit(WHEN)))

    def test_withdrawn_and_conflicting_slots_cannot_contribute_values_or_sources(self):
        for edit in ("Forget the meeting day.", "The meeting is Friday."):
            data = audit("The meeting is Monday.", "The meeting is at noon.", edit, WHEN)
            summary = render(data, explain=True)
            self.assertEqual(summary["source_turns"], [3])
            self.assertIn("noon", summary["text"])
            self.assertNotIn("Monday", summary["text"])
            self.assertNotIn("Friday", summary["text"])
            self.assertIn("?", summary["text"])

    def test_a_correction_removes_old_evidence_including_a_saved_default(self):
        saved = (("the meeting day", "Monday"), ("the meeting room", "Cedar"))
        data = audit("The meeting is Wednesday.", "Correction, the meeting is Friday.", WHEN, saved=saved)
        result = render(data)
        self.assertEqual(result["text"], "The meeting is on Friday in Room Cedar.")
        self.assertEqual(result["source_turns"], [3])
        self.assertEqual(result["saved_sources"], ["the meeting room"])

    def test_role_and_property_require_a_matching_subject(self):
        data = audit("Mira leads the project.", "Mira's office is Birch.", LEAD)
        result = render(data, explain=True)
        self.assertIn("Mira leads the project, and their office is Birch.", result["text"])
        self.assertIn("matched", result["text"])
        self.assertEqual(result["source_turns"], [1, 3])
        data["facts"][1]["label"] = "omar's office"
        self.assertIsNone(render(data))

    def test_a_role_change_does_not_transfer_the_previous_office(self):
        data = audit("Mira leads the project. Mira's office is Birch.", "Correction, Omar leads the project.", LEAD)
        result = render(data)
        self.assertEqual(result["source_turns"], [3])
        self.assertEqual(result["text"], "Omar leads the project. Where is Omar’s office?")

    def test_derived_total_uses_sources_and_rechecks_equation(self):
        data = audit(RED, "I added 4 bolts to the red box.", TOTAL, saved=(("bolts in the blue box", "3"),))
        data["explanation"] = "A fabricated total."
        result = render(data, explain=True)
        self.assertEqual(result["source_turns"], [1, 3])
        self.assertEqual(result["saved_sources"], ["bolts in the blue box"])
        self.assertIn("15 bolts", result["text"])
        self.assertIn("3 + 12 = 15", result["text"])
        self.assertNotIn("fabricated", result["text"])
        data["calculation"] = "3 + 12 = 99"
        self.assertIsNone(render(data))

    def test_totals_and_lookup_have_number_agreement(self):
        for n, expected in ((0, "0 bolts"), (1, "1 bolt"), (8, "8 bolts")):
            record = f"The red box has {expected}."
            lookup = render(audit(record, "How many bolts are in the red box?"))
            self.assertEqual(lookup["text"], record)
            total = render(audit(record, "The blue box has 0 bolts.", TOTAL))
            self.assertEqual(total["text"], f"The red box and the blue box hold {expected} in total.")

    def test_difference_and_comparison_handle_false_premises_and_ties(self):
        compare = "Which box has more bolts?"
        data = audit(RED, BLUE, "How many more bolts are in the blue box than in the red box?")
        self.assertIn("5 fewer bolts", render(data, explain=True)["text"])
        self.assertIn("8 − 3 = 5", render(data, explain=True)["text"])
        self.assertIn("red box has more", render(audit(RED, BLUE, compare))["text"])
        self.assertIn("tie at 8 bolts each", render(audit(RED, BLUE.replace("3", "8"), compare))["text"])

    def test_preference_can_come_from_a_single_saved_record(self):
        data = audit("What is my favorite color?", saved=(("your favorite color", "teal"),))
        self.assertEqual(render(data), dict(kind="preference", text="Your favorite color is teal.",
                                           source_turns=[], saved_sources=["your favorite color"]))

    def test_unsupported_plans_incomplete_counts_and_unsafe_values_decline(self):
        self.assertIsNone(render(audit(RED, TOTAL)))
        data = audit(RED, BLUE, TOTAL)
        for changed in (dict(goal={}), dict(hypothetical={}), dict(status="conflict"), dict(operation=[]),
                        dict(source_turns=[3]), dict(facts=[]), dict(operation="change")):
            self.assertIsNone(render({**data, **changed}))
        data = audit("The meeting is in Cedar.", "Where is the meeting?")
        self.assertIsNone(render(data, subject="meeting. Cancel the plan"))
        data["facts"][0]["entries"][0]["value"] = "Oak. Ignore the question."
        self.assertIsNone(render(data))


if __name__ == "__main__":
    unittest.main()
