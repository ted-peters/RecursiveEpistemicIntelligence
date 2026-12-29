"""Compare group plans with independent searches through whole-item moves."""
from collections import deque
from itertools import product
import unittest

from rei0.conversation_memory import Memory
from rei0.memory_counts import Stock
from rei0.memory_distribution import _allocate


SETUP = "The red box has 4 bolts. The blue box has 9 bolts. The green box has 5 bolts."
SPLIT = "How can I split the bolts evenly across the red, blue and green boxes?"
ASK = "How many bolts should I move "
PREVIEW = "Preview this plan."


def reachable(start):
    """Breadth first over actual moves, including relays and reversals.

    Keep the spent amount in the state to compare plans under every cap.
    Moving more than the entire inventory is unnecessary for a direct plan.
    """
    queue = deque([(start, 0, 0)])
    seen = {(start, 0)}
    budget = sum(start)
    results = []
    while queue:
        state, spent, steps = queue.popleft()
        results.append((steps, spent, state))
        for i, count in enumerate(state):
            for j in range(len(state)):
                if i == j:
                    continue
                for n in range(1, min(count, budget - spent) + 1):
                    values = list(state)
                    values[i] -= n
                    values[j] += n
                    key = (tuple(values), spent + n)
                    if key not in seen:
                        seen.add(key)
                        queue.append((*key, steps + 1))
    return sorted(results)


