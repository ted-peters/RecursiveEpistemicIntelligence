"""Enforce inventory bounds and directed load limits on every trip."""
from __future__ import annotations

from math import gcd

from . import memory_capacity as loads
from . import memory_route_search as pricing
from . import memory_routes as network
from .memory_limits import _MAX


# Limit work as well as inventory size. Many distinct prices and durations can
# make paths to the same inventory incomparable even on a very small network.
MAX_WORK = 2_000_000


def _direct(goal, before, low, high, minimum, trip_limit):
    """Direct shipments only increase recipients' stock and decrease donors'.

    When every direction has the same load limit and rates and all routes
    are open, relaying an item cannot improve on a direct shipment.
    """
    if goal.capacity is None:
        candidates = tuple((r.after, r.moves) for r in goal._direct(before, low, high, minimum))
    else:
        candidates = loads.allocate(before, low, high, goal.limit, goal.capacity, allow_partial=True)
    # A shorter remaining horizon can rule out the lightest plan while
    # the shortest one still fits. The limit never creates a new optimum.
    return tuple(row for row in dict.fromkeys(candidates or ()) if len(row[1]) <= trip_limit)


def _frontier(goal, start, low, high, caps, leg_limits, capacity, scale, minimum, trip_limit):
    """Enumerate individual trips, retaining one path per efficient score.

    Future legal moves depend on current stock alone. All four scores add
    across trips and higher values never improve feasibility. A dominated
    prefix at the same stock can therefore be discarded. Keep the actual
    trip sequence, since combining loads or sorting legs can overflow a box.
    """
    maximum = trip_limit * capacity
    if goal.limit is not None:
        maximum = min(maximum, goal.limit // scale)

    fees = {}
    for (i, j), limit in leg_limits.items():
        fees[i, j] = [(0, 0)]
        for n in range(1, min(limit // scale, caps[i], caps[j]) + 1):
            fee = pricing.charges(goal, i, j, n * scale)
            fees[i, j].append((fee["cost"] or 0, fee["time"] or 0))

    # The movement component stays in scaled units, all charges in original
    # cents and seconds. The other bounds are also expressed in scaled units.
    first = (0, 0, 0, 0)
    seen = {start: [first]}
    layer = [(start, first, ())]
    winners = {}
    work = 0
    exhausted = network.Issue("search_limit", "The storage search reached its work limit. "
                              "Try fewer items, simpler rates or a tighter movement limit.", minimum)
    while layer:
        following = []
        for stock, score, path in layer:
            work += len(seen[stock]) + len(winners)
            if work > MAX_WORK:
                return exhausted
            if score not in seen[stock] or any(pricing._covers(p, score) for p in winners):
                continue
            steps, amount, price, time = score
            need = sum(max(0, a - v) for a, v in zip(low, stock))
            excess = sum(max(0, v - b) for b, v in zip(high, stock))
            remaining = max(need, excess)
            if not remaining:
                for p in tuple(winners):
                    if pricing._covers(score, p):
                        del winners[p]
                winners[score] = (tuple(v * scale for v in stock), path)
                continue
            if amount + remaining > maximum or remaining > (trip_limit - steps) * capacity:
                continue
            for (i, j), charges in fees.items():
                room = min(stock[i], caps[j] - stock[j], len(charges) - 1, maximum - amount)
                for load in range(room, 0, -1):
                    cost, seconds = charges[load]
                    new = (steps + 1, amount + load, price + cost, time + seconds)
                    after = list(stock)
                    after[i] -= load
                    after[j] += load
                    state = tuple(after)
                    prior = seen.get(state, ())
                    work += 1 + len(prior)
                    if work > MAX_WORK:
                        return exhausted
                    if any(pricing._covers(p, new) for p in prior):
                        continue
                    seen[state] = [p for p in prior if not pricing._covers(new, p)] + [new]
                    following.append((state, new, (*path, (i, j, load * scale))))
        # All shorter paths are settled. Later plans cannot improve the trip
        # count of any winner, so these scores cannot disappear in later layers.
        if len(winners) > pricing.MAX_OPTIONS:
            return network.Issue("search_limit", f"More than {pricing.MAX_OPTIONS} routes offer distinct trade-offs. "
                                 "Simplify the rates or tighten the movement limit.", minimum)
        layer = following
    if any(max(score) > _MAX for score in winners):
        return network.Issue("search_limit", "The totals are too large to display exactly. "
                             "Reduce the quantities or rates.", minimum)
    return tuple(winners[score] for score in sorted(winners))


def solve(goal, before, low, high):
    """Compare all efficient scores within both the trip and movement limits."""
    n, total = len(before), sum(before)
    places = [k.place for k in goal.keys]
    reserved = [0] * n
    for i, amount in goal.reserves:
        reserved[i] = amount
    for i, cap in goal.storage_limits:
        if reserved[i] > cap:
            return network.Issue("reserve_limit", f"The {places[i]} has a reserve of {reserved[i]} "
                                 f"but can hold only {cap}. Lower the reserve or raise the storage limit.")
    caps = [total] * n
    for i, cap in goal.storage_limits:
        if before[i] > cap:
            return network.Issue("storage_limit", f"The {places[i]} starts with {before[i]}, "
                                 f"above its storage limit of {cap}. Raise that limit to at least {before[i]}.")
        if low[i] > cap:
            return network.Issue("storage_limit", f"The {places[i]} needs at least {low[i]} at the end "
                                 f"but can hold only {cap}. Raise its storage limit or change the target.")
        caps[i] = min(cap, total)
    upper = [min(h, c) for h, c in zip(high, caps)]
    if sum(upper) < total:
        return network.Issue("storage_limit", f"With these storage limits and final targets, only {sum(upper)} "
                             f"of {total} items fit. Increase the available space by at least {total - sum(upper)}.")
    edges = [(i, j) for i in range(n) for j in range(n) if i != j and (i, j) not in goal.blocked_routes]
    if issue := network._cut(before, low, high, edges, places):
        return issue
    if issue := network._cut(before, low, upper, edges, places):
        return network.Issue("storage_limit", issue.message + " Increase storage or change the targets.")
    edges = [(i, j) for i, j in edges if caps[i] and caps[j]]
    if network._cut(before, low, upper, edges, places):
        empty = ", ".join(places[i] for i, cap in goal.storage_limits if cap == 0)
        return network.Issue("storage_limit", "Meeting all targets requires a stop with no storage space "
                             f"({empty}). Give a relay room for at least one item or change the targets.")

    if not any(reserved):
        return _movable(goal, before, low, upper, caps, edges)

    # Diagnose impossible targets and cuts in the original quantities so
    # that messages describe the same inventory the user sees.
    for i, amount in goal.reserves:
        if before[i] < amount:
            return network.Issue("reserve_limit", f"The {places[i]} starts with {before[i]}, below "
                                 f"its reserve of {amount}. Lower the reserve to {before[i]} or less.")
        if high[i] < amount:
            return network.Issue("reserve_limit", f"The {places[i]} must finish with at most {high[i]} "
                                 f"but must keep at least {amount}. Lower the reserve or change the target.")
    floors = [max(v, r) for v, r in zip(low, reserved)]
    if sum(floors) > total:
        return network.Issue("reserve_limit", f"The reserves and final targets together require at least "
                             f"{sum(floors)} items. Only {total} are available. Reduce those requirements "
                             f"by at least {sum(floors) - total} in total.")
    if issue := network._cut(before, floors, upper, edges, places):
        return network.Issue("reserve_limit", issue.message + " Lower a reserve or change the targets.")
    edges = [(i, j) for i, j in edges if caps[i] > reserved[i] and caps[j] > reserved[j]]
    if network._cut(before, floors, upper, edges, places):
        full = ", ".join(places[i] for i, cap in goal.storage_limits if reserved[i] == cap > 0)
        return network.Issue("reserve_limit", f"A required stop has no room above its reserve ({full}). "
                             "Lower the reserve or increase storage to let items pass through.")

    # Subtract the same protected quantity from each position in the
    # itinerary. This gives a bijection to nonnegative inventories whose
    # steps have exactly the same loads, movement, charges and duration.
    # Clamp redundant upper bounds before computing a common scale.
    free = total - sum(reserved)
    start = [v - r for v, r in zip(before, reserved)]
    lower = [v - r for v, r in zip(floors, reserved)]
    maximum = [min(v - r, free) for v, r in zip(upper, reserved)]
    room = [min(v - r, free) for v, r in zip(caps, reserved)]
    result = _movable(goal, start, lower, maximum, room, edges)
    if isinstance(result, network.Issue):
        return result
    return tuple((tuple(v + r for v, r in zip(after, reserved)), moves) for after, moves in result)


def _movable(goal, before, low, upper, caps, edges):
    """Solve using only the stock and storage available above the reserves."""
    n, total = len(before), sum(before)
    # Ignoring the trip bound, any unit of flow can travel a simple path of
    # positive-capacity nodes. Empty relays receive first, full relays send
    # first. These neighboring precedence rules cannot form a cycle on a path.
    minimum = network._minimum(before, low, upper, edges)
    if not minimum:
        return ((tuple(before), ()),)
    if goal.limit is not None and minimum > goal.limit:
        if goal.checkpoint:
            unit = "movement" if minimum == 1 else "movements"
            return network.Issue("movement_limit", f"Reaching the targets needs at least {minimum} more item {unit}. "
                                 f"Your remaining movement limit is {goal.limit}.", minimum)
        return network.Issue("movement_limit", f"The plan needs at least {minimum} item movements. "
                             f"Your total movement limit is {goal.limit}.", minimum)
    trip_limit = loads.MAX_TRIPS
    if goal.checkpoint:
        trip_limit -= goal.checkpoint.trips
        if not trip_limit:
            return network.Issue("trip_limit", f"All {loads.MAX_TRIPS} trips have been used. "
                                 "No trips remain to reach the targets.", minimum)
        message = (f"With {goal.checkpoint.trips} of {loads.MAX_TRIPS} trips used, no plan fits within "
                   f"the remaining {trip_limit} {'trip' if trip_limit == 1 else 'trips'}.")
    else:
        message = f"No plan fits within {trip_limit} trips under the current restrictions."
    trips = network.Issue("trip_limit", message + " Try increasing storage or the load per trip.", minimum)
    capacity = min(goal.capacity or total, total)
    if minimum > trip_limit * capacity:
        return trips
    if not goal.blocked_routes and not goal.route_rates and not goal.route_capacities:
        return _direct(goal, before, low, upper, minimum, trip_limit) or trips

    # A small direct load can make a detour with more movement take fewer
    # trips. Keep each usable direction separate, including reverse edges.
    local = {(i, j): v for i, j, v in goal.route_capacities}
    leg_limits = {edge: min(capacity, local.get(edge, capacity)) for edge in edges}

    # Fix any proposed sequence of trip slots. Model inventory held between
    # slots as edges in a time-expanded flow network, bounded by storage.
    # All its bounds are multiples of scale. Minimizing movement in scaled
    # units has an integral optimum. This cannot increase per-item charges,
    # and dropping unused slots can only save trips and fixed fees.
    scale = gcd(*before, *low, *upper, *caps, capacity, *leg_limits.values())
    if total // scale > pricing.SEARCH_TOTAL[n]:
        return network.Issue("search_limit", f"Comparing storage and routes for {n} containers supports up to "
                             f"{pricing.SEARCH_TOTAL[n]} items after common factors are removed. "
                             "Try a smaller example or clear the route restrictions and rates.", minimum)
    rows = (tuple(v // scale for v in row) for row in (before, low, upper, caps))
    return _frontier(goal, *rows, leg_limits, capacity // scale, scale, minimum, trip_limit) or trips
