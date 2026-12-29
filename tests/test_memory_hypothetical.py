"""Independent checks of hypothetical quantities, references and boundaries."""
from copy import deepcopy
import unittest

from rei0.conversation_memory import Memory
from rei0.local_ai import StandaloneREI


FACTS = "The red box has 4 bolts. The blue box has 9 bolts. The green box has 95 bolts."
MOVE = "What if I moved two bolts from blue to red?"
REAL = "What are the recorded counts?"


class ScenarioTests(unittest.TestCase):
    def pair(self):
        reader = Memory()
        reader.apply(FACTS + " How many bolts are in both boxes?", 1)
        reader.apply("Red and blue.", 3)
        return reader

    def test_transfer_across_container_types_and_boundary_counts(self):
        for kind in ("box", "bin", "jar", "crate", "tray", "shelf", "drawer", "basket", "bag"):
            for first, second in (("east " + kind, "west " + kind), (kind + " a", kind + " b")):
                for n in (0, 1, 4, 9, 10):
                    with self.subTest(first=first, amount=n):
                        reader = Memory()
                        reader.apply(f"The {first} has 9 clips. The {second} has 1 clip.", 1)
                        original = deepcopy(reader.facts)
                        unit = "clip" if n == 1 else "clips"
                        _, audit = reader.apply(f"What if we moved {n} {unit} from {first} to {second}?", 3)
                        trial = audit["hypothetical"]
                        if n > 9:
                            self.assertEqual(trial["status"], "blocked")
                            self.assertNotIn("calculation", audit)
                        else:
                            self.assertEqual([row["after"] for row in trial["changes"]], [9 - n, 1 + n])
                            _, follow = reader.apply("And together?", 5)
                            self.assertEqual(follow["calculation"], f"{9-n} + {1+n} = 10")
                            self.assertEqual(follow["source_turns"], [1])
                        self.assertEqual(reader.facts, original)

    def test_transfer_phrasings_and_singular_items(self):
        for q in ("What if I moved a bolt from blue to red?", "What if I moved one of the bolts from blue to red?",
                  "What if I transferred 1 bolt from the blue box into the red box?",
                  "Suppose I moved one from blue to red.", "Let’s say I moved one bolt from blue to red."):
            with self.subTest(q=q):
                answer, audit = self.pair().apply(q, 5)
                self.assertIn("8 bolts", answer)
                self.assertIn("5 bolts", answer)
                self.assertEqual(audit["calculation"], "9 − 1 = 8 · 4 + 1 = 5")

    def test_proposal_and_dependent_question_work_in_both_orders(self):
        for q in ("If I moved three bolts from blue to red, which would have more?",
                  "What if I moved 3 bolts from blue to red? Which one would have more?",
                  "Which box would have more if I moved 3 bolts from the blue box to the red box?"):
            with self.subTest(q=q):
                reader = self.pair()
                answer, audit = reader.apply(q, 5)
                self.assertIn("red box has more", answer)
                self.assertEqual(audit["calculation"], "max(6, 7) = 7")
                _, audit = reader.apply("What would the difference be?", 7)
                self.assertEqual(audit["calculation"], "7 − 6 = 1")
                self.assertEqual(audit["hypothetical"]["scenario_turn"], 5)
                self.assertNotIn("hypothetical", reader.apply(REAL, 9)[1])

    def test_counts_and_projection_in_one_turn_separate_setup_from_changes(self):
        reader = Memory()
        answer, audit = reader.apply(FACTS + " " + MOVE, 1)
        self.assertIn("7 bolts", answer)
        self.assertIn("6 bolts", answer)
        self.assertIn("only the facts", answer)
        self.assertEqual({f["value"] for f in audit["save_candidates"]}, {"4", "9", "95"})
        self.assertEqual(audit["source_turns"], [1])
        self.assertEqual(audit["hypothetical"]["scenario_turn"], 1)
        self.assertEqual(reader.apply("And together?", 3)[1]["calculation"], "7 + 6 = 13")
        self.assertEqual(reader.apply("How many bolts are in all boxes?", 5)[1]["calculation"], "4 + 9 + 95 = 108")

    def test_single_container_projection_cannot_widen_to_every_box(self):
        reader = Memory()
        reader.apply(FACTS, 1)
        reader.apply("What if I took one bolt out of the blue box?", 3)
        for i, q in enumerate(("How many would be left?", "How many bolts would it have?", "What's the total?")):
            answer, audit = reader.apply(q, 5 + i * 2)
            self.assertIn("8 bolts", answer)
            self.assertEqual(len(audit["facts"]), 1)
            self.assertEqual(audit["hypothetical"]["scenario_turn"], 3)
        self.assertEqual(reader.apply("What is the recorded total?", 11)[1]["calculation"], "9 = 9")

    def test_explicit_reality_ends_a_scenario_and_restores_the_original_pair(self):
        for q, expected in (("What’s the actual total?", "13 bolts"), ("What is the recorded total?", "13 bolts"),
                            ("What's the current total?", "13 bolts"), ("Which actually has more?", "9 bolts"),
                            ("How many are really in each?", "4 bolts"), ("What about the real counts?", "9 bolts"),
                            ("What's the original difference?", "5 bolts")):
            with self.subTest(q=q):
                reader = self.pair()
                reader.apply("What if I removed 7 bolts from blue?", 5)
                self.assertEqual(reader.apply("And together?", 7)[1]["calculation"], "2 + 4 = 6")
                answer, audit = reader.apply(q, 9)
                self.assertNotIn("hypothetical", audit)
                self.assertIn(expected, answer)
                _, follow = reader.apply("What's the difference?", 11)
                self.assertNotIn("hypothetical", follow)
                self.assertEqual(follow["calculation"], "9 − 4 = 5")

    def test_projection_and_named_recorded_lookup_are_distinct(self):
        reader = self.pair()
        reader.apply(MOVE, 5)
        for i, q in enumerate(("How many bolts would be left in the blue box?",
                               "How many would blue have then?", "How many bolts would each have?")):
            answer, audit = reader.apply(q, 7 + 2 * i)
            self.assertIn("7 bolts", answer)
            self.assertIn("hypothetical", audit)
        answer, audit = reader.apply("How many bolts are in the blue box?", 13)
        self.assertIn("9 bolts", answer)
        self.assertNotIn("hypothetical", audit)
        self.assertIsNone(reader.scenario)

    def test_unsupported_conditional_or_unrelated_tail_cannot_change_facts(self):
        for text in ("Did you assume I moved two bolts from the blue box to the red box.",
                     "I might have moved two bolts from the blue box to the red box.",
                     "Pretend I added four bolts to the blue box.", "What if I removed 2 bolts from red, write a note.",
                     "What if I moved two bolts from blue to red? How many nuts would each have?",
                     "What if I moved two bolts from blue to red and removed three more?"):
            with self.subTest(text=text):
                reader = self.pair()
                before = deepcopy(reader.facts)
                result = reader.apply(text, 5)
                self.assertEqual(reader.facts, before)
                self.assertIsNone(reader.scenario)
                if result:
                    self.assertNotIn("calculation", result[1])

    def test_two_direct_questions_and_a_proposal_replay_over_the_local_chat(self):
        engine = StandaloneREI(lambda: self.fail("Unexpected model request"))
        history = []
        for text, phrase in ((FACTS, "95 bolts"), (MOVE, "7 bolts"),
                             ("Which would have more?", "blue box"), ("What’s the difference?", "1 bolt"),
                             ("What are the recorded counts?", "9 bolts")):
            history.append(dict(role="user", content=text))
            result = engine.answer(history, mode="adaptive")
            self.assertIn(phrase, result["answer"])
            self.assertEqual(result["audit"]["model_calls"], 0)
            history.append(dict(role="assistant", content=result["answer"]))
