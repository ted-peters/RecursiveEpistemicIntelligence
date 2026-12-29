"""Reconcile reported trips against the selected delivery in this conversation."""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
import re

from . import memory_capacity as loads
from . import memory_counts as counts
from . import memory_hypothetical as hypothetical
from . import memory_limits as limits
from . import memory_rates as rates
from .quantities import parse_count


@dataclass(frozen=True)
class Checkpoint:
    trips: int
    amount: int
    cost: int | None
    time: int | None
    limit: int | None
    # Empty runs consume a trip and its fixed charge but move no inventory.
    empty_trips: int = 0

    def metadata(self):
        return dict(trips=self.trips, amount=self.amount, cost=self.cost, time=self.time, limit=self.limit)

    def valid(self, remaining):
        return (type(self.trips) is int and 1 <= self.trips <= loads.MAX_TRIPS
                and type(self.empty_trips) is int and 0 <= self.empty_trips <= self.trips
                and type(self.amount) is int and self.trips - self.empty_trips <= self.amount <= limits._MAX
                and (self.empty_trips < self.trips or self.amount == 0)
                and all(v is None or type(v) is int and 0 <= v <= limits._MAX
                        for v in (self.cost, self.time, self.limit))
                and (remaining is None and self.limit is None or
                     type(remaining) is int and remaining >= 0 and self.limit == self.amount + remaining))

    def totals_fit(self, charges):
        for field in ("cost", "time"):
            spent = getattr(self, field)
            if spent is not None and any(
                    path and path[0][field] is not None and sum(leg[field] for leg in path) + spent > limits._MAX
                    for path in charges):
                return False
        return True

    def caption(self, goal, before):
        trips = "trip" if self.trips == 1 else "trips"
        moves = "movement" if self.amount == 1 else "movements"
        summary = [f"Completed {self.trips} {trips} ({self.amount} item {moves})."]
        stock = ", ".join(f"{v} in the {k.place}" for k, v in zip(goal.keys, before))
        summary.append(f"Current checkpoint — {stock}.")
        for dimension, cap, unit in limits._FIELDS:
            spent = getattr(self, dimension)
            if spent is None:
                continue
            maximum = getattr(goal.limits, cap)
            label = "Cost" if dimension == "cost" else "Time"
            value = f"{label} so far {rates.display(unit, spent)}"
            if maximum is not None:
                margin = maximum - spent
                value += f" ({rates.display(unit, abs(margin))} {'left' if margin >= 0 else 'over the limit'})"
            summary.append(value + ".")
        if remaining := goal.limit:
            summary.append(f"Remaining movement allowance — {remaining}.")
        elif goal.limit == 0:
            summary.append("No item movements remain under the original limit.")
        return " ".join(summary)


@dataclass(frozen=True)
class Charge:
    per_transfer: int
    per_item: int
    total: int


@dataclass(frozen=True)
class Offer:
    """Original leg and defaults. The step holds the matching directional rates."""
    source: int
    destination: int
    amount: int
    cost: rates.Rates | None
    time: rates.Rates | None

    def charge(self, step, key):
        default = getattr(self, key)
        if default is None:
            return None
        direction = step.index, step.recipient
        fixed = next((getattr(r, key) for r in step.route_rates if (r.source, r.destination) == direction), None)
        fixed = default.per_transfer if fixed is None else fixed
        return Charge(fixed, default.per_item, fixed + default.per_item * step.amount)

    def complete(self, step, actual=None):
        return Completion(self.charge(step, "cost"), self.charge(step, "time"), actual, self)


@dataclass(frozen=True)
class Actual:
    """Observed totals override this trip only. Null fields still use the offer."""
    planned: int
    amount: int | None
    cost: int | None
    time: int | None
    turn: int
    destination: int | None = None

    def valid(self, step):
        return (type(self.planned) is int and 0 < self.planned <= limits._MAX
                and type(self.turn) is int and self.turn >= step.turn
                and any(v is not None for v in (self.amount, self.cost, self.time, self.destination))
                and (self.destination is None or type(self.destination) is int and
                     self.destination == step.recipient and self.destination != step.index)
                and (self.amount is None or type(self.amount) is int and 0 <= self.amount <= 999_999)
                and step.amount == (self.planned if self.amount is None else self.amount)
                and all(v is None or type(v) is int and 0 <= v <= rates._MAX for v in (self.cost, self.time)))


