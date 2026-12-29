"""Exercise reported trip completion on both offline Adaptive APIs.

Run python -m research.standalone_eval.memory_checkpoint_trial. Add
--replay-baseline /path/to/previous/REI to evaluate the previous release.
Each prefix comes from the selected, independently checked itinerary. The
reference search starts at the prefix's actual ending stock and prices only
the remaining trips, adding frozen charges before ranking the alternatives.
"""
import argparse
from dataclasses import dataclass, replace
import json
from pathlib import Path
import re
import sys

from . import memory_route_capacities_trial as previous
from .long_term_memory_trial import check
from .memory_capacity_trial import ONE, REMOVE, THREE, TWO, follow, itinerary
from .memory_choices_trial import run
from .memory_clarification_trial import send
from .memory_distribution_trial import Case, DECOYS, PREVIEW, RECORDED, SPLIT, UNDO, rows
from .memory_hypothetical_trial import amounts, evidence, no_write
from .memory_limits_trial import both, budget, deadline
from .memory_preferences_trial import (BY_ITEMS, BY_TRANSFERS, NAMED, QUESTION, SAVED, SCENARIO,
                                       SETUP, TRADE, TRANSFERS, cap)
from .memory_rates_trial import CENT, COST, FAST, HANDLING, TRIP
from .memory_reserves_trial import KEEP, LOCK
from .memory_route_capacities_trial import (DIRECT, EARLIER, FREE_DIRECT, HYBRID, IN, MIXED,
                                            OUT, REVERSE, Settings, load)
from .memory_route_rates_trial import (CLEAR_ALL, CLOCK, COMPARE, EXPRESS, EXTRA, FLAT, SLOW,
                                       Price, check_both, joint, link, replay)
from .memory_routes_trial import BINS, CHAIN, CLEAR, DELIVER, MIDDLE, RB, NoRoute, close, relay, reopen
from .memory_storage_trial import FREE, FULL, GREEN, LARGE, hold


PREVIOUS = "977d7c18dc18848cc64264c34eb97f1a5240212d"
RUNTIME = "12e381bf963723f521f3d5ddacc17b94b2cbcb9cf7f18ebeff97128a2e56fec6"
BASELINE = dict(progress=0, sequential=0, choices=0, reroute=0, inventory=0, capacity=0, rates=0,
                limits=0, scenarios=0, saved=0, invalid=0, stale=0, unknown=0, controls=6)


@dataclass(frozen=True)
class Done:
    count: int


def done(n=1, *, first=False):
    which = "first" if first else "next"
    how_many = "trip" if n == 1 else f"{n} trips"
    return f"I completed the {which} {how_many}.", Done(n)


REJECT = object()
REVIEW = "Replan the rest.", None
ORDINAL = "I completed trip 2.", Done(1)
FINISHED = "I finished the next trip, replan the rest.", Done(1)
NEXT, FIRST = done(), done(first=True)
PAIR, FIRST_TWO = done(2), done(2, first=True)
ROUTE_2 = "Choose route 2.", "route_2"
# Two trips of two items remain. Blocking the direct route adds two more
# trips to the original three. The first $1 and two minutes still count.
OVERRUN = TWO, check_both(3, 6), NEXT, RB
REPAIR = "Use the limits for route 1.", joint(5, 10, "route_1")
SAVED_ONLY = replace(NAMED, setup=(), saved=(*DECOYS, *SAVED), turns=(None,) * 4)
PART_SAVED = replace(NAMED, setup=("The red box has 0 bolts.",), saved=(*DECOYS, *SAVED[1:]),
                     turns=(1, None, None, None))
