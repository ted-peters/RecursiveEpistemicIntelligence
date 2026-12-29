"""Check the reserve solver against complete trips in the original inventory."""
from dataclasses import replace
from itertools import permutations, product
from random import Random
import unittest

from rei0.memory_distribution import Distribution
from rei0.memory_route_rates import Rate
from rei0.memory_routes import Issue
from rei0.memory_storage_search import solve
from test_memory_storage_search import KEYS, LIMITS, efficient, rated


def enumerate_trips(goal, start):
    """Try every load, checking the actual inventory before and after it.

    A repeated inventory can be removed along with the intervening trips,
    reducing movement and never increasing cost or time. Only that kind of
    loop is pruned. This check does not rescale stock or subtract reserves.
    """
    rates = {(r.source, r.destination): (r.cost, r.time) for r in goal.route_rates}
    edges = [pair for pair in permutations(range(len(start)), 2) if pair not in goal.blocked_routes]
    seen = {start}
    results = {}

    def legal(state):
        return (all(state[i] >= minimum for i, minimum in goal.reserves) and
                all(state[i] <= cap for i, cap in goal.storage_limits))

    def visit(stock, moved, price, seconds):
        results.setdefault(stock, set()).add((len(seen) - 1, moved, price, seconds))
        if len(seen) == 25 or moved == goal.limit:
            return
        for i, j in edges:
            fee, delay = rates.get((i, j), (2, 2))
            for load in range(1, min(stock[i], goal.capacity or stock[i]) + 1):
                if goal.limit is not None and moved + load > goal.limit:
                    break
                after = list(stock)
                after[i] -= load
                after[j] += load
                after = tuple(after)
                if not legal(after):
                    break
                if after in seen:
                    continue
                seen.add(after)
                visit(after, moved + load, price + fee + load, seconds + delay + 2 * load)
                seen.remove(after)

    if legal(start):
        visit(start, 0, 0, 0)
    return results


