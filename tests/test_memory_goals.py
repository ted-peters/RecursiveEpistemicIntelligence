"""Independent transfer enumeration plus end-to-end Adaptive planning examples."""
from itertools import product
import unittest

from rei0.conversation_memory import Memory
from rei0.local_ai import StandaloneREI
from rei0.memory_counts import Stock
from rei0.memory_goals import Goal


PAIR = "The red box has 4 bolts. The blue box has 9 bolts."
BALANCE = "How many bolts should I move to make them equal?"
PREVIEW = "Preview this plan."


def enumerate_moves(goal, before):
    """Try every legal split and rank by distance, then by number of items moved."""
    total = sum(before)
    candidates = []
    for first in range(total + 1):
        after = first, total - first
        delta = first - before[0]
        if delta and goal.source is not None and after[goal.source] > before[goal.source]:
            continue
        if goal.limit is not None and abs(delta) > goal.limit:
            continue
        a, b = after[goal.focus], after[1 - goal.focus]
        if goal.kind == "target":
            distance = abs(a - goal.target)
        elif goal.kind == "lead":
            distance = abs(a - b - goal.target)
        else:
            distance = abs(a - b)
        candidates.append((distance, abs(delta), after))
    return min(candidates)


class GoalTests(unittest.TestCase):
    def test_minimum_transfer_matches_every_legal_split_on_small_inventories(self):
        keys = (Stock("box a", "clips"), Stock("box b", "clips"))
        goals = [("equal", 0, 0), *product(("lead", "target"), range(14), range(2))]
        for before, spec, source, cap in product(product(range(7), repeat=2), goals,
                                                  (None, 0, 1), (None, 0, 1, 4)):
            goal = Goal(keys, *spec, source, cap)
            distance, moved, after = enumerate_moves(goal, before)
            winner = goal.solve(before)
            status = "closest" if distance else "exact" if moved else "already"
            self.assertEqual((winner.status, winner.amount), (status, moved), (goal, before))
            self.assertEqual(bool(winner.reason), bool(distance), (goal, before))
            if moved:
                self.assertEqual(before[winner.source] - moved, after[winner.source], (goal, before))

    def ask(self, question, setup=PAIR):
        reader = Memory()
        reader.apply(setup, 1)
        answer, audit = reader.apply(question, 3)
        return answer, audit["goal"]

    def test_equivalent_balance_goals_resolve_to_the_same_minimum(self):
        for question in (BALANCE, "How many bolts would I need to move to make the counts equal?",
                         "How many should I move so both boxes have the same number?",
                         "How can I balance the two boxes?", "Can I make them equal by moving bolts?",
                         "How many bolts do we need to transfer between red and blue to make them equal?",
                         "How many bolts should we move to make the red and blue boxes even?"):
            with self.subTest(question=question):
                answer, goal = self.ask(question)
                self.assertEqual((goal["status"], goal["source"], goal["amount"]), ("closest", "blue box", 2))
                self.assertIn("13 is odd", answer)
                self.assertIn("difference of 1 bolt", answer)

    def test_target_and_lead_can_require_opposite_directions(self):
        for query, kind, source, amount in (
                ("so red has 1 bolt", "target", "red box", 3),
                ("so red has exactly 1 more bolt than blue", "lead", "blue box", 3),
                ("to give the blue box eleven bolts", "target", "red box", 2),
                ("so the red box ends up with 3 more than the blue box", "lead", "blue box", 4)):
            with self.subTest(query=query):
                _, goal = self.ask("How many bolts must I move " + query + "?")
                self.assertEqual((goal["kind"], goal["source"], goal["amount"]), (kind, source, amount))
                self.assertEqual(goal["status"], "exact")

    def test_a_binding_cap_changes_the_recommendation_but_a_nonbinding_cap_does_not(self):
        for cap, expected in ((0, 0), (1, 1), (2, 2), (8, 2)):
            question = BALANCE[:-1] + f" if I can move at most {cap} bolts?"
            answer, goal = self.ask(question)
            self.assertEqual(goal["limit"], cap)
            self.assertEqual(goal["amount"], expected)
            self.assertEqual("transfer limit" in answer, cap < 2)
            self.assertIn("odd", answer)

    def test_shortfall_and_direction_do_not_create_items(self):
        answer, goal = self.ask("How many bolts should I move from red to blue so red has 20?")
        self.assertEqual((goal["status"], goal["amount"]), ("closest", 0))
        self.assertIn("13 bolts", answer)
        self.assertIn("direction", answer)
        answer, goal = self.ask("How many bolts should I move so red has 20?")
        self.assertEqual([r["after"] for r in goal["changes"]], [13, 0])
        self.assertIn("Only 13", answer)

    def test_explicit_pair_can_select_two_places_among_many(self):
        setup = PAIR + " The green box has 11 bolts."
        for question in ("How can I balance the green and blue boxes?",
                         "How many bolts should I move between the green box and the blue box to make them equal?",
                         "How many bolts should I transfer from green to blue so blue has 10?"):
            answer, goal = self.ask(question, setup)
            self.assertNotIn("red box", answer)
            self.assertEqual((goal["source"], goal["destination"], goal["amount"]),
                             ("green box", "blue box", 1))
            self.assertEqual([r["after"] for r in goal["changes"]], [10, 10])

    def test_ambiguous_or_mismatched_names_are_never_guessed(self):
        for question, setup in (
                ("How many bolts should I move from red to blue to make them equal?", PAIR + " Box red has 5 bolts."),
                ("How many bolts should I move from red to the red bin to make them equal?", PAIR),
                ("How many bolts should I move to make the two jars equal?", PAIR),
                ("How many should I move to make them equal?", PAIR + " The blue box has 2 nails."),
                ("How many bolts should I move from red to blue so red has 2 more than green?", PAIR)):
            with self.subTest(question=question):
                _, goal = self.ask(question, setup)
                self.assertEqual(goal, {"status": "blocked", "goal_turn": 3})

    def test_large_counts_and_empty_containers(self):
        for n in (0, 1, 2, 999998, 999999):
            _, goal = self.ask("How many clips should I move to make the bins equal?",
                               f"Bin A has {n} clips. Bin B has 0 clips.")
            self.assertEqual(goal["amount"], n // 2)
            self.assertEqual([r["after"] for r in goal["changes"]], [n - n//2, n//2])

    def test_full_conversation_uses_the_projection_only_after_preview(self):
        history = []
        engine = StandaloneREI(lambda: self.fail("Unexpected model access"))

        def send(text):
            history.append(dict(role="user", content=text))
            reply = engine.answer(history, mode="adaptive")
            history.append(dict(role="assistant", content=reply["answer"]))
            self.assertEqual(reply["audit"]["model_calls"], 0)
            return reply["audit"]["conversation_memory"]

        send(PAIR)
        self.assertEqual(send(BALANCE)["goal"]["amount"], 2)
        self.assertEqual(send("What's the difference?")["calculation"], "9 − 4 = 5")
        send(BALANCE)
        self.assertEqual(send(PREVIEW)["hypothetical"]["scenario_turn"], 9)
        self.assertEqual(send("What's the difference?")["calculation"], "7 − 6 = 1")
        plan = send("How many bolts should I move so red has 3 more than blue?")
        self.assertEqual(plan["goal"]["amount"], 2)
        self.assertEqual(plan["goal"]["scenario_turn"], 9)
        self.assertEqual(plan["calculation"], "7 − 2 = 5 · 6 + 2 = 8 · 8 − 5 = 3")
        projection = send(PREVIEW)["hypothetical"]
        self.assertEqual([s["turn"] for s in projection["steps"]], [9, 15])
        self.assertEqual(send("What changed since step 1?")["calculation"], "5 − 7 = −2 · 8 − 6 = 2")
        self.assertEqual(send("Undo the last step.")["hypothetical"]["scenario_turn"], 9)
        self.assertEqual(send("What's the actual difference?")["calculation"], "9 − 4 = 5")
