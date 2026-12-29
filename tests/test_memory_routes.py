"""Exhaustive directed networks and non-dominated route choices."""
from collections import deque
from itertools import permutations, product
import unittest

from rei0.conversation_memory import Memory
from rei0.memory_routes import Issue, solve
from test_memory_routes_ui import FIVE, TRADE, DETOUR


def reachable(start, edges, capacity):
    """Enumerate individual loads including cycles and split deliveries.

    Keep movement as a separate dimension. An efficient plan needs no
    positive cycle, so no item needs to visit a place twice.
    """
    ceiling = (len(start) - 1) * sum(start)
    queue = deque([(start, 0, 0)])
    seen = {(start, 0)}
    while queue:
        state, steps, spent = queue.popleft()
        yield state, steps, spent
        for i, j in edges:
            for n in range(1, min(state[i], capacity, ceiling - spent) + 1):
                new = list(state)
                new[i] -= n
                new[j] += n
                key = (tuple(new), spent + n)
                if key not in seen:
                    queue.append((key[0], steps + 1, key[1]))
                    seen.add(key)


class RouteTests(unittest.TestCase):
    def check(self, start, low, high, blocked, capacity, limit, scores):
        case = start, low, high, blocked, capacity, limit
        paths = solve(*case, "ABCDE")
        if not scores:
            self.assertIsInstance(paths, Issue, case)
            self.assertEqual(paths.reason, "disconnected", case)
            return
        minimum = min(q for _, q in scores)
        if limit is not None and minimum > limit:
            self.assertIsInstance(paths, Issue, case)
            self.assertEqual((paths.reason, paths.minimum), ("movement_limit", minimum), case)
            return
        expected = []
        for steps, amount in sorted(scores):
            if limit is not None and amount > limit:
                continue
            if not expected or expected[-1][1] > amount:
                expected.append((steps, amount))
        self.assertNotIsInstance(paths, Issue, case)
        self.assertEqual([(len(p), sum(m[2] for m in p)) for _, p in paths], expected, case)
        for after, moves in paths:
            state = list(start)
            for i, j, amount in moves:
                self.assertNotIn((i, j), blocked, case)
                self.assertNotEqual(i, j)
                self.assertTrue(0 < amount <= min(capacity, state[i]), case)
                state[i] -= amount
                state[j] += amount
            self.assertEqual(after, tuple(state), case)
            self.assertTrue(all(a <= x <= b for a, x, b in zip(low, state, high)), case)

    def test_every_three_place_network_start_and_exact_goal_with_three_items(self):
        edges = tuple(permutations(range(3), 2))
        stocks = [v for v in product(range(4), repeat=3) if sum(v) == 3]
        checked = 0
        for bits in product((0, 1), repeat=len(edges)):
            blocked = tuple(link for link, bit in zip(edges, bits) if bit)
            allowed = set(edges) - set(blocked)
            for capacity, start in product((1, 2, 3), stocks):
                possible = {end: set() for end in stocks}
                for state, steps, spent in reachable(start, allowed, capacity):
                    possible[state].add((steps, spent))
                for end, scores in possible.items():
                    self.check(start, end, end, blocked, capacity, None, scores)
                    checked += 1
        self.assertEqual(checked, 19200)

    def test_mixed_final_bounds_and_item_limits(self):
        checked = 0
        for start in ((4, 0, 1, 0), (0, 3, 1, 1, 0)):
            n = len(start)
            ring = {(i, (i + 1) % n) for i in range(n)}
            for edges in (ring, ring | {(2, 1), (1, 0), (3, 1)}, ring - {(1, 2)}):
                blocked = tuple(sorted(set(permutations(range(n), 2)) - edges))
                for capacity in (1, 3):
                    paths = list(reachable(start, edges, capacity))
                    for ranges in product(((0, sum(start)), (0, 0), (2, 3)), repeat=n):
                        low, high = zip(*ranges)
                        if not sum(low) <= sum(start) <= sum(high):
                            continue
                        scores = {(s, q) for state, s, q in paths
                                  if all(a <= v <= b for a, b, v in zip(low, high, state))}
                        for limit in (None, 5):
                            self.check(start, low, high, blocked, capacity, limit, scores)
                            checked += 1
        self.assertGreater(checked, 2000)

    def offer(self):
        reader = Memory()
        for n, text in enumerate((FIVE, TRADE, DETOUR), 1):
            answer, audit = reader.apply(text, n)
        self.assertEqual([(r["steps"], r["amount"]) for r in audit["goal"]["options"]],
                         [(2, 7), (3, 6), (4, 5)])
        return reader

    def test_middle_route_is_the_only_feasible_path(self):
        reader = self.offer()
        text = ("Check a budget of $15 and a deadline of 9 minutes at $1 per transfer and $2 per item, "
                "2 minutes per transfer and 30 seconds per item.")
        answer, audit = reader.apply(text, 4)
        goal = audit["goal"]
        self.assertIn("I recommend route 2.", answer)
        self.assertEqual(goal["limits"]["cost"]["totals"], [1600, 1500, 1400])
        self.assertEqual(goal["limits"]["time"]["totals"], [450, 540, 630])
        self.assertEqual(goal["limits"]["fits"], [False, True, False])
        self.assertEqual(goal["preference"], "route_2")
        _, preview = reader.apply("Preview this plan.", 5)
        self.assertEqual(sum(s["amount"] for s in preview["hypothetical"]["steps"]), 6)

    def test_numbered_selection_applies_only_to_the_displayed_route_list(self):
        for number, key in enumerate(("transfers", "route_2", "items"), 1):
            reader = self.offer()
            _, result = reader.apply(f"Choose route {number}.", 4)
            self.assertEqual(result["goal"]["preference"], key)
            self.assertEqual(len(result["goal"]["transfers"]), number + 1)
            _, check = reader.apply("Check a budget of $40 at $1 per transfer and $2 per item.", 5)
            self.assertEqual(check["goal"]["limits"]["objective"], key)
            _, updated = reader.apply("Reopen all routes.", 6)
            self.assertNotIn("blocked_routes", updated["goal"])
            self.assertNotEqual(updated["goal"]["limits"]["objective"], "route_2")
            _, blocked = reader.apply("Choose route 2.", 7)
            self.assertEqual(blocked["goal"]["status"], "blocked")
            self.assertIsNone(reader.plan)

    def test_rates_use_every_alternative_and_break_ties_in_trip_order(self):
        setup = ("The red box has 0 bolts. The blue box has 0 bolts. The green box has 5 bolts. "
                 "The gold box has 2 bolts. The black box has 3 bolts.")
        question = ("How many bolts should I move so red has exactly 4, blue has exactly 1, "
                    "green has at most 3, gold has at least 1 and black has at least 1?")
        reader = Memory()
        for t, text in enumerate((setup, question, DETOUR), 1):
            reader.apply(text, t)
        for turn, (base, expected, best, preference) in enumerate((
                (3, [2400, 2300, 2400], "route_2", "route_2"),
                (2, [2200, 2000, 2000], "tie", "route_2"),
                (4, [2600, 2600, 2800], "tie", "transfers")), 4):
            _, reply = reader.apply("Which plan is cheaper at $" + str(base) + " per transfer and $2 per item?", turn)
            goal = reply["goal"]
            self.assertEqual(goal["estimate"]["totals"], expected)
            self.assertEqual(goal["estimate"]["best"], best)
            self.assertEqual(goal["preference"], preference)
            self.assertEqual(goal["estimate"]["savings"], 100 if base == 3 else 0)