class ReserveSearchTests(unittest.TestCase):
    def check(self, goal, start, low, high, expected):
        case = goal, start, low, high
        result = solve(*case)
        if not expected:
            self.assertIsInstance(result, Issue, case)
            self.assertIn(result.reason, ("reserve_limit", "storage_limit", "disconnected", "movement_limit"), case)
            return
        self.assertNotIsInstance(result, Issue, case)
        scores = []
        rates = {(r.source, r.destination): (r.cost, r.time) for r in goal.route_rates}
        for after, moves in result:
            stock = list(start)
            moved = cents = seconds = 0
            for i, j, load in moves:
                self.assertNotEqual(i, j, case)
                self.assertNotIn((i, j), goal.blocked_routes, case)
                self.assertTrue(0 < load <= min(stock[i], goal.capacity or stock[i]), case)
                stock[i] -= load
                stock[j] += load
                self.assertTrue(all(stock[k] >= n for k, n in goal.reserves), case)
                self.assertTrue(all(stock[k] <= n for k, n in goal.storage_limits), case)
                price, delay = rates.get((i, j), (2, 2))
                moved += load
                cents += price + load
                seconds += delay + 2 * load
            self.assertEqual(tuple(stock), after, case)
            self.assertTrue(all(lo <= v <= hi for lo, v, hi in zip(low, stock, high)), case)
            scores.append((len(moves), moved, cents, seconds))
        self.assertEqual(scores, efficient(expected), case)

    def test_three_movable_items_all_endpoint_pairs_and_directed_networks(self):
        edges = tuple(permutations(range(3), 2))
        profiles = ((((2, 1),), ((2, 2),)), (((0, 2), (1, 1)), ((1, 1),)),
                    (((1, 1),), ((0, 2), (1, 3))))
        checked = 0
        for reserves, storage in profiles:
            base = dict(reserves)
            stocks = [tuple(v + base.get(i, 0) for i, v in enumerate(row))
                      for row in product(range(4), repeat=3) if sum(row) == 3]
            for mask, capacity in product(range(64), (None, 1, 2)):
                closed = tuple(edge for i, edge in enumerate(edges) if mask & (1 << i))
                goal = rated(3, storage, reserves=reserves, capacity=capacity, blocked_routes=closed)
                for start in stocks:
                    reached = enumerate_trips(goal, start)
                    for end in stocks:
                        self.check(goal, start, end, end, reached.get(end))
                        checked += 1
        self.assertEqual(checked, 57600)

    def test_variable_fees_intervals_and_total_movement_on_larger_groups(self):
        rng = Random(23024)
        for n, case in product((4, 5), range(500)):
            fixed = [rng.randint(0, 2) for _ in range(n)]
            fixed[case % n] += 1
            start, target = fixed.copy(), fixed.copy()
            for _ in range(3):
                start[rng.randrange(n)] += 1
                target[rng.randrange(n)] += 1
            total = sum(start)
            low = tuple(rng.randint(0, v) for v in target)
            high = tuple(rng.randint(v, total) for v in target)
            reserves = tuple((i, v) for i, v in enumerate(fixed) if v)
            storage = tuple((i, rng.randint(start[i], total)) for i in sorted(rng.sample(range(n), case % (n + 1))))
            edges = tuple(permutations(range(n), 2))
            closed = tuple(e for e in edges if rng.randrange(3) == 0) if case % 2 else ()
            rates = tuple(Rate(*e, rng.randrange(9), rng.randrange(9)) for e in edges) if case % 3 else ()
            goal = Distribution(KEYS[:n], reserves=reserves, storage_limits=storage, route_rates=rates,
                                capacity=rng.choice((None, 1, 2)), limit=rng.randint(1, 4),
                                blocked_routes=closed, limits=LIMITS)
            reachable = enumerate_trips(goal, tuple(start))
            scores = {score for end, outcomes in reachable.items()
                      if all(a <= v <= b for a, v, b in zip(low, end, high)) for score in outcomes}
            self.check(goal, tuple(start), low, high, scores)

    def test_full_relay_retains_a_reserve_and_cannot_forward_when_fully_protected(self):
        goal = rated(3, ((2, 2),), reserves=((2, 1),), blocked_routes=((0, 1),))
        start, end = (4, 0, 2), (0, 4, 2)
        self.assertEqual(solve(goal, start, end, end), ((end, ((2, 1, 1), (0, 2, 1)) * 4),))
        locked = replace(goal, reserves=((2, 2),))
        issue = solve(locked, start, end, end)
        self.assertEqual(issue.reason, "reserve_limit")
        self.assertIn("green box", issue.message)
        self.assertEqual(solve(replace(locked, storage_limits=()), start, end, end),
                         ((end, ((0, 2, 4), (2, 1, 4))),))

    def test_zero_reserve_and_wholly_reserved_inventory(self):
        goal = rated(3, ((2, 2),), blocked_routes=((0, 1),))
        values = (4, 0, 2), (0, 4, 2), (0, 4, 2)
        self.assertEqual(solve(goal, *values), solve(replace(goal, reserves=((2, 0),)), *values))
        fixed = replace(goal, reserves=((0, 4), (2, 2)))
        start = values[0]
        self.assertEqual(solve(fixed, start, start, start), ((start, ()),))

    def test_explain_violations_in_actual_counts(self):
        start = (4, 1, 1)
        for storage, reserves, low, high, phrase in (
                (((2, 1),), ((2, 2),), (0, 0, 0), (6, 6, 6), "can hold only 1"),
                ((), ((1, 2),), (0, 2, 0), (6, 6, 6), "starts with 1"),
                ((), ((0, 2),), (0, 2, 0), (1, 6, 6), "finish with at most 1"),
                ((), ((0, 3),), (1, 4, 0), (6, 6, 6), "require at least 7")):
            issue = solve(rated(3, storage, reserves=reserves), start, low, high)
            self.assertEqual(issue.reason, "reserve_limit")
            self.assertIn(phrase, issue.message)
            self.assertIsNone(issue.minimum)

    def test_cut_caused_by_reserves_is_distinct_from_storage_or_closures(self):
        # Only red and green can supply one another. Blue cannot meet a new
        # shortage there, even though the global total covers all bounds.
        goal = rated(3, (), reserves=((0, 3),), blocked_routes=((1, 0), (1, 2)))
        start, low, high = (4, 2, 0), (0, 0, 2), (6, 6, 6)
        issue = solve(goal, start, low, high)
        self.assertEqual(issue.reason, "reserve_limit")
        self.assertIn("red box, green box", issue.message)
        self.assertIn("has 4 and needs at least 5", issue.message)
        self.assertEqual(solve(goal, start, (0, 0, 5), high).reason, "disconnected")
        self.assertEqual(solve(replace(goal, storage_limits=((2, 1),)), start, low, high).reason, "storage_limit")

    def test_large_protected_stocks_leave_an_exact_scaled_relay(self):
        goal = rated(3, ((2, 7201),), reserves=((0, 11), (1, 17), (2, 5201)),
                     blocked_routes=((0, 1),), capacity=3000)
        start, end = (6011, 17, 5201), (11, 6017, 5201)
        # The physical counts have gcd one. Movable counts scale by 1000.
        self.assertEqual(solve(goal, start, end, end), ((end, ((0, 2, 2000), (2, 1, 2000)) * 3),))
        self.check(goal, start, end, end, {(6, 12000, 12027, 24006)})
        issue = solve(replace(goal, limit=11999), start, end, end)
        self.assertEqual((issue.reason, issue.minimum), ("movement_limit", 12000))

    def test_direct_comparison_and_twenty_four_trip_boundary(self):
        goal = Distribution(KEYS[:4], reserves=((0, 3), (1, 5)), limits=LIMITS, capacity=3)
        args = (3, 76, 2, 1), (4, 7, 0, 70), (5, 82, 0, 82)
        self.check(goal, *args, {(24, 71, 119, 190)})
        self.assertEqual(solve(replace(goal, limit=70), *args).reason, "trip_limit")

    def test_size_limit_applies_only_to_available_stock(self):
        goal = rated(3, (), reserves=((0, 999900), (1, 13), (2, 31)))
        start = (999961, 13, 31)
        end = (999901, 73, 31)
        self.assertEqual(solve(goal, start, end, end).reason, "search_limit")
        adjusted = replace(goal, reserves=((0, 999901), (1, 13), (2, 31)))
        answer = solve(adjusted, start, end, end)
        self.assertNotIsInstance(answer, Issue)
        self.assertTrue(all(after == end for after, _ in answer))
