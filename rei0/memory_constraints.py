"""Whole-item limits on the final counts of a two-container transfer."""
from __future__ import annotations

from dataclasses import dataclass, replace
import re

from . import memory_counts as counts
from . import memory_hypothetical as hypothetical
from .quantities import parse_count


_PLACE = hypothetical._PLACE
_AMOUNT = rf"({counts._AMOUNT})(?: ({counts._ITEM}))?"
_RELATION = r"(at least|no fewer than|at most|no more than|exactly)"
_VERB = r"(?:has|holds|gets|keeps|contains|needs|would have|will have|ends up with)"
_COUNT = re.compile(rf"{_PLACE} {_VERB} (?:{_RELATION} )?{_AMOUNT}")
_GIVE = re.compile(rf"give {_PLACE} (?:{_RELATION} )?{_AMOUNT}")
_KEEP = re.compile(rf"(?:(?:keep|leave) )?(?:{_RELATION} )?{_AMOUNT} in {_PLACE}")
_SHORT = re.compile(rf"{_PLACE} {_RELATION} {_AMOUNT}")
_SAME = re.compile(rf"{_RELATION} {_AMOUNT}")
BOUND = re.compile(r"\b(?:at least|no fewer than|at most|no more than|between)\b")
_RANGE = re.compile(rf"\bbetween ({counts._AMOUNT}(?: {counts._ITEM})?) and ({counts._AMOUNT})\b")
_RELATIONS = {"at least": "at_least", "no fewer than": "at_least",
              "at most": "at_most", "no more than": "at_most", "exactly": "exactly"}
_INVALID = ("Please give one to six final counts. For each, name a container and use "
            "“at least”, “at most” or “exactly” with a whole number.")


@dataclass(frozen=True)
class Requirement:
    place: str
    relation: str
    value: int

    def metadata(self):
        return dict(place=self.place, relation=self.relation, value=self.value)

    def accepts(self, count):
        if self.relation == "at_least":
            return count >= self.value
        if self.relation == "at_most":
            return count <= self.value
        return count == self.value


def parse(body, units, *, single=False):
    """Read the entire conjunction. Leave ordinary single targets to the goal reader."""
    if not body.startswith(("so ", "to give ", "to keep ", "to leave ")):
        return None
    if not single and not BOUND.search(body) and not re.search(r"\b(?:and|but)\b|,", body):
        return None
    if body.startswith("so "):
        body = body[3:].removeprefix("that ")
    else:
        body = body.removeprefix("to ")
    # Preserve both limits as separate rules, including an inverted range.
    body = _RANGE.sub(r"at least \1 and at most \2", body)
    parts = re.split(r",? (?:and|but) |, ", body)
    if len(parts) > 6:
        return hypothetical.Blocked(_INVALID)
    rules = []
    for part in parts:
        if match := _COUNT.fullmatch(part) or _GIVE.fullmatch(part) or _SHORT.fullmatch(part):
            name, relation, number, item = match.groups()
        elif match := _KEEP.fullmatch(part):
            relation, number, item, name = match.groups()
        elif rules and (match := _SAME.fullmatch(part)):
            name = rules[-1].place
            relation, number, item = match.groups()
        else:
            return hypothetical.Blocked(_INVALID)
        value = parse_count(number)
        if value is None:
            return hypothetical.Blocked(_INVALID)
        if item:
            units.add(counts.canonical_unit(item, value))
        rules.append(Requirement(name, _RELATIONS[relation or "exactly"], value))
    return tuple(rules)


def resolve(rules, keys):
    """All names must refer unambiguously to the same pair, including repeats."""
    places = {k.place for k in keys}
    resolved = []
    for rule in rules:
        place = hypothetical._resolve(rule.place, keys)
        if place not in places:
            return hypothetical.Blocked("Use the same two containers for every requirement.")
        resolved.append(replace(rule, place=place))
    return tuple(resolved)


