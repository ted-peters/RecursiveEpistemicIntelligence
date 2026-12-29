"""Check reported loads, expenses and durations through both offline Adaptive APIs.

Run python -m research.standalone_eval.memory_actual_trial. Use
--replay-baseline /path/to/previous/REI to score the previous package.
The reference ledger uses the offer visible at each report. Each correction
replays inventory from the original evidence and revisits the independent
whole-item route search, without importing the production planner.
"""
import argparse
from dataclasses import dataclass, replace
import json
from pathlib import Path
import sys

from . import memory_checkpoint_trial as prior
from .long_term_memory_trial import check
from .memory_capacity_trial import ONE, REMOVE, THREE, TWO, follow
from .memory_checkpoint_trial import (NEXT, PAIR, PART_SAVED, REJECT, REVIEW, ROUTE_2,
                                      SAVED_ONLY, START, Done, done)
from .memory_choices_trial import run
from .memory_clarification_trial import send
from .memory_distribution_trial import Case, DECOYS, FIVE, PREVIEW, RECORDED, SPLIT, UNDO, rows
from .memory_hypothetical_trial import amounts, evidence
from .memory_limits_trial import both, budget, deadline
from .memory_preferences_trial import BY_ITEMS, SCENARIO, TRANSFERS, cap
from .memory_rates_trial import CENT, COST, FAST, HANDLING, TRIP
from .memory_reserves_trial import KEEP
from .memory_route_capacities_trial import DIRECT, EARLIER, MIXED, Settings, load, select, verify_plan
from .memory_route_rates_trial import CLEAR_ALL, CLOCK, FLAT, check_both, joint, link, replay
from .memory_routes_trial import BINS, CHAIN, CLEAR, DELIVER, RB, NoRoute, close, relay
from .memory_storage_trial import FULL, GREEN


PREVIOUS = "0930bb975ce8cd78bdadf7e1df81c99f61dc6953"
RUNTIME = "a7e529177b9a3711d7ed97dd38e14ea294274a0bf291aa8957352c7168e1eb12"
BASELINE = dict(loads=0, history=0, charges=0, unknown=0, limits=0, finished=0, routes=0,
                stock=0, sources=0, invalid=1, expired=0, controls=6)


@dataclass(frozen=True)
class Report:
    trip: int
    amount: int | None = None
    cost: int | None = None
    time: int | None = None


def reject(text):
    return text, REJECT