START = (*DELIVER.messages(), DELIVER.question)
SCRIPTS = {
    "progress": (
        follow(DELIVER, NEXT), follow(DELIVER, TWO, FIRST), follow(DELIVER, TWO, FIRST_TWO),
        follow(DELIVER, TWO, ("I completed all remaining trips.", Done(3))), follow(DELIVER, RB, PAIR),
        follow(BINS, ONE, NEXT), follow(Case(SPLIT, (8, 0, 0)), NEXT), follow(TRADE, NEXT),
    ),
    "sequential": (
        follow(DELIVER, RB, NEXT, ORDINAL), follow(DELIVER, TWO, NEXT, REVIEW, NEXT, NEXT),
        follow(DELIVER, ONE, FIRST_TWO, PAIR, ("Mark the next two trips as done.", Done(2))), follow(DELIVER, ONE, FIRST, THREE, FINISHED),
        follow(DELIVER, THREE, NEXT, ONE, PAIR, NEXT), follow(DELIVER, ONE, FIRST_TWO, REMOVE, NEXT),
        follow(DELIVER, TWO, NEXT, RB, NEXT, CLEAR, NEXT), follow(DELIVER, RB, TWO, PAIR, PAIR),
    ),
    "choices": (
        follow(DELIVER, DIRECT, NEXT), follow(DELIVER, DIRECT, ROUTE_2, NEXT),
        follow(DELIVER, DIRECT, COMPARE, ROUTE_2, FIRST_TWO),
        follow(DELIVER, DIRECT, BY_ITEMS, NEXT, BY_TRANSFERS),
        follow(relay(8), *HYBRID, NEXT), follow(relay(8), *HYBRID, BY_ITEMS, PAIR),
        follow(MIDDLE, load(2, 0, 1), NEXT), follow(TRADE, BY_ITEMS, NEXT, COMPARE),
    ),
    "reroute": (
        follow(DELIVER, TWO, NEXT, RB), follow(DELIVER, TWO, NEXT, RB, reopen(0, 1)),
        follow(DELIVER, TWO, NEXT, DIRECT, FREE_DIRECT), follow(DELIVER, TWO, NEXT, load(0, 1, 1)),
        follow(DELIVER, TWO, NEXT, REVERSE, REMOVE), follow(DELIVER, RB, NEXT, close(2, 1)),
        follow(DELIVER, TWO, NEXT, RB, close(2, 1), CLEAR),
        follow(CHAIN, TWO, NEXT, RB, close(0, 2), NEXT),
    ),
    "inventory": (
        follow(DELIVER, TWO, NEXT, hold(1, 5)), follow(DELIVER, TWO, NEXT, hold(0, 3)),
        follow(FULL, GREEN, KEEP, RB, NEXT), follow(FULL, GREEN, KEEP, RB, PAIR, LARGE),
        follow(FULL, GREEN, KEEP, RB, PAIR, LOCK), follow(FULL, GREEN, RB, NEXT, KEEP),
        follow(FULL, GREEN, KEEP, RB, PAIR, LOCK, FREE),
        follow(FULL, GREEN, KEEP, RB, FIRST_TWO, done(6)),
    ),
    "capacity": (
        follow(cap(DELIVER, 6), TWO, NEXT), follow(cap(DELIVER, 6), TWO, NEXT, RB),
        follow(cap(DELIVER, 10), TWO, NEXT, RB), follow(cap(DELIVER, 12), RB, THREE, NEXT, NEXT),
        follow(relay(24), ONE, done(23), NEXT), follow(relay(25), TWO, NEXT, ONE),
        follow(relay(26), TWO, NEXT, ONE), follow(relay(12), ONE, RB, done(22), PAIR),
    ),
    "rates": (
        follow(DELIVER, TWO, COST, NEXT, TRIP, NEXT), follow(DELIVER, TWO, FAST, NEXT, HANDLING),
        follow(DELIVER, TWO, CENT, PAIR, COST), follow(DELIVER, TWO, FLAT, link(0, 1, 0), NEXT, CLEAR_ALL),
        follow(DELIVER, TWO, FLAT, link(0, 1, 25), NEXT, link(0, 1, 90), NEXT),
        follow(DELIVER, CLOCK, SLOW, NEXT, link(2, 1, seconds=0)),
        follow(DELIVER, FLAT, EXTRA, NEXT, CLEAR_ALL), follow(DELIVER, *MIXED, NEXT, NEXT, NEXT),
    ),
    "limits": (
        follow(DELIVER, TWO, budget(15), NEXT), follow(DELIVER, TWO, deadline(540), PAIR),
        follow(DELIVER, TWO, both(15, 9), NEXT, ONE), follow(DELIVER, *OVERRUN),
        follow(DELIVER, *OVERRUN, REPAIR, REVIEW), follow(DELIVER, *OVERRUN, REPAIR, NEXT),
        follow(DELIVER, TWO, check_both(3, 6), NEXT, EXPRESS),
        follow(DELIVER, TWO, check_both(3, 6), NEXT, check_both(1, 2)),
    ),
    "scenarios": (
        follow(SCENARIO, NEXT), follow(SCENARIO, TWO, NEXT, ONE),
        follow(EARLIER, load(1, 3, 1), NEXT), follow(EARLIER, TWO, both(30, 20), NEXT, NEXT),
    ),
    "saved": (
        follow(SAVED_ONLY, NEXT), follow(SAVED_ONLY, load(1, 3, 1), COST, NEXT),
        follow(PART_SAVED, TWO, FIRST), follow(PART_SAVED, TWO, both(20, 12), NEXT, ONE),
    ),
    "invalid": (
        follow(DELIVER, ("I completed the next 0 trips.", REJECT), NEXT),
        follow(DELIVER, ("I completed the next -1 trips.", REJECT), NEXT),
        follow(DELIVER, ("I completed the next 1.5 trips.", REJECT), NEXT),
        follow(DELIVER, (PAIR[0], REJECT), NEXT),
        follow(DELIVER, TWO, NEXT, (FIRST[0], REJECT), NEXT),
        follow(DELIVER, TWO, NEXT, (done(3)[0], REJECT), ORDINAL),
        (*START, NEXT[0], NEXT[0]), (*START, NEXT[0][:-1] + " and save it."),
        (*START, TWO[0], budget(1)[0], NEXT[0]), (*START, RB[0], close(2, 1)[0], NEXT[0]),
    ),
    "stale": (
        (NEXT[0],), (SETUP, NEXT[0]), (SETUP, QUESTION, PREVIEW, NEXT[0]),
        (SETUP, QUESTION, RECORDED, NEXT[0]), (SETUP, QUESTION, "Start over.", NEXT[0]),
        (SETUP, QUESTION, "Correction: the red box has 3 bolts.", NEXT[0]),
        (*START, TWO[0], NEXT[0], PREVIEW, NEXT[0]), (*START, TWO[0], NEXT[0], RECORDED, NEXT[0]),
    ),
    "unknown": (
        (*START, TWO[0], NEXT[0], COST[0]), (*START, TWO[0], NEXT[0], FAST[0]),
        (*START, TWO[0], COST[0], NEXT[0], deadline(540)[0]),
        (*START, TWO[0], FAST[0], NEXT[0], budget(15)[0]),
    ),
    "controls": (
        follow(DELIVER, DIRECT, ROUTE_2), follow(DELIVER, *MIXED),
        follow(FULL, RB, GREEN, KEEP), follow(DELIVER, RB, TWO, IN, OUT),
        follow(SCENARIO, TWO, FAST), follow(SAVED_ONLY, BY_ITEMS),
    ),
}


