"""Replay ordered loads and compare scores with independent trip enumeration."""
from dataclasses import replace
from itertools import permutations, product
from random import Random
import unittest
from unittest.mock import patch

from rei0.memory_counts import Stock
from rei0.memory_distribution import Distribution
from rei0.memory_limits import Limits
from rei0.memory_rates import Rates
from rei0.memory_route_rates import Rate
from rei0.memory_routes import Issue
from rei0.memory_storage_search import solve


KEYS = tuple(Stock(name + " box", "bolts") for name in ("red", "blue", "green", "gold", "black"))
FEES = {(0, 1): (17, 1), (1, 2): (0, 6), (2, 0): (1, 19), (0, 2): (7, 0), (3, 1): (0, 0)}
LIMITS = Limits(Rates("cents", 2, 1), Rates("seconds", 2, 2))


def rated(n, storage, **settings):
    rates = tuple(Rate(*edge, *fee) for edge, fee in FEES.items() if max(edge) < n)
    return Distribution(KEYS[:n], storage_limits=storage, route_rates=rates, limits=LIMITS, **settings)


def enumerate_trips(goal, start):
    """Enumerate *every* legal path without repeated inventories.

    Returning to the same inventory wastes trips and cannot save money or
    time, so deleting any such loop preserves a legal, no-worse solution.
    No score pruning, scaling, flow reduction or cut tests are used here.
    """
    total = sum(start)
    caps = dict(goal.storage_limits)
    result = {}
    if any(start[i] > cap for i, cap in caps.items()):
        return result
    edges = [edge for edge in permutations(range(len(start)), 2) if edge not in goal.blocked_routes]
    visited = {start}

    def visit(state, moved, price, seconds):
        result.setdefault(state, set()).add((len(visited) - 1, moved, price, seconds))
        if len(visited) == 25 or moved == goal.limit:
            return
        for i, j in edges:
            room = min(state[i], caps.get(j, total) - state[j], goal.capacity or total)
            if goal.limit is not None:
                room = min(room, goal.limit - moved)
            for n in range(1, room + 1):
                values = list(state)
                values[i] -= n
                values[j] += n
                candidate = tuple(values)
                if candidate in visited:
                    continue
                visited.add(candidate)
                c, t = FEES.get((i, j), (2, 2)) if goal.route_rates else (2, 2)
                visit(candidate, moved + n, price + c + n, seconds + t + 2 * n)
                visited.remove(candidate)

    visit(start, 0, 0, 0)
    return result


def efficient(scores):
    best = []
    for score in sorted(scores):
        if not any(all(a <= b for a, b in zip(other, score)) for other in best):
            best.append(score)
    return best


