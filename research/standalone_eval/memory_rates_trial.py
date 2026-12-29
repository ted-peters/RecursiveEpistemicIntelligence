"""Check time and cost comparisons on both local Adaptive APIs with the model blocked.

Run python -m research.standalone_eval.memory_rates_trial. To score the previous
release against the same conversations, add --replay-baseline /path/to/older/REI.
Both versions must give the right visible estimates and transfers. The new
estimate object is checked only for the current version.
"""
import argparse
from dataclasses import dataclass, replace
import json
from pathlib import Path
import sys

from .long_term_memory_trial import check
from .memory_choices_trial import run
from .memory_clarification_trial import send
from .memory_distribution_trial import (Case, DECOYS, PREVIEW, RECORDED, SPLIT, moves, read_moves,
                                        rows, splits)
from .memory_hypothetical_trial import amounts, evidence, no_write
from .memory_preferences_trial import (BY_ITEMS, BY_TRANSFERS, CLIPS, COMPARE, FIFTH, ITEMS, NAMED,
                                       QUESTION, SAVED, SCENARIO, SETUP, TRADE, TRANSFERS, WIDER,
                                       cap, feasible, play as previous_case, switch)


PREVIOUS = "14f77521f5179b2e5634f137b9bae34de6883452"
RUNTIME = "c116ed168e0a78ecc9241a83aad4346d463348ac4148dbc90ede799e01292ddf"
BASELINE = dict(direct=0, time=0, cost=0, changes=0, ties=0, limits=0, scenarios=0, saved=0,
                clarification=0, invalid=1, expired=0, controls=6)


@dataclass(frozen=True)
class Rates:
    unit: str
    transfer: int
    item: int

    def total(self, score):
        steps, amount = score
        return self.transfer * steps + self.item * amount

    def visible(self, value):
        if self.unit == "cents":
            return f"${value // 100}.{value % 100:02}"
        hours, rest = divmod(value, 3600)
        minutes, seconds = divmod(rest, 60)
        parts = ((hours, "hour"), (minutes, "minute"), (seconds, "second"))
        return " ".join(f"{n} {label}{'s' if n != 1 else ''}" for n, label in parts if n) or "0 seconds"


def time(transfer, item, trip_seconds, item_seconds):
    return (f"Which plan is faster at {transfer} per transfer and {item} per item?",
            Rates("seconds", trip_seconds, item_seconds))


def cost(transfer, item, trip_cents, item_cents):
    return (f"Which plan is cheaper at {transfer} per transfer and {item} per item?",
            Rates("cents", trip_cents, item_cents))


def opening(case, request, prefix=False):
    text, rates = request
    clause = text.split(" at ")[1][:-1]
    initial = (f"At {clause}, {case.question[0].lower()}{case.question[1:]}" if prefix
               else f"{case.question[:-1]} at {clause}?")
    return initial, rates


def direct(case, request, *changes, prefix=False):
    return case, (opening(case, request, prefix), *changes)


def follow(case, *changes):
    return case, ((case.question, TRANSFERS), *changes)


FAST = time("2 minutes", "30 seconds", 120, 30)
HANDLING = time("1 minute", "1.5 minutes", 60, 90)
COST = cost("$1", "$2", 100, 200)
CENT = cost("$1.01", "$1", 101, 100)
TRIP = ("What if each transfer costs $3?", Rates("cents", 300, 200))
ITEM = ("What if each item takes 5 minutes?", Rates("seconds", 120, 300))
# At this inventory, two trips move nine bolts and three trips move six.
# The threshold is three times the item charge, unlike the one-to-one example.
TRIPLE = replace(WIDER, counts=(0, 7, 4, 0))
LIMIT = cap(TRADE, 4)

