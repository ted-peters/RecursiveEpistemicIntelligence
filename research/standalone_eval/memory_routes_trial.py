"""Verify directed route changes through both offline Adaptive APIs.

Run python -m research.standalone_eval.memory_routes_trial. Supply
--replay-baseline /path/to/previous/REI to score the same scripts on
the earlier release. Only the new release needs the new route metadata.
The reference solver enumerates directed flows in topological order.
"""
import argparse
from dataclasses import dataclass, replace
from functools import cache
import json
from pathlib import Path
import sys

from .long_term_memory_trial import check
from .memory_capacity_trial import (CARRY, ONE, REMOVE, THREE, TWO, follow, itinerary,
                                    play as old_case)
from .memory_choices_trial import run
from .memory_clarification_trial import send
from .memory_distribution_trial import (ASK, DECOYS, FIVE, FOUR, HIGH, IS, LOW, PREVIEW,
                                        RECORDED, SPLIT, Case, rows)
from .memory_hypothetical_trial import amounts, evidence
from .memory_limits_trial import (CHEAP, EITHER, NEITHER, QUICK, TRIPS, Limits, blocked,
                                  both, budget, deadline)
from .memory_preferences_trial import (BY_ITEMS, BY_TRANSFERS, CLIPS, COMPARE, FIFTH, ITEMS,
                                       NAMED, QUESTION, SAVED, SCENARIO, SETUP, TRADE, TRANSFERS,
                                       WIDER, cap, explanation, feasible)
from .memory_rates_trial import COST, FAST, ITEM, LIMIT, TRIP, Rates, cost, estimate


PREVIOUS = "22c63509504aafc980a8927a8633d28bb34f3f59"
RUNTIME = "4f468eec41192f6acfd0e379755b131531981134cdee2fa3612d6e676332be98"
BASELINE = dict(inline=0, direction=0, detours=0, recovery=0, capacity=0, estimates=0,
                limits=0, alternatives=0, scenarios=0, saved=0, invalid=2, expired=0, controls=7)


@dataclass(frozen=True)
class Edit:
    close: tuple = ()
    reopen: tuple = ()


def close(i, j):
    return (f"Block the route from {NAMES[i]} to {NAMES[j]}.", Edit(((i, j),)))


def reopen(i, j):
    return (f"Reopen the route from {NAMES[i]} to {NAMES[j]}.", Edit(reopen=((i, j),)))


def inline(case, i, j, *followups):
    text = case.question[:-1] + f" if the route from {NAMES[i]} to {NAMES[j]} is blocked?"
    return case, ((text, Edit(((i, j),))), *followups)


def relay(n):
    return Case(ASK + f"red has exactly 0, blue has exactly {n} and green has exactly 0?",
                (n, 0, 0), ((0, IS, 0), (1, IS, n), (2, IS, 0)))


def choices(counts, red, green):
    return Case(ASK + f"red has exactly {red}, blue has exactly 1, green has at most {green}, "
                "gold has at least 1 and black has at least 1?", counts,
                ((0, IS, red), (1, IS, 1), (2, HIGH, green), (3, LOW, 1), (4, LOW, 1)))


NAMES = ("red", "blue", "green", "gold", "black")
RB = ("Block the route from the red box to the blue box.", Edit(((0, 1),)))
WHAT_IF = ("What if the route from red to blue is blocked?", RB[1])
BOTH = ("Block the route between red and blue.", Edit(((0, 1), (1, 0))))
CLEAR = ("Reopen all routes.", Edit())
DELIVER = relay(6)
CHAIN = Case(ASK + "red has exactly 0, blue has exactly 4, green has exactly 0 and gold has exactly 0?",
             (4, 0, 0, 0), ((0, IS, 0), (1, IS, 4), (2, IS, 0), (3, IS, 0)))
BINS = Case("How many clips should I move to make bin A, bin B and bin C equal?",
            (6, 0, 0), unit="clips", places=("bin a", "bin b", "bin c"))