class StorageSearchTests(unittest.TestCase):
    def verify(self, goal, start, low, high, scores):
        case = goal, start, low, high
        results = solve(goal, start, low, high)
        if not scores:
            self.assertIsInstance(results, Issue, case)
            self.assertIn(results.reason, ("storage_limit", "disconnected", "movement_limit"), case)
            return
        self.assertNotIsInstance(results, Issue, case)
        actual = []
        for after, moves in results:
            stock = list(start)
            amount = price = seconds = 0
            for i, j, n in moves:
                self.assertNotEqual(i, j, case)
                self.assertNotIn((i, j), goal.blocked_routes, case)
                self.assertTrue(0 < n <= min(stock[i], goal.capacity or sum(start)), case)
                stock[i] -= n
                stock[j] += n
                for k, cap in goal.storage_limits:
                    self.assertLessEqual(stock[k], cap, case)
                cost, time = FEES.get((i, j), (2, 2)) if goal.route_rates else (2, 2)
                amount += n
                price += cost + n
                seconds += time + 2 * n
            self.assertEqual(tuple(stock), after, case)
            self.assertTrue(all(a <= v <= b for a, v, b in zip(low, after, high)), case)
            actual.append((len(moves), amount, price, seconds))
        self.assertEqual(actual, efficient(scores), case)

    def test_all_three_item_endpoints_and_directed_networks(self):
        stocks = [row for row in product(range(4), repeat=3) if sum(row) == 3]
        edges = tuple(permutations(range(3), 2))
        checked = 0
        for mask, capacity, storage in product(range(64), (None, 1, 2),
                                               (((2, 1),), ((0, 2), (1, 2)), ((1, 0),))):
            closed = tuple(e for i, e in enumerate(edges) if mask & (1 << i))
            goal = rated(3, storage, blocked_routes=closed, capacity=capacity)
            for start in stocks:
                reachable = enumerate_trips(goal, start)
                for end in stocks:
                    self.verify(goal, start, end, end, reachable.get(end))
                    checked += 1
        self.assertEqual(checked, 57600)

    def test_mixed_intervals_and_total_movement_caps(self):
        rng = Random(22)
        for n, case in product((4, 5), range(500)):
            start, target = [0] * n, [0] * n
            for _ in range(3):
                start[rng.randrange(n)] += 1
                target[rng.randrange(n)] += 1
            low = tuple(rng.randint(0, v) for v in target)
            high = tuple(rng.randint(v, 3) for v in target)
            storage = tuple((i, rng.randint(start[i], 3)) for i in rng.sample(range(n), 2))
            edges = tuple(permutations(range(n), 2))
            closed = tuple(e for e in edges if rng.randrange(3) == 0) if case % 2 else ()
            goal = rated(n, tuple(sorted(storage)), blocked_routes=closed,
                         capacity=rng.choice((None, 1, 2)), limit=rng.randint(1, 4))
            if case % 3 == 0:
                goal = replace(goal, route_rates=())
            reachable = enumerate_trips(goal, tuple(start))
            scores = {score for end, choices in reachable.items()
                      if all(a <= v <= b for a, v, b in zip(low, end, high)) for score in choices}
            self.verify(goal, tuple(start), low, high, scores)

    def test_full_relay_must_send_first_and_refill_before_finishing(self):
        goal = rated(3, ((2, 2),), blocked_routes=((0, 1),))
        target = (0, 4, 2)
        self.assertEqual(solve(goal, (4, 0, 2), target, target),
                         ((target, ((2, 1, 2), (0, 2, 2)) * 2),))

    def test_scale_uses_physical_room_even_if_final_count_is_zero(self):
        goal = rated(3, ((2, 2000),), blocked_routes=((0, 1),), capacity=3000, limit=12001)
        start, target = (6000, 0, 0), (0, 6000, 0)
        self.assertEqual(solve(goal, start, target, target),
                         ((target, ((0, 2, 2000), (2, 1, 2000)) * 3),))
        issue = solve(replace(goal, limit=11999), start, target, target)
        self.assertEqual((issue.reason, issue.minimum), ("movement_limit", 12000))

    def test_storage_failures_and_disconnection_are_distinct(self):
        start, target = (6, 0, 0), (0, 6, 0)
        for i, cap in ((0, 5), (1, 5), (2, 0)):
            goal = rated(3, ((i, cap),), blocked_routes=((0, 1),))
            issue = solve(goal, start, target, target)
            self.assertEqual(issue.reason, "storage_limit")
            self.assertIn(KEYS[i].place, issue.message)
        # Red can export only to blue. Green has ample space but cannot
        # receive anything from either of the first two containers.
        limited = rated(3, ((1, 2),), blocked_routes=((0, 2), (1, 2)))
        issue = solve(limited, start, (0, 0, 0), (1, 6, 6))
        self.assertEqual(issue.reason, "storage_limit")
        self.assertIn("red box, blue box", issue.message)
        goal = rated(3, ((2, 0),), blocked_routes=((0, 1), (2, 1)))
        self.assertEqual(solve(goal, start, target, target).reason, "disconnected")
        goal = rated(3, ((1, 2), (2, 3)))
        self.assertEqual(solve(goal, start, (0, 0, 0), (0, 6, 6)).reason, "storage_limit")

    def test_large_direct_transfer_and_no_move_do_not_need_network_search(self):
        goal = Distribution(KEYS[:3], storage_limits=((1, 999999),), limits=Limits())
        start, target = (999998, 0, 1), (0, 999998, 1)
        self.assertEqual(solve(goal, start, target, target), ((target, ((0, 1, 999998),)),))
        self.assertEqual(solve(replace(goal, blocked_routes=((0, 1),)), start, start, start),
                         ((start, ()),))
        self.assertEqual(solve(goal, (0, 0, 0), (0, 0, 0), (0, 0, 0)), (((0, 0, 0), ()),))

    def test_only_the_higher_movement_option_fits_24_trips(self):
        # Moving 70 items takes 25 trips. Sending two to red instead of one
        # fills the other 23 loads and leaves all containers within bounds.
        goal = Distribution(KEYS[:4], storage_limits=((0, 2),), capacity=3, limits=LIMITS)
        args = (0, 71, 2, 1), (1, 2, 0, 70), (74, 74, 0, 74)
        self.verify(goal, *args, {(24, 71, 119, 190)})
        self.assertEqual(solve(replace(goal, limit=70), *args).reason, "trip_limit")
        self.assertEqual(solve(replace(goal, limit=69), *args).reason, "movement_limit")

    def test_trip_limit_accounts_for_repeated_leaves_and_returns(self):
        goal = rated(3, ((2, 1),), blocked_routes=((0, 1),))
        for count in (12, 13):
            target = (0, count, 0)
            result = solve(goal, (count, 0, 0), target, target)
            if count == 12:
                self.assertEqual(result, ((target, ((0, 2, 1), (2, 1, 1)) * 12),))
            else:
                self.assertEqual((result.reason, result.minimum), ("trip_limit", 26))

    def test_search_limits_never_return_partial_scores(self):
        goal = rated(3, ((2, 1),))
        for count in (61, 12):
            target = (0, count, 0)
            result = solve(replace(goal, capacity=1 if count == 12 else None),
                           (count, 0, 0), target, target)
            self.assertEqual(result.reason, "search_limit")
        with patch("rei0.memory_storage_search.MAX_WORK", 3):
            result = solve(goal, (6, 0, 0), (0, 6, 0), (0, 6, 0))
            self.assertEqual(result.reason, "search_limit")
            self.assertIn("work limit", result.message)
