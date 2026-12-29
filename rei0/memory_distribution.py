"""Redistribute a single type of whole item among three to five named containers."""
from __future__ import annotations

from dataclasses import dataclass, replace
from functools import lru_cache
from itertools import groupby
import re

from . import memory_capacity as capacity
from . import memory_checkpoint as progress
from . import memory_constraints as bounds
from . import memory_counts as counts
from . import memory_hypothetical as hypothetical
from . import memory_route_capacities as route_loads
from . import memory_route_rates as pricing
from . import memory_route_search as search
from . import memory_routes as network
from . import memory_storage as storage
from . import memory_storage_search as storage_search
from .memory_limits import Limits
from .memory_rates import Rates, preferences
from .quantities import parse_count


@lru_cache(maxsize=6)
def _partitions(size):
    """At most 52 partitions. Only cache indices, never quantities or names."""
    if not size:
        return ((),)
    result = []
    for blocks in _partitions(size - 1):
        result.append(blocks + ((size - 1,),))
        for i, block in enumerate(blocks):
            result.append(blocks[:i] + (block + (size - 1,),) + blocks[i + 1:])
    return tuple(sorted(result, key=len, reverse=True))


def _allocate(before, low, high, limit=None, *, preference="transfers"):
    """Minimize direct transfers, then items moved, independently of stock size.

    Every plan connects disjoint groups of containers. Connecting k containers
    takes at least k-1 transfers. Within a group the larger of its shortfall
    and excess is the minimum number of items to move. Clamp the counts, put
    any imbalance into available slack and pair donors with recipients. Each
    transfer finishes a donor or recipient (the last finishes both), meeting
    the edge bound. A smaller solution would induce a finer feasible partition.

    Look at partitions in descending order of group count. Respect the cap
    on the sum of all movements, then break ties on that sum. A tighter cap
    can require more transfers even if the final bounds are unchanged.
    """
    need = [max(0, a - v) for v, a in zip(before, low)]
    excess = [max(0, v - b) for v, b in zip(before, high)]
    minimum = max(sum(need), sum(excess))
    if not minimum:
        return tuple(before), ()
    if limit is not None and minimum > limit:
        return None
    # With direct routes the lower bound is attainable. Filling the deficits
    # also consumes the excess, and the remaining imbalance fits within slack.
    # Use it as a tighter cap to find the shortest minimum-movement plan.
    if preference == "items":
        limit = minimum
    elif preference != "transfers":
        raise ValueError("Unknown transfer preference")
    # A group is feasible when its original stock fits its aggregate bounds.
    best = None
    ceiling = sum(before) if limit is None else limit
    costs = {}
    for blocks in _partitions(len(before)):
        if best is not None and len(blocks) < len(best):
            break
        total = 0
        for block in blocks:
            if block not in costs:
                stock = sum(before[i] for i in block)
                if sum(low[i] for i in block) <= stock <= sum(high[i] for i in block):
                    costs[block] = max(sum(need[i] for i in block), sum(excess[i] for i in block))
                else:
                    costs[block] = ceiling + 1
            total += costs[block]
            if total > ceiling:
                break
        if total <= ceiling:
            best = blocks
            if total == minimum:
                break
            ceiling = total - 1
    if best is None:
        raise ValueError("No feasible distribution within the given intervals")

    after = [v + extra - spare for v, extra, spare in zip(before, need, excess)]
    moves = []
    for block in best:
        balance = sum(before[i] - after[i] for i in block)
        for i in block:
            delta = max(low[i] - after[i], min(balance, high[i] - after[i]))
            after[i] += delta
            balance -= delta
        deficits = {i: after[i] - before[i] for i in block if after[i] > before[i]}
        for source in block:
            spare = before[source] - after[source]
            if spare <= 0:
                continue
            for dest, missing in deficits.items():
                amount = min(spare, missing)
                if amount:
                    moves.append((source, dest, amount))
                    deficits[dest] -= amount
                    spare -= amount
                if not spare:
                    break
    return tuple(after), tuple(sorted(moves))