def snapshot(settings, names, move):
    """Freeze the effective fee, including any directional override."""
    key = names.index(move["source"]), names.index(move["destination"])
    link_price = settings.prices.get(key, Price(*key))
    charges = {}
    for dim in ("cost", "time"):
        rate = getattr(settings.limits, dim)
        if rate is None:
            charges[dim] = None
        else:
            override = getattr(link_price, dim)
            fixed = rate.transfer if override is None else override
            charges[dim] = dict(per_transfer=fixed, per_item=rate.item,
                                total=fixed + rate.item * move["amount"])
    return charges


def steps(offer, count, turn, settings, completed):
    states, moves = offer
    names = tuple(states[0])
    check(0 < count <= len(moves), f"Invalid prefix length {count} for {moves}")
    rules = {k: v for k, v in settings.restrictions(names).items() if v is not None}
    result = []
    for i, move in enumerate(moves[:count]):
        changes = [dict(place=k, before=states[i][k], after=states[i + 1][k]) for k in names]
        step = dict(turn=turn, action="transfer", place=move["source"], destination=move["destination"],
                    amount=move["amount"], changes=changes, **rules)
        if completed:
            step["completed"] = snapshot(settings, names, move)
        result.append(step)
    return result


def totals(completed, limit):
    values = dict(trips=len(completed), amount=sum(s["amount"] for s in completed), limit=limit)
    for dim in ("cost", "time"):
        fees = [s["completed"][dim] for s in completed]
        check(all(f is None for f in fees) or all(f is not None for f in fees), "Incomplete pricing history")
        values[dim] = None if fees[0] is None else sum(f["total"] for f in fees)
    return values


