"""Test minimum inventory reserves through both offline Adaptive APIs.

Run python -m research.standalone_eval.memory_reserves_trial. Add
--replay-baseline /path/to/previous/REI to score the preceding release.
The reference search enumerates legal inventories in original units and
works backwards one trip at a time, checking every proposed alternative.
"""
import argparse
from collections import deque
from dataclasses import dataclass, field, replace
from functools import cache
import json
from pathlib import Path
import sys

from . import memory_storage_trial as storage
from .long_term_memory_trial import check
from .memory_capacity_trial import ONE, REMOVE, THREE, TWO, follow, itinerary
from .memory_choices_trial import run
from .memory_clarification_trial import send
from .memory_distribution_trial import (ASK, DECOYS, IS, PREVIEW, RECORDED, SPLIT, UNDO,
                                        Case, rows, splits)
from .memory_hypothetical_trial import amounts, evidence
from .memory_limits_trial import Limits, blocked, both, budget, deadline
from .memory_preferences_trial import (BY_ITEMS, BY_TRANSFERS, NAMED, QUESTION, SAVED, SCENARIO,
                                       SETUP, TRADE, TRANSFERS, cap, feasible)
from .memory_rates_trial import COST, FAST
from .memory_route_rates_trial import (CHEAPER, CLEAR_ALL, CLOCK, COMPARE, EXPRESS, EXTRA, FASTER,
                                       FLAT, MIXED, RELAYS, SLOW, Price, admit, check_both, joint,
                                       replay, trip)
from .memory_routes_trial import BINS, BOTH, CLEAR, DELIVER, MIDDLE, NAMES, RB, NoRoute, close, reopen
from .memory_storage_trial import FREE, FULL, GREEN, LARGE, PARTIAL, RESET, SMALL, hold


PREVIOUS = "d5e4f25e8d12ff1ab73ccf5cf6d441ffd90a4154"
RUNTIME = "15f71bf21bb406b1e4d1b70d0523a675c092149ff78fe289fd76812a2d612bb6"
BASELINE = dict(inline=0, relays=0, inventory=0, changes=0, capacity=0, limits=0, prices=0,
                scenarios=0, saved=0, invalid=2, expired=0, controls=8)


@dataclass(frozen=True)
class Reserve:
    index: int | None = None
    minimum: int | None = None


def reserve(i, n):
    return f"Set reserve for the {NAMES[i]} box to {n} item{'s' if n != 1 else ''}.", Reserve(i, n)


def inline(case, suffix, i, n, *actions):
    return case, ((case.question[:-1] + " " + suffix, Reserve(i, n)), *actions)


def loaded(n):
    return Case(ASK + f"red has exactly 0, blue has exactly {n} and green has exactly 2?",
                (n, 0, 2), ((0, IS, 0), (1, IS, n), (2, IS, 2)))


ZERO, KEEP, LOCK = (reserve(2, n) for n in range(3))
RELEASE = "Clear reserve for the green box.", Reserve(2)
RELEASE_ALL = "Clear all reserves.", Reserve()
BLUE = reserve(1, 3)
SPLIT_EIGHT = Case(SPLIT, (8, 0, 0))
TWO_STOPS = Case(ASK + "red has exactly 0, blue has exactly 4, green has exactly 2 and gold has exactly 1?",
                 (4, 0, 2, 1), ((0, IS, 0), (1, IS, 4), (2, IS, 2), (3, IS, 1)))
