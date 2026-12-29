"""Check one group's transfer plans against money and elapsed-time limits."""
from __future__ import annotations

from dataclasses import dataclass, replace
import re
from typing import TYPE_CHECKING

from . import memory_rates as rates
from .memory_hypothetical import Blocked

if TYPE_CHECKING:
    from .memory_distribution import Distribution


_ORDER = ("transfers", "items")
_LABELS = ("Fewer transfers", "Fewer items")
_FIELDS = (("cost", "budget", "cents"), ("time", "deadline", "seconds"))
_MAX = (1 << 53) - 1  # The UI independently verifies totals with exact integers.


@dataclass(frozen=True)
class Limits:
    cost: rates.Rates | None = None
    time: rates.Rates | None = None
    budget: int | None = None
    deadline: int | None = None
    objective: str = "transfers"

    @classmethod
    def for_goal(cls, goal):
        if goal.limits:
            return goal.limits
        if goal.rates:
            key = "cost" if goal.rates.unit == "cents" else "time"
            return cls(**{key: goal.rates}, objective=key)
        return cls(objective=goal.preference)

    def missing(self, route_rates=()):
        return [dimension for dimension, cap, _ in _FIELDS
                if getattr(self, dimension) is None and
                (getattr(self, cap) is not None or self.objective == dimension or
                 any(getattr(link, dimension) is not None for link in route_rates))]

    def evaluate(self, shortest, lightest, middle=()):
        """Evaluate all efficient step/item pairs, including any detours.

        See Rates.estimate for the bound. Both resources increase monotonically
        in the same two counts. A dominated route can neither rescue a conflict
        nor improve a repair. Never convert seconds to money to rank repairs.
        """
        if self.missing() or (self.budget is None and self.deadline is None):
            raise ValueError("Each requested limit needs its own rates")
        routes = (shortest, *middle, lightest)
        return self.evaluate_options(routes, rates.preferences(len(routes)))

    def evaluate_options(self, routes, order, *, charges=None, checkpoint=None):
        """Apply both hard limits to the same route before ranking feasible choices."""
        fields = {}
        gaps = [dict(budget=0, deadline=0) for _ in routes]
        for dimension, cap, unit in _FIELDS:
            rate = getattr(self, dimension)
            limit = getattr(self, cap)
            fields[dimension] = None
            if rate is None:
                continue
            if rate.unit != unit or min(rate.per_item, rate.per_transfer) < 0:
                raise ValueError("Invalid transfer or item rate")
            if charges is None:
                totals = [len(r.moves) * rate.per_transfer + r.amount * rate.per_item for r in routes]
            else:
                totals = [sum(leg[dimension] for leg in path) for path in charges]
            if checkpoint:
                spent = getattr(checkpoint, dimension)
                totals = [spent + value for value in totals]
            fields[dimension] = dict(per_transfer=rate.per_transfer, per_item=rate.per_item,
                                     limit=limit, totals=totals)
            if limit is not None:
                for gap, total in zip(gaps, totals):
                    gap[cap] = max(0, total - limit)

        fits = [not any(gap.values()) for gap in gaps]
        repairs = []
        selected = None
        if any(fits):
            feasible = [i for i, fit in enumerate(fits) if fit]
            if self.objective.startswith("route_"):
                wanted = order.index(self.objective) if self.objective in order else feasible[0]
                index = wanted if fits[wanted] else feasible[0]
            elif self.objective == "items" and charges is not None:
                index = min(feasible, key=lambda i: routes[i].amount)
            elif self.objective in _ORDER:
                index = feasible[0] if self.objective == "transfers" else feasible[-1]
            else:
                totals = fields[self.objective]["totals"]
                index = min(feasible, key=totals.__getitem__)
            selected = order[index]
        else:
            for i, gap in enumerate(gaps):
                # Discard a repair that needs at least as much of every
                # resource. If identical, display the shorter route once.
                if any((other != gap or j < i) and all(other[k] <= gap[k] for k in gap)
                       for j, other in enumerate(gaps)):
                    continue
                repairs.append(dict(preference=order[i], **gap))
        return selected, dict(**fields, fits=fits, objective=self.objective, adjustments=repairs)

    def accept(self, repair):
        # Interior route numbers describe this offer only. Its minimal
        # adjustment admits that route first, even if a later edit renumbers it.
        priority = repair["preference"]
        return replace(self, objective=priority if priority in _ORDER else "transfers",
                       budget=None if self.budget is None else self.budget + repair["budget"],
                       deadline=None if self.deadline is None else self.deadline + repair["deadline"])

    def explain(self, report, shortest, lightest, preference, middle=()):
        routes = (shortest, *middle, lightest)
        order = rates.preferences(len(routes))
        labels = (_LABELS[0], *(f"Route {i}" for i in range(2, len(routes))), _LABELS[1])
        distinct = shortest != lightest
        fits = report["fits"]
        if not any(fits):
            headline = "No plan fits the current limits."
        elif not shortest.moves:
            headline = "No move is needed. The current counts meet the goal."
        elif not distinct:
            headline = "Both priorities give the same plan, which fits the limits."
        else:
            chosen = order.index(preference)
            headline = f"I recommend {labels[chosen].lower()}."
            if sum(fits) == 1:
                headline += " Only this plan fits the limits."
            elif self.objective in ("cost", "time"):
                totals = report[self.objective]["totals"]
                saving = min(v for i, v in enumerate(totals) if fits[i] and i != chosen) - totals[chosen]
                unit = "cents" if self.objective == "cost" else "seconds"
                headline += (f" It saves {rates.display(unit, saving)}." if saving else
                             " Both plans tie on your priority, so I chose fewer transfers.")
            else:
                headline += (" Both plans fit the limits." if not middle
                             else f" {sum(fits)} of {len(routes)} routes fit the limits.")
        caps = [f"{cap.title()} {rates.display(unit, getattr(self, cap))}."
                for _, cap, unit in _FIELDS if getattr(self, cap) is not None]
        lines = [headline, " ".join(caps)]
        for i, route in enumerate(routes if distinct else (shortest,)):
            label = labels[i] if distinct else "Plan"
            values = []
            for dimension, _, unit in _FIELDS:
                if detail := report[dimension]:
                    total, cap = detail["totals"][i], detail["limit"]
                    value = rates.display(unit, total)
                    if cap is not None:
                        if total > cap:
                            value += f" ({rates.display(unit, total - cap)} over)"
                        elif total == cap:
                            value += " (at limit)"
                        else:
                            value += f" ({rates.display(unit, cap - total)} left)"
                    values.append(value)
            steps, amount = len(route.moves), route.amount
            lines.append(f"{label} ({steps} transfer{'s' if steps != 1 else ''}, "
                         f"{amount} item{'s' if amount != 1 else ''}) — " + ", ".join(values) + ".")
        lines.extend(self.adjustment_lines(report, order, labels))
        return "\n".join(lines)

    def adjustment_lines(self, report, order, labels):
        lines = []
        for repair in report["adjustments"]:
            actions = []
            if extra := repair["budget"]:
                actions.append(f"raise the budget by {rates.display('cents', extra)} "
                               f"to {rates.display('cents', self.budget + extra)}")
            if extra := repair["deadline"]:
                actions.append(f"extend the deadline by {rates.display('seconds', extra)} "
                               f"to {rates.display('seconds', self.deadline + extra)}")
            label = labels[order.index(repair["preference"])].lower()
            lines.append(f"For {label}, " + " and ".join(actions) + ".")
        if report["adjustments"]:
            lines.append("Choose an adjustment or give new limits before previewing.")
        return lines

    def calculation(self, report, routes):
        parts = []
        for dimension, _, unit in _FIELDS:
            if detail := report[dimension]:
                for i, route in enumerate(routes):
                    if i and route == routes[0]:
                        break
                    parts.append(f"{len(route.moves)} × {detail['per_transfer']} + "
                                 f"{route.amount} × {detail['per_item']} = {detail['totals'][i]} {unit}")
        return " · ".join(parts)


