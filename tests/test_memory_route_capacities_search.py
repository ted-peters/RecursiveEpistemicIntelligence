"""Compare directed load limits with unscaled enumeration of complete trips."""
from dataclasses import replace
from itertools import permutations, product
from random import Random
import unittest
from unittest.mock import patch

from rei0.memory_distribution import Distribution
from rei0.memory_route_rates import Rate
from rei0.memory_routes import Issue
from rei0.memory_storage_search import solve
from test_memory_storage_search import KEYS, LIMITS, efficient, rated


def enumerate_trips(goal, start):
    """Every path without a repeated inventory, in original units.

    A loop can only add trips, movement and nonnegative charges. This
    enumeration uses no scaling, flow computation or score pruning.
    """
    rates = {(r.source, r.destination): (r.cost, r.time) for r in goal.route_rates}
    limits = {(i, j): size for i, j, size in goal.route_capacities}
    edges = [pair for pair in permutations(range(len(start)), 2) if pair not in goal.blocked_routes]
    path = {start}
    results = {}

    def visit(stock, moved, price, seconds):
        if (any(stock[i] < n for i, n in goal.reserves) or
                any(stock[i] > n for i, n in goal.storage_limits)):
            return
        results.setdefault(stock, set()).add((len(path) - 1, moved, price, seconds))
        if len(path) == 25 or moved == goal.limit:
            return
        for i, j in edges:
            fee, delay = rates.get((i, j), (2, 2))
            for load in range(1, stock[i] + 1):
                if ((goal.capacity and load > goal.capacity) or load > limits.get((i, j), stock[i]) or
                        (goal.limit is not None and moved + load > goal.limit)):
                    break
                after = list(stock)
                after[i] -= load
                after[j] += load
                after = tuple(after)
                if after in path:
                    continue
                path.add(after)
                visit(after, moved + load, price + fee + load, seconds + delay + 2 * load)
                path.remove(after)

    visit(start, 0, 0, 0)
    return results


