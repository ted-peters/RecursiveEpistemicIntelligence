"""Verify per-trip planning on both offline Adaptive APIs.

Run python -m research.standalone_eval.memory_capacity_trial. Add
--replay-baseline /path/to/previous/REI to score the previous source on
the same scripts. Only the new release needs the capacity audit field.
The reference search enumerates final inventories and individual loads.
"""
import argparse
from dataclasses import replace
from functools import cache
import json
from pathlib import Path
import re
import sys

from .long_term_memory_trial import check
from .memory_choices_trial import run
from .memory_clarification_trial import send
from .memory_distribution_trial import (Case, DECOYS, FIVE, FOUR, PREVIEW, RECORDED, SPLIT,
                                        read_moves, rows, splits)
from .memory_hypothetical_trial import amounts, evidence
from .memory_limits_trial import (CARGO, CHEAP, EITHER, Limits, NEITHER, QUICK, TRIPS,
                                  blocked, both, budget, deadline)
from .memory_preferences_trial import (BY_ITEMS, BY_TRANSFERS, CLIPS, COMPARE, FIFTH, ITEMS, NAMED,
                                       QUESTION, SAVED, SCENARIO, SETUP, TRADE, TRANSFERS, WIDER,
                                       cap, explanation, feasible)
from .memory_rates_trial import COST, FAST, ITEM, LIMIT, TRIP, TRIPLE, Rates, estimate


PREVIOUS = "1f2c3db8793c4b2bb0ac05c3051ac4184d315696"
RUNTIME = "69f17801cc161d507be004a22ed1be1dd4b8991cf4e703ca57aece32e907cd90"
BASELINE = dict(inline=0, routing=0, changes=0, inventory=0, estimates=0, limits=0,
                scenarios=0, saved=0, invalid=2, expired=0, controls=7)


def set_to(n):
    return f"Set capacity to {n} item{'s' if n != 1 else ''} per trip.", n


def inline(case, n, *, named=False):
    suffix = (f"if I can carry at most {n} {case.unit} per trip" if named else
              f"with a capacity of {n} items per trip")
    return case, ((f"{case.question[:-1]} {suffix}?", n),)


def follow(case, *actions):
    return case, ((case.question, TRANSFERS), *actions)


