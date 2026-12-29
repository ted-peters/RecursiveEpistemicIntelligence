"""Check directional per-trip ceilings on both offline Adaptive APIs.

Run python -m research.standalone_eval.memory_route_capacities_trial.
Add --replay-baseline /path/to/previous/REI to test the previous package.
The reference search works in original units without the runtime solver.
"""
import argparse
from collections import deque
from dataclasses import dataclass, field, replace
from functools import cache
import json
from pathlib import Path
import sys

from . import memory_reserves_trial as reserves
from .long_term_memory_trial import check
from .memory_capacity_trial import ONE, REMOVE, THREE, TWO, follow, itinerary
from .memory_choices_trial import run
from .memory_clarification_trial import send
from .memory_distribution_trial import ASK, DECOYS, IS, PREVIEW, RECORDED, SPLIT, UNDO, Case, rows
from .memory_hypothetical_trial import amounts, evidence
from .memory_limits_trial import blocked, both, budget, deadline
from .memory_preferences_trial import (BY_ITEMS, BY_TRANSFERS, ITEMS, NAMED, QUESTION, SAVED, SCENARIO,
                                       SETUP, TRADE, TRANSFERS, cap, feasible)
from .memory_rates_trial import COST, FAST
from .memory_reserves_trial import KEEP, LOCK
from .memory_route_rates_trial import (CHEAPER, CLEAR_ALL, CLOCK, COMPARE, EXPRESS, EXTRA, FASTER,
                                       FLAT, RELAYS, SLOW, Price, admit, check_both, joint, link,
                                       rank, replay, trip)
from .memory_routes_trial import (BINS, BOTH, CHAIN, CLEAR, DELIVER, MIDDLE, NAMES, RB,
                                  NoRoute, close, relay, reopen)
from .memory_storage_trial import FREE, FULL, GREEN, LARGE, hold


PREVIOUS = "70a7b0dc5dac4456df717ca152ef886beee2bd34"
RUNTIME = "c8c19832f8117be7f1cac96c5ea23417e91e3a0e58ca1d376530cb212c26d249"
BASELINE = dict(inline=0, directions=0, alternatives=0, changes=0, capacity=0, closures=0,
                inventory=0, prices=0, limits=0, scenarios=0, saved=0, invalid=1, expired=0, controls=6)


@dataclass(frozen=True)
class Load:
    edges: tuple = ()
    ceiling: int | None = None


def load(i, j, n, *, pair=False):
    if pair:
        route = f"between {NAMES[i]} and {NAMES[j]}"
        edges = ((i, j), (j, i))
    else:
        route = f"from the {NAMES[i]} box to the {NAMES[j]} box"
        edges = ((i, j),)
    unit = "item" if n == 1 else "items"
    return f"Set route capacity {route} to {n} {unit} per trip.", Load(edges, n)


def inline(case, i, j, n, *actions):
    a, b = tuple(case.inventory())[i], tuple(case.inventory())[j]
    unit = case.unit[:-1] if n == 1 else case.unit
    suffix = f" if the route from {a} to {b} can carry {n} {unit} per trip?"
    return case, ((case.question[:-1] + suffix, Load(((i, j),), n)), *actions)


DIRECT, REVERSE, IN, OUT = load(0, 1, 2), load(1, 0, 1), load(0, 2, 2), load(2, 1, 1)
PAIR = load(0, 1, 2, pair=True)
FREE_DIRECT = "Clear route capacity from the red box to the blue box.", Load(((0, 1),))
RESET = "Clear all route capacities.", Load()
STATED = "The route from red to blue can carry at most 2 bolts per trip.", DIRECT[1]
BACK = Case(ASK + "red has exactly 6, blue has exactly 0 and green has exactly 0?",
            (0, 6, 0), ((0, IS, 6), (1, IS, 0), (2, IS, 0)))