@dataclass(frozen=True)
class Distribution:
    keys: tuple[counts.Stock, ...]
    constraints: tuple[bounds.Requirement, ...] = ()
    limit: int | None = None
    preference: str = "transfers"
    request_turn: int | None = None
    compare: bool = False
    rates: Rates | None = None
    limits: Limits | None = None
    capacity: int | None = None
    blocked_routes: tuple[tuple[int, int], ...] = ()
    route_rates: tuple[pricing.Rate, ...] = ()
    storage_limits: tuple[tuple[int, int], ...] = ()
    reserves: tuple[tuple[int, int], ...] = ()
    route_capacities: tuple[tuple[int, int, int], ...] = ()
    checkpoint: progress.Checkpoint | None = None

    @property
    def numbered(self):
        return bool(self.checkpoint or self.route_rates or self.route_capacities or self.storage_limits or self.reserves)

    def reroute(self, **changes):
        """A numbered choice belongs to a particular list of routes."""
        limits = self.limits
        if limits and limits.objective.startswith("route_"):
            limits = replace(limits, objective="transfers")
        preference = "transfers" if self.preference.startswith("route_") else self.preference
        return replace(self, **changes, limits=limits, preference=preference, compare=False)

    def details(self, turn, scenario):
        info = dict(kind="distribution", mode="constraints" if self.constraints else "equal",
                    request_turn=self.request_turn or turn, comparison=self.compare,
                    goal_turn=turn, scenario_turn=scenario.turn if scenario else None,
                    unit=self.keys[0].unit, limit=self.limit, constraints=[r.metadata() for r in self.constraints])
        if self.checkpoint:
            info["checkpoint"] = self.checkpoint.metadata()
        if self.capacity is not None:
            info["capacity"] = self.capacity
        if self.route_capacities:
            info["route_capacities"] = capacity.describe_routes(self.keys, self.route_capacities)
        if self.blocked_routes:
            info["blocked_routes"] = network.describe(self.keys, self.blocked_routes)
        if self.route_rates:
            info["route_rates"] = [r.metadata(self.keys) for r in self.route_rates]
        if self.storage_limits:
            info["storage_limits"] = storage.describe(self.keys, self.storage_limits)
        if self.reserves:
            info["reserves"] = [dict(place=self.keys[i].place, minimum=v) for i, v in self.reserves]
        return info

    def _direct(self, before, low, high, minimum):
        if self.limit is not None and minimum > self.limit:
            return None
        shortest = Route(*_allocate(before, low, high, self.limit))
        lightest = (shortest if shortest.amount == minimum else
                    Route(*_allocate(before, low, high, self.limit, preference="items")))
        if self.capacity is not None and any(
                load > self.capacity for route in (shortest, lightest) for _, _, load in route.moves):
            options = capacity.allocate(before, low, high, self.limit, self.capacity)
            return tuple(Route(*r) for r in options) if options else None
        return shortest, lightest

    def solve(self, before):
        if self.capacity is not None and not capacity.valid(self.capacity):
            return hypothetical.Blocked("The trip capacity must be a whole number from 1 to 999999.")
        n, total = len(before), sum(before)
        if self.checkpoint is not None:
            if not isinstance(self.checkpoint, progress.Checkpoint) or not self.checkpoint.valid(self.limit):
                return hypothetical.Blocked("The completed trips do not match the movement allowance.")
            fields = Limits.for_goal(self)
            # Actual totals can be known even when no future rates were set.
            if any(getattr(self.checkpoint, k) is None and getattr(fields, k) is not None for k in ("cost", "time")):
                return hypothetical.Blocked("The rates do not cover the completed trips.")
        if not capacity.valid_routes(self.route_capacities, n):
            return hypothetical.Blocked("Give each directed route one whole capacity from 1 to 999999.")
        if not storage.valid(self.reserves, n):
            return hypothetical.Blocked("Give each container one reserve from 0 to 999999 whole items.")
        if not storage.valid(self.storage_limits, n):
            return hypothetical.Blocked("Give each container one storage limit from 0 to 999999 whole items.")
        unit = self.keys[0].unit
        noun = counts.noun(total, unit)
        if not self.constraints:
            base, remainder = divmod(total, n)
            low, high = [base] * n, [base + bool(remainder)] * n
        else:
            low, high = [0] * n, [total] * n
            indices = {key.place: i for i, key in enumerate(self.keys)}
            for rule in self.constraints:
                i = indices[rule.place]
                if rule.relation != "at_most":
                    low[i] = max(low[i], rule.value)
                if rule.relation != "at_least":
                    high[i] = min(high[i], rule.value)
            for i, key in enumerate(self.keys):
                if low[i] > high[i] and low[i] <= total:
                    return hypothetical.Blocked(
                        f"The {key.place} needs at least {low[i]} and can hold at most {high[i]}. "
                        "Change one of these requirements.")
            if sum(low) > total:
                gap = sum(low) - total
                return hypothetical.Blocked(
                    f"The requested counts require at least {sum(low)} {unit}, but the total is {total}. "
                    f"Reduce the minimums or exact counts by at least {gap} in total.")
            if sum(high) < total:
                return hypothetical.Blocked(
                    f"The upper limits allow only {sum(high)} of the {total} {noun}. "
                    f"Raise the maximums or exact counts by at least {total - sum(high)} in total.")
        if self.numbered:
            use_stock = self.checkpoint or self.storage_limits or self.reserves or self.route_capacities
            solver = storage_search if use_stock else search
            goal = self if self.limits else replace(self, limits=Limits.for_goal(self), rates=None)
            result = solver.solve(goal, before, low, high)
            if isinstance(result, network.Issue):
                return Unavailable(goal, result)
            options = tuple(Route(*r) for r in result)
            charges = tuple(tuple(search.charges(goal, *move) for move in r.moves) for r in options)
            if self.checkpoint and not self.checkpoint.totals_fit(charges):
                return hypothetical.Blocked("The combined totals are too large to display exactly.")
            selected, report = goal.limits.evaluate_options(options, _numbers(options), charges=charges,
                                                            checkpoint=self.checkpoint)
            if self.checkpoint and not options[0].moves:
                # An overrun on a finished delivery is a fact. No adjustment
                # to yesterday's budget can make it a feasible future route.
                selected = "route_1"
                report["adjustments"] = []
            return Plan(replace(goal, preference=selected or self.preference), options[0], options[-1],
                        report=report, middle=options[1:-1], charges=charges)
        minimum = max(sum(max(0, a - v) for v, a in zip(before, low)),
                      sum(max(0, v - b) for v, b in zip(before, high)))
        if not self.blocked_routes and self.limit is not None and minimum > self.limit:
            return hypothetical.Blocked(
                f"That would require moving at least {minimum} {counts.noun(minimum, unit)}. "
                f"The transfer limit is {self.limit}. Raise it to {minimum} or change the goal.")
        options = self._direct(before, low, high, minimum)
        # If both unrestricted optima remain legal, removing other links
        # cannot add an efficient option. Otherwise search all allowed legs.
        if self.blocked_routes and (not options or any(
                (i, j) in self.blocked_routes for route in options for i, j, _ in route.moves)):
            result = network.solve(before, low, high, self.blocked_routes, self.capacity, self.limit,
                                   [key.place for key in self.keys])
            if isinstance(result, network.Issue):
                return Unavailable(self, result)
            options = tuple(Route(*r) for r in result)
        if not options:
            return hypothetical.Blocked(
                f"The fewest-items plan needs more than {capacity.MAX_TRIPS} trips at this capacity. "
                "Ask again with a larger load per trip or a smaller goal.")
        shortest, lightest, middle = options[0], options[-1], options[1:-1]
        if self.limits:
            selected, report = self.limits.evaluate(shortest, lightest, middle)
            return Plan(replace(self, preference=selected or self.preference), shortest, lightest,
                        report=report, middle=middle)
        if self.rates:
            estimate = self.rates.estimate(shortest, lightest, middle)
            totals = estimate["totals"]
            selected = preferences(len(totals))[totals.index(min(totals))]
            return Plan(replace(self, preference=selected), shortest, lightest, estimate, middle=middle)
        return Plan(self, shortest, lightest, middle=middle)


