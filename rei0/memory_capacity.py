"""Trip load limits and exact direct planning with a common capacity."""
from __future__ import annotations

from itertools import product


MAX_TRIPS = 24  # Also bounds the numbered itinerary and its projected states.


def valid(value):
    return type(value) is int and 1 <= value <= 999999


def valid_routes(entries, size):
    """Require one positive, integer limit per directed edge, in row order."""
    if not isinstance(entries, tuple) or len(entries) > size * (size - 1):
        return False
    last = (-1, -1)
    for entry in entries:
        if not isinstance(entry, tuple) or len(entry) != 3:
            return False
        i, j, cap = entry
        if (type(i) is not int or type(j) is not int or not 0 <= i < size or not 0 <= j < size
                or i == j or (i, j) <= last or not valid(cap)):
            return False
        last = (i, j)
    return True


def describe_routes(keys, entries):
    return [dict(source=keys[i].place, destination=keys[j].place, capacity=cap) for i, j, cap in entries]


def _splits(total, lower, upper):
    """Possible trip counts on one row, pruning the tail before recursing."""
    if len(lower) == 1:
        if lower[0] <= total <= upper[0]:
            yield (total,)
        return
    lo = max(lower[0], total - sum(upper[1:]))
    hi = min(upper[0], total - sum(lower[1:]))
    for value in range(lo, hi + 1):
        for rest in _splits(total - value, lower[1:], upper[1:]):
            yield (value, *rest)


def _sides(before, low, high):
    """Each active container either sends or receives. Orient the smaller side as rows."""
    signs = []
    for value, lo, hi in zip(before, low, high, strict=True):
        signs.append((1,) if value < lo else (-1,) if value > hi else
                     tuple(s for s, possible in ((-1, value > lo), (1, value < hi)) if possible) or (0,))
    for directions in product(*signs):
        send, receive = [], []
        for i, sign in enumerate(directions):
            if sign == -1:
                send.append((i, max(0, before[i] - high[i]), before[i] - low[i]))
            if sign == 1:
                receive.append((i, max(0, low[i] - before[i]), high[i] - before[i]))
        if send and receive:
            yield (receive, send, True) if len(send) > len(receive) else (send, receive, False)


def _matrices(rows, columns, trips, capacity):
    """Enumerate trip slots, not individual items. At most two rows and six edges."""
    def needed(amount):
        return (amount + capacity - 1) // capacity

    (_, a_min, a_max), (_, b_min, b_max) = rows
    required = tuple(needed(lo) for _, lo, hi in columns)
    if sum(required) > trips:
        return
    # A shortest route never needs two partly filled trips on the same edge.
    upper_a = tuple(needed(min(hi, a_max)) for _, lo, hi in columns)
    upper_b = tuple(needed(min(hi, b_max)) for _, lo, hi in columns)
    lower_a = tuple(max(0, n - m) for n, m in zip(required, upper_b))
    first = max(needed(a_min), trips - min(b_max, sum(upper_b)))
    last = min(a_max, sum(upper_a), trips - needed(b_min))
    for count in range(first, last + 1):
        for a in _splits(count, lower_a, upper_a):
            lower_b = tuple(max(0, n - m) for n, m in zip(required, a))
            for b in _splits(trips - count, lower_b, upper_b):
                yield [(x * capacity, y * capacity, lo, min(hi, (x + y) * capacity))
                       for x, y, (_, lo, hi) in zip(a, b, columns)]


def _bounds(slots):
    """Exact ranges for total from row A, from B and from both combined.

    Each column permits 0 <= x <= a, 0 <= y <= b, lo <= x+y <= hi.
    Adding these polygons adds their extrema in these same six directions.
    The integer decomposition is constructed one column at a time in _route.
    """
    amin = amax = bmin = bmax = lower = upper = 0
    for a, b, lo, hi in slots:
        amin += max(0, lo - b)
        amax += min(a, hi)
        bmin += max(0, lo - a)
        bmax += min(b, hi)
        lower += lo
        upper += hi
    return amin, amax, bmin, bmax, lower, upper


