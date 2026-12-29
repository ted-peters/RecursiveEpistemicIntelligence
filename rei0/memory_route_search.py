"""Exact small-network search with different fixed charges on each leg."""
from __future__ import annotations

from functools import cache
from math import gcd

from . import memory_routes as network
from .memory_capacity import MAX_TRIPS
from .memory_limits import _MAX


SEARCH_TOTAL = {3: 60, 4: 24, 5: 12}
MAX_OPTIONS = 12


def charges(goal, i, j, amount, trips=1):
    """Only the fixed part varies by direction. A zero override is explicit."""
    rate = next((r for r in goal.route_rates if (r.source, r.destination) == (i, j)), None)
    result = {}
    for key in ("cost", "time"):
        default = getattr(goal.limits, key)
        override = getattr(rate, key, None)
        fixed = override if override is not None else default.per_transfer if default else None
        result[key] = (trips * fixed + amount * default.per_item) if default else None
    return result


def _covers(a, b):
    return a[0] <= b[0] and a[1] <= b[1] and a[2] <= b[2] and a[3] <= b[3]


def _frontier(start, low, high, cost, maximum):
    """Enumerate acyclic flows by settling one possible source at a time.

    Subtract the minimum flow on any directed cycle. Final stocks stay
    unchanged, every charge is nonnegative and movement strictly improves.
    Thus every efficient score has a topological order. For each source,
    combine parallel shipments into the fewest trips that carry that load.

    After a source is settled, future choices depend only on the remaining
    stock and nodes. Scores add componentwise, so a dominated suffix can
    never improve any feasible plan, even with both resource limits set.
    """
    @cache
    def plans(nodes, stock):
        if all(low[i] <= stock[i] <= high[i] for i in nodes):
            return (((0, 0, 0, 0), ()),)
        winners = {}

        def distribute(k, required, room, steps, amount, price, time):
            if steps > MAX_TRIPS or amount > maximum:
                return
            if k == len(targets) or room == 0:
                if required > 0:
                    return
                for (s, a, p, t), suffix in plans(others, tuple(values)):
                    if steps + s > MAX_TRIPS or amount + a > maximum:
                        continue
                    score = (steps + s, amount + a, price + p, time + t)
                    if any(_covers(prior, score) for prior in winners):
                        continue
                    for prior in tuple(winners):
                        if _covers(score, prior):
                            del winners[prior]
                    winners[score] = tuple(path) + suffix
                return
            j = targets[k]
            least = max(required, 0) if k == len(targets) - 1 else 0
            for load in range(least, room + 1):
                s, a, p, t = cost[i, j][load]
                if load:
                    values[j] += load
                    path.append((i, j, load))
                distribute(k + 1, required - load, room - load, steps + s, amount + a, price + p, time + t)
                if load:
                    path.pop()
                    values[j] -= load

        for i in nodes:
            if stock[i] < low[i]:
                continue
            others = tuple(j for j in nodes if j != i)
            targets = tuple(j for j in others if (i, j) in cost)
            required = max(0, stock[i] - high[i])
            room = min(stock[i] - low[i], sum(high[j] - stock[j] for j in others))
            if room < required or (required and not targets):
                continue
            values = list(stock)
            values[i] = 0
            path = []
            distribute(0, required, room, 0, 0, 0, 0)
        return tuple(winners.items())

    try:
        return sorted(plans(tuple(range(len(start))), start))
    finally:
        plans.cache_clear()


def solve(goal, before, low, high):
    n = len(before)
    edges = [(i, j) for i in range(n) for j in range(n) if i != j and (i, j) not in goal.blocked_routes]
    if issue := network._cut(before, low, high, edges, [k.place for k in goal.keys]):
        return issue
    minimum = network._minimum(before, low, high, edges)
    if not minimum:
        return ((tuple(before), ()),)
    if goal.limit is not None and minimum > goal.limit:
        return network.Issue("movement_limit", f"The open routes require at least {minimum} item movements. "
                             f"Your total movement limit is {goal.limit}.", minimum)
    trips = network.Issue("trip_limit", f"The plan moving the fewest items needs more than {MAX_TRIPS} "
                          "trips at this capacity. Try a larger load per trip or reopen a route.", minimum)
    capacity = goal.capacity or sum(before)
    if minimum > MAX_TRIPS * capacity:
        return trips
    # For fixed trip counts the flow bounds are integral multiples of scale.
    # Minimize movement under those edge capacities in scaled units. An
    # integral optimum exists and can only reduce handling and fixed costs.
    scale = gcd(*before, *low, *high, capacity)
    total = sum(before) // scale
    if total > SEARCH_TOTAL[n]:
        return network.Issue("search_limit", f"Comparing route rates for {n} containers supports up to "
                             f"{SEARCH_TOTAL[n]} items after common factors are removed. "
                             "Try a smaller example or clear all route rates.", minimum)
    cap = capacity // scale
    start, lower, upper = (tuple(v // scale for v in row) for row in (before, low, high))
    cost = {}
    for i, j in edges:
        scores = []
        for load in range(total + 1):
            steps = (load + cap - 1) // cap
            fee = charges(goal, i, j, load * scale, steps)
            scores.append((steps, load * scale, fee["cost"] or 0, fee["time"] or 0))
        cost[i, j] = scores
    maximum = goal.limit if goal.limit is not None else MAX_TRIPS * capacity
    frontier = _frontier(start, lower, upper, cost, maximum)
    if not any(score[1] == minimum for score, _ in frontier):
        return trips
    if len(frontier) > MAX_OPTIONS:
        return network.Issue("search_limit", f"More than {MAX_OPTIONS} routes offer distinct trade-offs. "
                             "Simplify the rates or tighten the movement limit.", minimum)
    options = []
    for score, path in frontier:
        if max(score) > _MAX:
            return network.Issue("search_limit", "The totals are too large to display exactly. "
                                 "Reduce the quantities or rates.", minimum)
        moves = tuple(network._ordered(path, cap, scale))
        after = list(before)
        for i, j, amount in moves:
            after[i] -= amount
            after[j] += amount
        options.append((tuple(after), moves))
    return tuple(options)
