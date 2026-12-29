"""Adaptive selection completes the requested read and identifies its inputs."""
from itertools import permutations
import unittest

from rei0.conversation_memory import Memory
from rei0.local_ai import StandaloneREI
from rei0.saved_memory import decode


THREE = "The red box has 4 bolts. The blue box has 9 bolts. The green box has 5 bolts."
MIXED = THREE + " The red box has 2 nuts."
ASK = "How many bolts are in both boxes?"
TOTAL = THREE + " " + ASK
PLACES = ("box", "bin", "bag", "jar", "basket", "drawer", "crate", "shelf", "tray")


class ChoiceTests(unittest.TestCase):
    def test_named_and_lettered_container_pairs_in_both_orders(self):
        values = (0, 4, 9)
        for kind in PLACES:
            plural = {"box": "boxes", "shelf": "shelves"}.get(kind, kind + "s")
            for pattern, names in (("{} " + kind, ("red", "blue", "green")), (kind + " {}", ("a", "b", "c"))):
                labels = [pattern.format(name) for name in names]
                facts = " ".join(f"The {k} has {v} clips." for k, v in zip(labels, values))
                reader = Memory()
                reader.apply(facts, 1)
                for turn, (a, b) in enumerate(permutations(range(3), 2)):
                    with self.subTest(labels=labels, a=a, b=b):
                        _, audit = reader.apply(f"How many clips are in both {plural}?", 3 + 4 * turn)
                        self.assertEqual(audit["clarification"]["choice"]["options"], labels)
                        _, result = reader.apply(f"{names[a]} and {names[b]}.", 5 + 4 * turn)
                        self.assertEqual(result["calculation"], f"{values[a]} + {values[b]} = {values[a]+values[b]}")
                        self.assertEqual(result["clarification"]["selected"], [labels[a], labels[b]])
                        self.assertEqual(result["source_turns"], [1])

    def test_positions_and_shared_nouns(self):
        for reply in ("#1 and #3", "The first and third boxes.", "1st & 3rd.", "Use red and green ones.",
                      "Please choose the red and green boxes.", "The first one and the last one."):
            with self.subTest(reply=reply):
                reader = Memory()
                reader.apply(TOTAL, 1)
                _, result = reader.apply(reply, 3)
                self.assertEqual(result["calculation"], "4 + 5 = 9")
                self.assertEqual(result["clarification"], dict(question_turn=1, selection_turn=3,
                                 selected=["red box", "green box"], status="resolved", missing=[]))

    def test_tentative_pair_can_be_retried(self):
        reader = Memory()
        _, original = reader.apply(TOTAL, 1)
        for turn, text in enumerate(("Red or blue?", "Maybe red and blue.", "Red and blue?"), 1):
            _, result = reader.apply(text, 2 * turn + 1)
            self.assertEqual(result["clarification"], original["clarification"])
        _, result = reader.apply("Red and blue ones.", 9)
        self.assertEqual(result["calculation"], "4 + 9 = 13")
        self.assertEqual(result["clarification"]["selection_turn"], 9)

    def test_generic_item_choice_uses_only_matching_counts(self):
        reader = Memory()
        reader.apply(MIXED, 1)
        _, question = reader.apply("What's the total?", 3)
        self.assertEqual(question["clarification"]["choice"], dict(kind="item", required=1, options=["bolts", "nuts"]))
        _, retry = reader.apply("Maybe bolts.", 5)
        self.assertEqual(retry["clarification"], question["clarification"])
        _, result = reader.apply("The second item.", 7)
        self.assertEqual(result["calculation"], "2 = 2")
        self.assertEqual(result["clarification"]["selected"], ["nuts"])

    def test_specific_pair_survives_missing_count_and_wrong_unit(self):
        reader = Memory()
        reader.apply(MIXED, 1)
        reader.apply("What's the total in the red and blue boxes?", 3)
        for turn, text in ((5, "Nuts."), (7, "3 bolts.")):
            _, waiting = reader.apply(text, turn)
            self.assertEqual(waiting["clarification"], dict(question_turn=3, selection_turn=5,
                             selected=["nuts"], status="waiting", missing=["nuts in the blue box"]))
        _, result = reader.apply("4 nuts.", 9)
        self.assertEqual(result["calculation"], "2 + 4 = 6")
        self.assertEqual(result["source_turns"], [1, 9])
        self.assertEqual(result["clarification"]["selection_turn"], 5)
        self.assertEqual(result["save_candidates"], [dict(label="nuts in the blue box", value="4")])

    def test_meeting_selected_by_name_or_position_supports_followup(self):
        for text in ("Our meeting.", "The second meeting.", "The latter.", "2."):
            with self.subTest(text=text):
                reader = Memory()
                reader.apply("The meeting is Monday in Room Elm. Our meeting is Tuesday in Room Oak.", 1)
                reader.apply("Where are we meeting?", 3)
                answer, audit = reader.apply(text, 5)
                self.assertIn("Oak", answer)
                self.assertEqual(audit["clarification"]["selected"], ["our meeting"])
                self.assertIn("Tuesday", reader.apply("And when?", 7)[0])

    def test_unambiguous_requests_use_their_full_scope(self):
        reader = Memory()
        reader.apply(THREE, 1)
        for question, calculation in (("Which box has the most bolts?", "max(4, 9, 5) = 9"),
                                      ("How many bolts are in all boxes?", "4 + 9 + 5 = 18"),
                                      ("How many bolts are in the red and green boxes?", "4 + 5 = 9")):
            _, audit = reader.apply(question, 3)
            self.assertNotIn("clarification", audit)
            self.assertEqual(audit["calculation"], calculation)

    def test_saved_only_menu_identifies_the_question_without_citing_values(self):
        saved = decode([dict(label=f"bolts in the {color} box", value=str(i))
                        for i, color in enumerate(("red", "blue", "green"))])
        engine = StandaloneREI(lambda: self.fail("Unexpected model call"))
        result = engine.answer([dict(role="user", content=ASK)], mode="adaptive", saved_facts=saved)
        audit = result["audit"]
        self.assertEqual(audit["provenance"]["label"], "REI · chat memory")
        self.assertIn("more than one possible interpretation", audit["provenance"]["explanation"])
        self.assertIn("Choose from the options", result["verification_notice"])
        self.assertEqual(audit["conversation_memory"]["saved_sources"], [])
        self.assertEqual(audit["conversation_memory"]["facts"], [])

    def test_eight_options_and_explicit_fallback_for_a_longer_list(self):
        reader = Memory()
        for i, color in enumerate("red blue green yellow black white gray orange violet".split(), 1):
            reader.apply(f"The {color} box has {i} bolts.", i * 2 - 1 if i <= 8 else 21)
            if i == 8:
                reader.apply(ASK, 17)
                _, audit = reader.apply("The eighth and first.", 19)
                self.assertEqual(audit["calculation"], "8 + 1 = 9")
        answer, audit = reader.apply(ASK, 23)
        self.assertIn("repeat the question", answer)
        self.assertNotIn("clarification", audit)
        self.assertIsNone(reader.waiting)
