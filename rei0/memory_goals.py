"""Plan whole-item transfers from confirmed counts without changing the records."""
from __future__ import annotations

from dataclasses import dataclass, replace
import re

from . import memory_constraints as constraints
from . import memory_counts as counts
from . import memory_distribution as distribution
from . import memory_hypothetical as hypothetical
from . import memory_limits as limits
from . import memory_preferences as preferences
from . import memory_reserves as reserves
from . import memory_route_capacities as route_loads
from . import memory_routes as routes
from . import memory_storage as storage
from .quantities import parse_count


_ITEM = counts._ITEM
_NUMBER = counts._AMOUNT
_PLACE = hypothetical._PLACE
_MOVE = re.compile(rf"how many(?: ({_ITEM}))?? (?:(?:should|must|can) (?:i|we) "
                   r"|(?:do|would) (?:i|we) (?:need|have) to )(?:move|transfer) (.+)")
_SIMPLE = re.compile(r"(?:how (?:can|do)|can|could) (?:i|we) "
                     r"((?:make|balance|equalize|split|distribute|divide|spread|share) .+)")
_KEEP = re.compile(r"(?:how (?:can|do)|can|could) (?:i|we) ((?:keep|leave|give) .+)")
_BY_MOVING = re.compile(rf"(.+) by (?:moving|transferring) (?:the )?({_ITEM})")
_LIMIT = re.compile(rf"(?:,? if (?:i|we) can (?:move|transfer)|,? (?:by )?moving) "
                    rf"(?:at most|no more than) ({_NUMBER})(?: ({_ITEM}))?$")
_FROM = re.compile(rf"from {_PLACE} (?:to|into) {_PLACE} (.+)")
_BETWEEN = re.compile(r"between (.+?) ((?:to|so) .+)")
_EQUAL = re.compile(r"(?:to )?(?:make (.+?) (?:equal|even|the same)"
                    r"|(?:balance|equalize) (.+)|split (.+) (?:equally|evenly)"
                    rf"|so (?:that )?((?:both|the two)(?: (?:{counts._PLACES}))?) have the same number)")
_GENERIC = re.compile(rf"(?:them|both|things|it|(?:the )?(?:two |both )?"
                      rf"(?:counts|numbers|amounts|{counts._PLACES}))")
_TARGET = re.compile(rf"(?:so (?:that )?{_PLACE} (?:has|holds|gets|would have|will have|ends up with)"
                     rf"|to give {_PLACE}) (?:exactly )?({_NUMBER})"
                     rf"(?:(?: more(?: ({_ITEM}))? than {_PLACE})|(?: ({_ITEM})))?")
_PREVIEW = re.compile(r"(?:preview|try|simulate) (?:this|that|the) (?:plan|transfer)")
_REVISE = re.compile(r"(?:use|try) (?:these|the|those) suggested (?:limits|changes)")
_INVALID = "Ask for an equal split, a whole-number count or a specific lead between two containers."
_PAIR = "Please name two distinct containers in the question or select a pair with a total first."
_UNIT = "Please specify one item that both containers share."


def preview_request(text):
    return bool(_PREVIEW.fullmatch(text))


def revision_request(text):
    return bool(_REVISE.fullmatch(text))


def unconfirmed_request(text):
    """A quoted or malformed preview cannot be a correction to a real value."""
    return (_PREVIEW.search(text) or _REVISE.search(text) or preferences.unconfirmed(text) or
            (_KEEP.match(text) and constraints.BOUND.search(text)) or
            re.search(r"\bhow many\b.+\b(?:move|transfer)\b", text))