ONE, TWO, THREE = map(set_to, (1, 2, 3))
CARRY = ("I can carry at most 2 bolts per trip.", 2)
CHANGE = ("What if I can carry 3 items per trip?", 3)
REMOVE = ("Remove the trip limit.", "remove")
CHEAPEST = (CHEAP, Limits(1200, 480, objective="cost"))
QUICKEST = (QUICK, Limits(1200, 480, objective="time"))
# Dividing the previous plan's shipments into loads takes five trips for
# the first inventory and four for the second. Changing the pairings saves one.
REROUTE = Case(FOUR, (0, 1, 5, 10))
REPAIR = Case(FOUR, (0, 1, 9, 6))
FULL = Case(SPLIT, (36, 0, 0))
TOO_MANY = Case(SPLIT, (39, 0, 0))
EARLIER_LIMIT = replace(SCENARIO, setup=(*SCENARIO.setup[:-1], ONE[0], PREVIEW))
SCRIPTS = {
    "inline": (
        inline(Case(SPLIT), 2), inline(REROUTE, 2, named=True), inline(TRADE, 2),
        inline(CLIPS, 3, named=True), inline(FIFTH, 2), inline(WIDER, 3, named=True),
        inline(Case(FIVE, (0, 1, 6, 1, 0)), 2),
    ),
    "routing": (
        follow(REROUTE, TWO), follow(REPAIR, CHANGE), follow(Case(SPLIT, (12, 0, 0)), THREE),
        follow(Case(SPLIT, (4, 9, 4)), ONE), follow(Case(SPLIT, (6, 6, 6)), TWO),
        follow(Case(FIVE, (0, 0, 10, 0, 0)), ONE), follow(FIFTH, TWO),
        follow(TRIPLE, THREE), follow(FULL, ONE),
    ),
    "changes": (
        follow(TRADE, CARRY, CHANGE, COMPARE), follow(TRADE, THREE, TWO, ONE, REMOVE),
        follow(WIDER, BY_ITEMS, TWO, set_to(4)), follow(FIFTH, TWO, THREE, BY_ITEMS),
        follow(TRADE, TWO, CHANGE, BY_ITEMS, BY_TRANSFERS),
        follow(TRADE, ONE, (QUESTION, TRANSFERS)), follow(CLIPS, TWO, CHANGE, REMOVE),
    ),
    "inventory": (
        follow(LIMIT, THREE, TWO, REMOVE), follow(cap(WIDER, 5), TWO, set_to(4)),
        follow(cap(TRIPLE, 7), set_to(5), ONE), follow(cap(FIFTH, 7), THREE, COMPARE),
    ),
    "estimates": (
        follow(TRADE, COST, TWO, ONE, CHANGE), follow(TRADE, FAST, TWO, REMOVE),
        follow(FIFTH, TWO, FAST, CHANGE, ITEM), follow(WIDER, set_to(4), COST, TRIP, TWO),
        follow(TRIPLE, FAST, THREE, set_to(5)), follow(LIMIT, CARRY, COST, TRIP),
        follow(REROUTE, COST, TWO, COMPARE),
    ),
    "limits": (
        follow(TRADE, EITHER, ONE, TWO, CHANGE), follow(TRADE, NEITHER, CARRY),
        follow(TRADE, TWO, NEITHER, (TRIPS, Limits(1100, 480))),
        follow(TRADE, ONE, EITHER, (TRIPS, Limits(1200, 600))),
        follow(TRADE, TWO, both(12, 7), CHANGE), follow(TRADE, EITHER, CHEAPEST, TWO, CHANGE, QUICKEST),
        follow(FIFTH, THREE, both(19, 11), TWO), follow(TRIPLE, deadline(510), THREE, REMOVE),
        follow(WIDER, budget(13), TWO, ONE), follow(LIMIT, both(12, 7), TWO, REMOVE),
    ),
    "scenarios": (
        follow(SCENARIO, CARRY, ONE), follow(EARLIER_LIMIT, FAST, TWO, CHANGE),
        follow(SCENARIO, NEITHER, TWO, (TRIPS, Limits(1100, 480))),
    ),
    "saved": (
        follow(replace(NAMED, setup=(), saved=(*DECOYS, *SAVED), turns=(None,) * 4), TWO, COST),
        follow(replace(NAMED, setup=("The red box has 0 bolts.",), saved=(*DECOYS, *SAVED[1:]),
                       turns=(1, None, None, None)), EITHER, ONE, CHANGE),
    ),
    "invalid": (
        (SETUP, QUESTION, "Set capacity to 0 items per trip."),
        (SETUP, QUESTION, "Set capacity to -1 items per trip."),
        (SETUP, QUESTION, "Set capacity to 1.5 items per trip."),
        (SETUP, QUESTION, "I can carry at most 2 clips per trip."),
        (SETUP, QUESTION, TWO[0], "Set capacity to 0 items per trip."),
        (SETUP, QUESTION, EITHER[0], "Set capacity to 2 clips per trip."),
        (SETUP, QUESTION[:-1] + " with a capacity of 0 items per trip?"),
        (SETUP, QUESTION[:-1] + " if I can carry at most 2 nuts per trip?"),
        (*TOO_MANY.messages(), SPLIT, ONE[0]),
    ),
    "expired": (
        (SETUP, QUESTION, PREVIEW, TWO[0]), (SETUP, QUESTION, RECORDED, TWO[0]),
        (SETUP, QUESTION, "Correction: the red box has 3 bolts.", TWO[0]),
        (SETUP, QUESTION, "Start over.", TWO[0]),
        (SETUP, QUESTION, TWO[0], PREVIEW, REMOVE[0]),
        (SETUP, QUESTION, TWO[0], RECORDED, CHANGE[0]),
        (SETUP, QUESTION, TWO[0], "Start over.", REMOVE[0]),
    ),
    "controls": (
        follow(TRADE, NEITHER), follow(TRADE, NEITHER, (CARGO, Limits(1100, 480, objective=ITEMS))),
        follow(TRADE, EITHER, QUICKEST),
        follow(LIMIT, FAST), follow(SCENARIO, COST, TRIP), follow(FIFTH, BY_ITEMS, COMPARE),
        follow(Case(SPLIT), budget(9)),
    ),
}


