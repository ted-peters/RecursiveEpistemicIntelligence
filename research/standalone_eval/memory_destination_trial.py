"""Test unexpected delivery destinations on both offline Adaptive APIs.

Run python -m research.standalone_eval.memory_destination_trial. Add
--replay-baseline /path/to/previous/REI for the previous release. Every
accepted edit must reconcile inventory and old prices from the original
offers. The reference search scores the remaining routes independently.
"""
import argparse
from copy import deepcopy
from dataclasses import dataclass, replace
import json
from pathlib import Path
import sys

from . import memory_actual_trial as actual
from . import memory_checkpoint_trial as checkpoint
from .long_term_memory_trial import check
from .memory_actual_trial import BILL, CORRECT, EMPTY, FREE, PART, PRICED, RESTORE, Report, reject
from .memory_capacity_trial import ONE, THREE, TWO, follow
from .memory_checkpoint_trial import NEXT, PAIR, PART_SAVED, REJECT, REVIEW, ROUTE_2, SAVED_ONLY, START, Done, done
from .memory_choices_trial import run
from .memory_clarification_trial import send
from .memory_distribution_trial import Case, DECOYS, FIVE, PREVIEW, RECORDED, SPLIT, UNDO, rows
from .memory_hypothetical_trial import amounts, evidence
from .memory_limits_trial import both, budget, deadline
from .memory_preferences_trial import BY_ITEMS, SCENARIO, TRANSFERS, cap
from .memory_rates_trial import COST, FAST, HANDLING, TRIP
from .memory_reserves_trial import KEEP
from .memory_route_capacities_trial import DIRECT, EARLIER, MIXED, Settings, load, verify_plan
from .memory_route_rates_trial import CLEAR_ALL, CLOCK, FLAT, check_both, joint, link
from .memory_routes_trial import BINS, CHAIN, CLEAR, DELIVER, RB, close, relay, reopen
from .memory_storage_trial import FULL, GREEN, hold


PREVIOUS = "48c4f2d817f74d8796cf16d301c6bb176f8495b0"
RUNTIME = "949d3edd513ad155ed35eca39400199f45f05fff96a1fb4fc71205b7c7bac912"
BASELINE = dict(first=0, history=0, combined=0, rates=0, totals=0, limits=0, routes=0,
                stock=2, sources=0, clarification=0, invalid=8, expired=5, controls=6)


@dataclass(frozen=True)
class Arrival(Report):
    destination: int = 2  # Index in the case's named containers, usually green.


MISTAKE = "I accidentally delivered the bolts to the green box instead of the blue box.", Arrival(1)
FIRST = "I completed the next trip to the green box.", Arrival(1)
SECOND = FIRST[0], Arrival(2)
REDIRECT = "Trip 1 went to the green box.", Arrival(1)
LATEST = "That trip went to green instead of blue.", Arrival(2)
BACK = "Trip 1 went to blue instead of green.", Arrival(1, destination=1)
SMALL = "Trip 1 delivered 1 item to the green box.", Arrival(1, 1)
GOLD = "Trip 1 went to the gold box.", Arrival(1, destination=3)
RED = "Trip 1 went to the red box.", Arrival(1, destination=0)
ALL = ("I completed the next trip with 1 item to the green box. It cost $1.50 and took 3 minutes.",
       Arrival(1, 1, 150, 180))