@dataclass(frozen=True)
class Goal:
    keys: tuple[counts.Stock, counts.Stock]
    kind: str
    target: int = 0
    focus: int = 0
    source: int | None = None
    limit: int | None = None
    constraints: tuple[constraints.Requirement, ...] = ()

    def solve(self, values):
        """Minimize absolute error, then the number transferred.

        One transfer changes the focused count by one or the signed lead
        by two. Round a half-step toward zero and clamp to the legal range.
        No search over the stock size is needed.
        """
        if self.constraints:
            end, edits, reason = constraints.solve(self, values)
            amount = abs(end - values[0])
            status = "conflict" if edits else "exact" if amount else "already"
            return Plan(self, 1 if end > values[0] else 0, amount, status, reason, edits)
        current = values[self.focus]
        stride = 1 if self.kind == "target" else 2
        if stride == 2:
            current -= values[1 - self.focus]
        error = self.target - current
        source = 1 - self.focus if error > 0 else self.focus
        if not error:
            return Plan(self, source, 0, "already")
        required, remainder = divmod(abs(error), stride)
        amount = min(required, values[source])
        reason = None
        if self.source is not None and self.source != source:
            amount = 0
            reason = "Moving items in that direction would take the counts farther from the goal."
        elif self.limit is not None and self.limit < amount:
            amount = self.limit
            reason = f"The transfer limit of {self.limit} rules out a closer result."
        total = sum(values)
        if self.target > total:
            unit = counts.noun(total, self.keys[0].unit)
            stock = f"Only {total} {unit} {'is' if total == 1 else 'are'} available in total."
            reason = f"{stock} {reason}" if reason else stock
        elif remainder:
            if self.kind == "equal":
                parity = f"An equal split is impossible because the total of {total} is odd."
            else:
                parity = (f"Each item moved changes the lead by two. With {total} items, "
                          f"the lead can’t be exactly {self.target}.")
            reason = f"{parity} {reason}" if reason else parity
        status = "exact" if amount == required and not remainder else "closest"
        return Plan(self, source, amount, status, reason)


@dataclass(frozen=True)
class Plan:
    goal: Goal
    source: int
    amount: int
    status: str
    reason: str | None = None
    adjustments: tuple[tuple[int, int], ...] = ()

    def revised_goal(self):
        """Reapply the suggested bounds only to the new planning request."""
        rules = list(self.goal.constraints)
        for index, value in self.adjustments:
            rules[index] = replace(rules[index], value=value)
        return replace(self.goal, constraints=tuple(rules))

    def preview(self, turn, scenario):
        """Only an explicit follow-up makes a suggestion a hypothetical step."""
        if scenario:
            step = hypothetical.Step("transfer", self.amount, self.source, turn)
            return hypothetical.Scenario(scenario.keys, scenario.steps + (step,))
        keys = self.goal.keys
        return hypothetical.Scenario((keys[self.source], keys[1 - self.source]),
                                     (hypothetical.Step("transfer", self.amount, 0, turn),))

    def reply(self, before, turn, scenario):
        goal = self.goal
        unit = goal.keys[0].unit
        places = [key.place for key in goal.keys]
        metadata = dict(status=self.status, kind=goal.kind, goal_turn=turn, unit=unit,
                        limit=goal.limit, scenario_turn=scenario.turn if scenario else None)
        sentences = []
        if scenario:
            sentences.append(f"This plan starts from step {len(scenario.steps)} of your scenario.")
        if goal.constraints:
            metadata.update(constraints=[rule.metadata() for rule in goal.constraints],
                            direction=places[goal.source] if goal.source is not None else None)
        if self.status == "conflict":
            metadata.update(inputs=[dict(place=p, value=n) for p, n in zip(places, before, strict=True)],
                            adjustments=[dict(index=i, value=v) for i, v in self.adjustments])
            sentences.extend([self.reason, "Recorded counts are unchanged."])
            return " ".join(sentences), f"{before[0]} + {before[1]} = {sum(before)}", metadata
        src, dst = self.source, 1 - self.source
        after = list(before)
        after[src] -= self.amount
        after[dst] += self.amount
        changes = [dict(place=p, before=a, after=b) for p, a, b in zip(places, before, after, strict=True)]
        metadata.update(amount=self.amount, source=places[src] if self.amount else None,
                        destination=places[dst] if self.amount else None, changes=changes, target=goal.target,
                        place=places[goal.focus] if goal.kind in ("target", "lead") else None)
        if self.status == "closest":
            sentences.append(self.reason)
            if not self.amount:
                sentences.append("The current counts are already the closest allowed result.")
            elif goal.kind == "equal":
                gap = abs(after[0] - after[1])
                sentences.append(f"The closest split leaves a difference of {gap} {counts.noun(gap, unit)}.")
            else:
                sentences.append("This transfer gets closest to your goal.")
        elif self.status == "already":
            sentences.append("The counts already meet your goal.")
        elif goal.constraints:
            sentences.append("This is the smallest transfer that meets all the requirements.")
        if self.amount:
            sentences.append(f"Move {self.amount} {counts.noun(self.amount, unit)} "
                             f"from the {places[src]} to the {places[dst]}.")
        else:
            sentences.append("No move is needed.")
        sentences.append(f"The {places[0]} would have {after[0]} {counts.noun(after[0], unit)} "
                         f"and the {places[1]} would have {after[1]} {counts.noun(after[1], unit)}.")
        sentences.append("Recorded counts are unchanged.")
        equation = (f"{before[src]} − {self.amount} = {after[src]} · "
                    f"{before[dst]} + {self.amount} = {after[dst]}")
        if goal.kind == "equal":
            equation += f" · {max(after)} − {min(after)} = {abs(after[0] - after[1])}"
        elif goal.kind == "lead":
            a, b = after[goal.focus], after[1 - goal.focus]
            equation += f" · {a} − {b} = {a - b}".replace("-", "−")
        return " ".join(sentences), equation, metadata