@cache
def trips(delta, capacity):
    """Settle one recipient by trying every possible source and load size."""
    if not any(delta):
        return 0
    dest = next(i for i, v in enumerate(delta) if v > 0)
    best = sum(v for v in delta if v > 0)  # One item at a time always works.
    for source, value in enumerate(delta):
        for load in range(1, min(-value, delta[dest], capacity) + 1):
            rest = list(delta)
            rest[source] += load
            rest[dest] -= load
            best = min(best, 1 + trips(tuple(rest), capacity))
    return best


def feasible_scores(case, before, capacity):
    """Find the minimum trips for each feasible ending, including non-winners."""
    possible = set()
    total = sum(before.values())
    for after in splits(total, len(before)):
        if not feasible(after, case.rules):
            continue
        delta = tuple(b - a for a, b in zip(before.values(), after, strict=True))
        amount = sum(x for x in delta if x > 0)
        if case.limit is None or amount <= case.limit:
            possible.add((trips(delta, capacity or total), amount))
    return possible


def itinerary(answer, unit, before, capacity):
    """Expand numbered ranges in the visible plan before consulting its audit."""
    if capacity is None:
        return read_moves(answer, unit, before)
    lines = []
    for line in answer.splitlines():
        if not re.match(r"^\d+(?:–\d+)?\. ", line):
            continue
        match = re.fullmatch(r"(\d+)(?:–(\d+))?\. (Move .+?)( on each trip)?\.", line)
        check(match and bool(match[2]) == bool(match[4]), f"Invalid trip description: {line}")
        start = int(match[1])
        end = int(match[2] or match[1])
        check(start == len(lines) + 1 and start + bool(match[2]) <= end <= 24,
              f"Invalid trip numbering: {line}")
        lines.extend([match[3] + "."] * (end - start + 1))
    states, transfers = read_moves("\n".join(lines), unit, before)
    check(len(transfers) == len(lines), f"Unreadable trip: {answer}")
    return states, transfers


