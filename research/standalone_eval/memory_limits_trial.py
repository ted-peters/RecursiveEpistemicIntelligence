"""Check budgets, deadlines and minimal repairs on both offline Adaptive APIs.

Run python -m research.standalone_eval.memory_limits_trial. Add
--replay-baseline /path/to/previous/REI to measure the preceding release.
Both versions face the same prompts, visible results and preview checks.
Only the current release must provide the new limits audit.
"""
import argparse
from dataclasses import dataclass, replace
import json
from pathlib import Path
import sys

from .long_term_memory_trial import check
from .memory_choices_trial import run
from .memory_clarification_trial import send
from .memory_distribution_trial import Case, DECOYS, PREVIEW, RECORDED, SPLIT, read_moves, rows
from .memory_hypothetical_trial import amounts, evidence, no_write
from .memory_preferences_trial import (BY_ITEMS, BY_TRANSFERS, CLIPS, COMPARE, FIFTH, ITEMS, NAMED,
                                       QUESTION, SAVED, SCENARIO, SETUP, TRADE, TRANSFERS, WIDER,
                                       cap, feasible)
from .memory_rates_trial import (COST, FAST, ITEM, LIMIT, TRIP, TRIPLE, Rates, feasible_scores, follow,
                                 play as previous_case)


PREVIOUS = "3f97a1a1dac165de38dc7d9e74e404bcaaad6e51"
RUNTIME = "cbbb901f333e9f1d94ab6e5a2eec102bf4cc02cb50dce2559de57455aaf24dd8"
BASELINE = dict(budget=0, deadline=0, joint=0, repairs=0, changes=0, inventory=0,
                reuse=0, clarification=0, scenarios=0, saved=0, invalid=0, expired=0, controls=6)
QUICK, CHEAP = "Choose the fastest plan.", "Choose the cheapest plan."
TRIPS, CARGO = "Use the limits for fewer transfers.", "Use the limits for fewer items."
MONEY = "$1 per transfer and $2 per item"
TIME = "2 minutes per transfer and 30 seconds per item"
LABELS = (TRANSFERS, ITEMS)


@dataclass(frozen=True)
class Limits:
    budget: int | None = None
    deadline: int | None = None
    cost: Rates | None = COST[1]
    time: Rates | None = FAST[1]
    objective: str = TRANSFERS

    def overrun(self, score):
        return tuple(max(0, rates.total(score) - limit) if limit is not None else 0
                     for rates, limit in ((self.cost, self.budget), (self.time, self.deadline)))

    def rank(self, score):
        if self.objective in LABELS:
            return score if self.objective == TRANSFERS else score[::-1]
        rate = self.cost if self.objective == "cost" else self.time
        return rate.total(score), *score

    def repairs(self, gaps, options, text):
        """Discard all adjustments that cost more time or money without a benefit."""
        pairs = set(gaps.values())
        frontier = {(b, d) for b, d in pairs if not any(
            x <= b and y <= d and (x, y) != (b, d) for x, y in pairs)}
        results = []
        for name, score in zip(LABELS, options, strict=True):
            if gaps[score] not in frontier:
                continue
            frontier.remove(gaps[score])
            b, d = gaps[score]
            results.append(dict(preference=name, budget=b, deadline=d))
            wording = []
            if b:
                show = self.cost.visible
                wording.append(f"raise the budget by {show(b)} to {show(self.budget + b)}")
            if d:
                show = self.time.visible
                wording.append(f"extend the deadline by {show(d)} to {show(self.deadline + d)}")
            check(f"for fewer {name}, " + " and ".join(wording) + "." in text.splitlines(),
                  f"Incorrect adjustments: {text}")
        check(not frontier, "A minimal repair was missed")
        check(len(results) == sum(line.startswith("for fewer ") for line in text.splitlines()),
              "Extraneous repair suggested")
        return results

    def evaluate(self, possible, options, answer):
        """Check viability and minimal overruns across every inventory split."""
        text = answer.casefold()
        gaps = {score: self.overrun(score) for score in possible}
        viable = [score for score, gap in gaps.items() if gap == (0, 0)]
        fits = [score in viable for score in options]
        repairs = []
        selected = None
        if viable:
            winner = min(viable, key=self.rank)
            selected = ITEMS if winner != options[0] or (
                options[0] == options[1] and self.objective == ITEMS) else TRANSFERS
            check(winner == options[LABELS.index(selected)], "Missing a better feasible route")
            if options[0] != options[1]:
                check(f"i recommend fewer {selected}" in text, f"Wrong recommendation: {answer}")
        else:
            check("no plan fits" in text, f"Missing conflict: {answer}")
            repairs = self.repairs(gaps, options, text)
        result = dict(fits=fits, objective=self.objective, adjustments=repairs)
        for name, rates, label, limit in (("cost", self.cost, "budget", self.budget),
                                          ("time", self.time, "deadline", self.deadline)):
            if not rates:
                result[name] = None
                continue
            totals = [rates.total(option) for option in options]
            result[name] = dict(per_transfer=rates.transfer, per_item=rates.item, limit=limit, totals=totals)
            if limit is not None:
                check(f"{label} {rates.visible(limit)}" in text, f"Incorrect {label}: {answer}")
            labels = ("plan",) if options[0] == options[1] else ("fewer transfers", "fewer items")
            for index, label in enumerate(labels):
                total = totals[index]
                summary = next((line for line in text.splitlines() if line.startswith(label + " (")), "")
                value = rates.visible(total)
                if limit is not None:
                    margin = rates.visible(abs(limit - total))
                    delta = f"{margin} {'over' if total > limit else 'left'}" if total != limit else "at limit"
                    value += f" ({delta})"
                check(value in summary.partition(" — ")[2].removesuffix(".").split(", "),
                      f"Incorrect {label} {name} or margin: {answer}")
        return selected, result