# Require a complete request. Keep unrelated calendar and spending discussions
# outside the transfer reader, even when there are counts in saved memory.
_CAP = r"(?:budget|deadline|time limit)"
_ARTICLE = r"(?:(?:a|the|my|our) )?"
_START = re.compile(rf"(?:please )?(?:(?:check|use|with|set|change|update|try|what if|i have|"
                    rf"which plan fits|can (?:i|we) (?:do (?:it|this)|finish) with) )?"
                    rf"{_ARTICLE}{_CAP}\b")
_CAPS = re.compile(rf"{_ARTICLE}({_CAP}) (?:(?:of|is now|is|to|at|for) )?(.+)")
_JOIN = re.compile(rf"(?:,? and |, | with )(?={_ARTICLE}{_CAP} )")
_SPLIT = re.compile(r"(?<!budget)(?<!deadline)(?<!time limit),? (?:at|using|with|if) "
                    rf"(?!{_ARTICLE}{_CAP} )")
_REPAIR = re.compile(r"(?:please )?(?:use|try|accept) (?:the )?(?:limits|adjustment) for fewer (items|transfers)")
_ROUTE_REPAIR = re.compile(r"(?:please )?(?:use|try|accept) (?:the )?(?:limits|adjustment) for route ([1-9][0-9]?)")
_CHOOSE = re.compile(r"(?:please )?(?:choose|prefer|pick|use|i prefer|prioritize) (?:the )?"
                     r"(cheapest|fastest|lower cost|less time)(?: plan| option)?")