def _names(text):
    """Accept shared container nouns or two explicit names, never alternatives."""
    if " or " not in text:
        if pair := counts._named_pair(text):
            return pair
        if match := re.fullmatch(rf"{_PLACE} and {_PLACE}", text):
            return match.groups()


def parse(text, facts, pair=None, scenario=None):
    """Parse a complete question before looking at any values."""
    if len(text) > 480 or (len(text) > 240 and not extended_request(text)):
        return None
    text, route_load = route_loads.split(text)
    text, edit = routes.split(text)
    text, load = preferences.split_capacity(text)
    text, reserve = reserves.split(text)
    text, space = storage.split(text)
    if cap := _LIMIT.search(text):
        # Accept a priority or a pair of rates before the cap without
        # interpreting the cap as part of the last rate.
        base, selected = preferences.split(text[:cap.start()])
        question = base + cap.group()
    else:
        question, selected = preferences.split(text)
    if len(question) > 240:
        return None
    goal = _parse(question, facts, pair, scenario)
    if edit and goal:
        goal = preferences.Choice("route", route=edit).apply(goal)
    if load and goal:
        goal = load.apply(goal)
    if route_load and goal:
        if isinstance(route_load, hypothetical.Blocked):
            return route_load
        if selected and selected.route_load:
            return hypothetical.Blocked("Set one route capacity at a time.")
        goal = preferences.Choice("route_capacity", route_load=route_load).apply(goal)
    if space and goal:
        goal = preferences.Choice("storage", space=space).apply(goal)
    if reserve and goal:
        goal = preferences.Choice("reserve", space=reserve).apply(goal)
    return selected.apply(goal) if selected and goal else goal


def extended_request(text):
    return (limits.unconfirmed(text) or preferences._TRIP_WORDS.search(text) or
            routes.unconfirmed(text) or route_loads.unconfirmed(text) or
            storage.unconfirmed(text) or reserves.unconfirmed(text))


