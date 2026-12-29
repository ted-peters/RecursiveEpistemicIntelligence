"""Pairwise stock questions should never expand to every known container."""
from itertools import permutations
import json
import unittest

from rei0.conversation_memory import Memory
from rei0.local_ai import StandaloneREI
from rei0.memory_counts import Stock, request
from rei0.saved_memory import decode


BLUE = "bolts in the blue box"
RED = "bolts in the red box"
PAIR = "How many bolts are in the blue and red boxes combined?"
COMPARE = "Which has more bolts, the blue box or the red box?"
PROFILE = {BLUE: "8", RED: "5", "bolts in the yellow box": "90", "washers in the green bin": "40"}


class NamedCountTests(unittest.TestCase):
    def ask(self, *user_texts, saved=PROFILE, status="current"):
        chat = []
        for text in user_texts:
            if chat:
                chat.append(dict(role="assistant", content="The red box holds 100 bolts."))
            chat.append(dict(role="user", content=text))
        facts = decode([dict(label=k, value=v) for k, v in saved.items()])
        result = StandaloneREI(lambda: self.fail("Unexpected model use")).answer(
            chat, mode="adaptive", saved_facts=facts)
        self.assertEqual(result["audit"]["model_calls"], 0)
        self.memory = result["audit"]["conversation_memory"]
        self.assertEqual(self.memory["status"], status)
        self.assertNotRegex(json.dumps(result), "yellow box|washers")
        if status != "current":
            self.assertNotIn("calculation", self.memory)
        return result["answer"]

    def test_shared_and_explicit_names_limit_audit_and_preserve_order(self):
        for question in (PAIR, "How many bolts do we have across the blue and red boxes?",
                         "How many bolts do the blue and red boxes contain together?",
                         "What's the combined total of bolts in the blue box and the red box?",
                         "What's the total in the blue and red boxes?"):
            with self.subTest(question=question):
                self.assertIn("13 bolts", self.ask(question))
                self.assertEqual(self.memory["saved_sources"], [BLUE, RED])
                self.assertEqual(self.memory["source_turns"], [])
                self.assertEqual(self.memory["calculation"], "8 + 5 = 13")
        self.ask("What is the total number of bolts in the red box and the blue box?")
        self.assertEqual(self.memory["calculation"], "5 + 8 = 13")
        self.assertEqual(self.memory["saved_sources"], [RED, BLUE])

    def test_mixed_containers_carry_only_related_saved_and_chat_values(self):
        answer = self.ask("The green bin has 1 bolt.", "I added 2 bolts to the blue box.",
                          "The orange bin has 13 bolts.",
                          "How many bolts are there in the blue box and the green bin altogether?")
        self.assertIn("11 bolts", answer)
        self.assertEqual(self.memory["source_turns"], [1, 3])
        self.assertEqual(self.memory["saved_sources"], [BLUE])
        self.assertEqual(self.memory["calculation"], "10 + 1 = 11")

    def test_shared_prefix_for_lettered_containers_and_zero(self):
        self.assertIn("1 clip.", self.ask("Bin A has 0 clips.", "Bin B has one clip.",
                                          "Bin C holds six clips.", "How many clips in bins A and B?",
                                          saved={}))
        self.assertEqual(self.memory["source_turns"], [1, 3])
        self.assertEqual(self.memory["calculation"], "0 + 1 = 1")

    def test_orders_and_shared_names_across_all_nine_container_types(self):
        nouns = {"box": "boxes", "bin": "bins", "bag": "bags", "jar": "jars", "basket": "baskets",
                 "drawer": "drawers", "crate": "crates", "shelf": "shelves", "tray": "trays"}
        for noun, plural in nouns.items():
            for prefix in (True, False):
                labels = ("a", "b", "c") if prefix else ("blue-green", "north", "east")
                values = dict(zip(labels, (0, 5, 21)))
                keys = {x: Stock(f"{noun} {x}" if prefix else f"{x} {noun}", "pins") for x in labels}
                saved = [(keys[x], str(values[x])) for x in labels]
                for a, b in permutations(labels, 2):
                    for op in ("total", "more", "fewer"):
                        joiner = " and " if op == "total" else " or "
                        pair = a + joiner + b
                        scope = f"{plural} {pair}" if prefix else f"{pair} {plural}"
                        question = f"How many pins in {scope}?" if op == "total" else f"Which has {op} pins, {scope}?"
                        with self.subTest(question=question):
                            _, audit = Memory(saved).apply(question, 1)
                            self.assertEqual(audit["saved_sources"], [keys[a].label, keys[b].label])
                            expected = {"more": max, "fewer": min, "total": sum}[op]([values[a], values[b]])
                            self.assertTrue(audit["calculation"].endswith(f" = {expected}"))

    def test_comparison_and_ties_ignore_other_places_and_follow_corrections(self):
        self.assertIn("blue box", self.ask(COMPARE))
        self.assertEqual(self.memory["calculation"], "max(8, 5) = 8")
        self.assertIn("blue box", self.ask("Which holds more bolts, the blue or the red box?"))
        self.assertIn("red box", self.ask("Which box has fewer bolts: the blue box or the red box?"))
        self.assertEqual(self.memory["calculation"], "min(8, 5) = 5")
        self.assertIn("Tie", self.ask("The red box holds 6 bolts.", "Correction: the red box has 8 bolts.",
                                      COMPARE))
        self.assertEqual(self.memory["saved_sources"], [BLUE])
        self.assertEqual(self.memory["source_turns"], [3])

    def test_ambiguous_units_and_duplicate_operands_ask_before_calculating(self):
        for question in ("Which has more bolts, the red box or the red box?",
                         "How many bolts in the red and red boxes?",
                         "How many more bolts are in the red box than in the red box?",
                         "Which box has more bolts, the red box or the green bin?",
                         "How many bolts in the red or blue boxes?"):
            with self.subTest(question=question):
                self.assertIn("?", self.ask(question, status="unknown"))
                self.assertEqual(self.memory["facts"], [])
        self.assertIn("Which item", self.ask("The red box has 2 nuts.",
                                              "What's the total in the blue and red boxes?", status="unknown"))
        self.assertIn("13 bolts", self.ask("The red box has 2 nuts.", PAIR))

    def test_no_zero_assumption_for_an_absent_place_or_wrong_unit(self):
        for question in ("How many bolts in the red and purple boxes?",
                         "Which has fewer bolts, the blue box or the green bin?"):
            with self.subTest(question=question):
                self.assertIn("How many bolts", self.ask(question, status="unknown"))
        self.assertIn("each container", self.ask("How many pins in the red and blue boxes?", status="unknown"))

    def test_withdrawn_uncertain_and_conflicting_counts_do_not_revert_to_saved(self):
        self.assertIn("withdrew", self.ask("Forget the red box.", PAIR, status="withdrawn"))
        self.assertEqual(self.memory["source_turns"], [1])
        self.ask("The red box has some bolts.", COMPARE, status="unknown")
        self.assertIn("conflicting", self.ask("The red box has 3 bolts.", "The red box has 7 bolts.",
                                               PAIR, status="conflict"))
        self.assertEqual(self.memory["source_turns"], [1, 3])
        self.assertEqual(self.memory["saved_sources"], [BLUE])

    def test_do_not_capture_unrelated_or_incompletely_parsed_questions(self):
        for question in (PAIR, COMPARE):
            self.assertIsNone(request(question.lower().rstrip("?"), []))
        for text in ("how many bolts are in the blue and red boxes if i remove two",
                     "suppose the blue and red boxes contain 2 bolts each",
                     "how many bolts are in each and every box",
                     "how many bolts are in the blue and red box",
                     "how many bolts are in the blue and red boxes per hour",
                     "how many bolts are in the blue box and the red box and the orange box"):
            self.assertIsNone(request(text, [Stock("blue box", "bolts")]))