CASH_AFTER = "Trip 1 cost $3.", Report(1, cost=300)
LATE_LAST = "That trip took 4 minutes.", Report(3, time=240)
SHORT = "I delivered one bolt instead of two.", Report(1, 1)
LIGHT = "I actually delivered 1 bolt.", Report(1, 1)
CORRECT = "Correct trip 1 to 1 item.", Report(1, 1)
RESTORE = "Correct trip 1 to 2 items.", Report(1, 2)
ZERO = "I completed the next trip with 0 items.", Report(1, 0)
EMPTY = "Trip 1 delivered 0 bolts.", Report(1, 0)
SECOND = "I completed trip 2 with 1 bolt.", Report(2, 1)
BILL = "Trip 1 cost $2 and took 4 minutes.", Report(1, cost=200, time=240)
FREE = "Trip 1 cost $0 and took 0 seconds.", Report(1, cost=0, time=0)
CENTS = "Trip 2 cost 99 cents.", Report(2, cost=99)
LATE = "That trip took 4 minutes.", Report(1, time=240)
EARLY = "That trip took 1.5 minutes.", Report(1, time=90)
CASH = "I completed the next trip. It cost $3.", Report(1, cost=300)
PART = "I completed the next trip with 1 item. It cost $1.50 and took 3 minutes.", Report(1, 1, 150, 180)
ALL_FIELDS = "I delivered 1 bolt. It cost $2 and took 4 minutes.", Report(1, 1, 200, 240)
LAST = "I delivered one bolt instead of two.", Report(2, 1)
PRICED = TWO, check_both(3, 6)
TIGHT = GREEN, KEEP, RB
ADJUST = "Use the limits for route 1.", joint(4, 8, "route_1")
SCRIPTS = {
    "loads": (
        follow(DELIVER, LIGHT), follow(DELIVER, TWO, SHORT), follow(DELIVER, TWO, NEXT, SHORT),
        follow(DELIVER, THREE, ZERO, NEXT), follow(DELIVER, TWO, NEXT, SECOND, NEXT),
        follow(DELIVER, TWO, NEXT, ("I completed the next trip with 2 items.", Report(2, 2))),
        follow(BINS, ("I delivered 1 clip.", Report(1, 1))), follow(Case(SPLIT, (8, 0, 0)), LIGHT),
    ),
    "history": (
        follow(DELIVER, TWO, PAIR, CORRECT, NEXT), follow(DELIVER, TWO, PAIR, LAST),
        follow(DELIVER, TWO, PAIR, ("I delivered 1 bolt on trip 1.", Report(1, 1)), LAST),
        follow(DELIVER, TWO, NEXT, EMPTY, CORRECT, RESTORE),
        follow(DELIVER, TWO, LIGHT, NEXT, RESTORE, NEXT),
        follow(DELIVER, TWO, PAIR, EMPTY, ("Correct trip 2 to 1 item.", Report(2, 1))),
        follow(DELIVER, THREE, PAIR, CORRECT, REVIEW),
        follow(DELIVER, TWO, done(3), CORRECT, ("I completed the next trip with 1 item.", Report(4, 1))),
    ),
    "charges": (
        follow(DELIVER, TWO, COST, NEXT, TRIP, CORRECT, NEXT),
        follow(DELIVER, TWO, FAST, NEXT, HANDLING, CORRECT, NEXT),
        follow(DELIVER, TWO, CENT, NEXT, reject("Trip 1 cost more than expected."),
               ("$4.", Report(1, cost=400)), SHORT),
        follow(DELIVER, TWO, COST, link(0, 1, 25), NEXT, link(0, 1, 90), SHORT, NEXT),
        follow(DELIVER, TWO, FAST, link(0, 1, seconds=0), NEXT, CLEAR_ALL, SHORT, NEXT),
        follow(DELIVER, TWO, check_both(10, 20), PART, RESTORE, EARLY, NEXT, CENTS),
        follow(DELIVER, TWO, both(30, 30), ZERO, NEXT, BILL, CORRECT, CENTS),
        follow(DELIVER, TWO, both(30, 30), PAIR, BILL, CENTS, ("That trip took 4 minutes.", Report(2, time=240))),
    ),
    "unknown": (
        follow(DELIVER, TWO, PART), follow(DELIVER, TWO, NEXT, BILL, check_both(10, 20), NEXT),
        follow(DELIVER, TWO, CASH, COST, NEXT), follow(DELIVER, TWO, NEXT, EARLY, FAST, NEXT),
        follow(DELIVER, TWO, PART, NEXT, reject(COST[0]), CENTS, COST),
        follow(DELIVER, TWO, PAIR, BILL, reject(FAST[0]), ("Trip 2 took 4 minutes.", Report(2, time=240)), FAST),
        follow(DELIVER, TWO, CLOCK, NEXT, FREE, COST, NEXT),
        follow(DELIVER, TWO, FLAT, ALL_FIELDS, NEXT, CENTS),
    ),
    "limits": (
        follow(DELIVER, *PRICED, PART), follow(DELIVER, *PRICED, ALL_FIELDS),
        follow(DELIVER, *PRICED, NEXT, BILL, ADJUST, PAIR),
        follow(DELIVER, *PRICED, NEXT, reject("That trip took longer than expected."), ("4 minutes.", LATE[1]),
               EARLY, NEXT),
        follow(DELIVER, *PRICED, NEXT, SHORT, FREE, REVIEW),
        follow(DELIVER, TWO, budget(15), NEXT, SHORT, CASH_AFTER),
        follow(DELIVER, TWO, deadline(540), NEXT, LATE, CORRECT),
        follow(DELIVER, TWO, both(15, 9), NEXT, SHORT, FREE, NEXT),
    ),
    "finished": (
        follow(DELIVER, check_both(1, 2), NEXT, BILL), follow(DELIVER, check_both(1, 2), CASH, FREE),
        follow(DELIVER, *PRICED, done(3), CENTS, LATE_LAST),
        follow(DELIVER, *PRICED, done(3), BILL, CORRECT),
        follow(DELIVER, *PRICED, done(3), BILL, FREE),
        follow(DELIVER, *PRICED, done(3), CORRECT, RESTORE),
        follow(DELIVER, NEXT, BILL), follow(DELIVER, TWO, done(3), BILL, CENTS, LATE_LAST),
    ),
    "routes": (
        follow(DELIVER, TWO, NEXT, RB, SHORT), follow(DELIVER, RB, NEXT, CORRECT, CLEAR),
        follow(DELIVER, DIRECT, ROUTE_2, LIGHT), follow(DELIVER, DIRECT, NEXT, CORRECT),
        follow(DELIVER, DIRECT, BY_ITEMS, NEXT, SHORT, load(0, 1, 3)),
        follow(DELIVER, *MIXED, NEXT, BILL, CORRECT),
        follow(DELIVER, TWO, NEXT, RB, close(2, 1), SHORT, CLEAR),
        follow(CHAIN, TWO, NEXT, RB, SHORT, close(0, 2)),
    ),
    "stock": (
        follow(cap(DELIVER, 6), TWO, NEXT, SHORT, RB),
        follow(cap(DELIVER, 10), TWO, NEXT, RB, SHORT, RESTORE),
        follow(cap(DELIVER, 12), TWO, RB, LIGHT, NEXT),
        follow(relay(24), ONE, ZERO, TWO), follow(relay(24), ONE, done(24), EMPTY),
        follow(FULL, *TIGHT, NEXT, EMPTY, NEXT), follow(FULL, *TIGHT, PAIR, reject(EMPTY[0]), REVIEW),
        follow(FULL, *TIGHT, NEXT, reject(RESTORE[0]), REVIEW),
    ),
    "sources": (
        follow(SCENARIO, TWO, NEXT, SHORT), follow(EARLIER, TWO, PART, NEXT),
        follow(SAVED_ONLY, TWO, NEXT, SHORT), follow(PART_SAVED, TWO, NEXT, BILL),
        follow(SAVED_ONLY, TWO, both(30, 20), PART), follow(PART_SAVED, TWO, PAIR, CORRECT),
        follow(Case(FIVE, (10, 0, 0, 0, 0)), TWO, PAIR, CORRECT),
        follow(BINS, TWO, NEXT, reject("I delivered 1 bolt."), CORRECT),
    ),
    "invalid": (
        *(follow(DELIVER, TWO, NEXT, reject(text), REVIEW, NEXT) for text in (
            "I delivered 1 nut.", "I delivered one bolt instead of three.", "I delivered 1 bolt and save it.",
            "Trip 1 cost $1.001.", "Trip 1 took 0.1 seconds.", "Trip 1 took 3 minutes and 5 minutes.",
            "That trip took longer than expected.", "Correct trip 0 to 1 item.", "Correct trip 2 to 1 item.",
            "I completed trip 3 with 1 bolt.", "Trip 1 delivered -1 bolts.", "Trip 1 delivered 1.5 bolts.",
        )),
        follow(DELIVER, TWO, NEXT, REMOVE, reject("Correct trip 1 to 3 items."), REVIEW),
        follow(DELIVER, RB, PAIR, reject(CORRECT[0]), REVIEW),
        follow(DELIVER, DIRECT, ROUTE_2, NEXT, reject("Correct trip 1 to 3 items."), REVIEW),
        follow(DELIVER, NEXT, reject("Correct trip 1 to 7 items."), REVIEW),
    ),
    "expired": (
        (CORRECT[0],), (*START, CORRECT[0]), (*START, TWO[0], NEXT[0], RECORDED, CORRECT[0]),
        (*START, TWO[0], NEXT[0], PREVIEW, CORRECT[0]),
        (*START, TWO[0], NEXT[0], "Start over.", BILL[0]),
        (*START, TWO[0], NEXT[0], "Correction: the red box has 9 bolts.", CORRECT[0]),
    ),
    "controls": (
        follow(DELIVER, TWO, PAIR), follow(DELIVER, *PRICED, NEXT, RB),
        follow(DELIVER, *MIXED, NEXT), follow(FULL, *TIGHT, NEXT), follow(SCENARIO, NEXT),
        follow(SAVED_ONLY, TWO, NEXT),
    ),
}