_INCREASE = re.compile(rf"(?:please )?(?:raise|extend|increase) {_ARTICLE}({_CAP}) by (.+?)(?: to (.+))?")
_BOTH = re.compile(r"(?:i have|can (?:we|i) (?:do (?:this|it)|finish) (?:for|within)) "
                   r"(\$[.0-9]+) (?:and|in|within) (.+)")
_GOAL = re.compile(rf"((?:how|can|could) .+?),? (?:with|given|within) ({_ARTICLE}{_CAP} .+)")
_BEFORE = re.compile(rf"(?:with|given|within) ({_ARTICLE}{_CAP} .+?)[,.] ((?:how|can|could) .+)")
_WORDS = re.compile(r"\b(?:budget|deadline|time limit|limits for fewer|cheapest plan|fastest plan)\b")
_HELP = ("Please give the plan again with a budget in dollars or a deadline in elapsed time. "
         "For each limit, give one rate per transfer and one per item.")
_DURATION = re.compile(r"(?:(\d{1,15}) hours? )?(?:(\d{1,15}) minutes? )?(\d{1,15}) seconds?"
                       r"|(\d{1,15}) hours? (\d{1,15}) minutes?")


def _bound(text, unit):
    if quantity := rates._quantity(text, maximum=_MAX):
        return quantity[1] if quantity[0] == unit else None
    if unit == "seconds" and (match := _DURATION.fullmatch(text)):
        hours, mins, secs, h, m = (int(v or 0) for v in match.groups())
        value = (hours + h) * 3600 + (mins + m) * 60 + secs
        if value <= _MAX:
            return value


def _quotes(body, item):
    """Reject incomplete, duplicate or mixed pairs. Neither rate defaults to zero."""
    amounts = {}
    for clause in re.split(r",? and |, | plus | \+ ", body):
        if not (rate := rates._rate(clause, item)):
            return None
        key, unit, amount = rate
        fields = amounts.setdefault(unit, {})
        if key in fields:
            return None
        fields[key] = amount
    if not all(len(fields) == 2 for fields in amounts.values()):
        return None
    return {"cost" if unit == "cents" else "time": rates.Rates(unit, **fields)
            for unit, fields in amounts.items()}


@dataclass(frozen=True)
class NeedRates(Blocked):
    goal: Distribution


class UnpricedHistory(Blocked):
    """A missing past measurement cannot be filled using a new quote."""


def with_routes(goal, fields):
    """Number alternatives while any route price, route capacity or stock bound is active.

    When the last rule is cleared, keep hard limits and restore the ordinary
    single-estimate format if no limit remains.
    """
    if goal.numbered or fields.budget is not None or fields.deadline is not None:
        return _checked(goal, fields)
    quote = fields.time if fields.objective == "time" else fields.cost or fields.time
    preference = fields.objective if fields.objective in _ORDER else goal.preference
    return replace(goal, limits=None, rates=quote, preference=preference)


def _checked(goal, fields):
    if goal.checkpoint:
        missing = fields.missing(goal.route_rates)
        for key, _, _ in _FIELDS:
            if (getattr(goal.checkpoint, key) is None and
                    (key in missing or getattr(fields, key) is not None or fields.objective == key)):
                example = "cost $1.50" if key == "cost" else "took 4 minutes"
                return UnpricedHistory(f"I don't have the {key} of the completed trips. The current plan is "
                                       f"unchanged. Give each missing trip's actual {key}, for example "
                                       f"“Trip 1 {example}.” Then set rates for the remaining work.")
    if (goal.numbered and goal.limits and fields.objective.startswith("route_")
            and (fields.cost, fields.time) != (goal.limits.cost, goal.limits.time)):
        fields = replace(fields, objective="transfers")
    updated = replace(goal, limits=fields, rates=None, compare=False)
    missing = fields.missing(goal.route_rates)
    if missing:
        if goal.route_rates:
            examples = {"cost": "$1 per transfer and $0 per item",
                        "time": "1 minute per transfer and 0 seconds per item"}
            example = ", ".join(examples[name] for name in missing)
            return NeedRates(f"What are the default {' and '.join(missing)} rates? "
                             f"Reply with both rates for other trips, for example “{example}”.", updated)
        examples = {"cost": "$1 per transfer and $2 per item",
                    "time": "2 minutes per transfer and 30 seconds per item"}
        example = ", ".join(examples[name] for name in missing)
        return NeedRates(f"What are the {' and '.join(missing)} rates? "
                         f"Reply with the missing rates, for example “{example}”.", updated)
    return updated