# Blocking green -> red creates a genuine third option between the endpoints.
# In MIDDLE only the intermediate option meets $15 and 9 minutes. In CHEAPEST
# the intermediate option costs less than either endpoint at $3 and $2.
MIDDLE = choices((0, 0, 4, 2, 2), 3, 2)
CHEAPEST = choices((0, 0, 5, 2, 3), 4, 3)
LINK = close(2, 0)
SCRIPTS = {
    "inline": (
        inline(DELIVER, 0, 1), inline(Case(SPLIT), 1, 0), inline(TRADE, 1, 3),
        inline(FIFTH, 2, 3), inline(CLIPS, 2, 0, COMPARE),
        inline(cap(DELIVER, 10), 0, 1, CLEAR), inline(DELIVER, 0, 1, THREE, COST),
    ),
    "direction": (
        follow(DELIVER, RB), follow(DELIVER, close(1, 0)), follow(DELIVER, WHAT_IF),
        follow(DELIVER, BOTH), follow(DELIVER, BOTH, reopen(0, 1)),
        follow(DELIVER, BOTH, reopen(1, 0)), follow(DELIVER, RB, (DELIVER.question, TRANSFERS)),
        follow(BINS, ("Block the route from bin A to bin B.", RB[1])),
    ),
    "detours": (
        follow(CHAIN, RB, close(0, 3), close(2, 1)),
        follow(TRADE, close(1, 3)), follow(TRADE, LINK, BY_ITEMS),
        follow(FIFTH, close(2, 3), BY_ITEMS, COMPARE), follow(FIFTH, close(4, 3), BY_TRANSFERS),
        follow(Case(FOUR, (0, 1, 5, 10)), close(3, 0)),
        follow(Case(FIVE, (0, 0, 10, 0, 0)), LINK, close(2, 1)),
        follow(Case(SPLIT, (4, 9, 4)), close(1, 0)), follow(Case(SPLIT, (2, 2, 2)), BOTH),
    ),
    "recovery": (
        follow(DELIVER, RB, close(2, 1)), follow(DELIVER, RB, close(0, 2)),
        follow(DELIVER, RB, close(2, 1), reopen(2, 1)),
        follow(DELIVER, BOTH, close(0, 2), CLEAR),
        follow(DELIVER, THREE, COST, RB, close(2, 1), reopen(0, 1)),
        follow(DELIVER, both(26, 10), RB, close(2, 1), CLEAR),
        follow(cap(DELIVER, 6), RB), follow(cap(DELIVER, 11), RB, CLEAR),
        follow(cap(DELIVER, 12), RB),
    ),
    "capacity": (
        follow(DELIVER, RB, CARRY), follow(DELIVER, THREE, BOTH, ONE, REMOVE),
        follow(CHAIN, TWO, RB, close(0, 3), close(2, 1)),
        follow(TRADE, TWO, close(1, 3), THREE), follow(FIFTH, LINK, THREE, TWO),
        follow(relay(12), ONE, RB), follow(relay(13), ONE, RB),
        follow(relay(13), ONE, RB, TWO), follow(relay(13), ONE, RB, CLEAR),
    ),
    "estimates": (
        follow(DELIVER, COST, RB, TRIP), follow(DELIVER, FAST, RB, ITEM, CLEAR),
        follow(DELIVER, WHAT_IF, TWO, COST), follow(FIFTH, COST, close(2, 3)),
        follow(FIFTH, close(4, 3), FAST, COMPARE), follow(WIDER, FAST, close(1, 3), CLEAR),
    ),
    "limits": (
        follow(DELIVER, both(26, 10), RB), follow(DELIVER, RB, both(25, 9)),
        follow(DELIVER, RB, both(25, 9), (TRIPS, Limits(2600, 600))),
        follow(DELIVER, deadline(599), RB, CLEAR), follow(DELIVER, RB, budget(27), THREE),
        follow(TRADE, EITHER, close(1, 3), CLEAR), follow(FIFTH, close(2, 3), both(20, 12)),
    ),
    "alternatives": (
        follow(MIDDLE, LINK), follow(MIDDLE, BY_ITEMS, LINK), follow(MIDDLE, LINK, both(15, 9)),
        follow(MIDDLE, LINK, both(14, 8)),
        follow(MIDDLE, LINK, both(14, 8), ("Use the limits for route 2.", Limits(1500, 540))),
        follow(MIDDLE, LINK, both(16, 11), (QUICK, Limits(1600, 660, objective="time"))),
        follow(CHEAPEST, LINK, cost("$3", "$2", 300, 200)),
        follow(MIDDLE, LINK, cost("$1", "$1", 100, 100)),
        follow(CHEAPEST, LINK, both(22, 12), (CHEAP, Limits(2200, 720, objective="cost"))),
    ),
    "scenarios": (
        follow(SCENARIO, close(1, 3)), follow(SCENARIO, TWO, LINK, FAST),
        follow(SCENARIO, close(1, 3), both(13, 9)),
    ),
    "saved": (
        follow(replace(NAMED, setup=(), saved=(*DECOYS, *SAVED), turns=(None,) * 4), close(1, 3), COST),
        follow(replace(NAMED, setup=("The red box has 0 bolts.",), saved=(*DECOYS, *SAVED[1:]),
                       turns=(1, None, None, None)), EITHER, LINK, TWO),
    ),
    "invalid": (
        (SETUP, QUESTION, "Block the route from red to red."),
        (SETUP, QUESTION, "Block the route from blue to pink."),
        (SETUP, QUESTION, "Block the route between red and yellow."),
        (SETUP, QUESTION, "Block the route from red to blue and save it."),
        (SETUP, QUESTION, "Block the route from red to blue and preview this plan."),
        (SETUP, QUESTION[:-1] + " if the route from red to pink is blocked?"),
        (SETUP, QUESTION[:-1] + " if the route from red to red is blocked?"),
    ),
    "expired": (
        (SETUP, QUESTION, PREVIEW, RB[0]), (SETUP, QUESTION, RECORDED, WHAT_IF[0]),
        (SETUP, QUESTION, "Correction: the red box has 3 bolts.", RB[0]),
        (SETUP, QUESTION, "Start over.", BOTH[0]), (SETUP, QUESTION, RB[0], PREVIEW, CLEAR[0]),
        (SETUP, QUESTION, RB[0], RECORDED, CLEAR[0]), (SETUP, QUESTION, RB[0], "Start over.", CLEAR[0]),
    ),
    "controls": (
        follow(TRADE, NEITHER), follow(TRADE, TWO, EITHER), follow(LIMIT, FAST),
        follow(DELIVER, THREE, COST), follow(FIFTH, BY_ITEMS, COMPARE),
        follow(SCENARIO, TWO, FAST), follow(Case(SPLIT), budget(9)),
    ),
}