@dataclass(frozen=True)
class Completion:
    cost: Charge | None
    time: Charge | None
    actual: Actual | None = None
    offer: Offer | None = None

    def total(self, dimension):
        observed = getattr(self.actual, dimension, None)
        if observed is not None:
            return observed
        fee = getattr(self, dimension)
        return fee.total if fee else None

    def valid(self, step, keys):
        offer = self.offer
        if (not isinstance(offer, Offer) or type(offer.amount) is not int or offer.amount < 1
                or any(type(i) is not int or not 0 <= i < len(keys)
                       for i in (offer.source, offer.destination, step.index, step.recipient))
                or offer.source != step.index or step.index in (step.recipient, offer.destination)):
            return False
        if type(step.amount) is not int or step.amount < 0:
            return False
        if self.actual is not None:
            if (not isinstance(self.actual, Actual) or not self.actual.valid(step)
                    or self.actual.planned != offer.amount):
                return False
        elif step.amount != offer.amount:
            return False
        if getattr(self.actual, "destination", None) is None and step.recipient != offer.destination:
            return False
        for dimension, _, unit in limits._FIELDS:
            default = getattr(offer, dimension)
            fee = getattr(self, dimension)
            if default is None:
                if fee is not None or any(getattr(r, dimension) is not None for r in step.route_rates):
                    return False
                continue
            if (not isinstance(default, rates.Rates) or default.unit != unit or not isinstance(fee, Charge)
                    or not all(type(v) is int and 0 <= v <= rates._MAX
                               for v in (default.per_transfer, default.per_item, fee.per_transfer, fee.per_item))
                    or type(fee.total) is not int or fee.total > limits._MAX
                    or fee != offer.charge(step, dimension)):
                return False
        return True

    def metadata(self, keys):
        result = dict(cost=asdict(self.cost) if self.cost else None, time=asdict(self.time) if self.time else None)
        if self.actual:
            actual = asdict(self.actual)
            if actual.pop("destination") is not None:
                actual["planned_destination"] = keys[self.offer.destination].place
                actual["destination"] = keys[self.actual.destination].place
            result["actual"] = actual
        return result


@dataclass(frozen=True)
class Progress:
    count: int | None
    origin: str


_SUBJECT = r"(?:(?:i|we)(?: have|'ve)? )?(?:completed|finished)"
_ORDER = r"(?:first|next)"
_UNIT = r"(?:trip|step)"
_ACTION = re.compile(rf"(?:{_SUBJECT}|(?:please )?complete) (?:the )?"
                     rf"(?:(first|next) )?(?:([a-z]+|[0-9]+) )?({_UNIT}s?)")
_NUMBERED = re.compile(rf"{_SUBJECT} (?:the )?{_UNIT} ([0-9]+)")
_MARK = re.compile(rf"(?:please )?mark (?:the )?(?:(first|next) )?(?:([a-z]+|[0-9]+) )?"
                   rf"({_UNIT}s?) (?:as )?(?:complete|completed|done)")
_ALL = re.compile(rf"(?:{_SUBJECT}|(?:please )?complete) all (?:the )?(?:remaining )?{_UNIT}s")
_REPLAN = re.compile(r"(?:please )?(?:replan (?:the rest|the remaining trips)|what(?:'s| is) left to do)")
_TRAIL = re.compile(r"(?:[,.] | and |, and )(?:please )?replan(?: the rest| the remaining trips)?$")
_MALFORMED = re.compile(rf"^(?:{_SUBJECT}|(?:please )?(?:complete|mark)) (?:the )?"
                        rf"(?:(?:{_ORDER}|all|remaining|[0-9]+) )?.{{0,32}}\b{_UNIT}s?\b")
_HELP = ("Report how many trips you completed on the selected plan. "
         "For example, “I completed the next trip.” Give changes to the remaining plan separately.")