def amend(steps, change, turn):
    """Overlay supplied measurements, retaining the original quote and prior edits."""
    step = steps[change.trip - 1]
    bill = step["completed"]
    actual = bill.setdefault("actual", dict(planned=step["amount"], amount=None, cost=None, time=None))
    actual["turn"] = turn
    for key in ("amount", "cost", "time"):
        if getattr(change, key) is not None:
            actual[key] = getattr(change, key)
    if change.amount is not None:
        step["amount"] = change.amount
        for key in ("cost", "time"):
            if rate := bill[key]:
                rate["total"] = rate["per_transfer"] + change.amount * rate["per_item"]


def effective(step, key):
    bill = step["completed"]
    value = bill.get("actual", {}).get(key)
    if value is None and bill[key]:
        return bill[key]["total"]
    return value


def rebuild(initial, steps, limit):
    """Replay all subsequent transfers, including other trips in a single batch."""
    stock = initial.copy()
    for step in steps:
        before = stock.copy()
        stock[step["place"]] -= step["amount"]
        stock[step["destination"]] += step["amount"]
        check(min(stock.values()) >= 0 and sum(stock.values()) == sum(initial.values()), "Impossible reference stock")
        step["changes"] = [dict(place=k, before=before[k], after=v) for k, v in stock.items()]
    totals = dict(trips=len(steps), limit=limit, amount=sum(s["amount"] for s in steps))
    for key in ("cost", "time"):
        values = [effective(s, key) for s in steps]
        totals[key] = None if None in values else sum(values)
    return stock, totals


