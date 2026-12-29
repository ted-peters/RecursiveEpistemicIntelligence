"""Directional per-trip limits on one distribution offer."""
from __future__ import annotations

from dataclasses import dataclass
import re

from . import memory_capacity as loads
from . import memory_counts as counts
from . import memory_hypothetical as hypothetical
from . import memory_limits as limits
from . import memory_routes as routes
from .quantities import parse_count


_ENDS = rf"(?:(?:on|for) {routes._ROUTE} )?{routes._DIRECTION}"
_RULE = r"(?:the )?(?:route )?(?:(?:(?:trip|carrying) )?capacity|load limit)"
_CARRY = r"(?:can (?:only )?(?:carry|take|handle)|has (?:a )?(?:(?:carrying |trip )?capacity|load limit) of|is limited to)"
_NAMED = rf"{routes._LINK} {_CARRY}"
_SET = re.compile(rf"(?:please )?(?:set|change|update) {_RULE} {_ENDS} to (.+)")
_STATE = re.compile(rf"(?:what if )?{_RULE} {_ENDS} is (.+)")
_LINK = re.compile(rf"(?:what if )?{_NAMED} (.+)")
_CARRIER = r"(?:i|we) can (?:only )?carry"
_BASIS = r"(?:per|each|a) trip"
_TRIP = re.compile(rf"(?:(?:what if )?{_CARRIER}|(?:please )?set {_RULE} to) (.+? {_BASIS}) {_ENDS}")
_TRIP_END = re.compile(rf"(?:what if )?{_CARRIER} (.+?) {_ENDS} {_BASIS}")
_LIMIT = re.compile(rf"(?:please )?limit {routes._LINK} to (.+)")
_CLEAR = re.compile(rf"(?:please )?(?:clear|remove|drop) {_RULE} {_ENDS}")
_RESET = re.compile(r"(?:please )?(?:clear|remove|drop) all (?:the )?route (?:capacities|load limits)")
_WORDS = re.compile(r"\b(?:route (?:capacit(?:y|ies)|load limits?)|(?:capacity|load limit) (?:from|between))\b")
_COMMAND = re.compile(r"(?:please )?(?:set|change|update|remove|clear|drop) (?:all )?(?:the )?"
                      r"(?:route (?:capacit(?:y|ies)|load limits?)|(?:capacity|load limit) (?:from|between))\b")
_INLINE = re.compile(rf",? (?:if|assuming) ({_NAMED} .+?|{_CARRIER} .+? {_BASIS} {_ENDS}|"
                     rf"{_CARRIER} .+? {_ENDS} {_BASIS}|{_RULE} {_ENDS} is .+?)"
                     r"(?=$|,? (?:if|with|while|assuming|prioriti[sz]ing|preferring|favo[u]?ring|at(?! (?:most |a time))) )")
_AMOUNT = re.compile(rf"(?:(?:at most|up to|no more than|only|a maximum of) )?({counts._AMOUNT})"
                     rf"(?: ({counts._ITEM}))?(?: (?:(?:per|each|a) trip|per transfer|at a time))?")
_HELP = ("Give one route and a whole load from 1 to 999999 per trip. "
         "For example, “Set route capacity from red to blue to 2 items per trip.” "
         "To stop all trips on a route, block it.")


@dataclass(frozen=True)
class Edit:
    names: tuple[str, ...] = ()
    both: bool = False
    capacity: int | None = None
    unit: str | None = None

    def apply(self, goal):
        if self.unit and self.unit != goal.keys[0].unit:
            return hypothetical.Blocked("Use the same item as the original plan for the route capacity.")
        rules = {(i, j): cap for i, j, cap in goal.route_capacities}
        if self.names:
            edges = routes.resolve_edges(self.names, self.both, goal.keys)
            if not edges:
                return hypothetical.Blocked(routes._INVALID)
        else:
            edges = set(rules)
        if self.capacity is None:
            if not edges.intersection(rules):
                return hypothetical.Blocked("There are no matching route capacities on this plan.")
            for pair in edges:
                rules.pop(pair, None)
        else:
            for pair in edges:
                rules[pair] = self.capacity
        entries = tuple((i, j, rules[i, j]) for i, j in sorted(rules))
        updated = goal.reroute(route_capacities=entries)
        return limits.with_routes(updated, limits.Limits.for_goal(updated))


def request(text):
    if _RESET.fullmatch(text):
        return Edit()
    if match := _CLEAR.fullmatch(text):
        a, b, c, d = match.groups()
        return Edit((a or c, b or d), bool(c))
    if match := _SET.fullmatch(text) or _STATE.fullmatch(text) or _LINK.fullmatch(text) or _LIMIT.fullmatch(text):
        a, b, c, d, body = match.groups()
    elif match := _TRIP.fullmatch(text) or _TRIP_END.fullmatch(text):
        body, a, b, c, d = match.groups()
    elif _COMMAND.match(text):
        return hypothetical.Blocked(_HELP)
    else:
        return None
    amount = _AMOUNT.fullmatch(body)
    size = parse_count(amount[1]) if amount else None
    if not loads.valid(size):
        return hypothetical.Blocked(_HELP)
    item = amount[2]
    unit = None if item in (None, "items", "item", "units", "unit") else counts.canonical_unit(item, size)
    return Edit((a or c, b or d), bool(c), size, unit)


def split(text):
    """Strip only a complete route clause, leaving other limits to their readers."""
    if match := _INLINE.search(text):
        edit = request(match[1]) or hypothetical.Blocked(_HELP)
        rest = text[:match.start()] + text[match.end():]
        if _INLINE.search(rest):
            return rest, hypothetical.Blocked("Set one route capacity at a time.")
        return rest, edit
    return text, None


def unrelated(text, keys):
    # A geographic observation, including travel time, need not refer to this offer.
    if match := _LINK.fullmatch(text):
        a, b, c, d, _ = match.groups()
        return routes.unrelated_names((a or c, b or d), keys)
    return False


def unconfirmed(text):
    return _WORDS.search(text)


def caption(goal):
    unit = goal.keys[0].unit
    rows = [f"{goal.keys[i].place} → {goal.keys[j].place} {cap} {counts.noun(cap, unit)}"
            for i, j, cap in goal.route_capacities]
    line = "Route capacities per trip — " + ", ".join(rows) + "."
    if goal.capacity is not None:
        line += f" The smaller of the route and overall limits applies on each trip (overall {goal.capacity})."
    return line
