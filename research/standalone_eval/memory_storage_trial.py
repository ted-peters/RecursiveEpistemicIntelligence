"""Exercise every-trip storage limits through both offline Adaptive APIs.

Run python -m research.standalone_eval.memory_storage_trial. Add
--replay-baseline /path/to/previous/REI to replay against the previous
release. The reference search works backwards from every legal inventory.
"""
import argparse
from collections import deque
from dataclasses import dataclass, field, replace
from functools import cache
import json
from pathlib import Path
import sys

from .long_term_memory_trial import check
from .memory_capacity_trial import ONE, REMOVE, THREE, TWO, follow, itinerary
from .memory_choices_trial import run
from .memory_clarification_trial import send
from .memory_distribution_trial import (ASK, DECOYS, FIVE, IS, PREVIEW, RECORDED, SPLIT,
                                        UNDO, Case, rows, splits)
from .memory_hypothetical_trial import amounts, evidence
from .memory_limits_trial import Limits, blocked, both, budget, deadline
from .memory_preferences_trial import (BY_ITEMS, BY_TRANSFERS, ITEMS, NAMED, QUESTION, SAVED,
                                       SCENARIO, SETUP, TRADE, TRANSFERS, cap, feasible)
from .memory_rates_trial import COST, FAST, Rates
from .memory_route_rates_trial import (CHEAPER, CLEAR_ALL, CLOCK, COMPARE, EXPRESS, EXTRA, FASTER,
                                       FLAT, MIXED, RELAYS, SLOW, Price, admit, check_both, joint,
                                       play as previous_case, rank, replay, trip, verify)
from .memory_routes_trial import (BINS, BOTH, CHAIN, CLEAR, DELIVER, MIDDLE, NAMES, RB,
                                  Edit, NoRoute, close, optima, relay, reopen, verify_offer)


PREVIOUS = "7c2adac630d8a16d777b8d7bc26daa19916fcd44"
RUNTIME = "5248a05cf0ea35919730646ac070f0096cef4df61a1cc93a03678d7b3ead5e1b"
BASELINE = dict(inline=0, relays=0, inventory=0, changes=0, capacity=0, limits=0, prices=0,
                scenarios=0, saved=0, invalid=2, expired=0, controls=8)


@dataclass(frozen=True)
class Store:
    index: int | None = None
    amount: int | None = None


def hold(i, n):
    unit = "item" if n == 1 else "items"
    return f"Set storage limit for the {NAMES[i]} box to {n} {unit}.", Store(i, n)


def inline(case, i, n, *actions):
    name = tuple(case.inventory())[i]
    text = case.question[:-1] + f" if the {name} can hold at most {n} {case.unit}?"
    return case, ((text, Store(i, n)), *actions)


ZERO, SMALL, GREEN, LARGE = (hold(2, n) for n in range(4))
FREE = "Clear storage limit for the green box.", Store(2)
RESET = "Clear all storage limits.", Store()
# The relay must first ship its own stock. Its final target does not
# reserve these items during the plan, even when initial and final match.
FULL = Case(ASK + "red has exactly 0, blue has exactly 4 and green has exactly 2?",
            (4, 0, 2), ((0, IS, 0), (1, IS, 4), (2, IS, 2)))