WRONG = reject("I delivered the bolts to the wrong box.")
WHICH = reject("That trip went to the wrong box.")
HERE = "The green box.", Arrival(1)
REPAIR = "Use the limits for route 1.", joint(4, 8, "route_1")
RG = close(0, 2)
SCRIPTS = {
    "first": (
        follow(DELIVER, MISTAKE), follow(DELIVER, TWO, MISTAKE, done(3)),
        follow(DELIVER, THREE, ("I delivered 2 bolts to green instead of blue.", Arrival(1, 2))),
        follow(DELIVER, ("I delivered them to the green box.", Arrival(1)), NEXT),
        follow(DELIVER, TWO, NEXT, MISTAKE), follow(DELIVER, ONE, FIRST, PAIR),
        follow(DELIVER, TWO, NEXT, SECOND, PAIR), follow(Case(SPLIT, (8, 0, 0)), TWO, FIRST),
    ),
    "history": (
        follow(DELIVER, NEXT, REDIRECT, BACK), follow(DELIVER, TWO, PAIR, REDIRECT, BACK, NEXT),
        follow(DELIVER, TWO, PAIR, LATEST, REDIRECT, NEXT),
        follow(DELIVER, TWO, PAIR, ("I delivered the bolts to green on trip 1.", Arrival(1)), REVIEW),
        follow(DELIVER, TWO, done(3), REDIRECT, NEXT),
        follow(DELIVER, TWO, done(3), ("Trip 2 went to green.", Arrival(2)), NEXT),
        follow(CHAIN, NEXT, REDIRECT, GOLD, reject(BACK[0]), ("Trip 1 went to blue instead of gold.", BACK[1])),
        follow(CHAIN, TWO, PAIR, GOLD, LATEST, PAIR),
    ),
    "combined": (
        follow(DELIVER, TWO, ALL), follow(DELIVER, TWO, NEXT, SMALL, RESTORE, BACK),
        follow(DELIVER, TWO, NEXT, EMPTY, REDIRECT, RESTORE),
        follow(DELIVER, THREE, PART, REDIRECT, BACK),
        follow(DELIVER, TWO, NEXT, (ALL[0], Arrival(2, 1, 150, 180))),
        follow(DELIVER, TWO, ("I completed the next trip with 0 items to green.", Arrival(1, 0)), NEXT),
        follow(DELIVER, TWO, NEXT, ("Trip 1 delivered 1 item to green. It cost $0 and took 0 seconds.",
                                    Arrival(1, 1, 0, 0))),
        follow(DELIVER, THREE, NEXT, ("Trip 1 went to green. It cost $1.25.", Arrival(1, cost=125)), EMPTY),
    ),
    "rates": (
        follow(DELIVER, TWO, COST, link(0, 1, 25), NEXT, TRIP, REDIRECT, BACK),
        follow(DELIVER, TWO, COST, link(0, 2, 125), NEXT, link(0, 2, 350), SMALL, NEXT),
        follow(DELIVER, TWO, COST, link(0, 2, 0), NEXT, CLEAR_ALL, REDIRECT, BACK),
        follow(DELIVER, TWO, FAST, link(0, 1, seconds=15), NEXT, HANDLING, SMALL),
        follow(DELIVER, TWO, CLOCK, link(0, 2, seconds=0), NEXT, link(0, 2, seconds=180), REDIRECT),
        follow(DELIVER, TWO, FLAT, link(2, 0, 400), FIRST, NEXT),
        follow(DELIVER, TWO, check_both(20, 20), link(0, 1, 25, 60), link(0, 2, 190, 50), PAIR, CLEAR_ALL,
               REDIRECT, LATEST),
        follow(DELIVER, TWO, both(40, 30), link(0, 2, 200, 45), FIRST, CLEAR_ALL, CORRECT, BACK),
    ),
    "totals": (
        follow(DELIVER, TWO, COST, FIRST, BILL, BACK), follow(DELIVER, TWO, FAST, FIRST, FREE, SMALL),
        follow(DELIVER, TWO, both(40, 30), ALL, RESTORE, NEXT),
        follow(DELIVER, TWO, COST, link(0, 2, 75), NEXT, BILL, SMALL, BACK),
        follow(DELIVER, TWO, CLOCK, NEXT, REDIRECT, BILL, NEXT),
        follow(DELIVER, TWO, ALL, check_both(15, 20), NEXT),
        follow(DELIVER, TWO, NEXT, REDIRECT, reject(COST[0]), BILL, COST, NEXT),
        follow(DELIVER, TWO, check_both(20, 20), NEXT, FREE, REDIRECT, BACK, PAIR),
    ),
    "limits": (
        follow(DELIVER, *PRICED, MISTAKE), follow(DELIVER, *PRICED, NEXT, REDIRECT, REPAIR, done(3)),
        follow(DELIVER, *PRICED, NEXT, REDIRECT, BACK, PAIR),
        follow(DELIVER, *PRICED, ALL), follow(DELIVER, TWO, budget(15), FIRST),
        follow(DELIVER, TWO, deadline(540), FIRST), follow(cap(DELIVER, 6), TWO, NEXT, REDIRECT, BACK),
        follow(cap(DELIVER, 8), TWO, FIRST, done(3)),
    ),
    "routes": (
        follow(DELIVER, TWO, NEXT, RG, REDIRECT, REVIEW),
        follow(DELIVER, TWO, NEXT, RB, REDIRECT, CLEAR),
        follow(DELIVER, TWO, FIRST, close(2, 1), RB, reopen(2, 1), NEXT),
        follow(DELIVER, DIRECT, ROUTE_2, FIRST, BY_ITEMS),
        follow(DELIVER, DIRECT, NEXT, ("Trip 1 delivered 2 items to blue.", Arrival(1, 2, destination=1))),
        follow(DELIVER, *MIXED, NEXT, REDIRECT, BACK),
        follow(CHAIN, RB, TWO, NEXT, GOLD, close(3, 1)),
        follow(relay(24), ONE, FIRST, TWO),
    ),
    "stock": (
        follow(DELIVER, TWO, RG, NEXT, CLEAR, reject(REDIRECT[0]), REVIEW),
        follow(DELIVER, TWO, load(0, 2, 1), NEXT, load(0, 2, 2), reject(REDIRECT[0]), SMALL),
        follow(DELIVER, TWO, NEXT, load(0, 2, 1), REDIRECT),
        follow(DELIVER, TWO, hold(2, 1), NEXT, GREEN, reject(REDIRECT[0]), SMALL),
        follow(DELIVER, TWO, GREEN, PAIR, REDIRECT, reject(LATEST[0]), REVIEW),
        follow(FULL, TWO, KEEP, NEXT, REDIRECT, NEXT),
        follow(FULL, GREEN, KEEP, RB, PAIR, RED, REVIEW),
        follow(DELIVER, DIRECT, PAIR, reject("Trip 1 delivered 2 items to blue."), REVIEW),
    ),
    "sources": (
        follow(SCENARIO, TWO, NEXT, RED), follow(EARLIER, TWO, NEXT, REDIRECT),
        follow(SAVED_ONLY, TWO, NEXT, RED), follow(PART_SAVED, TWO, PAIR, REDIRECT),
        follow(SAVED_ONLY, TWO, both(30, 20), NEXT, REDIRECT),
        follow(BINS, TWO, NEXT, ("Trip 1 went to bin C.", Arrival(1))),
        follow(BINS, ("I delivered 1 clip to bin C.", Arrival(1, 1))),
        follow(Case(FIVE, (10, 0, 0, 0, 0)), TWO, PAIR, ("Trip 1 went to black.", Arrival(1, destination=4))),
    ),
    "clarification": (
        follow(DELIVER, WRONG, HERE), follow(DELIVER, TWO, NEXT, WHICH, HERE, NEXT),
        follow(DELIVER, THREE, NEXT, WRONG, ("To green.", Arrival(1))),
        follow(DELIVER, TWO, PAIR, WHICH, ("Green.", Arrival(2))),
        follow(DELIVER, TWO, NEXT, reject("That trip went to pink."), REDIRECT),
        follow(DELIVER, TWO, NEXT, reject("That trip went to green instead of red."), MISTAKE),
        follow(DELIVER, TWO, FIRST, reject(MISTAKE[0]), BACK),
        follow(DELIVER, TWO, NEXT, reject("Trip 1 went to red."), REVIEW, REDIRECT),
    ),
    "invalid": tuple(follow(DELIVER, TWO, NEXT, reject(text), REVIEW, NEXT) for text in (
        "Trip 1 went to green and blue.", "Trip 1 went to green and save it.",
        "Trip 1 delivered 2 nuts to green.", "Trip 1 delivered 1.5 items to green.",
        "Trip 1 went to green. It cost $1.001.", "Trip 1 went to the green box?",
        "Trip 0 went to the green box.", "Trip 2 went to the green box.",
    )),
    "expired": (
        (REDIRECT[0],), (*START, REDIRECT[0]), (*START, NEXT[0], PREVIEW, REDIRECT[0]),
        (*START, NEXT[0], RECORDED, REDIRECT[0]), (*START, NEXT[0], "Start over.", REDIRECT[0]),
        (*START, NEXT[0], "Correction: the red box has 9 bolts.", MISTAKE[0]),
    ),
    "controls": (
        follow(DELIVER, TWO, PART, NEXT), follow(DELIVER, *PRICED, NEXT, RB),
        follow(DELIVER, TWO, PAIR, CORRECT), follow(FULL, GREEN, KEEP, RB, PAIR),
        follow(SCENARIO, NEXT), follow(SAVED_ONLY, TWO, NEXT),
    ),
}