@dataclass(frozen=True)
class Unavailable:
    """Keep the user's goal editable without exposing an obsolete itinerary."""
    goal: Distribution
    issue: network.Issue
    report = None
    adjustments = ()
    amount = 0

    def reply(self, before, turn, scenario):
        info = self.goal.details(turn, scenario)
        info.update(status="unreachable", reason=self.issue.reason,
                    inputs=[dict(place=k.place, value=v) for k, v in zip(self.goal.keys, before, strict=True)])
        if self.issue.minimum is not None:
            info["minimum_movement"] = self.issue.minimum
        lines = []
        if self.goal.blocked_routes:
            lines.append(network.caption(self.goal.keys, self.goal.blocked_routes))
        if self.goal.route_rates:
            lines.append(pricing.caption(self.goal))
        if self.goal.route_capacities:
            lines.append(route_loads.caption(self.goal))
        lines.extend(storage.captions(self.goal, before))
        action = " You can reopen routes." if self.goal.blocked_routes else ""
        lines.append(f"{self.issue.message}{action} Recorded counts are unchanged.")
        message = "\n".join(lines)
        prefix = self.goal.checkpoint.caption(self.goal, before) + "\n" if self.goal.checkpoint else ""
        if len(prefix + message) > 2900:
            message = f"{lines[-1]} See the plan details for the full route and inventory restrictions."
        message = prefix + message
        return message, self.issue.message, info