def _parse(text, facts, pair, scenario):
    simple = False
    if match := _MOVE.fullmatch(text):
        unit, body = match.groups()
        if not re.search(r"\b(?:equal|even|same|balance|equalize|split|so|give|keep|leave)\b", body):
            return None
    elif (match := _KEEP.fullmatch(text)) and constraints.BOUND.search(match[1]):
        # Recognize a named pair from the question alone. On replay, both
        # saved counts might be gone while the old reply still contains them.
        if not re.search(rf"\b(?:{counts._CONTAINER}|in|and|give)\b", text):
            return None
        unit, body = None, "to " + match[1]
    elif match := _SIMPLE.fullmatch(text):
        simple = True
        unit, body = None, match[1]
        if by := _BY_MOVING.fullmatch(body):
            body, unit = by.groups()
    else:
        return None

    limit = None
    units = set()
    if unit:
        units.add(unit)
    if cap := _LIMIT.search(body):
        limit = parse_count(cap[1])
        if limit is None:
            return hypothetical.Blocked(_INVALID)
        if cap[2]:
            units.add(counts.canonical_unit(cap[2], limit))
        body = body[:cap.start()]

    if group := distribution.parse(body, units, limit, facts, scenario, simple=simple):
        return group
    if simple and (not _EQUAL.fullmatch(body) or not re.search(
            rf"\b(?:{counts._CONTAINER}|{counts._PLACES}|them|both|counts|numbers|amounts)\b", body)):
        return None

    named = direction = None
    if move := _FROM.fullmatch(body):
        first, second, body = move.groups()
        named = direction = (first, second)
    elif between := _BETWEEN.match(body):
        named = _names(between[1])
        if not named:
            return hypothetical.Blocked(_PAIR)
        body = between[2]

    focus = other = scope = None
    rules = constraints.parse(body, units)
    if isinstance(rules, hypothetical.Blocked):
        return rules
    if rules:
        kind, target = "constraints", 0
        if not named:
            if len(rules) >= 3 and (group := distribution.from_rules(rules, units, limit, facts, scenario)):
                return group
            # Resolve aliases before counting distinct containers. A lone
            # named bound does not authorize discovering a saved second one.
            pool = scenario.keys if scenario else pair.keys if pair else [
                k for k in facts if isinstance(k, counts.Stock)]
            names = tuple(dict.fromkeys(hypothetical._resolve(rule.place, pool) for rule in rules))
            if None in names or len(names) > 2:
                return hypothetical.Blocked(_PAIR)
            if len(names) == 2:
                named = names
    elif equal := _EQUAL.fullmatch(body):
        kind, target = "equal", 0
        scope = next(group for group in equal.groups() if group)
        if not _GENERIC.fullmatch(scope):
            if named or not (named := _names(scope)):
                return hypothetical.Blocked(_INVALID)
    elif match := _TARGET.fullmatch(body):
        first, second, number, lead_unit, other, target_unit = match.groups()
        focus = first or second
        kind = "lead" if other else "target"
        target = parse_count(number)
        if target is None:
            return hypothetical.Blocked(_INVALID)
        if lead_unit or target_unit:
            units.add(counts.canonical_unit(lead_unit or target_unit, target))
        if other and not named:
            named = (focus, other)
    else:
        return hypothetical.Blocked(_INVALID)
    if len(units) > 1:
        return hypothetical.Blocked(_UNIT)
    unit = next(iter(units), None)
    keys = _resolve_keys(facts, pair, scenario, named, unit)
    if isinstance(keys, hypothetical.Blocked):
        return keys
    places = [key.place for key in keys]
    if scope and scope.split()[-1] in counts._SINGULAR:
        container = counts._SINGULAR[scope.split()[-1]]
        if any(key.container != container for key in keys):
            return hypothetical.Blocked(_PAIR)
    index = 0
    if focus:
        place = hypothetical._resolve(focus, keys)
        if place not in places:
            return hypothetical.Blocked(_PAIR)
        index = places.index(place)
        if other and hypothetical._resolve(other, keys) != places[1 - index]:
            return hypothetical.Blocked(_PAIR)
    source = None
    if direction:
        start = hypothetical._resolve(direction[0], keys)
        if start not in places:
            return hypothetical.Blocked(_PAIR)
        source = places.index(start)
    if rules:
        rules = constraints.resolve(rules, keys)
        if isinstance(rules, hypothetical.Blocked):
            return rules
    return Goal(keys, kind, target, index, source, limit, rules or ())


def _resolve_keys(facts, pair, scenario, named, unit):
    """Use the selected scope or two named operands. Never guess a saved pair."""
    stock = [key for key in facts if isinstance(key, counts.Stock)]
    active = scenario.keys if scenario else pair.keys if pair else ()
    if scenario and len(active) != 2:
        return hypothetical.Blocked("A transfer needs a two-container scenario.")
    if named:
        available = active or stock
        places = tuple(hypothetical._resolve(name, available) for name in named)
        if None in places or places[0] == places[1]:
            return hypothetical.Blocked(_PAIR)
        if active and set(places) == {k.place for k in active}:
            if not unit or unit == active[0].unit:
                return active
        if scenario:
            return hypothetical.Blocked("Use the same item and containers as the current scenario.")
        if not unit:
            units = {k.unit for k in stock if k.place in places}
            if len(units) != 1:
                return hypothetical.Blocked(_UNIT)
            unit = next(iter(units))
        return tuple(counts.Stock(place, unit) for place in places)
    if active:
        if unit and unit != active[0].unit:
            return hypothetical.Blocked(_UNIT)
        return active
    chat = [k for k in stock if facts[k].entries[-1].get("source") != "saved"]
    if not unit and len({k.unit for k in chat}) > 1:
        return hypothetical.Blocked(_UNIT)
    keys = tuple(k for k in chat if not unit or k.unit == unit)
    if len(keys) != 2 or keys[0].place == keys[1].place:
        return hypothetical.Blocked(_PAIR)
    return keys