def amend(steps, history, names, change, turn):
    """Change only the designated leg. Its tariff is the one offered at completion."""
    actual.amend(steps, change, turn)
    if not isinstance(change, Arrival):
        return
    index = change.trip - 1
    step = steps[index]
    charges = step["completed"]
    report = charges["actual"]
    report.setdefault("planned_destination", step["destination"])
    step["destination"] = report["destination"] = names[change.destination]
    move = dict(source=step["place"], destination=step["destination"], amount=step["amount"])
    charges.update(checkpoint.snapshot(history[index], names, move))


def audit_history(steps, settings, names):
    """Check each endpoint against the restrictions in force on that trip."""
    for i, (step, frozen) in enumerate(zip(steps, settings, strict=True), 1):
        edge = names.index(step["place"]), names.index(step["destination"])
        check(edge[0] != edge[1] and edge not in frozen.closed, f"Illegal trip {i}")
        for ceiling in (frozen.capacity, frozen.loads.get(edge)):
            check(ceiling is None or step["amount"] <= ceiling, f"Overloaded trip {i}")
        for key in ("before", "after"):
            frozen.check_stock({r["place"]: r[key] for r in step["changes"]}, names, i)


def receipt(answer, number, step, unit):
    expected = step["completed"]["actual"].get("planned_destination")
    if expected and expected != step["destination"]:
        suffix = f" (planned for the {expected})"
        check(f"to the {step['destination']}{suffix}" in answer, "Receipt lost the original destination")
        answer = answer.replace(suffix, "", 1)
    actual.receipt(answer, number, step, unit)