PARTIAL = replace(FULL, counts=(3, 2, 1))
CHAIN_ONLY = RB, close(0, 3), close(2, 1)
EARLIER = replace(SCENARIO, setup=(*SCENARIO.setup[:-1], GREEN[0], PREVIEW))
SCRIPTS = {
    "inline": (
        inline(DELIVER, 2, 2, RB), inline(DELIVER, 1, 5), inline(DELIVER, 0, 6),
        inline(BINS, 2, 2), inline(TRADE, 3, 4, BY_ITEMS), inline(Case(SPLIT, (8, 0, 0)), 1, 2),
    ),
    "relays": (
        follow(DELIVER, RB, GREEN), follow(DELIVER, SMALL, BOTH), follow(relay(5), RB, GREEN),
        follow(FULL, RB, GREEN), follow(PARTIAL, GREEN, RB),
        follow(CHAIN, RB, ZERO), follow(CHAIN, RB, ZERO, hold(3, 2)),
        follow(CHAIN, *CHAIN_ONLY, hold(3, 1), GREEN),
        follow(CHAIN, *CHAIN_ONLY, SMALL, hold(3, 2), CLEAR),
    ),
    "inventory": (
        follow(DELIVER, hold(0, 5)), follow(DELIVER, hold(1, 5)), follow(DELIVER, RB, ZERO),
        follow(DELIVER, hold(0, 6), hold(1, 6), ZERO),
        follow(Case(SPLIT, (8, 0, 0)), GREEN, hold(1, 2)),
        follow(Case(SPLIT, (2, 2, 2)), GREEN),
        follow(Case(FIVE, (0, 0, 6, 0, 0)), hold(1, 1), hold(0, 1)),
        follow(TRADE, hold(3, 4), BY_ITEMS, BY_TRANSFERS),
        follow(BINS, ("Bin C can hold at most 2 clips.", Store(2, 2))),
    ),
    "changes": (
        follow(DELIVER, RB, GREEN, ("What if green can only hold 3?", Store(2, 3))),
        follow(DELIVER, RB, ZERO, ("The green box can hold at most 2 bolts.", Store(2, 2))),
        follow(DELIVER, GREEN, RB, FREE), follow(DELIVER, RB, ZERO, hold(1, 6), FREE),
        follow(DELIVER, RB, GREEN, hold(0, 5), RESET),
        follow(DELIVER, hold(1, 4), hold(1, 6), RB, ("Limit the green box to 2 bolts.", Store(2, 2))),
        follow(DELIVER, GREEN, RB, (DELIVER.question, TRANSFERS)),
        follow(DELIVER, RB, ("Set the storage limit for green to 2.", Store(2, 2)), close(2, 1), reopen(2, 1)),
    ),
    "capacity": (
        follow(DELIVER, THREE, RB, GREEN), follow(DELIVER, LARGE, TWO, RB),
        follow(DELIVER, RB, TWO, LARGE, REMOVE), follow(DELIVER, RB, GREEN, ONE, THREE),
        follow(cap(DELIVER, 11), GREEN, RB), follow(cap(DELIVER, 12), RB, GREEN),
        follow(relay(12), RB, SMALL), follow(relay(13), RB, SMALL),
        follow(relay(13), RB, SMALL, GREEN),
    ),
    "limits": (
        follow(DELIVER, GREEN, RB, budget(29)), follow(DELIVER, RB, deadline(1080), GREEN),
        follow(DELIVER, GREEN, RB, both(30, 18)), follow(DELIVER, RB, both(29, 17), GREEN, LARGE),
        follow(DELIVER, RB, GREEN, both(29, 17),
               ("Use the limits for route 1.", Limits(3000, 1080, objective="route_1"))),
        follow(DELIVER, *MIXED, GREEN), follow(DELIVER, *MIXED, GREEN, LARGE),
        follow(DELIVER, THREE, GREEN, check_both(12, 9), EXPRESS),
        follow(DELIVER, RB, GREEN, check_both(5, 10), RESET),
        follow(DELIVER, RB, GREEN, check_both(3, 5),
               ("Use the limits for route 1.", joint(6, 12, "route_1"))),
    ),
    "prices": (
        follow(DELIVER, FLAT, EXTRA, GREEN), follow(DELIVER, GREEN, CLOCK, SLOW),
        follow(DELIVER, FLAT, EXTRA, ZERO), follow(DELIVER, FLAT, EXTRA, GREEN, FREE),
        follow(DELIVER, GREEN, FLAT, EXTRA, CLEAR_ALL),
        follow(DELIVER, THREE, LARGE, check_both(30, 20), EXPRESS, ("Choose route 2.", "route_2")),
        follow(CHAIN, *RELAYS, GREEN, FASTER), follow(CHAIN, *RELAYS, hold(3, 0), CHEAPER),
        follow(TRADE, hold(3, 4), COST, COMPARE),
    ),
    "scenarios": (
        follow(SCENARIO, hold(0, 1)), follow(SCENARIO, hold(1, 4), hold(1, 5)),
        follow(EARLIER, LARGE, TWO, close(1, 3)), follow(EARLIER, hold(3, 4), FAST),
    ),
    "saved": (
        follow(replace(NAMED, setup=(), saved=(*DECOYS, *SAVED), turns=(None,) * 4), hold(3, 4), COST),
        follow(replace(NAMED, setup=("The red box has 0 bolts.",), saved=(*DECOYS, *SAVED[1:]),
                       turns=(1, None, None, None)), TWO, GREEN, both(14, 9)),
    ),
    "invalid": (
        (SETUP, QUESTION, "Set storage limit for pink to 2 items."),
        (SETUP, QUESTION, "Set storage limit for green to -1 items."),
        (SETUP, QUESTION, "Set storage limit for green to 1.5 items."),
        (SETUP, QUESTION, "Set storage limit for green to 1000000 items."),
        (SETUP, QUESTION, "The green box can hold at most 2 nuts."),
        (SETUP, QUESTION, "Set storage limit for green to 2 items and save it."),
        (SETUP, QUESTION, "Set storage limit for green to 2 items and preview this plan."),
        (SETUP, QUESTION, GREEN[0], "Clear storage limit for pink."),
        (SETUP, QUESTION[:-1] + " if the green box can hold at most 2 nuts?"),
        (SETUP, QUESTION[:-1] + " if the pink box can hold at most 2 bolts?"),
    ),
    "expired": (
        (SETUP, QUESTION, PREVIEW, GREEN[0]), (SETUP, QUESTION, RECORDED, GREEN[0]),
        (SETUP, QUESTION, "Correction: the red box has 3 bolts.", GREEN[0]),
        (SETUP, QUESTION, "Start over.", GREEN[0]),
        (SETUP, QUESTION, GREEN[0], PREVIEW, FREE[0]),
        (SETUP, QUESTION, GREEN[0], RECORDED, RESET[0]),
    ),
    "controls": (
        follow(DELIVER, RB), follow(DELIVER, TWO, RB), follow(MIDDLE, close(2, 0), both(15, 9)),
        follow(DELIVER, *MIXED), follow(DELIVER, FLAT, EXTRA, COMPARE),
        follow(CHAIN, *RELAYS, FASTER), follow(SCENARIO, TWO, FAST), follow(TRADE, BY_ITEMS),
    ),
}