@dataclass(frozen=True)
class Route:
    after: tuple[int, ...]
    moves: tuple[tuple[int, int, int], ...]

    @property
    def amount(self):
        return sum(move[2] for move in self.moves)

    def summary(self, preference):
        return dict(preference=preference, steps=len(self.moves), amount=self.amount)

    def cost(self, unit):
        steps = len(self.moves)
        return (f"takes {steps} {counts.noun(steps, 'transfers')} and moves "
                f"{self.amount} {counts.noun(self.amount, unit)}")


def _numbers(options):
    return tuple(f"route_{i + 1}" for i in range(len(options)))


@dataclass(frozen=True)
class Plan:
    goal: Distribution
    shortest: Route
    lightest: Route
    estimate: dict | None = None
    report: dict | None = None
    middle: tuple[Route, ...] = ()
    charges: tuple[tuple[dict, ...], ...] = ()
    adjustments = ()  # Only two-container conflict proposals can be revised.

    @property
    def options(self):
        if self.charges and len(self.charges) == 1:
            return (self.shortest,)
        return (self.shortest, *self.middle, self.lightest)

    @property
    def option_names(self):
        return _numbers(self.options) if self.charges else preferences(len(self.options))

    @property
    def conflict(self):
        return (self.report is not None and not any(self.report["fits"])
                and not (self.goal.checkpoint and not self.shortest.moves))

    @property
    def selected(self):
        if self.conflict:
            raise ValueError("No route meets both resource limits")
        return self.options[self.option_names.index(self.goal.preference)]

    @property
    def amount(self):
        return 0 if self.conflict else self.selected.amount

    def comparison(self, unit):
        if self.charges:
            return pricing.explain(self)
        if self.report:
            result = self.goal.limits.explain(self.report, self.shortest, self.lightest,
                                              self.goal.preference, self.middle)
            if not self.conflict and self.goal.compare and self.shortest != self.lightest:
                result += "\n" + self.outcomes(unit)
            return result
        if self.estimate:
            result = self.goal.rates.describe(self.estimate, self.shortest, self.lightest, unit, self.middle)
            if self.goal.compare and self.shortest != self.lightest:
                result += "\n" + self.outcomes(unit)
            return result
        if self.middle:
            selected = self.options.index(self.selected) + 1
            lines = [f"I recommend route {selected}."]
            for n, route in enumerate(self.options, 1):
                lines.append(f"Route {n} ({len(route.moves)} transfers, {route.amount} {counts.noun(route.amount, unit)}).")
            if self.goal.compare:
                lines.append(self.outcomes(unit))
            return "\n".join(lines)
        if self.shortest == self.lightest:
            result = (f"The shortest plan {self.shortest.cost(unit)} in total." if self.amount
                      else "No move is needed.")
            return f"Both priorities, fewer transfers and fewer items moved, lead to the same plan. {result}"
        steps = len(self.lightest.moves) - len(self.shortest.moves)
        items = self.shortest.amount - self.lightest.amount
        routes = (f"The shortest plan {self.shortest.cost(unit)}. "
                  f"The plan moving the fewest items {self.lightest.cost(unit)}.")
        if self.goal.compare:
            routes += "\n" + self.outcomes(unit) + "\n"
        else:
            routes += " "
        if self.goal.preference == "items":
            return (f"{routes}I recommend moving fewer items. "
                    f"That moves {items} fewer {counts.noun(items, unit)} and takes "
                    f"{steps} extra {counts.noun(steps, 'transfers')}.")
        return (f"{routes}I recommend fewer transfers. "
                f"That saves {steps} {counts.noun(steps, 'transfers')} and moves "
                f"{items} extra {counts.noun(items, unit)}.")

    def outcomes(self, unit):
        """Only the selected route is eligible for the preview."""
        if self.middle:
            return "\n".join(f"Route {i} ends with " + ", ".join(
                f"{count} in the {key.place}" for key, count in zip(self.goal.keys, route.after)) + "."
                for i, route in enumerate(self.options, 1))
        return "\n".join(
            f"The {key.place} would end with {first} {counts.noun(first, unit)} for fewer transfers "
            f"or {second} {counts.noun(second, unit)} for fewer items moved."
            for key, first, second in zip(self.goal.keys, self.shortest.after, self.lightest.after, strict=True)
            if first != second)

    def preview(self, turn, scenario):
        if self.conflict:
            return hypothetical.Blocked("Choose a limit adjustment before previewing.")
        steps = scenario.steps if scenario else ()
        extra = tuple(hypothetical.Step("transfer", v, i, turn, j, capacity=self.goal.capacity,
                                       blocked_routes=self.goal.blocked_routes, route_rates=self.goal.route_rates,
                                       storage_limits=self.goal.storage_limits, reserves=self.goal.reserves,
                                       route_capacities=self.goal.route_capacities)
                      for i, j, v in self.selected.moves)
        return hypothetical.Scenario(self.goal.keys, steps + extra)

    def reply(self, before, turn, scenario):
        keys = self.goal.keys
        unit, n = keys[0].unit, len(keys)
        places = [key.place for key in keys]
        sentences = []
        if self.goal.checkpoint:
            sentences.append(self.goal.checkpoint.caption(self.goal, before))
        elif scenario:
            sentences.append(f"This plan starts from step {len(scenario.steps)} of your scenario.")
        total = sum(before)
        base, remainder = divmod(total, n)
        equal = not self.goal.constraints
        if equal and remainder:
            sentences.append(f"{total} does not divide evenly by {n}. The closest split gives "
                             f"{remainder} {'container' if remainder == 1 else 'containers'} "
                             f"{base + 1} each and the rest {base} each.")
        elif equal:
            sentences.append(f"{total} divided by {n} gives {base} per container.")
        transfers = []
        if self.goal.blocked_routes:
            sentences.append(network.caption(keys, self.goal.blocked_routes))
        if self.goal.capacity is not None:
            size = self.goal.capacity
            sentences.append(f"Trip capacity: {size} {counts.noun(size, unit)} per trip. "
                             "Each transfer counts as one trip.")
        if self.goal.route_capacities:
            sentences.append(route_loads.caption(self.goal))
        finished = self.goal.checkpoint and not self.conflict and not self.selected.moves
        if finished:
            # An empty continuation is a receipt, not another route to recommend.
            sentences = ["Delivery complete. No trips remain.", self.goal.checkpoint.caption(self.goal, before)]
        else:
            sentences.extend(storage.captions(self.goal, before, None if self.conflict else self.selected.moves))
            sentences.append(self.comparison(unit))
        info = self.goal.details(turn, scenario)
        info["options"] = [route.summary(name) for name, route in zip(self.option_names, self.options)]
        if self.charges:
            for option, route in zip(info["options"], self.options):
                option["transfers"] = [dict(source=places[i], destination=places[j], amount=v)
                                       for i, j, v in route.moves]
            if not self.conflict:
                info["leg_totals"] = list(self.charges[self.option_names.index(self.goal.preference)])
        if self.report:
            info["limits"] = self.report
            costs = pricing.calculation(self) if self.charges else self.goal.limits.calculation(self.report, self.options)
            if self.conflict:
                info.update(status="conflict", inputs=[dict(place=k.place, value=v)
                                                      for k, v in zip(keys, before, strict=True)])
                answer = " ".join(sentences) + " Recorded counts are unchanged."
                return pricing.bounded_reply(self, answer, before) if self.charges else answer, costs, info
        route = self.selected
        lines = [" ".join(sentences)]
        running = list(before)
        done = self.goal.checkpoint.trips if self.goal.checkpoint else 0
        # Keep repeated loads readable and within the single-message history
        # limit. The audit and step preview still record every trip separately.
        for (i, j, value), group in groupby(route.moves):
            first = done + len(transfers) + 1
            for _ in group:
                transfers.append(dict(source=places[i], destination=places[j], amount=value))
                running[i] -= value
                running[j] += value
            last = done + len(transfers)
            step = str(first) if first == last else f"{first}–{last}"
            suffix = "" if first == last else " on each trip"
            line = (f"{step}. Move {value} {counts.noun(value, unit)} from the {places[i]} "
                    f"to the {places[j]}{suffix}.")
            if self.goal.capacity is None and not self.goal.blocked_routes and not self.charges:
                line += (f" That leaves {running[i]} in the {places[i]} "
                         f"and brings the {places[j]} to {running[j]}.")
            lines.append(line)
        outcomes = [f"The {key.place} would have {value} {counts.noun(value, unit)}."
                    for key, value in zip(keys, route.after)]
        lines.append("Recorded counts are unchanged." if finished else
                     " ".join(outcomes) + " Recorded counts are unchanged.")
        changes = [dict(place=k.place, before=v, after=w)
                   for k, v, w in zip(keys, before, route.after, strict=True)]
        status = "already" if not route.moves else "closest" if equal and remainder else "exact"
        info.update(preference=self.goal.preference, status=status, amount=self.amount,
                    changes=changes, transfers=transfers)
        if self.estimate:
            info["estimate"] = self.estimate
        calculation = " + ".join(map(str, before)) + f" = {total} = " + " + ".join(map(str, route.after))
        if self.report and costs:
            calculation += ". " + costs
        if self.estimate:
            rates = self.goal.rates
            cost = min(self.estimate["totals"])
            calculation += (f". {len(route.moves)} × {rates.per_transfer} + "
                            f"{self.amount} × {rates.per_item} = {cost} {counts.noun(cost, rates.unit)}")
        answer = "\n".join(lines)
        return pricing.bounded_reply(self, answer, before) if self.charges else answer, calculation, info