def play(client, path, group, script, baseline):
    if group == "expired":
        return checkpoint.play(client, path, group, script, baseline)
    case, actions = script
    profile = client.profile(client.primary)
    check(not profile["facts"], "Expected an empty profile")
    for label, value in case.saved:
        profile = client.profile(client.primary, "save", version=profile["version"], label=label, value=value)
    history = []
    for text in case.messages():
        send(client, path, history, text)
    records = case.inventory()
    names = tuple(records)
    initial = dict(zip(names, case.projected, strict=True)) if case.projected else records
    turns = case.turns or (1,) * len(names)
    facts = tuple((f"{case.unit} in the {k}", str(v), t) for (k, v), t in zip(records.items(), turns, strict=True))
    rules = [dict(place=names[i], relation=op, value=v) for i, op, v in case.rules]
    request_turn = len(history) + 1
    origin, completed, frozen = [], [], []
    settings = Settings()
    offer = None

    def ask(text):
        answer, audit = send(client, path, history, text)
        evidence(audit, facts)
        check(not any(v in answer + json.dumps(audit) for _, v in DECOYS), "Leaked saved data")
        return answer, audit

    for text, change in actions:
        turn = len(history) + 1
        if change is REJECT:
            checkpoint.refused(client, path, history, text)
            if text in (WRONG[0], WHICH[0]):
                check("?" in history[-1]["content"], "No question about the missing destination")
            continue
        if isinstance(change, (Report, Done)):
            count = change.count if isinstance(change, Done) else int(change.trip > len(completed))
            if count:
                check(offer is not None, f"No selected itinerary before {text}")
                completed.extend(checkpoint.steps(offer, count, turn, settings, True))
                frozen.extend([deepcopy(settings)] * count)
            if isinstance(change, Report):
                amend(completed, frozen, names, change, turn)
            if settings.limits.objective.startswith("route_"):
                settings.limits = replace(settings.limits, objective=TRANSFERS)
        else:
            settings.apply(change)
        before, totals = actual.rebuild(initial, completed, case.limit)
        audit_history(completed, frozen, names)
        answer, audit = ask(text)
        if isinstance(change, Report):
            receipt(answer, change.trip, completed[change.trip - 1], case.unit)
        if case.projected and turn == request_turn:
            origin = audit["hypothetical"]["steps"]
            check(origin and all("completed" not in s for s in origin), "Earlier preview counted as progress")
        steps = origin + completed
        scenario_turn = steps[-1]["turn"] if steps else None
        if steps:
            scenario = audit["hypothetical"]
            rows(scenario["changes"], records, before)
            check(scenario["scenario_turn"] == scenario_turn and scenario["steps"] == steps,
                  f"Wrong route, load, original terms, stock or trip charges after {text}")
        else:
            check("hypothetical" not in audit and "checkpoint" not in audit["goal"], "Unexpected progress")
        limit = None if case.limit is None else case.limit - totals["amount"]
        fields = dict(kind="distribution", goal_turn=turn, request_turn=request_turn, scenario_turn=scenario_turn,
                      unit=case.unit, constraints=rules, comparison=False, limit=limit)
        if completed:
            offer = actual.remaining(answer, audit["goal"], fields, before, case, settings, totals)
        else:
            offer = verify_plan(answer, audit["goal"], fields, before, case, settings)

    if offer and offer[1]:
        states, moves = offer
        pending = checkpoint.steps(offer, len(moves), len(history) + 1, settings, False)
        answer, audit = ask(PREVIEW)
        amounts(answer, case.unit, states[-1], states[-1].values(), projected=True)
        check(audit["hypothetical"]["steps"] == steps + pending, "Preview replaced the reported destination")
        answer, audit = ask(UNDO)
        amounts(answer, case.unit, states[-2], states[-2].values(), projected=True)
        check(audit["hypothetical"]["steps"] == steps + pending[:-1], "Undo changed reported trips")
    answer, audit = ask(RECORDED)
    amounts(answer, case.unit, records, records.values())
    check("hypothetical" not in audit and "goal" not in audit, "Recorded counts included the delivery")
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
        check(not failures and not requests and passed == totals, "Destination checks failed")


if __name__ == "__main__":
    main()