EARLIER = replace(SCENARIO, setup=(*SCENARIO.setup[:-1], DIRECT[0], PREVIEW))
# With eight items, the shortest plan sends six via green and two directly.
HYBRID = DIRECT, hold(2, 6)
# One direct trip and two relay trips are the only fit for $10 and 5 minutes.
MIXED = load(0, 1, 3), hold(2, 3), check_both(10, 5), EXPRESS
SCRIPTS = {
    "inline": (
        inline(DELIVER, 0, 1, 2), inline(DELIVER, 1, 0, 1, DIRECT), inline(FULL, 2, 1, 1, RB, GREEN),
        inline(BINS, 0, 1, 1), inline(TRADE, 1, 3, 1, BY_ITEMS), inline(Case(SPLIT, (8, 0, 0)), 0, 1, 2),
    ),
    "directions": (
        follow(DELIVER, DIRECT), follow(DELIVER, STATED), follow(DELIVER, REVERSE),
        follow(BACK, DIRECT), follow(BACK, PAIR), follow(BACK, DIRECT, REVERSE),
        follow(BINS, ("Set route capacity from bin A to bin B to 1 clip per trip.", Load(((0, 1),), 1))),
        follow(Case(SPLIT, (2, 2, 2)), DIRECT),
    ),
    "alternatives": (
        follow(DELIVER, DIRECT, BY_ITEMS), follow(DELIVER, DIRECT, COMPARE),
        follow(DELIVER, DIRECT, ("Choose route 2.", "route_2")),
        follow(relay(8), *HYBRID), follow(relay(8), *HYBRID, BY_ITEMS),
        follow(relay(8), *HYBRID, BY_ITEMS, BY_TRANSFERS),
        follow(TRADE, load(1, 3, 1), BY_ITEMS, COMPARE), follow(MIDDLE, load(2, 0, 1), BY_TRANSFERS),
    ),
    "changes": (
        follow(DELIVER, DIRECT, load(0, 1, 3)), follow(DELIVER, DIRECT, FREE_DIRECT),
        follow(BACK, PAIR, FREE_DIRECT), follow(BACK, PAIR, REVERSE, RESET),
        follow(DELIVER, OUT, DIRECT, IN, FREE_DIRECT), follow(DELIVER, IN, REVERSE, DIRECT, RESET),
        follow(DELIVER, REVERSE, PAIR), follow(DELIVER, DIRECT, (DELIVER.question, TRANSFERS)),
    ),
    "capacity": (
        follow(DELIVER, DIRECT, ONE), follow(DELIVER, TWO, load(0, 1, 5)),
        follow(DELIVER, THREE, DIRECT, REMOVE), follow(DELIVER, DIRECT, TWO, FREE_DIRECT),
        follow(DELIVER, ONE, DIRECT, THREE, REMOVE), follow(DELIVER, DIRECT, IN, OUT, TWO),
        follow(relay(24), close(0, 2), load(0, 1, 1)), follow(relay(25), close(0, 2), load(0, 1, 1)),
    ),
    "closures": (
        follow(DELIVER, DIRECT, RB, reopen(0, 1)), follow(DELIVER, RB, DIRECT, CLEAR),
        follow(DELIVER, RB, IN, OUT), follow(DELIVER, BOTH, PAIR, OUT, reopen(0, 1)),
        follow(DELIVER, DIRECT, close(0, 2), RB), follow(DELIVER, RB, IN, close(2, 1), CLEAR),
        follow(relay(12), RB, load(0, 2, 1), OUT), follow(relay(13), RB, load(0, 2, 1), OUT),
    ),
    "inventory": (
        follow(FULL, OUT, RB, GREEN), follow(FULL, GREEN, KEEP, RB, OUT),
        follow(FULL, GREEN, LOCK, RB, IN), follow(FULL, GREEN, LOCK, RB, IN, LARGE),
        follow(FULL, DIRECT, GREEN, KEEP), follow(FULL, OUT, GREEN, RB, LOCK, FREE),
        follow(cap(DELIVER, 11), DIRECT, RB), follow(cap(DELIVER, 12), RB, OUT),
    ),
    "prices": (
        follow(DELIVER, DIRECT, FLAT, EXTRA), follow(DELIVER, CLOCK, SLOW, DIRECT),
        follow(DELIVER, DIRECT, FLAT, EXTRA, CLEAR_ALL), follow(DELIVER, FLAT, EXTRA, DIRECT, FREE_DIRECT),
        follow(DELIVER, COST, DIRECT, link(0, 1, 300)), follow(DELIVER, DIRECT, FAST, SLOW, COMPARE),
        follow(CHAIN, *RELAYS, IN, FASTER), follow(CHAIN, *RELAYS, load(0, 3, 1), CHEAPER),
    ),
    "limits": (
        follow(DELIVER, DIRECT, budget(14)), follow(DELIVER, deadline(600), DIRECT),
        follow(DELIVER, DIRECT, both(15, 9)), follow(DELIVER, DIRECT, both(14, 8)),
        follow(DELIVER, *MIXED), follow(DELIVER, *MIXED, TWO),
        follow(DELIVER, DIRECT, check_both(1, 3)),
        follow(DELIVER, DIRECT, check_both(1, 3), ("Use the limits for route 1.", joint(2, 4, "route_1"))),
    ),
    "scenarios": (
        follow(SCENARIO, load(1, 3, 1)), follow(SCENARIO, PAIR, TWO, COST),
        follow(EARLIER, load(1, 3, 1), FAST), follow(EARLIER, PAIR, close(1, 3), RESET),
    ),
    "saved": (
        follow(replace(NAMED, setup=(), saved=(*DECOYS, *SAVED), turns=(None,) * 4), load(1, 3, 1), COST),
        follow(replace(NAMED, setup=(), saved=(*DECOYS, *SAVED), turns=(None,) * 4), PAIR, RESET),
        follow(replace(NAMED, setup=("The red box has 0 bolts.",), saved=(*DECOYS, *SAVED[1:]),
                       turns=(1, None, None, None)), TWO, REVERSE, both(14, 9)),
        follow(replace(NAMED, setup=("The red box has 0 bolts.",), saved=(*DECOYS, *SAVED[1:]),
                       turns=(1, None, None, None)), load(1, 3, 1), COMPARE),
    ),
    "invalid": (
        (SETUP, QUESTION, "Set route capacity from red to pink to 2 items per trip."),
        (SETUP, QUESTION, "Set route capacity from red to red to 2 items per trip."),
        (SETUP, QUESTION, DIRECT[0].replace("2 items", "0 items")),
        (SETUP, QUESTION, DIRECT[0].replace("2 items", "-2 items")),
        (SETUP, QUESTION, DIRECT[0].replace("2 items", "1.5 items")),
        (SETUP, QUESTION, DIRECT[0].replace("2 items", "1000000 items")),
        (SETUP, QUESTION, DIRECT[0].replace("2 items", "2 nuts")),
        (SETUP, QUESTION, DIRECT[0][:-1] + " and save it."),
        (SETUP, QUESTION, DIRECT[0], "Clear route capacity from red to pink."),
        (SETUP, QUESTION[:-1] + " if the route from red to blue can carry 2 nuts per trip?"),
    ),
    "expired": (
        (SETUP, QUESTION, PREVIEW, DIRECT[0]), (SETUP, QUESTION, RECORDED, DIRECT[0]),
        (SETUP, QUESTION, "Correction: the red box has 3 bolts.", DIRECT[0]),
        (SETUP, QUESTION, "Start over.", DIRECT[0]),
        (SETUP, QUESTION, DIRECT[0], PREVIEW, FREE_DIRECT[0]),
        (SETUP, QUESTION, DIRECT[0], RECORDED, RESET[0]),
    ),
    "controls": (
        follow(FULL, RB, GREEN, KEEP), follow(FULL, RB, GREEN, LOCK), follow(DELIVER, RB, TWO),
        follow(DELIVER, FLAT, EXTRA, COMPARE), follow(SCENARIO, TWO, FAST), follow(TRADE, BY_ITEMS),
    ),
}