CHAIN_ONLY = RB, close(0, 3), close(2, 1)
EARLIER = replace(SCENARIO, setup=(*SCENARIO.setup[:-1], reserve(1, 4)[0], PREVIEW))
SCRIPTS = {
    "inline": (
        inline(FULL, "if the green box must always keep 1 bolt?", 2, 1, RB, GREEN),
        inline(FULL, "if the red box must always keep 1 bolt?", 0, 1),
        inline(FULL, "if the blue box must never drop below 1 bolt?", 1, 1),
        inline(BINS, "while keeping at least 2 clips in bin A?", 0, 2),
        inline(TRADE, "if the blue box must always keep 3 bolts?", 1, 3, BY_ITEMS),
        inline(SPLIT_EIGHT, "with a reserve of 3 bolts in the red box?", 0, 3),
    ),
    "relays": (
        # Green starts and ends at two. With two storage slots, reserving
        # zero, one or two units means four trips, eight trips or no plan.
        follow(FULL, RB, GREEN, ZERO), follow(FULL, RB, GREEN, KEEP), follow(FULL, RB, GREEN, LOCK),
        follow(FULL, LOCK, RB), follow(FULL, LOCK, LARGE, BOTH), follow(PARTIAL, KEEP, GREEN, RB),
        follow(TWO_STOPS, RB, GREEN, LOCK),
        follow(TWO_STOPS, *CHAIN_ONLY, GREEN, KEEP, hold(3, 2), reserve(3, 1)),
        follow(TWO_STOPS, *CHAIN_ONLY, GREEN, LOCK, CLEAR),
    ),
    "inventory": (
        follow(FULL, reserve(2, 3)), follow(FULL, SMALL, LOCK), follow(FULL, KEEP, SMALL),
        follow(SPLIT_EIGHT, reserve(0, 4)), follow(Case(SPLIT, (2, 2, 2)), LOCK, reserve(0, 2)),
        follow(TRADE, reserve(1, 4)), follow(TRADE, reserve(3, 1), BY_ITEMS, BY_TRANSFERS),
        follow(MIDDLE, reserve(3, 1), close(2, 0), KEEP),
        follow(BINS, ("Keep at least 2 clips in bin A at all times.", Reserve(0, 2))),
    ),
    "changes": (
        follow(FULL, RB, GREEN, LOCK, ("What if green must always keep 1 bolt?", Reserve(2, 1))),
        follow(FULL, ("Keep at least 1 bolt in the green box at all times.", Reserve(2, 1)), ZERO),
        follow(FULL, RB, GREEN, LOCK, RELEASE), follow(FULL, GREEN, RB, LOCK, FREE),
        follow(TRADE, reserve(3, 1), BLUE, reserve(1, 4), RELEASE_ALL),
        follow(FULL, KEEP, RB, GREEN, RESET), follow(FULL, KEEP, RB, (FULL.question, TRANSFERS)),
        follow(FULL, RB, KEEP, close(2, 1), reopen(2, 1)),
    ),
    "capacity": (
        follow(FULL, THREE, RB, KEEP, LARGE), follow(FULL, LOCK, TWO, RB),
        follow(FULL, RB, TWO, KEEP, REMOVE), follow(FULL, RB, KEEP, LARGE, ONE, THREE),
        follow(cap(FULL, 7), RB, KEEP), follow(cap(FULL, 8), KEEP, RB, GREEN),
        follow(loaded(12), RB, GREEN, KEEP), follow(loaded(13), RB, GREEN, KEEP),
        follow(loaded(13), RB, GREEN, KEEP, LARGE),
    ),
    "limits": (
        follow(FULL, GREEN, RB, KEEP, budget(23)), follow(FULL, RB, deadline(1200), GREEN, KEEP),
        follow(FULL, GREEN, RB, KEEP, both(24, 20)), follow(FULL, RB, both(23, 19), GREEN, KEEP, LARGE),
        follow(FULL, RB, GREEN, KEEP, both(23, 19),
               ("Use the limits for route 1.", Limits(2400, 1200, objective="route_1"))),
        follow(loaded(6), *MIXED, hold(2, 4), KEEP), follow(loaded(6), *MIXED, hold(2, 4), KEEP, LOCK),
        follow(FULL, RB, KEEP, GREEN, check_both(8, 16)),
        follow(FULL, RB, GREEN, KEEP, check_both(5, 10), RELEASE),
        follow(FULL, RB, GREEN, KEEP, check_both(6, 12),
               ("Use the limits for route 1.", joint(8, 16, "route_1"))),
    ),
    "prices": (
        follow(FULL, FLAT, EXTRA, GREEN, KEEP), follow(FULL, GREEN, CLOCK, SLOW, KEEP),
        follow(FULL, FLAT, EXTRA, LOCK, GREEN), follow(FULL, FLAT, EXTRA, KEEP, RELEASE),
        follow(FULL, KEEP, FLAT, EXTRA, CLEAR_ALL),
        follow(FULL, THREE, LARGE, KEEP, check_both(30, 20), EXPRESS, ("Choose route 2.", "route_2")),
        follow(TWO_STOPS, *RELAYS, hold(3, 5), KEEP, FASTER),
        follow(TWO_STOPS, *RELAYS, GREEN, LOCK, CHEAPER),
        follow(TRADE, reserve(3, 1), COST, COMPARE),
    ),
    "scenarios": (
        follow(SCENARIO, reserve(0, 1)), follow(SCENARIO, reserve(1, 4), BLUE),
        follow(EARLIER, BLUE, TWO, close(1, 3)), follow(EARLIER, reserve(3, 1), FAST),
    ),
    "saved": (
        follow(replace(NAMED, setup=(), saved=(*DECOYS, *SAVED), turns=(None,) * 4), BLUE, COST),
        follow(replace(NAMED, setup=("The red box has 0 bolts.",), saved=(*DECOYS, *SAVED[1:]),
                       turns=(1, None, None, None)), TWO, BLUE, both(14, 9)),
    ),
    "invalid": (
        (SETUP, QUESTION, "Set reserve for pink to 2 items."),
        (SETUP, QUESTION, "Set reserve for green to -1 items."),
        (SETUP, QUESTION, "Set reserve for green to 1.5 items."),
        (SETUP, QUESTION, "Set reserve for green to 1000000 items."),
        (SETUP, QUESTION, "Keep at least 2 nuts in the green box at all times."),
        (SETUP, QUESTION, "Set reserve for green to 2 items and save it."),
        (SETUP, QUESTION, "Set reserve for green to 2 items and preview this plan."),
        (SETUP, QUESTION, BLUE[0], "Clear reserve for pink."),
        (SETUP, QUESTION[:-1] + " if the green box must always keep 2 nuts?"),
        (SETUP, QUESTION[:-1] + " if the pink box must always keep 2 bolts?"),
    ),
    "expired": (
        (SETUP, QUESTION, PREVIEW, KEEP[0]), (SETUP, QUESTION, RECORDED, KEEP[0]),
        (SETUP, QUESTION, "Correction: the red box has 3 bolts.", KEEP[0]),
        (SETUP, QUESTION, "Start over.", KEEP[0]),
        (SETUP, QUESTION, BLUE[0], PREVIEW, "Clear reserve for the blue box."),
        (SETUP, QUESTION, BLUE[0], RECORDED, RELEASE_ALL[0]),
    ),
    "controls": (
        follow(FULL, RB, GREEN), follow(FULL, RB, SMALL), follow(DELIVER, RB, TWO),
        follow(DELIVER, *MIXED), follow(DELIVER, FLAT, EXTRA, COMPARE),
        follow(FULL, RB, GREEN, both(30, 18)), follow(SCENARIO, TWO, FAST), follow(TRADE, BY_ITEMS),
    ),
}