def summary(answer, before, checkpoint, settings):
    n, moved = checkpoint["trips"], checkpoint["amount"]
    label = f"Completed {n} trip{'s' if n != 1 else ''} ({moved} item movement{'s' if moved != 1 else ''})."
    stock = ", ".join(f"{v} in the {name}" for name, v in before.items())
    check(label in answer and "Current checkpoint — " + stock + "." in answer, f"Wrong checkpoint: {answer}")
    for dim, bound in (("cost", "budget"), ("time", "deadline")):
        heading = f"{dim.title()} so far "
        spent = checkpoint[dim]
        if spent is None:
            check(heading not in answer, f"Invented a {dim} total")
            continue
        display = getattr(settings.limits, dim).visible
        maximum = getattr(settings.limits, bound)
        expected = heading + display(spent)
        if maximum is not None:
            gap = maximum - spent
            expected += f" ({display(abs(gap))} {'left' if gap >= 0 else 'over the limit'})"
        check(expected + "." in answer, f"Wrong {dim} so far: {answer}")
    if checkpoint["limit"] is not None:
        left = checkpoint["limit"] - moved
        expected = (f"Remaining movement allowance — {left}." if left else
                    "No item movements remain under the original limit.")
        check(expected in answer, "Incorrect remaining movement allowance")


def read_remaining(answer, case, before, settings, used):
    """Check absolute trip numbers before expanding repeated loads."""
    last = used

    def relative(match):
        nonlocal last
        a = int(match[1])
        b = int(match[2] or match[1])
        check(a == last + 1 and a <= b <= 24, f"Discontinuous trip numbers: {answer}")
        last = b
        return str(a - used) + (f"–{b - used}" if match[2] else "") + ". "

    plain = re.sub(r"^(\d+)(?:–(\d+))?\. ", relative, answer, flags=re.MULTILINE)
    return itinerary(plain, case.unit, before, settings.capacity or max(1, sum(before.values())))


def finished(answer, full, limits):
    check(len(full) == 1 and full[0][:2] == (0, 0), "Completion offered additional work")
    check("Delivery complete. No trips remain." in answer and "I recommend route" not in answer,
          f"A complete delivery should have no further recommendation: {answer}")
    report = dict(objective=limits.objective, fits=[True], adjustments=[])
    for key, bound, total in (("cost", limits.budget, full[0][2]), ("time", limits.deadline, full[0][3])):
        rate = getattr(limits, key)
        check(bound is None or total <= bound, "An overrun cannot be presented as a feasible delivery")
        report[key] = (dict(per_transfer=rate.transfer, per_item=rate.item, limit=bound, totals=[total])
                       if rate else None)
    return 0, report