@dataclass
class Settings(reserves.Settings):
    loads: dict = field(default_factory=dict)

    def apply(self, change):
        if not isinstance(change, Load):
            return super().apply(change)
        if self.limits.objective.startswith("route_"):
            self.limits = replace(self.limits, objective=TRANSFERS)
        if not change.edges:
            self.loads.clear()
        for pair in change.edges:
            if change.ceiling is None:
                del self.loads[pair]
            else:
                self.loads[pair] = change.ceiling

    def restrictions(self, names):
        entries = [dict(source=names[i], destination=names[j], capacity=n)
                   for (i, j), n in sorted(self.loads.items())]
        return dict(super().restrictions(names), route_capacities=entries or None)

    def scores(self, case):
        return search(case, tuple(sorted(self.loads.items())), self.capacity, frozenset(self.closed),
                      tuple(self.reserves.items()), tuple(self.storage.items()), tuple(self.prices.values()),
                      self.limits.cost, self.limits.time)


@cache
def search(case, loads, capacity, closed, floors, storage, prices, cost, time):
    """Enumerate reachable inventories, retaining each nondominated score.

    No scaling, maximum-flow routines or trip bound enter this search. Each
    step conserves units and respects both limits on its directed load. A
    more expensive prefix at the same stock can be dropped only if no other
    measure improves. Apply the trip and movement cutoffs to the final scores.
    """
    start = case.projected or case.counts
    total = sum(start)
    minimum = [dict(floors).get(i, 0) for i in range(len(start))]
    maximum = [dict(storage).get(i, total) for i in range(len(start))]
    prices = {(p.source, p.destination): p for p in prices}
    edges = []
    for i in range(len(start)):
        for j in range(len(start)):
            if i == j or (i, j) in closed:
                continue
            rule = dict(loads).get((i, j), total)
            edges.append((i, j, min(capacity or total, rule), prices.get((i, j), Price(i, j))))
    zero = (0, 0, 0, 0)
    queue, seen, results = deque(), {start: [zero]}, []
    if all(a <= v <= b for a, v, b in zip(minimum, start, maximum)):
        queue.append((start, zero))
    while queue:
        state, score = queue.popleft()
        if score not in seen[state]:
            continue
        if feasible(state, case.rules):
            admit(results, score)
            continue
        steps, moved, cents, seconds = score
        for i, j, bound, price in edges:
            room = min(bound, state[i] - minimum[i], maximum[j] - state[j])
            for amount in range(1, room + 1):
                after = list(state)
                after[i] -= amount
                after[j] += amount
                after = tuple(after)
                bill = trip(price, cost, time, amount)
                new = steps + 1, moved + amount, cents + (bill["cost"] or 0), seconds + (bill["time"] or 0)
                if admit(seen.setdefault(after, []), new):
                    queue.append((after, new))
    if not results:
        # All ceilings are positive, so any path can be split into unit trips
        # without changing reachability. Ask the older independent oracle why
        # a path is impossible, ignoring trip counts and pricing.
        issue = reserves.search(replace(case, limit=None), floors, storage, None, closed, (), None, None)
        check(isinstance(issue, NoRoute), "A route was missed by the unit search")
        return issue
    least = min(score[1] for score in results)
    if case.limit is not None:
        results = [score for score in results if score[1] <= case.limit]
        if not results:
            return NoRoute("movement_limit", least)
    return sorted(score for score in results if score[0] <= 24) or NoRoute("trip_limit", least)