def request(text, *, active):
    """Accept only an explicit report of a contiguous prefix of the selected plan."""
    if _REPLAN.fullmatch(text) or active and text in ("show current progress", "what's left", "what is left"):
        return Progress(0, "review") if active or "replan" in text else None
    text = _TRAIL.sub("", text.removesuffix(". what's left").removesuffix(". what is left"))
    if _ALL.fullmatch(text):
        return Progress(None, "all")
    if match := _NUMBERED.fullmatch(text):
        return Progress(int(match[1]), "ordinal")
    if match := _ACTION.fullmatch(text) or _MARK.fullmatch(text):
        origin, quantity, unit = match.groups()
        count = parse_count(quantity) if quantity else 1
        if not count or unit.endswith("s") != (count != 1):
            return hypothetical.Blocked(_HELP)
        return Progress(count, origin or "first")
    if active and _MALFORMED.match(text):
        return hypothetical.Blocked(_HELP)


def _summary(steps, limit):
    def spent(name):
        charges = [step.completed.total(name) for step in steps]
        return None if None in charges else sum(charges)

    return Checkpoint(len(steps), sum(step.amount for step in steps), spent("cost"), spent("time"), limit,
                      sum(step.amount == 0 for step in steps))


def matches(goal, scenario):
    """Only the completed suffix of this request counts against its original limits."""
    point = goal.checkpoint
    if (not isinstance(point, Checkpoint) or scenario is None or scenario.keys != goal.keys
            or not point.valid(goal.limit)):
        return False
    steps = [s for s in scenario.steps if s.turn > goal.request_turn]
    return (len(steps) == point.trips and all(isinstance(s.completed, Completion) and s.completed.valid(s, goal.keys)
                                              for s in steps)
            and _summary(steps, point.limit) == point)


def advance(plan, scenario, report, turn):
    """Carry the selected prefix forward at its old prices. Re-solve only what remains."""
    goal = plan.goal
    previous = goal.checkpoint
    if report.origin == "review":
        if not previous:
            return hypothetical.Blocked("Report a completed trip before asking to replan the rest.")
        return goal, scenario
    if plan.conflict or not plan.amount:
        return hypothetical.Blocked("There is no feasible remaining trip selected. Check the plan first.")
    if report.origin == "first" and previous:
        return hypothetical.Blocked("Earlier trips already count. Say “I completed the next trip” to advance.")
    count = report.count if report.count is not None else len(plan.selected.moves)
    if report.origin == "ordinal":
        expected = previous.trips + 1 if previous else 1
        if count != expected:
            return hypothetical.Blocked(f"The next trip is trip {expected}. Please confirm trips in order.")
        count = 1
    if not 1 <= count <= len(plan.selected.moves):
        left = len(plan.selected.moves)
        return hypothetical.Blocked(f"The selected plan has {left} remaining {'trip' if left == 1 else 'trips'}. "
                                    "Please report only trips in that plan.")

    fields = limits.Limits.for_goal(goal)
    prior = scenario.steps if scenario else ()
    selected = plan.preview(turn, scenario).steps[len(prior):len(prior) + count]
    completed = []
    for trip in selected:
        offer = Offer(trip.index, trip.recipient, trip.amount, fields.cost, fields.time)
        completed.append(replace(trip, completed=offer.complete(trip)))
    steps = prior + tuple(completed)
    checkpoint_trips = count + (previous.trips if previous else 0)
    return _replan(goal, steps, checkpoint_trips)


def _replan(goal, steps, checkpoint_trips):
    fields = limits.Limits.for_goal(goal)
    original = goal.checkpoint.limit if goal.checkpoint else goal.limit
    point = _summary(steps[-checkpoint_trips:], original)
    remaining = None if original is None else original - point.amount
    if not point.valid(remaining):
        return hypothetical.Blocked("The reported trips exceed the movement limit or the supported totals.")
    updated = goal.reroute(checkpoint=point, limit=remaining)
    if fields.objective.startswith("route_"):
        fields = replace(fields, objective="transfers")
    return replace(updated, limits=fields, rates=None), hypothetical.Scenario(goal.keys, steps)


