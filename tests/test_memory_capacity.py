"""Check trip optimization against a search which allows relays and reversals."""
from collections import deque
from itertools import product
import unittest

from rei0.conversation_memory import Memory
from rei0.memory_capacity import allocate
from rei0.memory_counts import Stock
from rei0.memory_distribution import Distribution, _allocate
from rei0.memory_hypothetical import Blocked
from test_memory_preferences_safety import QUESTION, SETUP
from test_memory_limits_safety import CHECK


def reachable(start, capacity):
    # At a fixed trip count and inventory we need only the least movement.
    # A later arrival cannot improve a state reached more cheaply and earlier.
    queue = deque([(start, 0, 0)])
    best = {start: 0}
    while queue:
        state, steps, amount = queue.popleft()
        yield state, steps, amount
        for i, available in enumerate(state):
            for j in range(len(state)):
                if i == j:
                    continue
                for load in range(1, min(available, capacity) + 1):
                    values = list(state)
                    values[i] -= load
                    values[j] += load
                    target = tuple(values)
                    cost = amount + load
                    if target not in best or cost < best[target]:
                        best[target] = cost
                        queue.append((target, steps + 1, cost))


class CapacityTests(unittest.TestCase):
    def verify(self, start, lo, hi, limit, capacity, options):
        actual = allocate(start, lo, hi, limit, capacity)
        case = start, lo, hi, limit, capacity
        if not options:
            self.assertIsNone(actual, case)
            return
        self.assertIsNotNone(actual, case)
        endpoints = min(options), min(options, key=lambda p: p[::-1])
        for (after, moves), score in zip(actual, endpoints, strict=True):
            self.assertEqual((len(moves), sum(v for _, _, v in moves)), score, case)
            self.assertTrue({i for i, _, _ in moves}.isdisjoint(j for _, j, _ in moves))
            state = list(start)
            for i, j, value in moves:
                self.assertTrue(0 < value <= min(capacity, state[i]), case)
                state[i] -= value
                state[j] += value
            self.assertEqual(after, tuple(state), case)
            self.assertTrue(all(a <= v <= b for a, v, b in zip(lo, after, hi)), case)
        # The budget, deadline and rate readers need a complete set of
        # undominated options, even if the user asks for just one of them.
        self.assertTrue(all(any(x <= n and y <= q for x, y in endpoints) for n, q in options), case)
        self.assertLessEqual(endpoints[1][0] - endpoints[0][0], 1, case)

    def test_exact_and_interval_goals_vs_search(self):
        checked = 0
        for start in ((5, 0, 1), (0, 1, 5, 2), (0, 4, 2, 0, 1), (3, 0, 3, 0, 1)):
            total = sum(start)
            for capacity in (1, 2, 3, 5):
                paths = list(reachable(start, capacity))
                exact = {}
                for state, n, q in paths:
                    exact.setdefault(state, set()).add((n, q))
                for state, scores in exact.items():
                    self.verify(start, state, state, None, capacity, scores)
                    checked += 1
                # Include mandatory and optional donors and recipients, and
                # a mix of loose and fixed stock on both sides of a route.
                for ranges in product(((0, total), (0, 0), (1, 2), (3, total)), repeat=len(start)):
                    lo, hi = zip(*ranges)
                    possible = {(n, q) for state, n, q in paths
                                if all(a <= x <= b for (a, b), x in zip(ranges, state))}
                    if not possible:
                        continue
                    minimum = min(q for n, q in possible)
                    for limit in (None, minimum, minimum - 1 if minimum else 0):
                        allowed = {p for p in possible if limit is None or p[1] <= limit}
                        self.verify(start, lo, hi, limit, capacity, allowed)
                        checked += 1
        self.assertGreater(checked, 10000)

    def test_reassigning_loads_beats_splitting_the_old_route(self):
        start = (0, 1, 5, 10)
        target = (4,) * 4
        _, previous = _allocate(start, target, target)
        self.assertEqual(sum((q + 1) // 2 for _, _, q in previous), 5)
        self.verify(start, target, target, None, 2, {(4, 7)})

    def test_large_counts_and_a_binding_total_limit(self):
        scale = 100000
        start = (0, 5 * scale, 2 * scale, scale)
        lo = (scale, 2 * scale, 0, 4 * scale)
        hi = (8 * scale, 8 * scale, 0, 8 * scale)
        for limit in (None, 400000, 499999, 500000):
            self.verify(start, lo, hi, limit, 300000,
                        {(3, 400000), (2, 500000)} if limit in (None, 500000) else {(3, 400000)})
        self.assertIsNone(allocate(start, lo, hi, None, 1))

    def test_invalid_capacities_cannot_bypass_the_fast_path(self):
        keys = tuple(Stock(name + " box", "bolts") for name in ("red", "blue", "gold"))
        for value in (0, False, True, 2.5, "2", 1000000, -1):
            for before in ((2, 2, 2), (4, 1, 1)):
                self.assertIsInstance(Distribution(keys, capacity=value).solve(before), Blocked)
                with self.assertRaises(ValueError):
                    allocate(before, (2,) * 3, (2,) * 3, None, value)

    def test_resource_checks_and_preferences_on_either_side_of_capacity(self):
        load = "with a capacity of 2 items per trip"
        for clause, expected in (("prioritizing fewer items", {"preference": "items"}),
                                 ("at $1 per transfer and $2 per item", {"preference": "transfers"}),
                                 ("with " + CHECK.removeprefix("Check ").rstrip("."), {"status": "conflict"})):
            for first, second in ((load, clause), (clause, load)):
                question = f"{QUESTION[:-1]} {first} {second}?"
                reader = Memory()
                reader.apply(SETUP, 1)
                _, result = reader.apply(question, 3)
                goal = result["goal"]
                self.assertEqual(goal.get("capacity"), 2, question)
                self.assertTrue(expected.items() <= goal.items(), question)
                if "per transfer" in clause:
                    totals = (goal["estimate"] if clause.startswith("at ") else goal["limits"]["cost"])["totals"]
                    self.assertEqual(totals, [1100, 1100])

    def test_grouped_itinerary_numbers_and_final_partial_load(self):
        reader = Memory()
        reader.apply("The red box has 33 bolts. The blue box has 0 bolts. The green box has 0 bolts.", 1)
        answer, plan = reader.apply("How can I split the bolts evenly across the red, blue and green boxes "
                                    "if I can carry at most two bolts per trip?", 3)
        self.assertIn("1–5. Move 2 bolts from the red box to the blue box on each trip.", answer)
        self.assertIn("6. Move 1 bolt from the red box to the blue box.", answer)
        self.assertIn("7–11. Move 2 bolts from the red box to the green box on each trip.", answer)
        self.assertIn("12. Move 1 bolt from the red box to the green box.", answer)
        self.assertEqual(len(plan["goal"]["transfers"]), 12)
        _, preview = reader.apply("Preview this plan.", 5)
        self.assertEqual(len(preview["hypothetical"]["steps"]), 12)