def complete(pending, text):
    """A bare limit may be followed immediately by the missing rate pairs."""
    if not rates.unconfirmed(text) or not re.match(
            r"^(?:use |at |each |a |every |\$|\.?[0-9]|[a-z]+ (?:dollars?|cents?|hours?|minutes?|seconds?) )", text):
        return None
    goal = pending.goal
    quotes = _quotes(re.sub(r"^(?:use |at )", "", text), goal.keys[0].unit)
    if not quotes or set(quotes) != set(goal.limits.missing(goal.route_rates)):
        return Blocked(_HELP)
    return _checked(goal, replace(goal.limits, **quotes))


def reprice(goal, request):
    """A new time or price estimate must not silently discard a hard limit."""
    fields = goal.limits
    if not request.body:
        objective = "cost" if request.dimension == "cents" else "time"
        return _checked(goal, replace(fields, objective=objective))
    first = rates._rate(re.split(r",? and |, | plus | \+ ", request.body, maxsplit=1)[0], goal.keys[0].unit)
    if not first:
        return Blocked(_HELP)
    dimension = "cost" if first[1] == "cents" else "time"
    quote = request.resolve(goal.keys[0].unit, getattr(fields, dimension))
    if isinstance(quote, Blocked):
        return Blocked(_HELP)
    objective = dimension if request.dimension else fields.objective
    return _checked(goal, replace(fields, objective=objective, **{dimension: quote}))


@dataclass(frozen=True)
class Check:
    body: str = ""
    repair: str | None = None
    objective: str | None = None

    def apply(self, goal, report=None):
        fields = Limits.for_goal(goal)
        if self.repair:
            for repair in report["adjustments"] if report else ():
                if self.repair == repair["preference"]:
                    accepted = fields.accept(repair)
                    if goal.numbered:
                        accepted = replace(accepted, objective=self.repair)
                    return _checked(goal, accepted)
            return Blocked("That adjustment is unavailable. Check the limits again.")
        if self.objective:
            if not goal.limits:
                return Blocked("Check a budget or deadline for the plan first.")
            return _checked(goal, replace(fields, objective=self.objective))
        if change := _INCREASE.fullmatch(self.body):
            key, unit = ("budget", "cents") if change[1] == "budget" else ("deadline", "seconds")
            current, delta = getattr(fields, key), _bound(change[2], unit)
            if current is None or delta is None or current + delta > _MAX:
                return Blocked(_HELP)
            if change[3] and _bound(change[3], unit) != current + delta:
                return Blocked("The increase and the new limit disagree. Please check the plan again.")
            return _checked(goal, replace(fields, **{key: current + delta}))
        # Parse every clause before applying any part of an update.
        caps, *pricing = _SPLIT.split(self.body, maxsplit=1)
        updates = {}
        for part in _JOIN.split(caps):
            if not (match := _CAPS.fullmatch(part)):
                return Blocked(_HELP)
            key = "budget" if match[1] == "budget" else "deadline"
            value = _bound(match[2], "cents" if key == "budget" else "seconds")
            if key in updates or value is None:
                return Blocked(_HELP)
            updates[key] = value
        if pricing:
            if not (quotes := _quotes(pricing[0], goal.keys[0].unit)):
                return Blocked(_HELP)
            updates.update(quotes)
        return _checked(goal, replace(fields, **updates))


def request(text, *, active=False):
    if repair := _ROUTE_REPAIR.fullmatch(text):
        return Check(repair=f"route_{repair[1]}")
    if repair := _REPAIR.fullmatch(text):
        return Check(repair=repair[1])
    if active and (choice := _CHOOSE.fullmatch(text)):
        return Check(objective="cost" if choice[1] in ("cheapest", "lower cost") else "time")
    if active and _INCREASE.fullmatch(text):
        return Check(text)
    if active and (both := _BOTH.fullmatch(text)) and _bound(both[2], "seconds") is not None:
        return Check(f"budget of {both[1]} and deadline of {both[2]}")
    if not (start := _START.match(text)) or _BEFORE.fullmatch(text):
        return None
    explicit = text.startswith(("check a ", "check the ", "please check a ", "please check the "))
    # A bare reference like "my deadline is tomorrow" isn't a transfer limit.
    if not rates._TRANSFER.search(text):
        if not active and not explicit:
            return None
        if not re.search(r"\$|¢|\b(?:dollars?|cents?|seconds?|minutes?|hours?|mins?|secs?|hrs?)\b", text):
            return None
    pos = re.search(rf"\b{_CAP}\b", start[0]).start()
    return Check(text[pos:])


def split(text):
    if match := _GOAL.fullmatch(text):
        return match[1], Check(match[2])
    if match := _BEFORE.fullmatch(text):
        return match[2], Check(match[1])
    return text, None


def unconfirmed(text):
    return _WORDS.search(text)