@cache
def search(case, storage, capacity, closed, prices, cost, time):
    """Try every possible last trip, then the one preceding it, and so on.

    This small oracle uses the original item counts. Equal inventories
    permit the same prefixes, so dominated suffixes can be removed. Keep
    paths longer than 24 trips to distinguish a trip cutoff from a missing
    connection. Apply the total movement and trip bounds only at the end.
    """
    initial = case.projected or case.counts
    total = sum(initial)
    caps = [dict(storage).get(i, total) for i in range(len(initial))]
    if any(v > c for v, c in zip(initial, caps)):
        return NoRoute("storage_limit")
    prices = {(p.source, p.destination): p for p in prices}
    reached, queue = {}, deque()
    zero = (0, 0, 0, 0)
    for stock in splits(total, len(initial)):
        if feasible(stock, case.rules) and all(v <= c for v, c in zip(stock, caps)):
            reached[stock] = [zero]
            queue.append((stock, zero))
    while queue:
        stock, score = queue.popleft()
        if stock == initial or score not in reached[stock]:
            continue
        n, moved, cents, seconds = score
        for i, limit in enumerate(caps):
            for j, available in enumerate(stock):
                if i == j or (i, j) in closed:
                    continue
                price = prices.get((i, j), Price(i, j))
                for amount in range(1, 1 + min(capacity or total, available, limit - stock[i])):
                    prior = list(stock)
                    prior[i] += amount
                    prior[j] -= amount
                    prior = tuple(prior)
                    bill = trip(price, cost, time, amount)
                    result = n + 1, moved + amount, cents + (bill["cost"] or 0), seconds + (bill["time"] or 0)
                    if admit(reached.setdefault(prior, []), result):
                        queue.append((prior, result))
    if initial not in reached:
        # Did the same graph also fail without storage limits?
        unrestricted = optima(replace(case, limit=None), closed, None)
        return unrestricted if isinstance(unrestricted, NoRoute) else NoRoute("storage_limit")
    scores = reached[initial]
    minimum = min(score[1] for score in scores)
    if case.limit is not None:
        scores = [score for score in scores if score[1] <= case.limit]
        if not scores:
            return NoRoute("movement_limit", minimum)
    return sorted(score for score in scores if score[0] <= 24) or NoRoute("trip_limit", minimum)