SCRIPTS = {
    "direct": (
        direct(TRADE, COST), direct(TRADE, FAST, prefix=True), direct(WIDER, CENT, prefix=True),
        direct(FIFTH, HANDLING), direct(CLIPS, cost("$2.30", "$2.31", 230, 231)),
        direct(Case(SPLIT), FAST, prefix=True),
    ),
    "time": (
        follow(TRADE, FAST), follow(TRADE, HANDLING), follow(WIDER, time("1 minute", "31 seconds", 60, 31)),
        follow(TRIPLE, time("0.5 hours", "9 minutes", 1800, 540)),
        follow(FIFTH, time("0 seconds", "1 second", 0, 1)),
        follow(Case(SPLIT, (6, 6, 6)), FAST),
    ),
    "cost": (
        follow(TRADE, COST), follow(TRADE, CENT), follow(CLIPS, cost("99 cents", "$1", 99, 100)),
        follow(WIDER, cost("$1.99", "$1", 199, 100)),
        follow(FIFTH, cost("1 cent", "0 cents", 1, 0)),
        follow(Case(SPLIT, (4, 9, 4)), COST),
    ),
    "changes": (
        follow(TRADE, COST, TRIP, COMPARE), follow(TRADE, FAST, ITEM, COMPARE),
        direct(TRADE, COST, TRIP, ("What if each item costs $4?", Rates("cents", 300, 400))),
        direct(TRADE, FAST, ITEM, ("What if each transfer takes 6 minutes?", Rates("seconds", 360, 300))),
        follow(TRADE, COST, FAST, COST), follow(WIDER, COST, BY_TRANSFERS),
        follow(FIFTH, FAST, BY_ITEMS), follow(TRADE, COST, (QUESTION, TRANSFERS)),
        follow(TRIPLE, cost("$2.99", "$1", 299, 100), cost("$3.01", "$1", 301, 100)),
    ),
    "ties": (
        follow(TRADE, COST, cost("$2", "$2", 200, 200)), follow(WIDER, FAST, time("1 minute", "30 seconds", 60, 30)),
        direct(TRIPLE, cost("$3", "$1", 300, 100)), follow(FIFTH, time("0 seconds", "0 seconds", 0, 0)),
    ),
    "limits": (
        direct(LIMIT, FAST), direct(LIMIT, CENT, prefix=True), follow(cap(WIDER, 6), CENT, FAST),
        follow(cap(TRADE, 5), COST, TRIP),
    ),
    "scenarios": (follow(SCENARIO, COST, TRIP), direct(SCENARIO, FAST, ITEM, COMPARE)),
    "saved": (
        follow(replace(NAMED, setup=(), saved=(*DECOYS, *SAVED), turns=(None,) * 4), COST, TRIP),
        direct(replace(NAMED, setup=("The red box has 0 bolts.",), saved=(*DECOYS, *SAVED[1:]),
                       turns=(1, None, None, None)), FAST, ITEM),
    ),
    "clarification": (
        follow(TRADE, ("Which plan is cheaper?", "ask"), ("$1 per transfer and $2 per item.", COST[1]),
               ("What if each bolt costs 50 cents?", Rates("cents", 100, 50))),
        follow(TRADE, ("Which plan is faster?", "ask"), ("2 minutes per transfer and 30 seconds per item.", FAST[1]),
               ("What if each transfer takes 10 seconds?", Rates("seconds", 10, 30))),
        follow(LIMIT, FAST, ("How much would each plan cost?", "ask"), ("$2 per item and $1 per trip.", COST[1])),
        follow(SCENARIO, COST, ("How long would each plan take?", "ask"),
               ("Each transfer takes 1 minute and each item takes 90 seconds.", HANDLING[1]), COMPARE),
    ),
    "invalid": (
        (SETUP, QUESTION, "Which plan is cheaper at $1 per transfer?"),
        (SETUP, QUESTION, "Which plan is cheaper at $1 per transfer and 1 minute per item?"),
        (SETUP, QUESTION, "Which plan is cheaper at 2 minutes per transfer and 30 seconds per item?"),
        (SETUP, QUESTION, "Which plan is cheaper at $1.001 per transfer and $2 per item?"),
        (SETUP, QUESTION, "Which plan is cheaper at $1 per transfer and $2 per transfer?"),
        (SETUP, QUESTION, "Which plan is faster at 1 second per transfer and 0.5 seconds per item?"),
        (SETUP, QUESTION, FAST[0], TRIP[0]),
        (SETUP, opening(cap(TRADE, 3), COST)[0]),
    ),
    "expired": (
        (SETUP, QUESTION, PREVIEW, FAST[0]), (SETUP, QUESTION, RECORDED, COST[0]),
        (SETUP, QUESTION, "Correction: the red box has 3 bolts.", COST[0]),
        (SETUP, QUESTION, "Start over.", FAST[0]), (SETUP, cap(TRADE, 3).question, COST[0]),
    ),
    "controls": (
        switch(TRADE, BY_ITEMS), switch(TRADE, COMPARE, BY_TRANSFERS), switch(LIMIT, BY_TRANSFERS),
        switch(WIDER, BY_ITEMS, BY_TRANSFERS), switch(SCENARIO, BY_ITEMS), switch(Case(SPLIT)),
    ),
}