def remaining(answer, goal, fields, before, case, settings, checkpoint):
    """Score all remaining plans from their new stock, then add the prefix."""
    names = tuple(before)
    fields.update(checkpoint=checkpoint)
    summary(answer, before, checkpoint, settings)
    restrictions = settings.restrictions(names)
    check(all(goal.get(k) == v for k, v in restrictions.items()), f"Wrong retained rules: {goal}")
    state = replace(case, projected=tuple(before.values()), limit=fields["limit"])
    scores = settings.scores(state)
    if not isinstance(scores, NoRoute):
        least = min(s[1] for s in scores)
        scores = [s for s in scores if s[0] + checkpoint["trips"] <= 24] or NoRoute("trip_limit", least)
    states, moves = read_remaining(answer, case, before, settings, checkpoint["trips"])
    selected = None
    if isinstance(scores, NoRoute):
        fields.update(status="unreachable", reason=scores.reason)
        if scores.minimum is not None:
            fields["minimum_movement"] = scores.minimum
        check("limits" not in goal and "options" not in goal, "Offered an impossible route")
    else:
        # The trip and movement columns count future work. Money and time
        # must include the exact frozen costs of all reported trips.
        full = [(n, m, c + (checkpoint["cost"] or 0), t + (checkpoint["time"] or 0))
                for n, m, c, t in scores]
        choose = finished if not scores[0][0] else previous.select
        selected, fields["limits"] = choose(answer, full, settings.limits)
        if selected is None:
            fields["status"] = "conflict"
        else:
            uneven = not case.rules and sum(before.values()) % len(before)
            fields["status"] = "already" if not scores[selected][0] else "closest" if uneven else "exact"
        options = goal["options"]
        check(len(options) == len(scores), f"Expected remaining route scores {scores}, got {options}")
        for i, (option, score) in enumerate(zip(options, scores, strict=True), 1):
            check(option["preference"] == f"route_{i}" and (option["steps"], option["amount"]) == score[:2],
                  "Wrong remaining route order or counts")
            route = option["transfers"]
            bills = replay(route, before, state, settings.capacity, settings.closed,
                           settings.prices, settings.limits, score)
            stock = before.copy()
            settings.check_stock(stock, names, i)
            for move in route:
                a, b, load = move["source"], move["destination"], move["amount"]
                bound = settings.loads.get((names.index(a), names.index(b)))
                check(bound is None or load <= bound, f"Route {i} exceeded its trip ceiling")
                stock[a] -= load
                stock[b] += load
                settings.check_stock(stock, names, i)
            if selected == i - 1:
                check(goal["leg_totals"] == bills and goal["transfers"] == moves == route
                      and goal["amount"] == score[1] and goal["preference"] == option["preference"],
                      "Wrong selected plan, visible transfers or future charges")
    for k, v in fields.items():
        check(k in goal and goal[k] == v, f"Expected {k}={v}, got {goal.get(k)}")
    if selected is None:
        check(not moves and not any(k in goal for k in ("transfers", "amount", "leg_totals", "changes", "preference"))
              and goal["inputs"] == [dict(place=k, value=v) for k, v in before.items()],
              "A blocked plan projected a shipment or lost the checkpoint")
        return None
    rows(goal["changes"], before, states[-1])
    if moves:
        amounts(answer, case.unit, states[-1], states[-1].values(), projected=True)
    else:
        check("Recorded counts are unchanged." in answer and "would have" not in answer,
              "Finished delivery appeared as a projection or a record edit")
    return states, moves


def refused(client, path, history, text):
    answer, memory = send(client, path, history, text)
    no_write(memory)
    goal = memory.get("goal", {})
    check(goal.get("status") == "blocked" and "hypothetical" not in memory and
          not any(k in goal for k in ("checkpoint", "limits", "transfers", "options", "changes")),
          f"Expected a blocked request without partial progress: {answer}")