def budget(dollars):
    return f"Check a budget of ${dollars} at {MONEY}.", Limits(dollars * 100, time=None)


def deadline(seconds):
    return f"Check a deadline of {seconds} seconds at {TIME}.", Limits(deadline=seconds, cost=None)


def both(dollars, minutes):
    return (f"Check a budget of ${dollars} and a deadline of {minutes} minutes at {MONEY}, {TIME}.",
            Limits(dollars * 100, minutes * 60))


NEITHER = both(11, 7)
EITHER = both(12, 8)
RAISE = (TRIPS, Limits(1200, 420))
EXTEND = (CARGO, Limits(1100, 480, objective=ITEMS))
ONLY_MONEY = ("Set the budget to $12.", Limits(1200, 420))
ONLY_TIME = ("What if the deadline is 8 minutes?", Limits(1100, 480))
SCRIPTS = {
    "budget": (
        (TRADE, budget(12)), (TRADE, budget(11)), (WIDER, budget(13)), (CLIPS, budget(10)),
        (TRADE, (f"Check a budget of $10.99 at {MONEY}.", Limits(1099, time=None))),
    ),
    "deadline": (
        (TRADE, deadline(390)), (TRADE, deadline(389)), (TRIPLE, deadline(510)),
        (FIFTH, deadline(600)), (WIDER, deadline(0)),
    ),
    "joint": (
        (TRADE, NEITHER), (TRADE, EITHER), (TRADE, both(11, 8)), (TRADE, both(12, 7)),
        (TRIPLE, both(15, 9)), (FIFTH, both(18, 11)), (WIDER, both(14, 8)),
        (TRADE, ("Check a budget of $0 and a deadline of 0 seconds at $0 per transfer and $0 per item, "
                 "0 seconds per transfer and 0 seconds per item.",
                 Limits(0, 0, Rates("cents", 0, 0), Rates("seconds", 0, 0)))),
    ),
    "repairs": (
        (TRADE, NEITHER, RAISE), (TRADE, NEITHER, EXTEND),
        (TRADE, both(10, 6), (TRIPS, Limits(1200, 390))),
        (TRADE, both(10, 6), EXTEND),
        (TRADE, budget(9), (CARGO, Limits(1100, time=None, objective=ITEMS))),
        (TRADE, deadline(389), (TRIPS, Limits(deadline=390, cost=None))),
        (FIFTH, both(18, 11), (CARGO, Limits(1800, 690, objective=ITEMS))),
        (TRIPLE, both(14, 7), (TRIPS, Limits(2000, 510))),
    ),
    "changes": (
        (TRADE, NEITHER, ONLY_MONEY, (CHEAP, Limits(1200, 420, objective="cost"))),
        (TRADE, NEITHER, ONLY_TIME, (QUICK, Limits(1100, 480, objective="time"))),
        (TRADE, EITHER, (CHEAP, Limits(1200, 480, objective="cost")),
         (QUICK, Limits(1200, 480, objective="time"))),
        (TRADE, EITHER, (BY_ITEMS[0], Limits(1200, 480, objective=ITEMS)),
         (COMPARE[0], Limits(1200, 480, objective=ITEMS))),
        (TRADE, both(11, 8), (BY_TRANSFERS[0], Limits(1100, 480))),
        (TRADE, both(17, 8), (CHEAP, Limits(1700, 480, objective="cost")),
         (TRIP[0], Limits(1700, 480, cost=TRIP[1], objective="cost"))),
        (TRADE, both(12, 30), (QUICK, Limits(1200, 1800, objective="time")),
         (ITEM[0], Limits(1200, 1800, time=ITEM[1], objective="time"))),
    ),
    "inventory": (
        (LIMIT, NEITHER, (TRIPS, Limits(1100, 480))),
        (LIMIT, both(12, 7)), (cap(WIDER, 5), both(13, 9)),
        (Case(SPLIT), both(8, 6)), (Case(SPLIT, (4, 9, 4)), budget(7)),
        (Case(SPLIT, (6, 6, 6)), both(0, 0)),
    ),
    "reuse": (
        (TRADE, COST, ("Check a budget of $11.", Limits(1100, time=None, objective="cost"))),
        (TRADE, FAST, ("Check a deadline of 7 minutes.", Limits(deadline=420, cost=None, objective="time"))),
        (TRADE, COST, ("Check a budget of $12.", Limits(1200, time=None, objective="cost"))),
        (TRADE, BY_ITEMS, (EITHER[0], replace(EITHER[1], objective=ITEMS))),
    ),
    "clarification": (
        (TRADE, ("Check a budget of $11.", "cost rates"), (MONEY, Limits(1100, time=None))),
        (TRADE, ("Check a deadline of 7 minutes.", "time rates"), (TIME, Limits(deadline=420, cost=None))),
        (TRADE, ("Check a budget of $11 and a deadline of 7 minutes.", "cost and time rates"),
         (f"{MONEY}, {TIME}.", Limits(1100, 420)), EXTEND),
        (TRADE, FAST, ("Check a budget of $11.", "cost rates"), (MONEY, Limits(1100, objective="time"))),
        (TRADE, budget(12), (QUICK, "time rates"), (TIME, Limits(1200, objective="time"))),
    ),
    "scenarios": ((SCENARIO, NEITHER, RAISE), (SCENARIO, NEITHER, EXTEND), (SCENARIO, both(12, 7))),
    "saved": (
        (replace(NAMED, setup=(), saved=(*DECOYS, *SAVED), turns=(None,) * 4), NEITHER, EXTEND),
        (replace(NAMED, setup=("The red box has 0 bolts.",), saved=(*DECOYS, *SAVED[1:]),
                 turns=(1, None, None, None)), EITHER, (CHEAP, Limits(1200, 480, objective="cost"))),
    ),
    "invalid": (
        (SETUP, QUESTION, f"Check a budget of $-1 at {MONEY}."),
        (SETUP, QUESTION, f"Check a budget of $1.001 at {MONEY}."),
        (SETUP, QUESTION, f"Check a deadline of 0.1 seconds at {TIME}."),
        (SETUP, QUESTION, f"Check a deadline of $11 at {TIME}."),
        (SETUP, QUESTION, f"Check a budget of 2 minutes at {MONEY}."),
        (SETUP, QUESTION, TRIPS), (SETUP, QUESTION, budget(9)[0], TRIPS),
    ),
    "expired": (
        (SETUP, QUESTION, PREVIEW, NEITHER[0]), (SETUP, QUESTION, RECORDED, EITHER[0]),
        (SETUP, QUESTION, "Correction: the red box has 3 bolts.", NEITHER[0]),
        (SETUP, QUESTION, "Start over.", NEITHER[0]),
        (SETUP, QUESTION, NEITHER[0], "Start over.", CARGO),
        (SETUP, QUESTION, NEITHER[0], RECORDED, TRIPS),
    ),
    "controls": (
        follow(TRADE, COST), follow(TRADE, FAST), follow(TRADE, COST, TRIP, COMPARE),
        follow(LIMIT, FAST), follow(SCENARIO, COST, TRIP), follow(FIFTH, FAST, BY_ITEMS),
    ),
}