def select(answer, scores, limits):
    if limits.cost or limits.time:
        return rank(answer, scores, limits)
    labels = [f"Route {i} ({n} trip{'s' if n != 1 else ''}, {m} item movement{'s' if m != 1 else ''})."
              for i, (n, m, _, _) in enumerate(scores, 1)]
    check([s for s in answer.splitlines() if s.startswith("Route ")] == labels,
          f"Incorrect visible alternatives: {answer}")
    objective = limits.objective
    if objective.startswith("route_"):
        index = int(objective[6:]) - 1
    else:
        index = min(range(len(scores)), key=lambda i: scores[i][1]) if objective == ITEMS else 0
    check(f"I recommend route {index + 1}." in answer, f"Wrong selected route: {answer}")
    return index, dict(objective=objective, cost=None, time=None, fits=[True] * len(scores), adjustments=[])


def verify_plan(answer, goal, fields, before, case, config):
    names = tuple(before)
    restrictions = config.restrictions(names)
    check(all(goal.get(k) == v for k, v in restrictions.items()), f"Wrong restrictions: {goal}")
    if not config.loads:
        check("Route capacities per trip" not in answer, "Stale capacity caption")
        return reserves.verify_plan(answer, goal, fields, before, case, config, False)

    labels = [f"{names[i]} → {names[j]} {n} {case.unit[:-1] if n == 1 else case.unit}"
              for (i, j), n in sorted(config.loads.items())]
    caption = "Route capacities per trip — " + ", ".join(labels) + "."
    check(caption in answer, f"Missing capacity caption: {answer}")
    scores = config.scores(case)
    states, moves = itinerary(answer, case.unit, before, config.capacity or max(1, sum(before.values())))
    check("estimate" not in goal, "Unexpected stale estimate")
    selected = None
    if isinstance(scores, NoRoute):
        fields.update(status="unreachable", reason=scores.reason)
        if scores.minimum is not None:
            fields["minimum_movement"] = scores.minimum
        check("limits" not in goal and "options" not in goal, "Offered an impossible route")
    else:
        # The caption can share a line with a storage tally. Only numbered
        # route headings belong to the visible list of alternatives.
        selected, fields["limits"] = select(answer.replace(caption, "", 1), scores, config.limits)
        if selected is None:
            fields["status"] = "conflict"
        else:
            uneven = not case.rules and sum(before.values()) % len(before)
            fields["status"] = "already" if not scores[selected][0] else "closest" if uneven else "exact"
        options = goal["options"]
        check(len(options) == len(scores), f"Expected scores {scores}, got {options}")
        for i, (option, score) in enumerate(zip(options, scores, strict=True), 1):
            check(option["preference"] == f"route_{i}" and (option["steps"], option["amount"]) == score[:2],
                  "Wrong route order or score")
            route = option["transfers"]
            bills = replay(route, before, case, config.capacity, config.closed, config.prices, config.limits, score)
            stock = before.copy()
            config.check_stock(stock, names, i)
            for move in route:
                a, b, n = move["source"], move["destination"], move["amount"]
                limit = config.loads.get((names.index(a), names.index(b)))
                check(limit is None or n <= limit, f"Route {i} exceeded capacity {limit}: {move}")
                stock[a] -= n
                stock[b] += n
                config.check_stock(stock, names, i)
            if fields["comparison"]:
                line = "Ends with " + ", ".join(f"{v} in the {k}" for k, v in stock.items()) + "."
                check(line in answer, f"Missing alternative outcome for route {i}")
            if i - 1 == selected:
                check(goal["leg_totals"] == bills and goal["transfers"] == moves == route
                      and goal["amount"] == score[1] and goal["preference"] == option["preference"],
                      "Visible itinerary or charges differ from the chosen plan")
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


def evaluate(client, path, history, case, requests):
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
                    expected = [dict(source="red box", destination="blue box", capacity=2)]
                    check(old and all(s.get("route_capacities") == expected for s in old),
                          "Earlier route capacities changed")
            check(scenario["steps"] == old and scenario["scenario_turn"] == scenario_turn,
                  "Changing a route capacity rewrote the prior steps")
        else:
            check("hypothetical" not in memory, "Planning triggered a preview")
        fields = dict(kind="distribution", goal_turn=len(history) - 1, request_turn=request_turn,
                      scenario_turn=scenario_turn, unit=case.unit, constraints=rules,
                      comparison=text == COMPARE[0], limit=case.limit)
        offer = verify_plan(answer, memory["goal"], fields, before, case, config)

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
        return reserves.play(client, path, group, script, False)
    profile = client.profile(client.primary)
    check(not profile["facts"], "Expected an empty profile")
    history = []
    case, requests = script
    for label, value in case.saved:
        profile = client.profile(client.primary, "save", version=profile["version"], label=label, value=value)
    for text in case.messages():
        send(client, path, history, text)
    evaluate(client, path, history, case, requests)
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
        check(not failures and not requests and passed == totals, "Route capacity checks failed")


if __name__ == "__main__":
    main()