@dataclass
class Settings:
    storage: dict = field(default_factory=dict)
    closed: set = field(default_factory=set)
    prices: dict = field(default_factory=dict)
    capacity: int | None = None
    limits: Limits = Limits(cost=None, time=None)

    def apply(self, change):
        """Interpret scripted edits without reading any answer or production state."""
        if isinstance(change, Store):
            if change.index is None:
                self.storage.clear()
            elif change.amount is None:
                del self.storage[change.index]
            else:
                self.storage[change.index] = change.amount
        elif isinstance(change, Edit):
            if change == Edit():
                self.closed.clear()
            self.closed.update(change.close)
            self.closed.difference_update(change.reopen)
        elif isinstance(change, int):
            self.capacity = change
        elif change == "remove":
            self.capacity = None
        elif isinstance(change, Limits):
            self.limits = change
        elif isinstance(change, Rates):
            name = "cost" if change.unit == "cents" else "time"
            self.limits = replace(self.limits, **{name: change}, objective=name)
        elif isinstance(change, Price):
            self.prices[change.source, change.destination] = change
            self.limits = replace(self.limits, objective="cost" if change.cost is not None else "time")
        elif change == "clear":
            self.prices.clear()
        elif change is not None:
            self.limits = replace(self.limits, objective=change)

    def restrictions(self, names):
        return dict(capacity=self.capacity,
                    storage_limits=[dict(place=names[i], limit=v) for i, v in sorted(self.storage.items())] or None,
                    blocked_routes=[dict(source=names[i], destination=names[j])
                                    for i, j in sorted(self.closed)] or None,
                    route_rates=[dict(source=names[i], destination=names[j], cost=p.cost, time=p.time)
                                 for (i, j), p in sorted(self.prices.items())] or None)

    def unrestricted_storage(self, answer, goal, fields, before, case):
        """Use the previous release's checkers before an addition and after a reset."""
        if self.prices:
            return verify(answer, goal, fields, before, case, self.limits, self.closed, self.capacity,
                          self.prices, False)
        limits = self.limits
        priority = limits.objective
        if limits.budget is not None or limits.deadline is not None:
            priority = limits
        elif priority in ("cost", "time"):
            priority = getattr(limits, priority)
        scores = optima(case, frozenset(self.closed), self.capacity)
        return verify_offer(answer, goal, fields, before, case, priority, scores, self.capacity, self.closed, False)


def select(answer, scores, limits):
    if limits.cost or limits.time:
        return rank(answer, scores, limits)
    labels = [f"Route {i} ({n} trip{'s' if n != 1 else ''}, {m} item movement{'s' if m != 1 else ''})."
              for i, (n, m, _, _) in enumerate(scores, 1)]
    check([line for line in answer.splitlines() if line.startswith("Route ")] == labels,
          f"Wrong numbered routes: {answer}")
    index = min(range(len(scores)), key=lambda i: scores[i][1]) if limits.objective == ITEMS else 0
    check(f"I recommend route {index + 1}." in answer, f"Wrong selected route: {answer}")
    return index, dict(objective=limits.objective, cost=None, time=None, fits=[True] * len(scores), adjustments=[])