def evaluate(client, path, history, case, requests):
    records = case.inventory()
    before = dict(zip(records, case.projected, strict=True)) if case.projected else records
    turns = case.turns or (1,) * len(records)
    facts = tuple((f"{case.unit} in the {k}", str(v), t) for (k, v), t in zip(records.items(), turns, strict=True))
    rules = [dict(place=tuple(before)[i], relation=op, value=v) for i, op, v in case.rules]
    scenario_turn = len(history) - 1 if case.projected else None
    request_turn = len(history) + 1
    origin, completed = [], []
    settings = Settings()
    offer = None

    def ask(text):
        answer, memory = send(client, path, history, text)
        evidence(memory, facts)
        check(not any(v in answer + json.dumps(memory) for _, v in DECOYS), "Unrelated saved fact exposed")
        return answer, memory

    for text, change in requests:
        turn = len(history) + 1
        if change is REJECT:
            refused(client, path, history, text)
            continue
        if isinstance(change, Done):
            check(offer is not None, "Cannot complete an unavailable plan")
            completed.extend(steps(offer, change.count, turn, settings, True))
            before = offer[0][change.count]
            scenario_turn = turn
            if settings.limits.objective.startswith("route_"):
                settings.limits = replace(settings.limits, objective=TRANSFERS)
        else:
            settings.apply(change)
        answer, memory = ask(text)
        fields = dict(kind="distribution", goal_turn=turn, request_turn=request_turn, scenario_turn=scenario_turn,
                      unit=case.unit, constraints=rules, comparison=text == COMPARE[0], limit=case.limit)
        if scenario_turn:
            scenario = memory["hypothetical"]
            rows(scenario["changes"], records, before)
            if turn == request_turn:
                origin = scenario["steps"]
                check(origin and all("completed" not in s for s in origin), "Earlier preview counted as progress")
            check(scenario["scenario_turn"] == scenario_turn and scenario["steps"] == origin + completed,
                  f"Earlier steps, rates or completed trips changed: {scenario['steps']}")
        else:
            check("hypothetical" not in memory, "Planning triggered a scenario")
        if completed:
            checkpoint = totals(completed, case.limit)
            if case.limit is not None:
                fields["limit"] -= checkpoint["amount"]
            offer = remaining(answer, memory["goal"], fields, before, case, settings, checkpoint)
        else:
            check("checkpoint" not in memory["goal"], "Progress reported without a user confirmation")
            offer = previous.verify_plan(answer, memory["goal"], fields, before, case, settings)

    check(completed, "A progress case must include a reported trip")
    if offer and offer[1]:
        states, moves = offer
        pending = steps(offer, len(moves), len(history) + 1, settings, False)
        answer, memory = ask(PREVIEW)
        amounts(answer, case.unit, states[-1], states[-1].values(), projected=True)
        scenario = memory["hypothetical"]
        rows(scenario["changes"], records, states[-1])
        check(scenario["steps"] == origin + completed + pending, "Preview replayed or overwrote completed trips")
        answer, memory = ask(UNDO)
        check(memory["hypothetical"]["steps"] == origin + completed + pending[:-1], "Undo removed the wrong trips")
        amounts(answer, case.unit, states[-2], states[-2].values(), projected=True)
    if not offer or not offer[1] or len(offer[1]) == 1:
        _, memory = send(client, path, history, UNDO)
        no_write(memory)
        check(memory["hypothetical"]["status"] == "blocked" and "goal" not in memory,
              "Undo reversed a completed trip")
    answer, memory = ask(RECORDED)
    amounts(answer, case.unit, records, records.values())
    check("hypothetical" not in memory and "goal" not in memory, "Did not return to the original records")


def play(client, path, group, script, baseline):
    if group == "controls":
        return previous.play(client, path, group, script, False)
    profile = client.profile(client.primary)
    check(not profile["facts"], "Expected an empty profile")
    history = []
    if isinstance(script[0], str):
        for text in script[:-1]:
            send(client, path, history, text)
        refused(client, path, history, script[-1])
    else:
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
        check(not failures and not requests and passed == totals, "Checkpoint checks failed")


if __name__ == "__main__":
    main()