def evaluate(client, path, history, case, requests, baseline):
    records = case.inventory()
    before = dict(zip(records, case.projected, strict=True)) if case.projected else records
    turns = case.turns or (1,) * len(records)
    facts = tuple((f"{case.unit} in the {k}", str(v), t) for (k, v), t in zip(records.items(), turns, strict=True))
    rules = [dict(place=tuple(records)[i], relation=op, value=v) for i, op, v in case.rules]
    scenario_turn = len(history) - 1 if case.projected else None
    prior_steps = None
    priority, capacity = TRANSFERS, None

    def ask(text):
        answer, memory = send(client, path, history, text)
        evidence(memory, facts)
        check(not any(v in answer + json.dumps(memory) for _, v in DECOYS), "Unrelated saved fact exposed")
        return answer, memory

    for index, (text, change) in enumerate(requests):
        if not index or text == case.question:
            request_turn = len(history) + 1
            priority, capacity = TRANSFERS, None
        if isinstance(change, int):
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
                if case == EARLIER_LIMIT and not baseline:
                    check(all(s.get("capacity") == 1 for s in prior_steps), "Lost earlier trip limit")
            check(scenario["steps"] == prior_steps and scenario["scenario_turn"] == scenario_turn,
                  "Changed earlier scenario steps")
        else:
            check("hypothetical" not in memory, "Planning started a preview")

        possible = feasible_scores(case, before, capacity)
        scores = {TRANSFERS: min(possible), ITEMS: min(possible, key=lambda row: row[::-1])}
        options = [dict(preference=p, steps=n, amount=m) for p, (n, m) in scores.items()]
        goal = memory["goal"]
        fields = dict(kind="distribution", options=options, limit=case.limit, constraints=rules,
                      unit=case.unit, goal_turn=len(history) - 1, request_turn=request_turn,
                      scenario_turn=scenario_turn, comparison=text == COMPARE[0])
        if capacity:
            noun = case.unit[:-1] if capacity == 1 else case.unit
            check(f"{capacity} {noun} per trip" in answer, f"Missing trip limit: {answer}")
            if not baseline:
                fields["capacity"] = capacity
                check(type(goal.get("capacity")) is int, "Invalid capacity type")
        else:
            check("capacity" not in goal and "per trip" not in answer, "Stale trip limit")

        if isinstance(priority, Limits):
            selected, fields["limits"] = priority.evaluate(possible, tuple(scores.values()), answer)
        elif isinstance(priority, Rates):
            fields["estimate"] = estimate(priority, scores, possible, answer)
            selected = ITEMS if fields["estimate"]["best"] == ITEMS else TRANSFERS
        else:
            selected = priority
            explanation(answer, scores, selected, case.unit)
        check(all(k in goal and goal[k] == v for k, v in fields.items()), f"Wrong audit for {text}: {goal}")
        check(all((k in fields) == (k in goal) for k in ("limits", "estimate")), "Stale rates or limits")

        states, transfers = itinerary(answer, case.unit, before, capacity)
        if selected is None:
            check(goal["status"] == "conflict" and not transfers and
                  not any(k in goal for k in ("preference", "amount", "transfers", "changes")) and
                  goal["inputs"] == [dict(place=k, value=v) for k, v in before.items()],
                  f"Conflict exposed a plan: {goal}")
            continue
        final = states[-1]
        amount = sum(move["amount"] for move in transfers)
        check(not capacity or all(m["amount"] <= capacity for m in transfers), f"Overloaded trip: {answer}")
        check({m["source"] for m in transfers}.isdisjoint(m["destination"] for m in transfers),
              f"Unnecessary relay: {answer}")
        check((len(transfers), amount) == scores[selected], f"Wrong route: {answer}")
        check(feasible(tuple(final.values()), case.rules), f"Violated requirement: {answer}")
        check(goal["preference"] == selected and goal["transfers"] == transfers and goal["amount"] == amount,
              "Visible plan and audit disagree")
        rows(goal["changes"], before, final)
        amounts(answer, case.unit, final, final.values(), projected=True)

    if selected is None:
        return blocked(client, path, history, PREVIEW)
    if transfers:
        answer, memory = ask(PREVIEW)
        amounts(answer, case.unit, final, final.values(), projected=True)
        scenario = memory["hypothetical"]
        rows(scenario["changes"], records, final)
        steps, old = scenario["steps"], prior_steps or []
        check(steps[:len(old)] == old and len(steps) == len(old) + len(transfers), "Wrong preview length")
        for i, (step, move) in enumerate(zip(steps[len(old):], transfers, strict=True)):
            rows(step["changes"], states[i], states[i + 1])
            if not baseline:
                check(step.get("capacity") == capacity, "Wrong trip limit in preview")
            check(step["turn"] == len(history) - 1 and step["action"] == "transfer" and
                  step["place"] == move["source"] and step["destination"] == move["destination"] and
                  step["amount"] == move["amount"], "Preview differed from the selected plan")
    answer, memory = ask(RECORDED)
    amounts(answer, case.unit, records, records.values())
    check("hypothetical" not in memory and "goal" not in memory, "Did not return to the records")


def play(client, path, group, script, baseline):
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
        check(not failures and not requests and passed == totals, "Capacity checks failed")


if __name__ == "__main__":
    main()