def _totals(rows, slots, limit):
    amin, amax, bmin, bmax, lower, upper = _bounds(slots)
    amin, amax = max(amin, rows[0][1]), min(amax, rows[0][2])
    bmin, bmax = max(bmin, rows[1][1]), min(bmax, rows[1][2])
    total = max(lower, amin + bmin)
    if amin > amax or bmin > bmax or total > min(upper, amax + bmax, limit):
        return None
    a = max(amin, total - bmax)
    return a, total - a


def _route(before, capacity, rows, columns, reverse, slots, a, b):
    after = list(before)
    moves = []
    for k, (place, _, _) in enumerate(columns):
        # Reserve a feasible remainder for both rows and their sum.
        amin, amax, bmin, bmax, _, upper = _bounds(slots[k + 1:])
        acap, bcap, lo, _ = slots[k]
        xmin, ymin = max(0, a - amax), max(0, b - bmax)
        total = max(lo, xmin + ymin, a + b - upper)
        x = max(xmin, total - min(bcap, b - bmin))
        y = total - x
        a -= x
        b -= y
        for (other, _, _), amount in zip(rows, (x, y)):
            if amount:
                source, dest = (place, other) if reverse else (other, place)
                after[source] -= amount
                after[dest] += amount
                while amount:
                    load = min(amount, capacity)
                    moves.append((source, dest, load))
                    amount -= load
    return tuple(after), tuple(sorted(moves, key=lambda m: (m[0], m[1], -m[2])))


def allocate(before, low, high, limit, capacity, *, allow_partial=False):
    """Return shortest and lightest routes, or None if a full comparison exceeds MAX_TRIPS.

    With allow_partial, return the shortest route alone when it fits but
    the global movement minimum would need more than MAX_TRIPS. It is then
    the entire efficient set within the trip bound.

    Relays cannot help. Match incoming and outgoing loads at an intermediate
    place, shortcutting the smaller load each time. Each match retires at least
    one original trip, and any unmatched remainder stays within its load limit.

    M is the greater of total excess and total need. Moving M on a greedy
    direct route needs at most n-1 edges, so rounding its loads up separately
    costs at most n-2 extra trips beyond ceil(M/capacity).

    With <=5 places the lightest option takes at most one more trip than
    the shortest. In a shortest, minimum-cost-in-items route moving Q>M,
    both sides have slack above required movement. No slack sender ships
    to a slack receiver (we could reduce that load). Thus the smaller side
    has two places, one with slack and one without. Redirect Q-M items of
    the slack row's loads to the other row, removing the same amount from
    that other row's loads to slack columns. Whole trips can be redirected
    intact, with at most one split trip. This attains M and preserves the
    item limit. The two options therefore also suffice for rates and limits.
    """
    if not valid(capacity) or not 3 <= len(before) <= 5:
        raise ValueError("Expected a positive six-digit or smaller capacity and three to five places")
    minimum = max(sum(max(0, lo - v) for v, lo in zip(before, low)),
                  sum(max(0, v - hi) for v, hi in zip(before, high)))
    if limit is not None and minimum > limit:
        return None
    if not minimum:
        return ((tuple(before), ()),) * 2
    first = (minimum + capacity - 1) // capacity
    sides = tuple(_sides(before, low, high))
    shortest = None
    for trips in range(first, min(MAX_TRIPS, first + len(before) - 2) + 1):
        best = None
        ceiling = minimum if shortest else (sum(before) if limit is None else limit)
        for rows, cols, reverse in sides:
            if len(rows) == 1:
                rows = [*rows, (None, 0, 0)]
            for slots in _matrices(rows, cols, trips, capacity):
                if totals := _totals(rows, slots, ceiling):
                    best = rows, cols, reverse, slots, *totals
                    if sum(totals) == minimum:
                        lightest = _route(before, capacity, *best)
                        return shortest or lightest, lightest
                    ceiling = sum(totals) - 1
        if best:
            shortest = _route(before, capacity, *best)
    return (shortest,) if allow_partial and shortest else None
