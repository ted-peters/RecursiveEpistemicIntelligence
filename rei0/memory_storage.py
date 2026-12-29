"""Storage limits and minimum reserves for one distribution offer."""
from __future__ import annotations

from dataclasses import dataclass
import re

from . import memory_counts as counts
from . import memory_hypothetical as hypothetical
from . import memory_limits as limits
from .quantities import parse_count


_PLACE = hypothetical._PLACE
_LIMIT = r"(?:the )?storage (?:limit|capacity)"
_HOLD = r"(?:can (?:only )?(?:hold|store)|has room for|has a storage limit of)"
_MAXIMUM = r"(?:(?:at most|no more than|up to|only|a maximum of) )?"
_SET = re.compile(rf"(?:please )?(?:set|change|update) {_LIMIT} (?:for|of|on) {_PLACE} to (.+)"
                  rf"|(?:please )?limit {_PLACE} to (.+)"
                  rf"|(?:what if )?{_LIMIT} (?:for|of|on) {_PLACE} is (.+)")
_STOCK = re.compile(rf"(?:what if )?{_PLACE} {_HOLD} (.+)")
_AMOUNT = re.compile(rf"{_MAXIMUM}({counts._AMOUNT})(?: ({counts._ITEM}))?(?: at (?:once|(?:a|any|any one) time))?")
_CLEAR = re.compile(rf"(?:please )?(?:clear|remove|drop) {_LIMIT} (?:for|of|on|from) {_PLACE}")
_RESET = re.compile(r"(?:please )?(?:clear|remove|drop) all (?:the )?storage (?:limits|capacities)")
_COMMAND = re.compile(rf"(?:please )?(?:(?:set|change|update|clear|remove|drop) (?:all )?"
                      rf"|(?:what if )?){_LIMIT}s?\b")
_INLINE = re.compile(rf",? (?:if|assuming) ({_PLACE} {_HOLD} .+?)"
                     r"(?=$|,? (?:if|with|while|assuming|prioriti[sz]ing|preferring|at(?! (?:a |any |most |once\b))) )")
_WORDS = re.compile(rf"\b(?:storage (?:limits?|capacit(?:y|ies))|{_HOLD})\b")
_HELP = ("Give one storage limit from 0 to 999999 whole items for a container in this plan. "
         "For example, “Set storage limit for the green box to 2 items.”")


@dataclass(frozen=True)
class Edit:
    name: str | None = None
    limit: int | None = None
    unit: str | None = None
    reserve: bool = False

    def apply(self, goal):
        label = "reserve" if self.reserve else "storage limit"
        entries = dict(goal.reserves if self.reserve else goal.storage_limits)
        if self.name is None:
            if not entries:
                return hypothetical.Blocked(f"This plan has no {label}s to clear.")
            entries.clear()
        else:
            place = hypothetical._resolve(self.name, goal.keys)
            places = [key.place for key in goal.keys]
            if place not in places:
                return hypothetical.Blocked("Name one container from this plan. Use its full name if needed.")
            if self.unit and self.unit != goal.keys[0].unit:
                return hypothetical.Blocked(f"Use the same item as the original plan for the {label}.")
            index = places.index(place)
            if self.limit is not None:
                entries[index] = self.limit
            elif entries.pop(index, None) is None:
                return hypothetical.Blocked(f"The {place} has no {label} on this plan.")
        rules = tuple(sorted(entries.items()))
        updated = goal.reroute(reserves=rules) if self.reserve else goal.reroute(storage_limits=rules)
        return limits.with_routes(updated, limits.Limits.for_goal(updated))


def request(text, *, active=False):
    """Treat 'holds' as a count. 'Can hold' refers to space, never evidence."""
    if _RESET.fullmatch(text):
        return Edit()
    if match := _CLEAR.fullmatch(text):
        return Edit(match[1])
    if match := _SET.fullmatch(text):
        name, body = (part for part in match.groups() if part is not None)
        if match[3] and " " not in name and not active:
            return None
    elif match := _STOCK.fullmatch(text):
        name, body = match.groups()
        if name in ("i", "we", "you", "it", "they", "he", "she") or (not active and " " not in name):
            return None
    elif _COMMAND.match(text):
        return hypothetical.Blocked(_HELP)
    else:
        return None
    amount = _AMOUNT.fullmatch(body)
    value = parse_count(amount[1]) if amount else None
    if value is None:
        return hypothetical.Blocked(_HELP)
    item = amount[2]
    unit = None if item in (None, "item", "items", "unit", "units") else counts.canonical_unit(item, value)
    return Edit(name, value, unit)


def split(text):
    """Remove one inline condition, keeping every other part of the request."""
    if match := _INLINE.search(text):
        return text[:match.start()] + text[match.end():], request(match[1], active=True) or hypothetical.Blocked(_HELP)
    return text, None


def unconfirmed(text):
    return _WORDS.search(text)


def valid(entries, size):
    """One sorted integer bound per named container. Zero is an explicit value."""
    if not isinstance(entries, tuple) or len(entries) > size:
        return False
    last = -1
    for entry in entries:
        if not isinstance(entry, tuple) or len(entry) != 2:
            return False
        index, limit = entry
        if type(index) is not int or not last < index < size or type(limit) is not int or not 0 <= limit <= 999999:
            return False
        last = index
    return True


def describe(keys, entries):
    return [dict(place=keys[i].place, limit=limit) for i, limit in entries]


def captions(goal, before, moves=None):
    """Report the highest and lowest counts along the selected itinerary."""
    if not goal.storage_limits and not goal.reserves:
        return
    held = list(before)
    peak, lowest = held.copy(), held.copy()
    for i, j, load in moves or ():
        held[i] -= load
        held[j] += load
        peak[j] = max(peak[j], held[j])
        lowest[i] = min(lowest[i], held[i])
    for rules, label, measure, values in (
            (goal.storage_limits, "Storage limits", "peaks at", peak),
            (goal.reserves, "Minimum reserves", "lowest", lowest)):
        if not rules:
            continue
        rows = []
        for i, bound in rules:
            name = goal.keys[i].place
            occupancy = f"starts at {before[i]}"
            if moves is not None:
                occupancy += f", {measure} {values[i]}"
            rows.append(f"{name} {bound} {counts.noun(bound, goal.keys[i].unit)} ({occupancy})")
        yield label + " at every step — " + ", ".join(rows) + "."