def verify_plan(answer, goal, fields, before, case, config, baseline):
    limits = config.limits
    prices = config.prices
    names = tuple(before)
    restrictions = config.restrictions(names)
    if not config.storage or not baseline:
        check(all(goal.get(k) == v for k, v in restrictions.items()), f"Wrong restrictions: {goal}")
    if not config.storage:
        previous = config.unrestricted_storage(answer, goal, fields, before, case)
        return previous[:2] if previous else None

    scores = search(case, tuple(sorted(config.storage.items())), config.capacity, frozenset(config.closed),
                    tuple(prices.values()), limits.cost, limits.time)
    states, moves = itinerary(answer, case.unit, before, config.capacity or max(1, sum(before.values())))
    check("estimate" not in goal, "Stale estimate")
    selected = None
    if isinstance(scores, NoRoute):
        fields.update(status="unreachable", reason=scores.reason)
        if scores.minimum is not None:
            fields["minimum_movement"] = scores.minimum
        check("limits" not in goal and "options" not in goal, "Offered an impossible route")
    else:
        selected, fields["limits"] = select(answer, scores, limits)
        if selected is None:
            fields["status"] = "conflict"
        else:
            uneven = not case.rules and sum(before.values()) % len(before)
            fields["status"] = "already" if not scores[selected][0] else "closest" if uneven else "exact"
        options = goal["options"]
        check(len(options) == len(scores), "Wrong number of efficient choices")
        for i, (option, score) in enumerate(zip(options, scores, strict=True), 1):
            check(option["preference"] == f"route_{i}" and (option["steps"], option["amount"]) == score[:2],
                  "Wrong route order or score")
            route = option["transfers"]
            bills = replay(route, before, case, config.capacity, config.closed, prices, limits, score)
            stock = before.copy()
            for move in route:
                stock[move["source"]] -= move["amount"]
                stock[move["destination"]] += move["amount"]
                check(all(stock[names[k]] <= v for k, v in config.storage.items()),
                      f"Route {i} exceeds storage: {stock}")
            if i - 1 == selected:
                check(goal["leg_totals"] == bills and goal["transfers"] == moves == route
                      and goal["amount"] == score[1] and goal["preference"] == option["preference"],
                      "Visible itinerary or charges differ from the chosen plan")
    for i, limit in config.storage.items():
        place = names[i]
        unit = case.unit[:-1] if limit == 1 else case.unit
        peak = "" if selected is None else f", peaks at {max(state[place] for state in states)}"
        label = f"{place} {limit} {unit} (starts at {before[place]}{peak})"
        check(label in answer, f"Missing or incorrect storage information: {answer}")
    for key, value in fields.items():
        check(key in goal and goal[key] == value, f"Expected {key}={value}, got {goal.get(key)}")
    if selected is None:
        check(not moves and not any(k in goal for k in ("transfers", "amount", "leg_totals", "changes", "preference"))
              and goal["inputs"] == [dict(place=k, value=v) for k, v in before.items()],
              "Infeasible offer exposed a projection")
        return None
    rows(goal["changes"], before, states[-1])
    amounts(answer, case.unit, states[-1], states[-1].values(), projected=True)
    return states, moves