# Only a complete list, an explicit group size or "all" may expand the scope.
# Retain the two-container reader for unqualified pronouns and ordinary pairs.
_GROUP = re.compile(rf"(?:all(?: the)?(?: ([a-z]+|[0-9]+))?|(?:the |these )?([a-z]+|[0-9]+)) "
                    rf"({counts._PLACES}|containers)")
_LIST = re.compile(r",? and |, ")
_SPLIT = re.compile(rf"(?:to )?(?:split|divide|distribute|spread|share) (?:the )?({counts._ITEM}) "
                    r"(?:(?:evenly|equally) (?:across|among|between|in) (.+)"
                    r"|(?:across|among|between|in) (.+) (?:evenly|equally))")
_EQUAL = re.compile(r"(?:to )?(?:make (.+?) (?:equal|even|the same)"
                    r"|(?:balance|equalize) (.+)|split (.+) (?:equally|evenly))")
_SCOPED = re.compile(r"(?:among|across|between) (.+?) ((?:to |so ).+)")
_INVALID = ("Name three to five different containers with confirmed counts of the same item. "
            "Ask for an even split or give final count requirements.")
_ITEM = "Please specify one item that all the named containers share."
_SCOPE = "Use the same item and containers as the current scenario, or return to the recorded counts first."


def _list(scope):
    """Expand shared nouns in 'red, blue and green boxes' and 'bins A, B and C'."""
    if " or " in scope:
        return ()
    scope = scope.removeprefix("the ")
    plural = None
    if shared := re.fullmatch(rf"(.+) ({counts._PLACES})", scope):
        scope, plural = shared[1], counts._SINGULAR[shared[2]]
        suffix = True
    elif shared := re.fullmatch(rf"({counts._PLACES}) (.+)", scope):
        scope, plural = shared[2], counts._SINGULAR[shared[1]]
        suffix = False
    parts = _LIST.split(scope)
    if not 3 <= len(parts) <= 5:
        return ()
    names = []
    for part in parts:
        if not (match := re.fullmatch(hypothetical._PLACE, part)):
            return ()
        name = match[1]
        if plural:
            if " " in name:
                return ()
            name = f"{name} {plural}" if suffix else f"{plural} {name}"
            if not re.fullmatch(counts._PLACE, name):
                return ()
        names.append(name)
    return tuple(names)


