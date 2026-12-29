"""Directed closures and exact transfer plans with intermediate stops."""
from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations
from math import gcd
import re

from . import memory_hypothetical as hypothetical
from .memory_capacity import MAX_TRIPS


# Keep unrestricted planning independent of inventory size. When a detour
# is necessary these bounds give at most 7,315 distinct inventory states.
SEARCH_TOTAL = {3: 60, 4: 30, 5: 18}
_PLACE = hypothetical._PLACE
_DIRECTION = rf"(?:from {_PLACE} to {_PLACE}|between {_PLACE} and {_PLACE})"
_ROUTE = r"(?:the )?(?:direct )?(?:route|link|connection)"
_LINK = rf"{_ROUTE} {_DIRECTION}"
_CLOSE = r"(?:blocked|closed|unavailable)"
_OPEN = r"(?:open|available|unblocked|reopened)(?: again)?"
_COMMAND = re.compile(rf"(?:please )?(block|close|reopen|open|unblock) {_LINK}")
_STATUS = re.compile(rf"(?:what if )?{_LINK} is ({_CLOSE}|{_OPEN})")
_ALL = re.compile(r"(?:please )?(?:open|reopen|unblock) all (?:the )?(?:routes|links|connections)")
_INLINE = re.compile(rf",? if ({_LINK} is {_CLOSE})(?=$|,? (?:if|at|with|while|prioriti[sz]ing|preferring) )")
_COMMAND_START = re.compile(r"(?:please )?(?:block|close|reopen|open|unblock) (?:all )?(?:the )?(?:direct )?"
                            r"(?:routes?|links?|connections?)\b")
_WORDS = re.compile(r"\b(?:route|link|connection) (?:from|between)\b")
PICK = re.compile(r"(?:please )?(?:choose|use|pick|select) (?:the )?route ([1-9][0-9]?)")
_INVALID = "Name two different containers from this plan. Use “from … to …” for one direction or “between … and …” for both."


@dataclass(frozen=True)
class Edit:
    block: bool
    names: tuple[str, ...] = ()
    both: bool = False

    def apply(self, goal):
        if not self.names:
            return goal.reroute(blocked_routes=())
        links = resolve_edges(self.names, self.both, goal.keys)
        if not links:
            return hypothetical.Blocked(_INVALID)
        current = set(goal.blocked_routes)
        if not self.block and not links.intersection(current):
            return hypothetical.Blocked("That route is already open. Check the direction and ask for a plan again.")
        result = current | links if self.block else current - links
        return goal.reroute(blocked_routes=tuple(sorted(result)))


def resolve_edges(names, both, keys):
    """Use the same directed pairs for closures, prices and carrying limits."""
    places = [key.place for key in keys]
    a, b = (hypothetical._resolve(name, keys) for name in names)
    if a == b or a not in places or b not in places:
        return set()
    i, j = places.index(a), places.index(b)
    return {(i, j), (j, i)} if both else {(i, j)}


def request(text):
    if _ALL.fullmatch(text):
        return Edit(False)
    if match := _COMMAND.fullmatch(text):
        verb, a, b, c, d = match.groups()
        block = verb in ("block", "close")
    elif match := _STATUS.fullmatch(text):
        a, b, c, d, state = match.groups()
        block = bool(re.fullmatch(_CLOSE, state))
    else:
        return None
    return Edit(block, (a or c, b or d), bool(c))


def incomplete(text):
    return _COMMAND_START.match(text)


def unrelated_status(text, edit, keys):
    """A question about a geographic route needn't be an inventory request."""
    if not _STATUS.fullmatch(text):
        return False
    return unrelated_names(edit.names, keys)


def unrelated_names(names, keys):
    return not any(" " in name or hypothetical._resolve(name, keys) for name in names)


def split(text):
    if match := _INLINE.search(text):
        return text[:match.start()] + text[match.end():], request(match[1])
    return text, None


def unconfirmed(text):
    return _WORDS.search(text) or _COMMAND_START.search(text)


def describe(keys, blocked):
    return [dict(source=keys[i].place, destination=keys[j].place) for i, j in blocked]


def caption(keys, blocked):
    # Combine destinations so the longest possible closure list is readable.
    rows = []
    for i, source in enumerate(keys):
        targets = [keys[j].place for a, j in blocked if a == i]
        if targets:
            rows.append(f"{source.place} → " + ", ".join(targets))
    return "Blocked routes — " + " · ".join(rows) + ". Each leg counts as a transfer and adds its full load to the total moved."


@dataclass(frozen=True)
class Issue:
    reason: str
    message: str
    minimum: int | None = None


def _cut(before, low, high, edges, places):
    """An isolated group cannot import a shortage or export an excess."""
    for size in range(1, len(before)):
        for group in combinations(range(len(before)), size):
            held = sum(before[i] for i in group)
            need = sum(low[i] for i in group)
            room = sum(high[i] for i in group)
            if need > held and not any(i not in group and j in group for i, j in edges):
                names = ", ".join(places[i] for i in group)
                return Issue("disconnected", f"No open route leads into this group ({names}). "
                             f"It has {held} and needs at least {need}.")
            if room < held and not any(i in group and j not in group for i, j in edges):
                names = ", ".join(places[i] for i in group)
                return Issue("disconnected", f"No open route leads out of this group ({names}). "
                             f"It has {held} and can finish with at most {room}.")