class RouteCapacitySearchTests(unittest.TestCase):
    def check(self, goal, start, low, high, expected):
        case = goal, start, low, high
        answer = solve(*case)
        if not expected:
            self.assertIsInstance(answer, Issue, case)
            self.assertIn(answer.reason, ("reserve_limit", "storage_limit", "disconnected", "movement_limit"), case)
            return
        self.assertNotIsInstance(answer, Issue, case)
        scores = []
        rates = {(r.source, r.destination): (r.cost, r.time) for r in goal.route_rates}
        for after, moves in answer:
            stock = list(start)
            moved = cents = seconds = 0
            self.assertLessEqual(len(moves), 24, case)
            for i, j, load in moves:
                self.assertNotEqual(i, j, case)
                self.assertNotIn((i, j), goal.blocked_routes, case)
                self.assertTrue(0 < load <= stock[i], case)
                if goal.capacity:
                    self.assertLessEqual(load, goal.capacity, case)
                for a, b, limit in goal.route_capacities:
                    if (i, j) == (a, b):
                        self.assertLessEqual(load, limit, case)
                stock[i] -= load
                stock[j] += load
                self.assertTrue(all(stock[k] >= n for k, n in goal.reserves), case)
                self.assertTrue(all(stock[k] <= n for k, n in goal.storage_limits), case)
                fee, delay = rates.get((i, j), (2, 2))
                moved += load
                cents += fee + load
                seconds += delay + 2 * load
            self.assertEqual(tuple(stock), after, case)
            self.assertTrue(all(a <= v <= b for a, v, b in zip(low, stock, high)), case)
            scores.append((len(moves), moved, cents, seconds))
        self.assertEqual(scores, efficient(expected), case)

    def test_all_three_item_endpoints_and_directed_networks(self):
        edges = tuple(permutations(range(3), 2))
        profiles = (
            (((0, 1, 1),), (), ()),
            (((0, 1, 2), (1, 0, 1), (2, 1, 1)), ((2, 1),), ((2, 3),)),
            (((0, 2, 1), (1, 2, 2), (2, 0, 2), (2, 1, 1)), ((0, 2), (2, 1)), ((0, 4), (1, 2))),
        )
        checked = 0
        for limits, reserves, storage in profiles:
            base = dict(reserves)
            stocks = [tuple(v + base.get(i, 0) for i, v in enumerate(row))
                      for row in product(range(4), repeat=3) if sum(row) == 3]
            for mask, capacity in product(range(64), (None, 1, 2)):
                closed = tuple(edge for i, edge in enumerate(edges) if mask & (1 << i))
                goal = rated(3, storage, reserves=reserves, capacity=capacity, blocked_routes=closed,
                             route_capacities=limits)
                for start in stocks:
                    reached = enumerate_trips(goal, start)
                    for end in stocks:
                        self.check(goal, start, end, end, reached.get(end))
                        checked += 1
        self.assertEqual(checked, 57600)

    def test_variable_limits_rates_and_interval_targets(self):
        rng = Random(24024)
        for n, case in product((4, 5), range(500)):
            fixed = [rng.randrange(3) for _ in range(n)]
            start, target = fixed.copy(), fixed.copy()
            for _ in range(3):
                start[rng.randrange(n)] += 1
                target[rng.randrange(n)] += 1
            total = sum(start)
            low = tuple(rng.randint(0, v) for v in target)
            high = tuple(rng.randint(v, total) for v in target)
            reserves = tuple((i, v) for i, v in enumerate(fixed) if v)
            storage = tuple((i, rng.randint(start[i], total)) for i in range(n) if rng.randrange(2))
            edges = tuple(permutations(range(n), 2))
            closed = tuple(e for e in edges if rng.randrange(3) == 0) if case % 2 else ()
            rates = tuple(Rate(*e, rng.randrange(9), rng.randrange(9)) for e in edges) if case % 3 else ()
            chosen = sorted(rng.sample(edges, rng.randint(1, len(edges))))
            limits = tuple((*e, rng.randint(1, 3)) for e in chosen)
            goal = Distribution(KEYS[:n], reserves=reserves, storage_limits=storage, route_rates=rates,
                                capacity=rng.choice((None, 1, 2)), limit=rng.randint(1, 4),
                                blocked_routes=closed, route_capacities=limits, limits=LIMITS)
            reachable = enumerate_trips(goal, tuple(start))
            scores = {score for end, outcomes in reachable.items()
                      if all(a <= v <= b for a, v, b in zip(low, end, high)) for score in outcomes}
            self.check(goal, tuple(start), low, high, scores)

    def test_small_direct_load_can_favor_relay_but_reverse_remains_open(self):
        goal = Distribution(KEYS[:3], route_capacities=((0, 1, 2),), limits=LIMITS)
        red, blue = (6, 0, 0), (0, 6, 0)
        self.check(goal, red, blue, blue, {(2, 12, 16, 28), (3, 6, 12, 18)})
        self.assertEqual(solve(goal, blue, red, red), ((red, ((1, 0, 6),)),))
        self.assertEqual(solve(replace(goal, limit=6), red, blue, blue), ((blue, ((0, 1, 2),) * 3),))

    def test_mixed_direct_and_relay_with_both_kinds_of_capacity(self):
        goal = Distribution(KEYS[:3], route_capacities=((0, 1, 1), (0, 2, 5)), capacity=3, limits=LIMITS)
        start, end = (6, 0, 0), (0, 6, 0)
        self.check(goal, start, end, end, {(4, 12, 20, 32), (5, 9, 19, 28), (6, 6, 18, 24)})
        global_only = replace(goal, capacity=1)
        self.assertEqual(solve(global_only, start, end, end), ((end, ((0, 1, 1),) * 6),))

    def test_twenty_four_trip_boundary_depends_on_the_direction(self):
        goal = Distribution(KEYS[:3], route_capacities=((0, 1, 1),), storage_limits=((2, 0),), limits=LIMITS)
        self.assertEqual(solve(goal, (24, 0, 0), (0, 24, 0), (0, 24, 0)), (((0, 24, 0), ((0, 1, 1),) * 24),))
        start, end = (25, 0, 0), (0, 25, 0)
        issue = solve(goal, start, end, end)
        self.assertEqual((issue.reason, issue.minimum), ("trip_limit", 25))
        self.assertEqual(solve(goal, end, start, start), ((start, ((1, 0, 25),)),))

    def test_extra_movements_can_be_the_only_way_to_fit_twenty_four_trips(self):
        goal = Distribution(KEYS[:3], route_capacities=((0, 1, 1),), capacity=3, limit=28, limits=LIMITS)
        start, end = (25, 0, 0), (0, 25, 0)
        self.check(goal, start, end, end, {(24, 28, 76, 104)})
        self.assertEqual(solve(replace(goal, limit=27), start, end, end).reason, "trip_limit")
        self.assertEqual(solve(replace(goal, limit=24), start, end, end).reason, "movement_limit")

    def test_scaling_uses_only_effective_limits_on_open_directions(self):
        # The closed edge's limit of 1 and the large reverse limit must not
        # prevent scaling. The first leg's 1000 must reduce the common factor.
        goal = Distribution(KEYS[:3], reserves=((0, 7), (1, 17), (2, 5001)), storage_limits=((2, 7001),),
                            capacity=4000, route_capacities=((0, 1, 1), (0, 2, 1000), (1, 0, 999989)),
                            blocked_routes=((0, 1),), limits=LIMITS)
        start, end = (6007, 17, 5001), (7, 6017, 5001)
        self.check(goal, start, end, end, {(9, 12000, 12018, 24018)})
        changed = replace(goal, route_capacities=((0, 2, 1001),))
        self.assertEqual(solve(changed, start, end, end).reason, "search_limit")
        self.assertEqual(solve(changed, start, start, start), ((start, ()),))

    def test_limit_on_fully_reserved_stop_does_not_prevent_scaling(self):
        goal = Distribution(KEYS[:3], reserves=((2, 7),), storage_limits=((2, 7),),
                            route_capacities=((0, 1, 2000), (0, 2, 1)), limits=LIMITS)
        start, end = (6000, 0, 7), (0, 6000, 7)
        self.assertEqual(solve(goal, start, end, end), ((end, ((0, 1, 2000),) * 3),))

    def test_search_work_limit_never_releases_a_partial_list(self):
        goal = Distribution(KEYS[:3], route_capacities=((0, 1, 2),), limits=LIMITS)
        with patch("rei0.memory_storage_search.MAX_WORK", 5):
            result = solve(goal, (6, 0, 0), (0, 6, 0), (0, 6, 0))
        self.assertEqual(result.reason, "search_limit")
        self.assertIn("work limit", result.message)