def evaluate(client, path, history, case, requests, baseline):
    records = case.inventory()
    before = dict(zip(records, case.projected, strict=True)) if case.projected else records
    turns = case.turns or (1,) * len(records)
    facts = tuple((f"{case.unit} in the {k}", str(v), t) for (k, v), t in zip(records.items(), turns, strict=True))
    rules = [dict(place=tuple(before)[i], relation=op, value=v) for i, op, v in case.rules]
    scenario_turn = len(history) - 1 if case.projected else None
    old = []

    def ask(text):
        answer, memory = send(client, path, history, text)
        evidence(memory, facts)
        check(not any(v in answer + json.dumps(memory) for _, v in DECOYS), "Unrelated saved fact exposed")
        return answer, memory

    for index, (text, change) in enumerate(requests):
        if not index or text == case.question:
            request_turn = len(history) + 1
            config = Settings()
        config.apply(change)
        answer, memory = ask(text)
        if case.projected:
            scenario = memory["hypothetical"]
            rows(scenario["changes"], records, before)
            if not index:
                old = scenario["steps"]
                if case == EARLIER:
                    check(all(s.get("storage_limits") == [dict(place="green box", limit=2)] for s in old),
                          "Earlier limits changed")
            check(scenario["steps"] == old and scenario["scenario_turn"] == scenario_turn,
                  "Changing a limit rewrote the prior steps")
        else:
            check("hypothetical" not in memory, "Planning triggered a preview")
        fields = dict(kind="distribution", goal_turn=len(history) - 1, request_turn=request_turn,
                      scenario_turn=scenario_turn, unit=case.unit, constraints=rules,
                      comparison=text == COMPARE[0], limit=case.limit)
        offer = verify_plan(answer, memory["goal"], fields, before, case, config, baseline)

    if not offer:
        return blocked(client, path, history, PREVIEW)
    states, moves = offer
    if moves:
        answer, memory = ask(PREVIEW)
        final = states[-1]
        amounts(answer, case.unit, final, final.values(), projected=True)
        scenario = memory["hypothetical"]
        rows(scenario["changes"], records, final)
        steps = scenario["steps"]
        check(steps[:len(old)] == old and len(steps) == len(old) + len(moves), "Wrong preview length")
        restrictions = config.restrictions(tuple(before))
        for i, (step, move) in enumerate(zip(steps[len(old):], moves, strict=True)):
            rows(step["changes"], states[i], states[i + 1])
            check(all(step.get(k) == v for k, v in restrictions.items()), "Lost a limit or price in preview")
            check(step["turn"] == len(history) - 1 and step["action"] == "transfer" and
                  step["place"] == move["source"] and step["destination"] == move["destination"] and
                  step["amount"] == move["amount"], "Preview differed from the selected plan")
        if len(steps) > 1:
            answer, memory = ask(UNDO)
            amounts(answer, case.unit, states[-2], states[-2].values(), projected=True)
            check(memory["hypothetical"]["steps"] == steps[:-1], "Undo changed more than one trip")
    answer, memory = ask(RECORDED)
    amounts(answer, case.unit, records, records.values())
    check("hypothetical" not in memory and "goal" not in memory, "Did not return to the records")


def play(client, path, group, script, baseline):
    if group in ("controls", "invalid", "expired"):
        return previous_case(client, path, group, script, False)
    profile = client.profile(client.primary)
    check(not profile["facts"], "Expected an empty profile")
    history = []
    case, requests = script
    for label, value in case.saved:
        profile = client.profile(client.primary, "save", version=profile["version"], label=label, value=value)
    for text in case.messages():
        send(client, path, history, text)
    evaluate(client, path, history, case, requests, baseline)
    check(client.profile(client.primary) == profile and not client.profile(client.other)["facts"], "Profile changed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay-baseline", type=Path, metavar="REI")
    args = parser.parse_args()
    if args.replay_baseline:
        sys.path.insert(0, str(args.replay_baseline.resolve()))
    from .runtime_digest import runtime_digest

    runtime = runtime_digest()
    if args.replay_baseline:
        check(runtime == RUNTIME, f"Expected source tree from {PREVIOUS}")
    passed, failures, replies, requests = run(SCRIPTS, bool(args.replay_baseline), play=play)
    totals = {group: len(scripts) for group, scripts in SCRIPTS.items()}
    report = dict(runtime=runtime, previous_commit=PREVIOUS, baseline_passed=BASELINE,
                  passed=passed, cases=totals, replies=replies, blocked_model_requests=requests)
    if failures:
        report["failures"] = failures
    print(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False))
    if args.replay_baseline:
        check(passed == BASELINE, "Previous score changed")
    else:
        check(not failures and not requests and passed == totals, "Storage limit checks failed")


if __name__ == "__main__":
    main()