def feasible_scores(case, before):
    """Enumerate all valid final splits, independently of the planner's two routes."""
    results = set()
    for after in splits(sum(before.values()), len(before)):
        if feasible(after, case.rules):
            delta = tuple(b - a for a, b in zip(before.values(), after, strict=True))
            amount = sum(v for v in delta if v > 0)
            if case.limit is None or amount <= case.limit:
                results.add((moves(delta), amount))
    return results


def estimate(rates, scores, possible, answer):
    totals = [rates.total(score) for score in scores.values()]
    check(min(totals) == min(map(rates.total, possible)), "A better intermediate route exists")
    savings = abs(totals[1] - totals[0])
    best = "tie" if not savings else TRANSFERS if totals[0] < totals[1] else ITEMS
    text = answer.casefold()
    show = rates.visible
    check(f"{show(rates.transfer)} per transfer and {show(rates.item)} per item" in text,
          f"Incorrect rates: {answer}")
    verb = "costs" if rates.unit == "cents" else "takes"
    if scores[TRANSFERS] == scores[ITEMS]:
        check(f"same plan {verb} {show(totals[0])}" in text, f"Missing common total: {answer}")
    else:
        for label, value in zip(("fewer transfers", "fewer items"), totals, strict=True):
            check(f"{label} {verb} {show(value)}" in text, f"Incorrect comparison: {answer}")
    if savings:
        check(f"fewer {best} saves {show(savings)}." in text, f"Wrong savings: {answer}")
        if rates.item:
            few, heavy = scores[TRANSFERS]
            many, light = scores[ITEMS]
            threshold, remainder = divmod((heavy - light) * rates.item, many - few)
            check(not remainder and f"tie at {show(threshold)} per transfer" in text,
                  f"Wrong break-even rate: {answer}")
    elif scores[TRANSFERS] != scores[ITEMS]:
        check(f"tie at {show(totals[0])}." in text, f"Missing tie: {answer}")
    return dict(unit=rates.unit, per_transfer=rates.transfer, per_item=rates.item, totals=totals,
                best=best, savings=savings)