def _minimum(before, low, high, edges):
    """Minimum movements ignoring trip count, via integral min-cost flow.

    Saturating the sink fills every mandatory final count and sends exactly
    the remaining stock into optional storage. Only real transfers cost one
    per item. Reverse residual arcs let later paths undo earlier assignments.
    """
    n = len(before)
    source, extra, sink = n, n + 1, n + 2
    total = sum(before)
    graph = [[] for _ in range(n + 3)]

    def connect(i, j, amount, price=0):
        graph[i].append([j, amount, price, len(graph[j])])
        graph[j].append([i, 0, -price, len(graph[i]) - 1])

    for i, value in enumerate(before):
        connect(source, i, value)
        connect(i, sink, low[i])
        connect(i, extra, high[i] - low[i])
    connect(extra, sink, total - sum(low))
    for i, j in edges:
        connect(i, j, total, 1)

    cost = 0
    left = total
    while left:
        distance = [float("inf")] * len(graph)
        previous = [None] * len(graph)
        distance[source] = 0
        for _ in range(len(graph) - 1):
            changed = False
            for i, row in enumerate(graph):
                for arc in row:
                    j, room, price, _ = arc
                    if room and distance[j] > distance[i] + price:
                        distance[j] = distance[i] + price
                        previous[j] = (i, arc)
                        changed = True
            if not changed:
                break
        if previous[sink] is None:
            raise ValueError("Infeasible flow after checking every directed cut")
        path = []
        j = sink
        while j != source:
            j, arc = previous[j]
            path.append(arc)
        amount = min(arc[1] for arc in path)
        for arc in path:
            arc[1] -= amount
            graph[arc[0]][arc[3]][1] += amount
        cost += amount * distance[sink]
        left -= amount
    return cost


def _ordered(moves, capacity, scale):
    """Consolidate identical legs, sending inbound stock before it is used."""
    flows = {}
    for i, j, amount in moves:
        flows[i, j] = flows.get((i, j), 0) + amount
    # A cycle could be cancelled to save movements with no extra trips.
    # Consequently no efficient plan has one. Parallel loads can be packed
    # full apart from the last one, leaving step counts unchanged.
    while flows:
        destinations = {j for i, j in flows}
        source = min(i for i, j in flows if i not in destinations)
        for i, j in sorted(tuple(flows)):
            if i == source:
                amount = flows.pop((i, j))
                while amount:
                    load = min(capacity, amount)
                    yield i, j, load * scale
                    amount -= load


def _frontier(start, low, high, edges, capacity, minimum, limit, scale):
    """Breadth first by leg count. Keep only improvements in movement.

    Future actions depend solely on the current counts. Reaching the same
    state with at least as many trips and movements cannot improve any rate,
    limit or preference. Stop when the absolute movement bound is achieved.
    """
    layer = {start: (0, ())}
    spent = {start: 0}
    results = []
    ceiling = min(limit, MAX_TRIPS * capacity)
    for depth in range(MAX_TRIPS + 1):
        next_layer = {}
        winner = None
        for state, (cost, path) in layer.items():
            if cost > ceiling:
                continue
            if all(a <= v <= b for a, v, b in zip(low, state, high)):
                winner = (tuple(v * scale for v in state), tuple(_ordered(path, capacity, scale)))
                if cost == minimum:
                    return (*results, winner)
                ceiling = cost - 1
                continue
            if depth == MAX_TRIPS or cost == ceiling:
                continue
            for i, j in edges:
                for load in range(min(state[i], capacity, ceiling - cost), 0, -1):
                    values = list(state)
                    values[i] -= load
                    values[j] += load
                    destination = tuple(values)
                    new = cost + load
                    if new < spent.get(destination, ceiling + 1):
                        spent[destination] = new
                        next_layer[destination] = new, (*path, (i, j, load))
        if winner:
            results.append(winner)
        if not next_layer:
            break
        layer = next_layer
    return None


def solve(before, low, high, blocked, capacity, limit, places):
    """Find every efficient (trip count, movement) pair for this directed graph."""
    n = len(before)
    edges = [(i, j) for i in range(n) for j in range(n) if i != j and (i, j) not in blocked]
    if issue := _cut(before, low, high, edges, places):
        return issue
    minimum = _minimum(before, low, high, edges)
    if limit is not None and minimum > limit:
        return Issue("movement_limit", f"The open routes require at least {minimum} item movements. "
                     f"Your total movement limit is {limit}.", minimum)
    trips = Issue("trip_limit", f"The plan moving the fewest items needs more than {MAX_TRIPS} trips "
                  "at this capacity. Try a larger load per trip or reopen a route.", minimum)
    capacity = capacity or max(1, sum(before))
    if minimum > MAX_TRIPS * capacity:
        return trips
    # Fixing a trip count per edge gives a network flow with integral bounds.
    # Dividing every bound by a common factor preserves its integral optimum.
    # The movement limit filters these optima, so it need not divide evenly.
    scale = gcd(*before, *low, *high, capacity)
    if sum(before) // scale > SEARCH_TOTAL[n]:
        return Issue("search_limit", f"This detour is beyond the search size for {n} containers. "
                     f"The preview handles up to {SEARCH_TOTAL[n]} items after common factors are removed. "
                     "Try a smaller example or reopen a route.", minimum)
    start, lower, upper = (tuple(v // scale for v in row) for row in (before, low, high))
    cap = capacity // scale
    maximum = limit // scale if limit is not None else MAX_TRIPS * cap
    return _frontier(start, lower, upper, edges, cap, minimum // scale, maximum, scale) or trips