def _destination(keys, trip, report):
    """Resolve against this delivery only. A replacement must match the current history."""
    places = [key.place for key in keys]
    name = hypothetical._resolve(report.destination, keys)
    choices = ", ".join(place for i, place in enumerate(places) if i != trip.index)
    if name not in places:
        return hypothetical.Blocked(f"Name one destination for trip {report.trip}. The available names are {choices}.")
    if name == places[trip.index]:
        return hypothetical.Blocked(f"The {name} is the source of trip {report.trip}. "
                                    "Choose a different destination or report a load of 0 items if nothing moved.")
    if report.expected_destination is not None:
        expected = hypothetical._resolve(report.expected_destination, keys)
        if expected != places[trip.recipient] or expected == name:
            return hypothetical.Blocked(f"Trip {report.trip} currently goes to the {places[trip.recipient]}. "
                                        "Please check the trip number and previous destination.")
    return places.index(name)


def reconcile(plan, scenario, result, turn):
    """Replace exactly one outcome, preserving the source and every other trip.

    A correction keeps the original step's position and turn. The caller projects
    the *whole* candidate scenario before accepting it, including later trips.
    """
    goal = plan.goal
    n = goal.checkpoint.trips if goal.checkpoint else 0
    if n and not matches(goal, scenario):
        return hypothetical.Blocked("I could not verify the completed trips against this plan.")
    if type(result.trip) is not int or not 1 <= result.trip <= n + 1:
        return hypothetical.Blocked("Choose a completed trip or report the next trip in order.")
    if result.trip == n + 1:
        if not plan.amount:
            return hypothetical.Blocked("There is no feasible remaining trip selected. Check the plan first.")
        candidate = advance(plan, scenario, Progress(1, "next"), turn)
        if isinstance(candidate, hypothetical.Blocked):
            return candidate
        _, scenario = candidate
        n += 1
    steps = list(scenario.steps)
    i = len(steps) - n + result.trip - 1
    trip = steps[i]
    if result.expected is not None and result.expected != trip.amount:
        return hypothetical.Blocked(f"Trip {result.trip} currently shows {trip.amount} "
                                    f"{counts.noun(trip.amount, goal.keys[0].unit)}. "
                                    "Please check the trip number and the previous load.")
    paid = trip.completed
    prior = paid.actual or Actual(trip.amount, None, None, None, trip.turn)
    edits = {key: getattr(result, key) for key in ("amount", "cost", "time") if getattr(result, key) is not None}
    if result.destination is not None:
        recipient = _destination(goal.keys, trip, result)
        if isinstance(recipient, hypothetical.Blocked):
            return recipient
        edits["destination"] = recipient
    if not edits:
        return hypothetical.Blocked("Give the actual destination, load, cost or time for this trip.")
    actual = replace(prior, **edits, turn=turn)
    amount = trip.amount if actual.amount is None else actual.amount
    changed = replace(trip, amount=amount, destination=edits.get("destination", trip.recipient))
    if not actual.valid(changed):
        return hypothetical.Blocked("Check the load, cost and duration for this trip.")
    steps[i] = replace(changed, completed=paid.offer.complete(changed, actual))
    return _replan(goal, tuple(steps), n)


def receipt(goal, scenario, number):
    """Distinguish an observed expense or duration from the trip's estimate."""
    trip = scenario.steps[number - goal.checkpoint.trips - 1]
    paid = trip.completed
    actual = paid.actual
    unit = goal.keys[0].unit
    load = f"{trip.amount} {counts.noun(trip.amount, unit)}"
    if trip.amount != actual.planned:
        load += f" (planned {actual.planned})"
    parts = [f"Trip {number} — {load} from the {goal.keys[trip.index].place} to the {goal.keys[trip.recipient].place}"]
    if trip.recipient != paid.offer.destination:
        parts[0] += f" (planned for the {goal.keys[paid.offer.destination].place})"
    for key, _, unit in limits._FIELDS:
        value = paid.total(key)
        if value is not None:
            source = "reported" if getattr(actual, key) is not None else "estimated"
            parts.append(f"{source} {key} {rates.display(unit, value)}")
    return ", ".join(parts) + "."