def blocked(client, path, history, text):
    answer, memory = send(client, path, history, text)
    no_write(memory)
    goal = memory.get("goal", {})
    check(answer and goal.get("status") == "blocked" and not memory.get("calculation") and
          not any(k in goal for k in ("options", "limits", "estimate", "transfers", "changes"))
          and "hypothetical" not in memory, f"Expected refusal without a partial plan: {answer}")


def evaluate(client, path, history, case, requests, baseline):
    records = case.inventory()
    before = dict(zip(records, case.projected, strict=True)) if case.projected else records
    turns = case.turns or (1,) * len(records)
    facts = tuple((f"{case.unit} in the {k}", str(v), t) for (k, v), t in zip(records.items(), turns, strict=True))
    possible = feasible_scores(case, before)
    scores = (min(possible), min(possible, key=lambda row: row[::-1]))
    options = [dict(preference=p, steps=n, amount=m) for p, (n, m) in zip(LABELS, scores, strict=True)]
    rules = [dict(place=tuple(records)[i], relation=op, value=v) for i, op, v in case.rules]
    scenario_turn = len(history) - 1 if case.projected else None
    request_turn = len(history) + 1

    def ask(text):
        answer, memory = send(client, path, history, text)
        evidence(memory, facts)
        check(not any(v in answer + json.dumps(memory) for _, v in DECOYS), "Unrelated saved fact exposed")
        return answer, memory

    _, original = ask(case.question)
    prior_steps = original["hypothetical"]["steps"] if case.projected else []
    for text, expected in requests:
        if isinstance(expected, str) and expected.endswith(" rates"):
            answer, memory = send(client, path, history, text)
            no_write(memory)
            check(expected in answer and "?" in answer and not memory.get("calculation")
                  and not memory.get("goal", {}).get("transfers"), "Should request the missing rates")
            continue
        answer, memory = ask(text)
        if case.projected:
            scenario = memory["hypothetical"]
            rows(scenario["changes"], records, before)
            check(scenario["steps"] == prior_steps and scenario["scenario_turn"] == scenario_turn,
                  "Changed earlier scenario steps")
        else:
            check("hypothetical" not in memory, "Checking limits started a preview")
        if not isinstance(expected, Limits):
            # These setups are existing single-metric estimates or priorities.
            if isinstance(expected, Rates):
                check(memory["goal"]["estimate"]["unit"] == expected.unit, "Wrong initial estimate")
            else:
                check(memory["goal"]["preference"] == expected, "Wrong initial priority")
            continue
        selected, limits = expected.evaluate(possible, scores, answer)
        goal = memory["goal"]
        fields = dict(kind="distribution", options=options, limit=case.limit, constraints=rules,
                      unit=case.unit, goal_turn=len(history) - 1, request_turn=request_turn,
                      scenario_turn=scenario_turn)
        if not baseline:
            fields["limits"] = limits
            check("estimate" not in goal, "Stale single-metric estimate")
        check(all(k in goal and goal[k] == v for k, v in fields.items()), f"Wrong audit for {text}: {goal}")
        states, transfers = read_moves(answer, case.unit, before)
        if selected is None:
            check(goal["status"] == "conflict" and not transfers and
                  not any(k in goal for k in ("preference", "amount", "transfers", "changes")) and
                  goal["inputs"] == [dict(place=k, value=v) for k, v in before.items()],
                  f"Conflict exposed a plan: {goal}")
            continue
        final = states[-1]
        amount = sum(move["amount"] for move in transfers)
        check((len(transfers), amount) == scores[LABELS.index(selected)], f"Wrong route: {answer}")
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
        steps = scenario["steps"]
        check(steps[:len(prior_steps)] == prior_steps, "Preview changed earlier steps")
        check(len(steps) == len(prior_steps) + len(transfers), "Wrong preview length")
        for i, (step, move) in enumerate(zip(steps[len(prior_steps):], transfers, strict=True)):
            rows(step["changes"], states[i], states[i + 1])
            check(step["turn"] == len(history) - 1 and step["action"] == "transfer" and
                  step["place"] == move["source"] and step["destination"] == move["destination"] and
                  step["amount"] == move["amount"], "Preview differed from the selected plan")
    answer, memory = ask(RECORDED)
    amounts(answer, case.unit, records, records.values())
    check("hypothetical" not in memory and "goal" not in memory, "Did not return to the records")


def play(client, path, group, script, baseline):
    if group == "controls":
        return previous_case(client, path, "time", script, False)
    profile = client.profile(client.primary)
    check(not profile["facts"], "Expected an empty profile")
    history = []
    if group in ("invalid", "expired"):
        for text in script[:-1]:
            send(client, path, history, text)
        blocked(client, path, history, script[-1])
        blocked(client, path, history, PREVIEW)
    else:
        case, *requests = script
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
        check(not failures and not requests and passed == totals, "Budget and deadline checks failed")


if __name__ == "__main__":
    main()