def receipt(answer, trip, step, unit):
    observed = step["completed"]["actual"]
    n = step["amount"]
    label = f"Trip {trip} — {n} {unit[:-1] if n == 1 else unit}"
    if observed["planned"] != n:
        label += f" (planned {observed['planned']})"
    label += f" from the {step['place']} to the {step['destination']}"
    for key, rate in (("cost", COST[1]), ("time", FAST[1])):
        value = effective(step, key)
        if value is not None:
            source = "reported" if observed[key] is not None else "estimated"
            label += f", {source} {key} {rate.visible(value)}"
    check(label + "." in answer, f"Expected a receipt showing the origin of each figure: {label}")


def finish(answer, goal, totals, limits, before):
    """An incurred overrun stays visible. It cannot be repaired retroactively."""
    check("Delivery complete. No trips remain." in answer and "I recommend" not in answer and
          "For route " not in answer and "would have" not in answer, f"Misleading final receipt: {answer}")
    fits = True
    expected = dict(objective=limits.objective, adjustments=[])
    for key, cap in (("cost", limits.budget), ("time", limits.deadline)):
        rate = getattr(limits, key)
        if cap is not None and totals[key] > cap:
            fits = False
        expected[key] = (dict(limit=cap, per_transfer=rate.transfer, per_item=rate.item,
                              totals=[totals[key]]) if rate else None)
    expected["fits"] = [fits]
    empty = dict(preference="route_1", steps=0, amount=0, transfers=[])
    check(goal["limits"] == expected and goal["status"] == "already" and goal["preference"] == "route_1"
          and goal["amount"] == 0 and goal["transfers"] == goal["leg_totals"] == [] and goal["options"] == [empty],
          f"Incorrect final charges or a spurious plan: {goal}")
    rows(goal["changes"], before, before)
    return [before], []


def remaining(answer, goal, fields, before, case, settings, totals):
    # Reuse the full checkpoint oracle wherever it supports the expected outcome.
    # Reported charges without a future rate and final overruns are new cases.
    limits = settings.limits
    unquoted = any(totals[k] is not None and getattr(limits, k) is None for k in ("cost", "time"))
    over = any(bound is not None and totals[k] > bound
               for k, bound in (("cost", limits.budget), ("time", limits.deadline)))
    state = replace(case, projected=tuple(before.values()), limit=fields["limit"])
    scores = settings.scores(state)
    complete = not isinstance(scores, NoRoute) and scores[0][:2] == (0, 0)
    if not unquoted and not (complete and over):
        return prior.remaining(answer, goal, fields, before, case, settings, totals)

    # Provide display units for incurred amounts even when no pricing model exists.
    display = replace(limits, cost=COST[1], time=FAST[1])
    prior.summary(answer, before, totals, replace(settings, limits=display))
    check(all(goal[k] == v for k, v in fields.items()) and goal["checkpoint"] == totals,
          "Incorrect checkpoint or source fields")
    check(all(goal.get(k) == v for k, v in settings.restrictions(tuple(before)).items()), "Lost restrictions")
    if complete:
        return finish(answer, goal, totals, limits, before)
    check(not isinstance(scores, NoRoute) and len(scores) == 1, "Expected a single direct continuation")
    full = [(n, m, c + (totals["cost"] or 0), t + (totals["time"] or 0)) for n, m, c, t in scores]
    selected, expected = select(answer, full, limits)
    check(selected == 0 and goal["limits"] == expected, "An incurred charge became a new rate")
    states, moves = prior.read_remaining(answer, case, before, settings, totals["trips"])
    bills = replay(moves, before, state, settings.capacity, settings.closed, settings.prices, limits, scores[0])
    option = dict(preference="route_1", amount=scores[0][1], steps=scores[0][0], transfers=moves)
    check(goal["options"] == [option] and goal["transfers"] == moves and goal["leg_totals"] == bills
          and goal["preference"] == "route_1" and goal["amount"] == option["amount"] and goal["status"] == "exact",
          "Wrong continuation without a complete set of rates")
    rows(goal["changes"], before, states[-1])
    amounts(answer, case.unit, states[-1], states[-1].values(), projected=True)
    return states, moves