def skyline(scores):
    frontier = []
    for pair in sorted(set(scores)):
        if not frontier or pair[1] < frontier[-1][1]:
            frontier.append(pair)
    return tuple(frontier)


def solve(before, lo, hi, blocked, capacity):
    """Enumerate acyclic flow assignments in topological order.

    A directed cycle can always be reduced by its smallest edge load.
    This preserves the ending counts, never adds trips and lowers movement.
    Hence some place in every efficient plan has zero incoming flow. Choose
    that place, give it a valid final balance and try all possible divisions
    of its outgoing stock. Each leg is charged for the minimum number of
    whole loads needed. Recurse on the remaining places.
    """
    @cache
    def rest(remaining, stock):
        if not remaining:
            return ((0, 0),)
        scores = set()
        for i in remaining:
            if stock[i] < lo[i]:
                continue
            others = tuple(j for j in remaining if i != j)
            targets = tuple(j for j in others if (i, j) not in blocked)
            minimum = max(0, stock[i] - hi[i])
            maximum = min(stock[i] - lo[i], sum(hi[j] - stock[j] for j in others))
            amounts = list(stock)
            amounts[i] = 0

            def divide(index, sent, trips):
                if index == len(targets):
                    if sent >= minimum:
                        for n, q in rest(others, tuple(amounts)):
                            scores.add((n + trips, q + sent))
                    return
                dest = targets[index]
                first = max(0, minimum - sent) if index == len(targets) - 1 else 0
                for load in range(first, maximum - sent + 1):
                    amounts[dest] = stock[dest] + load
                    divide(index + 1, sent + load, trips + (load + capacity - 1) // capacity)
                amounts[dest] = stock[dest]

            if minimum <= maximum:
                divide(0, 0, 0)
        return skyline(scores)

    return rest(tuple(range(len(before))), before)


@dataclass(frozen=True)
class NoRoute:
    reason: str
    minimum: int | None = None


@cache
def optima(case, blocked_routes, capacity):
    before = case.projected or case.counts
    total = sum(before)
    n = len(before)
    low, high = [0] * n, [total] * n
    if not case.rules:
        low, high = [total // n] * n, [(total + n - 1) // n] * n
    for i, relation, count in case.rules:
        if relation != LOW:
            high[i] = min(high[i], count)
        if relation != HIGH:
            low[i] = max(low[i], count)
    possible = solve(before, low, high, blocked_routes, capacity or max(total, 1))
    if not possible:
        return NoRoute("disconnected")
    minimum = possible[-1][1]
    if case.limit is not None:
        possible = tuple(p for p in possible if p[1] <= case.limit)
        if not possible:
            return NoRoute("movement_limit", minimum)
    if possible[-1][0] > 24:
        return NoRoute("trip_limit", minimum)
    options = possible * 2 if len(possible) == 1 else possible
    names = (TRANSFERS, *(f"route_{i}" for i in range(2, len(options))), ITEMS)
    return dict(zip(names, options, strict=True))


def alternatives(answer, unit, scores, priority, fields):
    """Verify intermediate routes, including cases where both endpoints lose."""
    names = list(scores)
    pairs = list(scores.values())
    if isinstance(priority, Limits):
        gaps = [priority.overrun(p) for p in pairs]
        fits = [gap == (0, 0) for gap in gaps]
        usable = [i for i, ok in enumerate(fits) if ok]
        adjustments = []
        result = dict(fits=fits, adjustments=adjustments, objective=priority.objective)
        fields["limits"] = result
        for key, rate, limit in (("cost", priority.cost, priority.budget), ("time", priority.time, priority.deadline)):
            totals = [rate.total(p) for p in pairs]
            result[key] = dict(limit=limit, per_transfer=rate.transfer, per_item=rate.item, totals=totals)
            for i, value in enumerate(totals):
                label = ("Fewer transfers", "Route 2", "Fewer items")[i]
                summary = next((line for line in answer.splitlines() if line.startswith(label + " (")), "")
                check(rate.visible(value) in summary, f"Missing {label} {key}: {answer}")
        if usable:
            selected = min(usable, key=lambda i: priority.rank(pairs[i]))
            label = ("fewer transfers", "route 2", "fewer items")[selected]
            check(f"i recommend {label}" in answer.lower(), f"Wrong recommendation: {answer}")
            return names[selected]
        check("no plan fits" in answer.lower(), f"Expected a conflict: {answer}")
        for i, (b, d) in enumerate(gaps):
            if any(x <= b and y <= d and ((x, y) != (b, d) or j < i) for j, (x, y) in enumerate(gaps)):
                continue
            adjustments.append(dict(preference=names[i], budget=b, deadline=d))
        return None
    if isinstance(priority, Rates):
        totals = [priority.total(p) for p in pairs]
        first, second = sorted(totals)[:2]
        winner = totals.index(first)
        fields["estimate"] = dict(totals=totals, per_transfer=priority.transfer, per_item=priority.item,
                                  unit=priority.unit, savings=second - first,
                                  best=names[winner] if first < second else "tie")
        check(f"I recommend route {winner + 1}" in answer, "Wrong recommended route")
        for i, total in enumerate(totals, 1):
            n, q = pairs[i - 1]
            verb = "costs" if priority.unit == "cents" else "takes"
            expected = f"Route {i} ({n} transfers, {q} {unit}) {verb} {priority.visible(total)}."
            check(expected in answer, f"Missing route {i} total: {answer}")
        return names[winner]
    for i, (n, q) in enumerate(pairs, 1):
        check(f"Route {i} ({n} transfers, {q} {unit})" in answer, f"Missing alternative: {answer}")
    check(f"I recommend route {names.index(priority) + 1}" in answer, "Wrong recommendation")
    return priority


def verify_offer(answer, goal, fields, before, case, priority, scores, capacity, closed, baseline):
    names = tuple(before)
    routes = [dict(source=names[i], destination=names[j]) for i, j in sorted(closed)]
    if closed:
        groups = []
        for i, name in enumerate(names):
            ends = [dest for j, dest in enumerate(names) if (i, j) in closed]
            if ends:
                groups.append(name + " → " + ", ".join(ends))
        check("Blocked routes — " + " · ".join(groups) + "." in answer, f"Wrong restrictions: {answer}")
        if not baseline:
            fields["blocked_routes"] = routes
    else:
        check("blocked_routes" not in goal and "Blocked routes" not in answer, "Retained old restriction")
    if capacity:
        fields["capacity"] = capacity
    else:
        check("capacity" not in goal, "Stale capacity")
    selected = None
    if isinstance(scores, NoRoute):
        fields.update(status="unreachable", reason=scores.reason)
        if scores.minimum is not None:
            fields["minimum_movement"] = scores.minimum
        wording = {"disconnected": "No open route", "movement_limit": "total movement limit",
                   "trip_limit": "more than 24 trips"}
        check(wording[scores.reason] in answer, f"Missing reason: {answer}")
        check("options" not in goal, "Offered an inaccessible route")
    else:
        fields["options"] = [dict(preference=p, steps=n, amount=q) for p, (n, q) in scores.items()]
        if len(scores) > 2:
            selected = alternatives(answer, case.unit, scores, priority, fields)
        elif isinstance(priority, Limits):
            selected, fields["limits"] = priority.evaluate(set(scores.values()), tuple(scores.values()), answer)
        elif isinstance(priority, Rates):
            fields["estimate"] = estimate(priority, scores, set(scores.values()), answer)
            selected = ITEMS if fields["estimate"]["best"] == ITEMS else TRANSFERS
        else:
            selected = priority
            explanation(answer, scores, priority, case.unit)
        if selected is None:
            fields["status"] = "conflict"
    check(all(k in goal and goal[k] == v for k, v in fields.items()), f"Wrong audit: {goal}, expected {fields}")
    check(all((k in fields) == (k in goal) for k in ("limits", "estimate")), "Stale estimate or limits")
    # Restricted itineraries use the numbered format even without an
    # explicit capacity. A single trip cannot carry more than the stock.
    load_bound = capacity or (sum(before.values()) if closed else None)
    states, moves = itinerary(answer, case.unit, before, load_bound)
    if not selected:
        check(not moves and not any(k in goal for k in ("changes", "transfers", "amount", "preference"))
              and goal["inputs"] == [dict(place=k, value=v) for k, v in before.items()],
              "Unusable route exposed a projection")
        return None
    for move in moves:
        check(not capacity or move["amount"] <= capacity, "Overloaded trip")
        check((names.index(move["source"]), names.index(move["destination"])) not in closed,
              f"Blocked leg in itinerary: {answer}")
    amount = sum(m["amount"] for m in moves)
    check((len(moves), amount) == scores[selected], f"Suboptimal route: {answer}")
    check(goal["preference"] == selected and goal["amount"] == amount and goal["transfers"] == moves,
          "Visible transfers disagree with audit")
    final = states[-1]
    check(feasible(tuple(final.values()), case.rules), "Incorrect final inventory")
    rows(goal["changes"], before, final)
    amounts(answer, case.unit, final, final.values(), projected=True)
    return states, moves, routes


def evaluate(client, path, history, case, requests, baseline):
    records = case.inventory()
    before = dict(zip(records, case.projected, strict=True)) if case.projected else records
    turns = case.turns or (1,) * len(records)
    facts = tuple((f"{case.unit} in the {k}", str(v), t) for (k, v), t in zip(records.items(), turns, strict=True))
    rules = [dict(place=tuple(before)[i], relation=op, value=v) for i, op, v in case.rules]
    scenario_turn = len(history) - 1 if case.projected else None
    prior_steps = None

    def ask(text):
        answer, memory = send(client, path, history, text)
        evidence(memory, facts)
        check(not any(v in answer + json.dumps(memory) for _, v in DECOYS), "Unrelated saved fact exposed")
        return answer, memory

    for index, (text, change) in enumerate(requests):
        if not index or text == case.question:
            request_turn = len(history) + 1
            priority, capacity, closed = TRANSFERS, None, set()
        if isinstance(change, Edit):
            if change == Edit():
                closed.clear()
            closed.update(change.close)
            closed.difference_update(change.reopen)
        elif isinstance(change, int):
            capacity = change
        elif change == "remove":
            capacity = None
        elif change is not None:
            priority = change
        answer, memory = ask(text)
        if case.projected:
            scenario = memory["hypothetical"]
            rows(scenario["changes"], records, before)
            if prior_steps is None:
                prior_steps = scenario["steps"]
            check(scenario["steps"] == prior_steps and scenario["scenario_turn"] == scenario_turn,
                  "Changing routes changed a previous step")
        else:
            check("hypothetical" not in memory, "Planning triggered a preview")
        fields = dict(kind="distribution", goal_turn=len(history) - 1, request_turn=request_turn,
                      scenario_turn=scenario_turn, unit=case.unit, constraints=rules,
                      comparison=text == COMPARE[0], limit=case.limit)
        scores = optima(case, frozenset(closed), capacity)
        offer = verify_offer(answer, memory["goal"], fields, before, case, priority, scores,
                             capacity, closed, baseline)

    if not offer:
        return blocked(client, path, history, PREVIEW)
    states, moves, routes = offer
    if moves:
        answer, memory = ask(PREVIEW)
        final = states[-1]
        amounts(answer, case.unit, final, final.values(), projected=True)
        scenario = memory["hypothetical"]
        rows(scenario["changes"], records, final)
        steps, old = scenario["steps"], prior_steps or []
        check(steps[:len(old)] == old and len(steps) == len(old) + len(moves), "Wrong preview length")
        for i, (step, move) in enumerate(zip(steps[len(old):], moves, strict=True)):
            rows(step["changes"], states[i], states[i + 1])
            check(step.get("capacity") == capacity, "Wrong load limit in preview")
            if not baseline:
                check(step.get("blocked_routes") == (routes or None), "Lost route restrictions")
            check(step["turn"] == len(history) - 1 and step["action"] == "transfer" and
                  step["place"] == move["source"] and step["destination"] == move["destination"] and
                  step["amount"] == move["amount"], "Preview differed from the selected plan")
    answer, memory = ask(RECORDED)
    amounts(answer, case.unit, records, records.values())
    check("hypothetical" not in memory and "goal" not in memory, "Did not return to the records")


def play(client, path, group, script, baseline):
    if group == "controls":
        return old_case(client, path, group, script, False)
    profile = client.profile(client.primary)
    check(not profile["facts"], "Expected an empty profile")
    history = []
    if group in ("invalid", "expired"):
        for text in script[:-1]:
            send(client, path, history, text)
        blocked(client, path, history, script[-1])
        blocked(client, path, history, PREVIEW)
    else:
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
        check(not failures and not requests and passed == totals, "Route checks failed")


if __name__ == "__main__":
    main()