def _group(scope):
    if match := _GROUP.fullmatch(scope):
        number = match[1] or match[2]
        size = parse_count(number) if number else None
        if (not number or size is not None and size >= 3) or scope.startswith("all "):
            return size if size is not None or not number else -1, counts._SINGULAR.get(match[3])


def _distribution(facts, scenario, names, group, rules, units, limit):
    if len(units) > 1:
        return hypothetical.Blocked(_ITEM)
    unit = next(iter(units), None)
    stock = [k for k in facts if isinstance(k, counts.Stock)]
    if group:
        size, container = group
        # "All" by itself cannot bring saved-only records into the conversation.
        available = scenario.keys if scenario else [
            k for k in stock if facts[k].entries and facts[k].entries[-1].get("source") != "saved"]
        chosen = [k for k in available if (not container or k.container == container)
                  and (not unit or k.unit == unit)]
        if len({k.unit for k in chosen}) > 1:
            return hypothetical.Blocked(_ITEM)
        if size is not None and len(chosen) != size:
            return hypothetical.Blocked(_INVALID)
        places = tuple(k.place for k in chosen)
        if chosen:
            unit = chosen[0].unit
    else:
        pool = scenario.keys if scenario else stock
        places = tuple(hypothetical._resolve(p, pool) for p in names)
    if not 3 <= len(places) <= 5 or None in places or len(set(places)) != len(places):
        return hypothetical.Blocked(_INVALID)
    if scenario:
        keys = scenario.keys
        if set(places) != {k.place for k in keys} or (unit and unit != keys[0].unit):
            return hypothetical.Blocked(_SCOPE)
    else:
        if not unit:
            possible = {k.unit for k in stock if k.place in places}
            if len(possible) != 1:
                return hypothetical.Blocked(_ITEM)
            unit = next(iter(possible))
        keys = tuple(counts.Stock(place, unit) for place in places)
    resolved = bounds.resolve(rules, keys)
    if isinstance(resolved, hypothetical.Blocked):
        return hypothetical.Blocked("Use only the selected containers for your requirements.")
    return Distribution(keys, resolved, limit)


