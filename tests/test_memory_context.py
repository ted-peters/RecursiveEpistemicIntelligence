"""Reusable count comparisons with different wording, units and evidence."""
from itertools import permutations
import unittest

from rei0.conversation_memory import Memory


FACTS = "The red box has 4 bolts. The blue box has 9 bolts. The green box has 51 bolts."
BOTH = "How many bolts are in both boxes?"
NAMED = "How many bolts are in the red and blue boxes?"
PLURALS = {"box": "boxes", "bin": "bins", "jar": "jars", "crate": "crates", "tray": "trays",
           "shelf": "shelves", "drawer": "drawers", "basket": "baskets", "bag": "bags"}


class PairContextTests(unittest.TestCase):
    def selected(self):
        reader = Memory()
        reader.apply(FACTS + " " + BOTH, 1)
        reader.apply("Red and blue.", 3)
        return reader

    def test_reuse_both_orders_across_container_types(self):
        amounts = {"red": 0, "blue": 1, "green": 9}
        for kind, plural in PLURALS.items():
            intro = " ".join(f"The {name} {kind} has {v} {'clip' if v == 1 else 'clips'}."
                             for name, v in amounts.items())
            for a, b in permutations(amounts, 2):
                with self.subTest(kind=kind, first=a, second=b):
                    reader = Memory()
                    reader.apply(f"{intro} How many clips in both {plural}?", 1)
                    reader.apply(f"{a} and {b}", 3)
                    va, vb = amounts[a], amounts[b]
                    bigger, smaller = max(va, vb), min(va, vb)
                    for index, (question, expected) in enumerate((
                            (f"Which {kind} holds more clips?", f"max({va}, {vb}) = {bigger}"),
                            (f"Which of the two {plural} has fewer?", f"min({va}, {vb}) = {smaller}"),
                            (f"What’s the difference between those two {plural}?", f"{bigger} − {smaller} = {bigger-smaller}"),
                            ("How many are in both?", f"{va} + {vb} = {va+vb}"))):
                        _, audit = reader.apply(question, 5 + 2 * index)
                        self.assertEqual(audit["calculation"], expected)
                        self.assertEqual(audit["source_turns"], [1])
                        self.assertEqual(audit["pair_context"], dict(unit="clips", selection_turn=3,
                                         places=[f"{a} {kind}", f"{b} {kind}"], question_turn=1))

    def test_short_forms_and_polite_questions_keep_the_same_scope(self):
        forms = {
            "max(4, 9) = 9": ("Which one has more?", "So, which of them has more?", "Which has more bolts?"),
            "min(4, 9) = 4": ("Which has fewer?", "Which box has less?", "Can you tell me which has fewer?"),
            "9 − 4 = 5": ("And the difference?", "What’s the difference in bolts?", "By how much?",
                          "And how many more?", "How many more does it have?", "By how many?", "What's the gap?"),
            "4 + 9 = 13": ("What’s their combined total?", "Add them together.", "How many bolts altogether?",
                           "And together?", "How many do they have together?", "What's the total now?"),
        }
        for expected, variants in forms.items():
            for question in variants:
                with self.subTest(question=question):
                    _, audit = self.selected().apply(question, 5)
                    self.assertEqual(audit["calculation"], expected)
                    self.assertEqual(audit["pair_context"]["selection_turn"], 3)

    def test_each_shows_only_the_two_inputs_and_allows_another_question(self):
        reader = self.selected()
        for i, question in enumerate(("How many in each?", "How many are in each one?",
                                      "How many bolts does each box contain?", "How many are there in each box?")):
            answer, audit = reader.apply(question, 5 + 2 * i)
            self.assertEqual(answer, "The red box has 4 bolts. The blue box has 9 bolts.")
            self.assertNotIn("calculation", audit)
            self.assertEqual(audit["operation"], "each")
        self.assertEqual(reader.apply("And the difference?", 13)[1]["calculation"], "9 − 4 = 5")

    def test_combined_correction_and_followup_update_only_the_revised_source(self):
        reader = self.selected()
        _, audit = reader.apply("The blue box now has 3 bolts. Which has more?", 5)
        self.assertEqual(audit["calculation"], "max(4, 3) = 4")
        self.assertEqual(audit["source_turns"], [1, 5])
        self.assertEqual(audit["save_candidates"], [dict(label="bolts in the blue box", value="3")])
        answer, new = reader.apply("What's the difference?", 7)
        self.assertIn("1 bolt.", answer)
        self.assertEqual(new["pair_context"], audit["pair_context"])
        self.assertNotIn("save_candidates", new)

    def test_both_values_revised_then_tied(self):
        reader = self.selected()
        reader.apply("The red box now has 6 bolts and the blue box now has 6 bolts.", 5)
        answer, audit = reader.apply("By how much?", 7)
        self.assertIn("tie", answer.lower())
        self.assertIn("0 bolts", answer)
        self.assertEqual(audit["calculation"], "6 − 6 = 0")
        self.assertEqual(audit["source_turns"], [5])
        self.assertEqual(audit["pair_context"]["selection_turn"], 3)

    def test_item_choice_then_missing_count_then_comparison(self):
        reader = Memory()
        reader.apply(FACTS + " The blue box has 2 nuts.", 1)
        reader.apply("What's the total in the red and blue boxes?", 3)
        reader.apply("Nuts.", 5)
        reader.apply("7 nuts.", 7)
        _, audit = reader.apply("Which has more?", 9)
        self.assertEqual(audit["calculation"], "max(7, 2) = 7")
        self.assertEqual(audit["source_turns"], [1, 7])
        self.assertEqual(audit["pair_context"], dict(unit="nuts", places=["red box", "blue box"],
                                                     question_turn=3, selection_turn=5))

    def test_direct_question_answered_in_stages_keeps_the_first_question(self):
        reader = Memory()
        reader.apply(NAMED, 1)
        reader.apply("4 bolts.", 3)
        reader.apply("9.", 5)
        _, audit = reader.apply("Which has fewer?", 7)
        self.assertEqual(audit["source_turns"], [3, 5])
        self.assertEqual(audit["pair_context"], dict(unit="bolts", places=["red box", "blue box"],
                                                     question_turn=1))

    def test_mixed_container_types_allow_pronouns_but_require_an_accurate_noun(self):
        reader = Memory()
        reader.apply("The blue box has 7 clips. Bin B has 2 clips. Bin C has 91 clips.", 1)
        reader.apply("How many clips are in the blue box and bin B?", 3)
        _, audit = reader.apply("Which of them has more?", 5)
        self.assertEqual(audit["calculation"], "max(7, 2) = 7")
        self.assertIsNone(reader.apply("What's the difference between the two bins?", 7))
        self.assertIsNone(reader.apply("Which has more?", 9))

    def test_repeating_full_both_question_allows_a_fresh_choice(self):
        reader = self.selected()
        _, audit = reader.apply(BOTH, 5)
        self.assertEqual(audit["clarification"]["choice"]["required"], 2)
        reader.apply("Blue and green.", 7)
        _, new = reader.apply("What's the difference?", 9)
        self.assertEqual(new["calculation"], "51 − 9 = 42")
        self.assertEqual(new["pair_context"]["question_turn"], 5)
        self.assertEqual(new["pair_context"]["selection_turn"], 7)
