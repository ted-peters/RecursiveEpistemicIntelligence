"""Check the arithmetic, scope and user-visible history of a sequence of changes."""
from copy import deepcopy
from itertools import product
import unittest

from rei0.conversation_memory import Memory
from rei0.local_ai import StandaloneREI


SETUP = "The red box has 4 bolts. The blue box has 9 bolts."
MOVE = "What if I moved two bolts from blue to red?"


class ScenarioStepTests(unittest.TestCase):
    def start(self, question=MOVE):
        reader = Memory()
        reader.apply(SETUP, 1)
        reader.apply(question, 3)
        return reader

    def test_chained_transfers_conserve_the_total_even_at_zero(self):
        for kind in ("box", "bin", "bag", "jar", "basket", "drawer", "crate", "shelf", "tray"):
            for a, b in product((0, 1, 5), (0, 1, 7)):
                with self.subTest(kind=kind, a=a, b=b):
                    reader = Memory()
                    reader.apply(f"The east {kind} has {a} clips. The west {kind} has {b} clips.", 1)
                    originals = deepcopy(reader.facts)
                    reader.apply(f"What if I moved {a} clips from east to west?", 3)
                    _, audit = reader.apply(f"Then move {a+b} back.", 5)
                    trial = audit["hypothetical"]
                    self.assertEqual([s["turn"] for s in trial["steps"]], [3, 5])
                    self.assertEqual([s["place"] for s in trial["steps"]], ["east " + kind, "west " + kind])
                    self.assertEqual(trial["changes"], [
                        dict(place="east " + kind, before=a, after=a+b),
                        dict(place="west " + kind, before=b, after=0)])
                    self.assertEqual(audit["source_turns"], [1])
                    self.assertEqual(reader.apply("And together?", 7)[1]["calculation"], f"{a+b} + 0 = {a+b}")
                    self.assertEqual(reader.facts, originals)

    def test_repeated_back_means_reverse_the_last_transfer(self):
        for message in ("Then move one back.", "Next, transfer a bolt back.", "And then I moved 1 bolt back.",
                        "What if we then put one back?", "In that scenario, move one bolt back."):
            with self.subTest(message=message):
                reader = self.start()
                _, audit = reader.apply(message, 5)
                self.assertEqual(audit["calculation"], "6 − 1 = 5 · 7 + 1 = 8")
                _, audit = reader.apply("Then move two back.", 7)
                self.assertEqual(audit["calculation"], "8 − 2 = 6 · 5 + 2 = 7")
                self.assertEqual([s["place"] for s in audit["hypothetical"]["steps"]],
                                 ["blue box", "red box", "blue box"])

    def test_one_conditional_question_in_either_order_does_not_add_a_step(self):
        for message in ("What if I then moved six bolts from red to blue, which would have more?",
                        "Which would have more if I then moved six bolts from red to blue?",
                        "Then move six bolts from red to blue? Which would have more?",
                        "Then move six from red to blue and which would have more?"):
            with self.subTest(message=message):
                reader = self.start()
                answer, audit = reader.apply(message, 5)
                self.assertIn("blue box has more", answer)
                self.assertEqual(audit["calculation"], "max(13, 0) = 13")
                self.assertEqual(reader.apply("Then add them up.", 7)[1]["calculation"], "13 + 0 = 13")
                _, audit = reader.apply("Then undo the last step.", 9)
                self.assertEqual(audit["hypothetical"]["scenario_turn"], 3)
                self.assertEqual(audit["calculation"], "9 − 2 = 7 · 4 + 2 = 6")

    def test_mixed_actions_can_be_compared_with_any_earlier_step(self):
        reader = self.start()
        reader.apply("Then add 3 bolts to the red box.", 5)
        reader.apply("Then remove 1 bolt from blue.", 7)
        reader.apply("Then transfer 4 bolts from red into blue.", 9)
        for turn, text, step, equation in (
                (11, "What changed since step 1?", 1, "10 − 7 = 3 · 5 − 6 = −1"),
                (13, "Compare with the second step.", 2, "10 − 7 = 3 · 5 − 9 = −4"),
                (15, "What changed since the previous step?", 3, "10 − 6 = 4 · 5 − 9 = −4")):
            answer, audit = reader.apply(text, turn)
            self.assertIn(f"step {step} to step 4", answer)
            self.assertEqual(audit["operation"], "compare_steps")
            self.assertEqual(audit["calculation"], equation)
            self.assertEqual(audit["hypothetical"]["compare_step"], step)
            self.assertEqual([s["turn"] for s in audit["hypothetical"]["steps"]], [3, 5, 7, 9])
        _, audit = reader.apply("What's the difference?", 17)
        self.assertEqual(audit["calculation"], "10 − 5 = 5")
        self.assertNotIn("compare_step", audit["hypothetical"])

    def test_zero_net_change_compares_as_unchanged_and_keeps_both_rows(self):
        reader = self.start()
        reader.apply("Then add a bolt to red.", 5)
        reader.apply("Then take one out of red.", 7)
        answer, audit = reader.apply("What’s changed since the first step?", 9)
        self.assertEqual(answer.count("would still have"), 2)
        self.assertEqual(audit["calculation"], "7 − 7 = 0 · 6 − 6 = 0")
        self.assertEqual(reader.apply("What's the actual difference?", 11)[1]["calculation"], "9 − 4 = 5")
        self.assertIsNone(reader.scenario)

    def test_single_quantity_rewind_returns_to_the_correct_record(self):
        reader = self.start("What if I added five bolts to the red box?")
        reader.apply("Then take nine from red.", 5)
        self.assertIn("0 bolts", reader.apply("How many would it have?", 7)[0])
        reader.apply("After that, put 1 into red.", 9)
        self.assertIn("1 bolt", reader.apply("How many would it have?", 11)[0])
        self.assertIn("0 bolts", reader.apply("Go back one step.", 13)[0])
        self.assertIn("9 bolts", reader.apply("Undo.", 15)[0])
        answer, audit = reader.apply("Undo the last step.", 17)
        self.assertIn("red box has 4 bolts", answer)
        self.assertNotIn("blue box", answer)
        self.assertNotIn("hypothetical", audit)

    def test_real_correction_and_new_proposal_follow_the_actual_records(self):
        reader = self.start()
        reader.apply("Then add 9 to blue.", 5)
        self.assertIn("6 bolts", reader.apply("I removed 3 bolts from the blue box.", 7)[0])
        reader.apply(MOVE, 9)
        _, audit = reader.apply("Then add 1 bolt to red.", 11)
        self.assertEqual(audit["source_turns"], [1, 7])
        self.assertEqual([c["after"] for c in audit["hypothetical"]["changes"]], [4, 7])
        self.assertEqual([s["turn"] for s in audit["hypothetical"]["steps"]], [9, 11])

    def test_long_chain_fits_the_adaptive_history_limit(self):
        engine = StandaloneREI(lambda: self.fail("Unexpected model request"))
        history = []
        questions = [SETUP + " " + MOVE] + ["Then add one bolt to red."] * 21
        questions += ["What changed since step 11?", "Back to reality."]
        for i, message in enumerate(questions):
            history.append(dict(role="user", content=message))
            result = engine.answer(history, mode="adaptive")
            self.assertEqual(result["audit"]["model_calls"], 0)
            audit = result["audit"]["conversation_memory"]
            if i == 0:
                self.assertEqual({f["value"] for f in audit["save_candidates"]}, {"9", "4"})
            else:
                self.assertNotIn("save_candidates", audit)
            if i == 22:
                self.assertEqual(audit["calculation"], "7 − 7 = 0 · 27 − 16 = 11")
                self.assertEqual([s["turn"] for s in audit["hypothetical"]["steps"]], list(range(1, 44, 2)))
            history.append(dict(role="assistant", content=result["answer"]))
        self.assertNotIn("hypothetical", audit)
        self.assertIn("red box has 4 bolts", result["answer"])
