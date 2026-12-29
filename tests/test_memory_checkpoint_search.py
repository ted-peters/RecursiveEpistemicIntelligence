"""A checkpoint consumes trip slots even when replanning changes the route."""
from dataclasses import replace
from itertools import permutations, product
import unittest

from rei0.memory_checkpoint import Checkpoint
from rei0.memory_distribution import Distribution
from rei0.memory_routes import Issue
from rei0.memory_storage_search import solve
from test_memory_route_capacities_search import enumerate_trips
from test_memory_storage_search import KEYS, LIMITS, efficient, rated


def remaining(goal, trips):
    """Give the solver an inventory after 24 - trips one-item transfers."""
    used = 24 - trips
    cap = None if goal.limit is None else used + goal.limit
    return replace(goal, checkpoint=Checkpoint(used, used, 0, 0, cap))


def scores(routes):
    return [(len(moves), sum(n for _, _, n in moves)) for _, moves in routes]


class CheckpointSearchTests(unittest.TestCase):
    def test_all_trips_used_allows_only_a_completed_goal(self):
        start, end = (4, 0, 2), (0, 4, 2)
        for goal in (Distribution(KEYS[:3], limits=LIMITS), rated(3, ((2, 2),), reserves=((2, 1),))):
            exhausted = remaining(goal, 0)
            self.assertEqual(solve(exhausted, end, end, end), ((end, ()),))
            issue = solve(exhausted, start, end, end)
            self.assertEqual((issue.reason, issue.minimum), ("trip_limit", 4))
            self.assertIn("All 24 trips have been used", issue.message)
            self.assertIn("No trips remain", issue.message)

    def test_no_load_cap_still_requires_one_trip_per_destination(self):
        goal = Distribution(KEYS[:3], limits=LIMITS)
        start, end = (999998, 0, 0), (0, 499999, 499999)
        self.assertEqual(scores(solve(remaining(goal, 2), start, end, end)), [(2, 999998)])
        issue = solve(remaining(goal, 1), start, end, end)
        self.assertEqual(issue.reason, "trip_limit")
        self.assertIn("23 of 24 trips used", issue.message)
        self.assertIn("remaining 1 trip.", issue.message)

    def test_direct_options_filter_out_only_the_overlong_itinerary(self):
        args = (0, 5, 2, 1), (1, 2, 0, 4), (8, 8, 0, 8)
        for capacity in (None, 3):
            goal = Distribution(KEYS[:4], capacity=capacity, limits=LIMITS)
            self.assertEqual(scores(solve(remaining(goal, 3), *args)), [(2, 5), (3, 4)])
            self.assertEqual(scores(solve(remaining(goal, 2), *args)), [(2, 5)])
            light = replace(goal, limit=4)
            self.assertEqual(scores(solve(remaining(light, 3), *args)), [(3, 4)])
            self.assertEqual(solve(remaining(light, 2), *args).reason, "trip_limit")

    def test_residual_movement_limit_is_not_reduced_twice(self):
        start, end = (6, 0, 0), (0, 6, 0)
        goal = Distribution(KEYS[:3], capacity=2, limit=6, limits=LIMITS)
        self.assertEqual(scores(solve(remaining(goal, 3), start, end, end)), [(3, 6)])
        issue = solve(remaining(replace(goal, limit=5), 3), start, end, end)
        self.assertEqual((issue.reason, issue.minimum), ("movement_limit", 6))
        self.assertIn("remaining movement limit is 5", issue.message)

    def test_direct_and_detour_combinations_at_remaining_trip_bound(self):
        start, end = (6, 0, 0), (0, 6, 0)
        goal = Distribution(KEYS[:3], capacity=3, route_capacities=((0, 1, 1),), limits=LIMITS)
        expected = [(4, 12), (5, 9), (6, 6)]
        for slots in (4, 5, 6):
            self.assertEqual(scores(solve(remaining(goal, slots), start, end, end)), expected[:slots - 3])
        self.assertEqual(solve(remaining(goal, 3), start, end, end).reason, "trip_limit")
        self.assertEqual(solve(remaining(replace(goal, limit=8), 5), start, end, end).reason, "trip_limit")
        self.assertEqual(scores(solve(remaining(replace(goal, limit=9), 5), start, end, end)), [(5, 9)])

    def test_scaled_relay_with_reserves_needs_every_remaining_trip(self):
        start, end = (4000, 0, 2001), (0, 4000, 2001)
        goal = rated(3, ((2, 2001),), reserves=((2, 1001),), blocked_routes=((0, 1),))
        self.assertEqual(solve(remaining(goal, 8), start, end, end),
                         ((end, ((2, 1, 1000), (0, 2, 1000)) * 4),))
        issue = solve(remaining(goal, 7), start, end, end)
        self.assertEqual((issue.reason, issue.minimum), ("trip_limit", 8000))
        self.assertIn("remaining 7 trips", issue.message)

    def test_early_bound_precedes_size_check(self):
        # A trip shortfall can be certain even when the inventory is too
        # large to compare itineraries. Otherwise leave feasibility open.
        goal = rated(3, (), capacity=31)
        start, end = (61, 0, 0), (0, 61, 0)
        self.assertEqual(solve(remaining(goal, 1), start, end, end).reason, "trip_limit")
        self.assertEqual(solve(remaining(goal, 2), start, end, end).reason, "search_limit")

    def test_remaining_options_match_unscaled_trip_enumeration(self):
        # Enumerate paths once, then vary how many trips precede each suffix.
        edges = tuple(permutations(range(3), 2))
        stocks = [(x, y, z + 1) for x, y, z in product(range(4), repeat=3) if x + y + z == 3]
        checked = 0
        for mask, capacity in product(range(64), (None, 2)):
            closed = tuple(e for k, e in enumerate(edges) if mask & (1 << k))
            goal = rated(3, ((2, 3),), capacity=capacity, blocked_routes=closed,
                         reserves=((2, 1),), route_capacities=((0, 1, 1), (2, 0, 2)))
            start = (3, 0, 1)
            paths = enumerate_trips(goal, start)
            rates = {(r.source, r.destination): (r.cost, r.time) for r in goal.route_rates}
            for slots, end in product(range(7), stocks):
                expected = efficient(score for score in paths.get(end, ()) if score[0] <= slots)
                result = solve(remaining(goal, slots), start, end, end)
                checked += 1
                if not expected:
                    self.assertIsInstance(result, Issue)
                    if paths.get(end):
                        self.assertEqual(result.reason, "trip_limit")
                    else:
                        self.assertIn(result.reason, ("storage_limit", "disconnected", "reserve_limit"))
                    continue
                self.assertNotIsInstance(result, Issue)
                actual = []
                for after, moves in result:
                    self.assertEqual(after, end)
                    moved = sum(n for _, _, n in moves)
                    cost = sum(rates.get((i, j), (2, 2))[0] for i, j, _ in moves) + moved
                    seconds = sum(rates.get((i, j), (2, 2))[1] for i, j, _ in moves) + 2 * moved
                    actual.append((len(moves), moved, cost, seconds))
                self.assertEqual(actual, expected, (mask, capacity, slots, end))
        self.assertEqual(checked, 8960)