@cache
def search(case, reserves, limits, capacity, closed, prices, cost, time):
    """Try every possible last trip, then the one preceding it, and so on.

    This small oracle uses the original item counts. Equal inventories
    permit the same prefixes, so dominated suffixes can be removed. Keep
    paths longer than 24 trips to distinguish a trip cutoff from a missing
    connection. Apply the total movement and trip bounds only at the end.
    """
    initial = case.projected or case.counts
    total = sum(initial)
    floors = [0] * len(initial)
    caps = [total] * len(initial)
    for i, minimum in reserves:
        floors[i] = minimum
    for i, maximum in limits:
        caps[i] = maximum
    if any(floors[i] > cap for i, cap in limits):
        return NoRoute("reserve_limit")

    def valid(stock):
        return all(f <= v <= c for f, v, c in zip(floors, stock, caps))

    prices = {(p.source, p.destination): p for p in prices}
    reached, queue = {}, deque()
    zero = (0, 0, 0, 0)
    for stock in splits(total, len(initial)):
        if valid(stock) and feasible(stock, case.rules):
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
                # Undo i -> j. The sender needs room and the recipient
                # must have at least its protected stock left before the trip.
                largest = min(capacity or total, available - floors[j], limit - stock[i])
                for amount in range(1, largest + 1):
                    prior = list(stock)
                    prior[i] += amount
                    prior[j] -= amount
                    prior = tuple(prior)
                    bill = trip(price, cost, time, amount)
                    result = n + 1, moved + amount, cents + (bill["cost"] or 0), seconds + (bill["time"] or 0)
                    if admit(reached.setdefault(prior, []), result):
                        queue.append((prior, result))
    if initial not in reached:
        # Check for an independent route closure or storage conflict.
        plain = storage.search(replace(case, limit=None), limits, None, closed, (), None, None)
        return plain if isinstance(plain, NoRoute) and plain.reason != "trip_limit" else NoRoute("reserve_limit")
    scores = reached[initial]
    minimum = min(score[1] for score in scores)
    if case.limit is not None:
        scores = [score for score in scores if score[1] <= case.limit]
        if not scores:
            return NoRoute("movement_limit", minimum)
    return sorted(score for score in scores if score[0] <= 24) or NoRoute("trip_limit", minimum)