def play(client, path, group, script, baseline):
    if group in ("controls", "expired"):
        return prior.play(client, path, "progress", script, baseline)
    case, actions = script
    history = []
    profile = client.profile(client.primary)
    check(not profile["facts"], "Expected an empty profile")
    for label, value in case.saved:
        profile = client.profile(client.primary, "save", version=profile["version"], label=label, value=value)
    for text in case.messages():
        send(client, path, history, text)
    records = case.inventory()
    initial = dict(zip(records, case.projected, strict=True)) if case.projected else records
    turns = case.turns or (1,) * len(records)
    facts = tuple((f"{case.unit} in the {k}", str(v), t) for (k, v), t in zip(records.items(), turns, strict=True))
    rules = [dict(place=tuple(initial)[i], relation=op, value=v) for i, op, v in case.rules]
    request_turn = len(history) + 1
    origin, completed = [], []
    settings = Settings()
    offer = None

    def ask(text):
        answer, memory = send(client, path, history, text)
        evidence(memory, facts)
        check(not any(v in answer + json.dumps(memory) for _, v in DECOYS), "Unrelated saved fact exposed")
        return answer, memory

    for text, change in actions:
        turn = len(history) + 1
        if change is REJECT:
            prior.refused(client, path, history, text)
            continue
        if isinstance(change, (Report, Done)):
            count = change.count if isinstance(change, Done) else int(change.trip > len(completed))
            if count:
                check(offer is not None, "No selected itinerary to report")
                completed.extend(prior.steps(offer, count, turn, settings, True))
            if isinstance(change, Report):
                amend(completed, change, turn)
            if settings.limits.objective.startswith("route_"):
                settings.limits = replace(settings.limits, objective=TRANSFERS)
        else:
            settings.apply(change)
        before, totals = rebuild(initial, completed, case.limit)
        answer, memory = ask(text)
        if isinstance(change, Report):
            receipt(answer, change.trip, completed[change.trip - 1], case.unit)
        if case.projected and turn == request_turn:
            origin = memory["hypothetical"]["steps"]
            check(origin and all("completed" not in s for s in origin), "Earlier preview counted as progress")
        steps = origin + completed
        scenario_turn = steps[-1]["turn"] if steps else None
        if steps:
            scenario = memory["hypothetical"]
            rows(scenario["changes"], records, before)
            check(scenario["scenario_turn"] == scenario_turn and scenario["steps"] == steps,
                  f"Changed a route, original offer, reported amount or charge after {text}")
        else:
            check("hypothetical" not in memory and "checkpoint" not in memory["goal"], "Unexpected progress")
        limit = None if case.limit is None else case.limit - totals["amount"]
        fields = dict(kind="distribution", goal_turn=turn, request_turn=request_turn, scenario_turn=scenario_turn,
                      unit=case.unit, constraints=rules, comparison=False, limit=limit)
        if completed:
            offer = remaining(answer, memory["goal"], fields, before, case, settings, totals)
        else:
            offer = verify_plan(answer, memory["goal"], fields, before, case, settings)

    if offer and offer[1]:
        states, moves = offer
        pending = prior.steps(offer, len(moves), len(history) + 1, settings, False)
        answer, audit = ask(PREVIEW)
        amounts(answer, case.unit, states[-1], states[-1].values(), projected=True)
        check(audit["hypothetical"]["steps"] == steps + pending, "Preview lost actual results")
        answer, audit = ask(UNDO)
        amounts(answer, case.unit, states[-2], states[-2].values(), projected=True)
        check(audit["hypothetical"]["steps"] == steps + pending[:-1], "Undo changed a reported result")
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
        check(not failures and not requests and passed == totals, "Actual result checks failed")


if __name__ == "__main__":
    main()