def evaluate(client, path, history, case, requests, baseline):
    records = case.inventory()
    before = dict(zip(records, case.projected, strict=True)) if case.projected else records
    turns = case.turns or (1,) * len(records)
    facts = tuple((f"{case.unit} in the {k}", str(v), t) for (k, v), t in zip(records.items(), turns, strict=True))
    possible = feasible_scores(case, before)
    scores = {TRANSFERS: min(possible), ITEMS: min(possible, key=lambda row: row[::-1])}
    options = [dict(preference=p, steps=n, amount=m) for p, (n, m) in scores.items()]
    rules = [dict(place=tuple(records)[i], relation=op, value=v) for i, op, v in case.rules]
    scenario_turn = len(history) - 1 if case.projected else None
    prior_steps = None
    selected = TRANSFERS

    def ask(text):
        answer, memory = send(client, path, history, text)
        evidence(memory, facts)
        check(not any(v in answer + json.dumps(memory) for _, v in DECOYS), "Unrelated saved fact exposed")
        return answer, memory

    for index, (text, change) in enumerate(requests):
        if change == "ask":
            answer, memory = send(client, path, history, text)
            no_write(memory)
            check("both rates" in answer and "?" in answer and not memory.get("calculation")
                  and not memory.get("goal", {}).get("transfers"), "Should ask for rates before estimating")
            continue
        if not index or text == case.question:
            request_turn = len(history) + 1
        answer, memory = ask(text)
        selected = change or selected  # Comparing outcomes must keep both rates.
        expected = None
        if isinstance(selected, Rates):
            expected = estimate(selected, scores, possible, answer)
            preference = ITEMS if expected["best"] == ITEMS else TRANSFERS
        else:
            preference = selected
        states, transfers = read_moves(answer, case.unit, before)
        final = states[-1]
        amount = sum(m["amount"] for m in transfers)
        check((len(transfers), amount) == scores[preference], f"Wrong transfers: {answer}")
        check(feasible(tuple(final.values()), case.rules), f"Violated requirement: {answer}")
        amounts(answer, case.unit, final, final.values(), projected=True)
        goal = memory["goal"]
        fields = dict(kind="distribution", comparison=text == COMPARE[0], preference=preference,
                      options=options, transfers=transfers, amount=amount,
                      limit=case.limit, constraints=rules, goal_turn=len(history) - 1, request_turn=request_turn,
                      scenario_turn=scenario_turn)
        check(all(k in goal and goal[k] == v for k, v in fields.items()), f"Wrong plan: {goal}")
        rows(goal["changes"], before, final)
        if not baseline:
            check(goal.get("estimate") == expected, f"Wrong estimate: {goal}")
        if case.projected:
            scenario = memory["hypothetical"]
            rows(scenario["changes"], records, before)
            if prior_steps is None:
                prior_steps = scenario["steps"]
            check(scenario["steps"] == prior_steps and scenario["scenario_turn"] == scenario_turn,
                  "Changed earlier scenario steps")
        else:
            check("hypothetical" not in memory, "Estimate started a preview")

    if transfers:
        answer, memory = ask(PREVIEW)
        amounts(answer, case.unit, final, final.values(), projected=True)
        scenario = memory["hypothetical"]
        rows(scenario["changes"], records, final)
        steps, old = scenario["steps"], prior_steps or []
        check(steps[:len(old)] == old and len(steps) == len(old) + len(transfers), "Wrong preview length")
        for i, (step, move) in enumerate(zip(steps[len(old):], transfers, strict=True)):
            rows(step["changes"], states[i], states[i + 1])
            check(step["turn"] == len(history) - 1 and step["action"] == "transfer" and
                  step["place"] == move["source"] and step["destination"] == move["destination"] and
                  step["amount"] == move["amount"], "Preview differed from the selected plan")
    answer, memory = ask(RECORDED)
    amounts(answer, case.unit, records, records.values())
    check("hypothetical" not in memory and "goal" not in memory, "Did not return to the records")


def play(client, path, group, script, baseline):
    if group == "controls":
        # Both releases already support the full preference and comparison audit.
        return previous_case(client, path, "switches", script, False)
    profile = client.profile(client.primary)
    check(not profile["facts"], "Expected an empty profile")
    history = []
    if group in ("invalid", "expired"):
        for text in script[:-1]:
            send(client, path, history, text)
        for text in (script[-1], PREVIEW):
            answer, memory = send(client, path, history, text)
            no_write(memory)
            goal = memory.get("goal", {})
            check(answer and goal.get("status") == "blocked" and not memory.get("calculation") and
                  not any(goal.get(k) for k in ("options", "estimate", "transfers", "changes")),
                  f"Expected refusal without a partial plan: {answer}")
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
        check(not failures and not requests and passed == totals, "Rate checks failed")


if __name__ == "__main__":
    main()