def _domain(before, source, limit):
    """Range for the first count under fixed stock, direction and transfer cap."""
    a, b = before
    low, high = 0, a + b
    low_reason = high_reason = "the available total"
    if source == 0:
        high, high_reason = a, "the requested direction"
    elif source == 1:
        low, low_reason = a, "the requested direction"
    if limit is not None:
        if a - limit > low:
            low, low_reason = a - limit, f"the transfer limit of {limit}"
        if a + limit < high:
            high, high_reason = a + limit, f"the transfer limit of {limit}"
    return (low, low_reason), (high, high_reason)


def solve(goal, before):
    """Intersect inclusive bounds, then project the starting count onto the interval.

    For an empty interval, minimize the number of relaxed rules, their total
    change and then the transfer amount. Between adjacent rule thresholds,
    the violation count is constant and the total change is linear. Testing
    the thresholds, endpoints and current split suffices regardless of stock.
    """
    first, second = (k.place for k in goal.keys)
    total = sum(before)
    (low, lower), (high, upper) = _domain(before, goal.source, goal.limit)
    left, right = low, high
    candidates = {left, right, before[0]}
    for rule in goal.constraints:
        on_first = rule.place == first
        boundary = rule.value if on_first else total - rule.value
        if left <= boundary <= right:
            candidates.add(boundary)
        is_lower = (rule.relation == "at_least") == on_first
        if (is_lower or rule.relation == "exactly") and boundary > low:
            low, lower = boundary, rule
        if (not is_lower or rule.relation == "exactly") and boundary < high:
            high, upper = boundary, rule

    if low <= high:
        end = min(high, max(low, before[0]))
        return end, (), None

    def adjustments(x):
        changes = []
        for i, rule in enumerate(goal.constraints):
            count = x if rule.place == first else total - x
            if not rule.accepts(count):
                changes.append((i, count))
        return tuple(changes)

    def cost(x):
        edits = adjustments(x)
        change = sum(abs(goal.constraints[i].value - value) for i, value in edits)
        return len(edits), change, abs(x - before[0]), x if first < second else total - x

    edits = adjustments(min(candidates, key=cost))
    reason = _explain(goal, total, low, lower, high, upper, edits)
    # No transfer may be previewed until the user requests the revised limits.
    return before[0], edits, reason


def _explain(goal, total, low, lower, high, upper, edits):
    first, second = (k.place for k in goal.keys)

    def quantity(n):
        return f"{n} {counts.noun(n, goal.keys[0].unit)}"

    stock = quantity(total)
    parts = ["These requirements conflict."]

    def describe(bound, value, side):
        if isinstance(bound, str):
            return f"With {bound}, the {first} must have {side} {value}."
        if bound.place == first:
            return f"The {first} needs {bound.relation.replace('_', ' ')} {bound.value}."
        condition = f"{bound.relation.replace('_', ' ')} {bound.value} in the {second}"
        return f"Keeping {condition} leaves {side} {value} in the {first}."

    impossible = next((r for r in goal.constraints if r.relation != "at_most" and r.value > total), None)
    if impossible:
        parts.append(f"The {impossible.place} needs {impossible.relation.replace('_', ' ')} "
                     f"{quantity(impossible.value)}, more than the total of {total}.")
    elif (isinstance(lower, Requirement) and isinstance(upper, Requirement)
            and lower.place != upper.place and lower.relation == upper.relation):
        combined = lower.value + upper.value
        if lower.relation == "at_least":
            verb = "is" if total == 1 else "are"
            parts.append(f"The two minimums require {quantity(combined)}, but only {total} {verb} available.")
        elif lower.relation == "at_most":
            parts.append(f"The two maximums allow {quantity(combined)}, below the total of {total}.")
        else:
            parts.append(f"The requested counts add up to {combined}. The total is fixed at {stock}.")
    else:
        parts.append(f"The total is fixed at {stock}.")
        parts.extend((describe(lower, low, "at least"), describe(upper, high, "at most")))

    labels = {"at_least": "minimum", "at_most": "maximum", "exactly": "exact count"}
    suggestions = []
    for index, value in edits:
        rule = goal.constraints[index]
        suggestions.append(f"the {rule.place} {labels[rule.relation]} from {rule.value} to {value}")
    parts.append("One option is to change " + " and ".join(suggestions) + ".")
    return " ".join(parts)