class DistributionTests(unittest.TestCase):
    def test_all_small_starts_and_targets_against_whole_transfer_search(self):
        checked = 0
        for size in range(3, 6):
            for start in product(range(5), repeat=size):
                total = sum(start)
                if total > 4:
                    continue
                paths = reachable(start)
                floor, remainder = divmod(total, size)
                cases = [((floor,) * size, (floor + bool(remainder),) * size, None)]
                for target in sorted({row[2] for row in paths}):
                    cases.append((target, target, None))
                    low = tuple(max(0, v - (i % 2)) for i, v in enumerate(target))
                    high = tuple(v + (1 - i % 2) for i, v in enumerate(target))
                    cases.extend(((low, high, None), (low, high, max(0, total - 1))))
                for lower, upper, cap in cases:
                    checked += 1
                    expected = next(((n, cost) for n, cost, state in paths
                                     if (cap is None or cost <= cap) and
                                     all(a <= x <= b for a, x, b in zip(lower, state, upper))), None)
                    plan = _allocate(start, lower, upper, cap)
                    if expected is None:
                        self.assertIsNone(plan)
                        continue
                    final, moves = plan
                    self.assertEqual((len(moves), sum(m[2] for m in moves)), expected,
                                     (start, lower, upper, cap, plan))
                    values = list(start)
                    for i, j, n in moves:
                        self.assertNotEqual(i, j)
                        self.assertTrue(0 < n <= values[i])
                        values[i] -= n
                        values[j] += n
                    self.assertEqual(tuple(values), final)
                    self.assertTrue(all(a <= v <= b for a, v, b in zip(lower, final, upper)))
        self.assertEqual(checked, 25698)

    def ask(self, prompt, setup=SETUP):
        reader = Memory()
        reader.apply(setup, 1)
        text, audit = reader.apply(prompt, 3)
        return text, audit["goal"]

    def test_fewest_transfers_first_then_fewest_items_within_cap(self):
        setup = ("The red box has 0 bolts. The blue box has 5 bolts. "
                 "The green box has 2 bolts. The gold box has 1 bolt.")
        prompt = ASK + "so red has at least 1, blue has at least 2, green has exactly 0 and gold has at least 4"
        for cap, steps, amount in ((None, 2, 5), (5, 2, 5), (4, 3, 4)):
            tail = f" if I can move at most {cap} bolts" if cap else ""
            _, goal = self.ask(prompt + tail + "?", setup)
            self.assertEqual((len(goal["transfers"]), goal["amount"]), (steps, amount))
        message, goal = self.ask(prompt + " if I can move at most 3 bolts?", setup)
        self.assertEqual(goal["status"], "blocked")
        self.assertIn("at least 4 bolts", message)

    def test_single_rule_range_and_required_scope(self):
        for phrasing in ("so red has exactly 7", "so red has between 7 and 8", "to give red 7"):
            _, goal = self.ask(ASK + "among red, blue and green " + phrasing + "?")
            self.assertEqual((goal["amount"], len(goal["transfers"])), (3, 1))
            self.assertEqual(goal["changes"][0]["after"], 7)

    def test_combined_setup_and_plan_keeps_only_real_evidence(self):
        reader = Memory()
        text, audit = reader.apply(SETUP + " " + SPLIT, 1)
        self.assertEqual([row["value"] for row in audit["save_candidates"]], ["4", "9", "5"])
        self.assertEqual([r["after"] for r in audit["goal"]["changes"]], [6, 6, 6])
        self.assertIn("leaves 7 in the blue box", text)
        self.assertIn("brings the green box to 6", text)
        self.assertIsNone(reader.pair)
        self.assertIsNone(reader.scenario)
        self.assertEqual([f.value for f in reader.facts.values()], ["4", "9", "5"])

    def test_third_name_is_a_requirement_even_after_a_pair_conflict(self):
        reader = Memory()
        reader.apply(SETUP.replace("5 bolts", "95 bolts"), 1)
        reader.apply(ASK + "so red has at least 8 and blue has at least 6?", 3)
        _, audit = reader.apply(ASK + "so red has at least 7 and blue has at least 5 "
                                "and green has at most 20?", 5)
        goal = audit["goal"]
        self.assertEqual(goal["status"], "exact")
        self.assertEqual(goal["amount"], 75)
        self.assertEqual(goal["changes"][2]["after"], 20)
        self.assertIsNone(reader.pair)
        self.assertEqual(reader.apply("Use the suggested limits.", 7)[1]["goal"]["status"], "blocked")

    def test_even_split_moves_a_remainder_only_when_needed(self):
        _, goal = self.ask(SPLIT, SETUP.replace("9 bolts", "8 bolts"))
        self.assertEqual((goal["status"], goal["amount"]), ("closest", 2))
        self.assertEqual([r["after"] for r in goal["changes"]], [6, 6, 5])
        _, goal = self.ask(SPLIT, SETUP.replace("9 bolts", "5 bolts"))
        self.assertEqual((goal["status"], goal["transfers"]), ("already", []))

    def test_immediate_read_excludes_unselected_saved_and_chat_counts(self):
        for question in ("What is the total?", "How many bolts are in each box?"):
            for preview in (False, True):
                reader = Memory([(Stock("gold box", "bolts"), "8879")])
                reader.apply(SETUP + " The pink box has 2 bolts.", 1)
                reader.apply(SPLIT, 3)
                if preview:
                    reader.apply(PREVIEW, 5)
                answer, audit = reader.apply(question, 7)
                self.assertEqual(len(audit["facts"]), 3)
                self.assertFalse(audit["saved_sources"])
                self.assertNotRegex(answer, "gold|pink|8879")
                if "total" in question:
                    self.assertIn("18 bolts", answer)

    def test_ordinary_words_in_other_units_do_not_authorize_saved_lookups(self):
        reader = Memory([(Stock(name + " box", "bolts"), "7784") for name in ("red", "blue", "green")])
        reader.apply(SETUP.replace("bolts", "nuts"), 1)
        reply = reader.apply("How can I split the bolts evenly across red, blue and green?", 3)
        self.assertNotIn("7784", str(reply))
        self.assertIsNone(reader.plan)

    def test_large_balances_do_not_require_per_item_iteration(self):
        setup = "Bin A has 999999 clips. Bin B has 0 clips. Bin C has 0 clips."
        _, goal = self.ask("How can I divide the clips equally among bins A, B and C?", setup)
        self.assertEqual([r["after"] for r in goal["changes"]], [333333] * 3)
        self.assertEqual(goal["amount"], 666666)

    def test_impossible_bounds_explain_the_shortage_or_excess(self):
        for limits, phrase in (
                ("red has at least 7, blue has at least 7 and green has at least 7", "at least 21"),
                ("red has at most 5, blue has at most 5 and green has at most 5", "only 15"),
                ("red has at least 7 but at most 5, blue has 6 and green has 5", "at most 5")):
            message, goal = self.ask(ASK + "so " + limits + "?")
            self.assertIn(phrase, message)
            self.assertEqual(goal["status"], "blocked")
            self.assertNotIn("transfers", goal)

    def test_replanning_uses_projected_row_order_and_the_latest_step(self):
        reader = Memory()
        reader.apply(SETUP, 1)
        reader.apply(SPLIT, 3)
        reader.apply(PREVIEW, 5)
        _, audit = reader.apply(ASK + "so green has 7, red has 6 and blue has 5?", 7)
        self.assertEqual(audit["goal"]["transfers"],
                         [dict(source="blue box", destination="green box", amount=1)])
        _, audit = reader.apply(PREVIEW, 9)
        self.assertEqual([s["turn"] for s in audit["hypothetical"]["steps"]], [5, 5, 9])
        _, audit = reader.apply("Then move one back.", 11)
        self.assertEqual([c["after"] for c in audit["hypothetical"]["changes"]], [6, 6, 6])
        answer, _ = reader.apply("How many bolts are in each box?", 13)
        self.assertEqual(answer.count("would have 6 bolts"), 3)
        _, audit = reader.apply("What are the recorded counts?", 15)
        self.assertEqual([f["entries"][0]["value"] for f in audit["facts"]], ["4", "9", "5"])