@dataclass
class Settings(storage.Settings):
    reserves: dict = field(default_factory=dict)

    def apply(self, change):
        if not isinstance(change, Reserve):
            super().apply(change)
        elif change.index is None:
            self.reserves.clear()
        elif change.minimum is None:
            del self.reserves[change.index]
        else:
            self.reserves[change.index] = change.minimum

    def restrictions(self, names):
        floors = [dict(place=names[i], minimum=v) for i, v in sorted(self.reserves.items())]
        return dict(super().restrictions(names), reserves=floors or None)

    def check_stock(self, stock, names, route):
        check(all(stock[names[i]] >= v for i, v in self.reserves.items()),
              f"Route {route} fell below reserve: {stock}")
        check(all(stock[names[i]] <= v for i, v in self.storage.items()),
              f"Route {route} exceeded storage: {stock}")


def verify_plan(answer, goal, fields, before, case, config, baseline):
    limits = config.limits
    prices = config.prices
    names = tuple(before)
    if not config.reserves:
        check("Minimum reserves at every step" not in answer, "Stale reserve caption")
        return storage.verify_plan(answer, goal, fields, before, case, config, False)
    restrictions = config.restrictions(names)
    if baseline:
        del restrictions["reserves"]
    check(all(goal.get(k) == v for k, v in restrictions.items()), f"Wrong restrictions: {goal}")

    scores = search(case, tuple(config.reserves.items()), tuple(config.storage.items()), config.capacity,
                    frozenset(config.closed), tuple(prices.values()), limits.cost, limits.time)
    states, moves = itinerary(answer, case.unit, before, config.capacity or max(1, sum(before.values())))
    check("estimate" not in goal, "Stale estimate")
    selected = None
    if isinstance(scores, NoRoute):
        fields.update(status="unreachable", reason=scores.reason)
        if scores.minimum is not None:
            fields["minimum_movement"] = scores.minimum
        check("limits" not in goal and "options" not in goal, "Offered an impossible route")
    else:
        selected, fields["limits"] = storage.select(answer, scores, limits)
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
            config.check_stock(stock, names, i)
            for move in route:
                stock[move["source"]] -= move["amount"]
                stock[move["destination"]] += move["amount"]
                config.check_stock(stock, names, i)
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
    labels = []
    for i, minimum in sorted(config.reserves.items()):
        place = names[i]
        unit = case.unit[:-1] if minimum == 1 else case.unit
        lowest = "" if selected is None else f", lowest {min(state[place] for state in states)}"
        labels.append(f"{place} {minimum} {unit} (starts at {before[place]}{lowest})")
    check("Minimum reserves at every step — " + ", ".join(labels) + "." in answer,
          f"Missing or incorrect reserve information: {answer}")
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
                    check(old and all(s.get("reserves") == [dict(place="blue box", minimum=4)] for s in old),
                          "Earlier reserves changed")
            check(scenario["steps"] == old and scenario["scenario_turn"] == scenario_turn,
                  "Changing a reserve rewrote the prior steps")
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
            check(all(step.get(k) == v for k, v in restrictions.items()), "Lost restrictions in preview")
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
    if group in ("invalid", "expired"):
        return storage.play(client, path, group, script, False)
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
        check(not failures and not requests and passed == totals, "Reserve checks failed")


if __name__ == "__main__":
    main()