def from_rules(rules, units, limit, facts, scenario):
    """Three or more distinct names in the requirements also select a group."""
    pool = scenario.keys if scenario else [k for k in facts if isinstance(k, counts.Stock)]
    names = tuple(dict.fromkeys(hypothetical._resolve(rule.place, pool) for rule in rules))
    if len(names) >= 3:
        if None in names:
            return hypothetical.Blocked(_INVALID)
        return _distribution(facts, scenario, names, None, rules, units, limit)


def parse(body, units, limit, facts, scenario, *, simple):
    rules = ()
    if match := _SPLIT.fullmatch(body):
        if match[1] not in ("them", "it", "these", "those"):
            units.add(match[1])
        scope = match[2] or match[3]
    elif match := _SCOPED.fullmatch(body):
        scope, request = match.groups()
        if not (_group(scope) or len(_LIST.split(scope)) >= 3):
            return None
        if request not in ("to make them equal", "to make them even", "to balance them",
                           "to split them evenly", "to equalize them"):
            rules = bounds.parse(request, units, single=True)
            if not rules or isinstance(rules, hypothetical.Blocked):
                return hypothetical.Blocked(_INVALID)
    elif match := _EQUAL.fullmatch(body):
        scope = next(g for g in match.groups() if g)
        if scenario and len(scenario.keys) > 2 and scope == "them":
            return _distribution(facts, scenario, [k.place for k in scenario.keys], None, (), units, limit)
        if not (_group(scope) or len(_LIST.split(scope)) >= 3):
            return None
    else:
        return None
    names, group = _list(scope), _group(scope)
    # Keep ordinary questions about splitting work, time or rent with the
    # general reader. Short aliases alone may use only chat-local inventory.
    if simple and not group and not re.search(rf"\b(?:{counts._CONTAINER}|{counts._PLACES})\b", scope):
        chat = [k for k, f in facts.items() if isinstance(k, counts.Stock) and not f.uses_saved
                and (not units or k.unit in units)]
        if not names or not all(hypothetical._resolve(name, chat) for name in names):
            return None
    return _distribution(facts, scenario, names, group, rules, units, limit)
