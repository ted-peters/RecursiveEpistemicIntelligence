"""Compare inventory priorities on both local Adaptive APIs without a model.

Run python -m research.standalone_eval.memory_preferences_trial. Optionally
supply --replay-baseline /path/to/previous/REI to score the previous release.
Both versions face the same scripts and visible outcome checks. Only the
current version must also expose the new preference and comparison fields.
"""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import re
import sys

from .long_term_memory_trial import check
from .memory_choices_trial import run
from .memory_clarification_trial import send
from .memory_distribution_trial import (ASK, DECOYS, FIVE, HIGH, IS, LOW, PREVIEW, RECORDED, SPLIT, TARGET,
                                        UNDO, Case, RULES, moves, play as previous_case, read_moves,
                                        rows, splits)
from .memory_hypothetical_trial import READ_RED, amounts, evidence, no_write


PREVIOUS = "31cca2bddb2eac065c0e0abd5f4f7afe1e0cf446"
RUNTIME = "05050663c11a8a5b52909e5037647c5b185b46b31cfef84fb77099672dd4f2e4"
BASELINE = dict(direct=0, switches=0, comparisons=0, limits=0, aligned=0, scenarios=0, saved=0,
                expired=0, controls=8)
TRANSFERS, ITEMS = "transfers", "items"
BY_ITEMS = ("I prefer moving fewer items.", ITEMS)
BY_TRANSFERS = ("I prefer fewer transfers.", TRANSFERS)
COMPARE = ("Compare both plans.", None)
QUESTION = ASK + "red has at least 1, blue has at least 2, green has exactly 0 and gold has at least 4?"
BOUNDS = ((0, LOW, 1), (1, LOW, 2), (2, IS, 0), (3, LOW, 4))
TRADE = Case(QUESTION, (0, 5, 2, 1), BOUNDS)
WIDER = Case(QUESTION.replace("at least 4?", "at least 5?"), (0, 6, 3, 1), (*BOUNDS[:-1], (3, LOW, 5)))
FIFTH = Case(ASK + "red has at most 5, blue has exactly 3, green has exactly 0, gold has at least 6 "
             "and black has exactly 1?", (2, 1, 3, 1, 4),
             ((0, HIGH, 5), (1, IS, 3), (2, IS, 0), (3, LOW, 6), (4, IS, 1)))
CLIPS = replace(TRADE, question=QUESTION.replace("bolts", "clips"), unit="clips")
NAMED = replace(TRADE, question=ASK + "the red box has at least 1, the blue box has at least 2, "
                "the green box has exactly 0 and the gold box has at least 4?")
SAVED = tuple((f"bolts in the {k}", str(v)) for k, v in TRADE.inventory().items())
SETUP = TRADE.messages()[0]
# The preview brings the group to (0, 5, 2, 1). Later changes of preference
# must preserve the original steps and use that projection for both options.
EARLY = replace(TRADE, counts=(2, 4, 1, 1))
SCENARIO = replace(EARLY, setup=(*EARLY.messages(), ASK + "red has 0, blue has 5, green has 2 and gold has 1?",
                                 PREVIEW), projected=TRADE.counts)


def cap(case, value):
    text = case.question[:-1] + f" if I can move at most {value} {case.unit}?"
    return replace(case, question=text, limit=value)


def direct(case, priority, *followups):
    text = case.question[:-1] + f", prioritizing fewer {priority}?"
    return replace(case, question=text), priority, followups


def switch(case, *followups):
    return case, TRANSFERS, followups


SCRIPTS = {
    "direct": (
        direct(TRADE, ITEMS), direct(TRADE, TRANSFERS), direct(WIDER, ITEMS), direct(FIFTH, ITEMS),
        direct(CLIPS, ITEMS),
        (replace(TRADE, question="Prioritize fewer items. " + QUESTION), ITEMS, ()),
    ),
    "switches": (
        switch(TRADE, BY_ITEMS), switch(TRADE, BY_ITEMS, BY_TRANSFERS),
        switch(WIDER, BY_ITEMS, BY_TRANSFERS, BY_ITEMS),
        switch(TRADE, ("Prioritize fewer items.", ITEMS), ("Minimize transfers.", TRANSFERS)),
        switch(TRADE, ("Move as few bolts as possible.", ITEMS)),
        direct(FIFTH, ITEMS, BY_TRANSFERS),
        # A distinct user request after an explicit choice returns to the default.
        switch(TRADE, BY_ITEMS, (QUESTION, TRANSFERS)),
    ),
    "comparisons": (
        switch(TRADE), switch(TRADE, COMPARE), switch(TRADE, BY_ITEMS, COMPARE),
        direct(WIDER, ITEMS, COMPARE, BY_TRANSFERS, COMPARE),
        switch(FIFTH, COMPARE, BY_ITEMS, COMPARE),
    ),
    "limits": (
        direct(cap(TRADE, 5), ITEMS), direct(cap(TRADE, 4), TRANSFERS),
        switch(cap(TRADE, 4), BY_ITEMS, BY_TRANSFERS),
        switch(cap(WIDER, 6), COMPARE, BY_ITEMS),
        direct(cap(WIDER, 7), ITEMS, BY_TRANSFERS),
    ),
    "aligned": (
        direct(Case(SPLIT), ITEMS), switch(Case(TARGET, rules=RULES), COMPARE),
        switch(Case(SPLIT, (4, 9, 4)), BY_ITEMS, COMPARE),
        switch(Case(SPLIT, (6, 6, 6)), BY_TRANSFERS, BY_ITEMS),
        direct(Case(FIVE, (0, 0, 10, 0, 0)), ITEMS, BY_TRANSFERS),
    ),
    "scenarios": (
        switch(SCENARIO, BY_ITEMS, COMPARE), direct(SCENARIO, ITEMS, BY_TRANSFERS),
        switch(cap(SCENARIO, 4), BY_TRANSFERS),
    ),
    "saved": (
        switch(replace(NAMED, setup=(), saved=(*DECOYS, *SAVED), turns=(None,) * 4), BY_ITEMS, COMPARE),
        direct(replace(NAMED, setup=("The red box has 0 bolts.",), saved=(*DECOYS, *SAVED[1:]),
                       turns=(1, None, None, None)), ITEMS, BY_TRANSFERS),
        switch(replace(TRADE, saved=DECOYS), BY_ITEMS, BY_TRANSFERS),
    ),
    "expired": (
        (SETUP, QUESTION, PREVIEW),
        (SETUP, QUESTION, "Correction: the red box has 3 bolts."),
        (SETUP, QUESTION, RECORDED),
        (SETUP, QUESTION, READ_RED),
        (SETUP, cap(TRADE, 3).question),
        (SETUP, "Forget the green box.", QUESTION),
        (SETUP, QUESTION, "Start over."),
        # Also check for reuse when a different inventory follows the reset.
        (SETUP, QUESTION, "Start over.", "The yellow box has 1 bolt."),
    ),
    # Old tasks intentionally scored without requiring any new comparison.
    "controls": ("real correction", "actual addition", "ordinary projection", "reset",
                 "pair goal", "pair conflict", WIDER, Case(SPLIT)),
}


def feasible(after, rules):
    if not rules:
        return max(after) - min(after) <= 1
    return all({"at_least": after[i] >= count, "at_most": after[i] <= count,
                "exactly": after[i] == count}[op] for i, op, count in rules)


def optima(case, before):
    """Try every final split and use the independent recursive donor search."""
    results = set()
    for after in splits(sum(before.values()), len(before)):
        if not feasible(after, case.rules):
            continue
        delta = tuple(b - a for a, b in zip(before.values(), after, strict=True))
        amount = sum(d for d in delta if d > 0)
        if case.limit is None or amount <= case.limit:
            results.add((moves(delta), amount))
    return {TRANSFERS: min(results), ITEMS: min(results, key=lambda score: score[::-1])}


def explanation(answer, scores, preference, unit):
    """Require both figures and the direction of the tradeoff in the visible reply."""
    text = answer.casefold()
    (few, heavy), (many, light) = scores[TRANSFERS], scores[ITEMS]
    if few == many:
        check("both priorities" in text and "same plan" in text, f"Missing agreement: {answer}")
        return
    for name, (n, amount) in scores.items():
        label = "shortest plan" if name == TRANSFERS else "fewest items"
        check(re.search(rf"\b{label}[^.]*\b{n} transfers? and moves {amount} {unit}\b", text),
              f"Missing comparison for {n} transfers and {amount} {unit}: {answer}")
    extra, saved = many - few, heavy - light
    noun = unit[:-1] if saved == 1 else unit
    if preference == ITEMS:
        terms = (f"{saved} fewer {noun}", f"{extra} extra transfer")
    else:
        terms = (f"saves {extra} transfer", f"{saved} extra {noun}")
    check(all(term in text for term in terms), f"Incorrect advantage: {answer}")


def evaluate(client, path, history, case, preference, followups, baseline):
    records = case.inventory()
    before = dict(zip(records, case.projected, strict=True)) if case.projected else records
    turns = case.turns or (1,) * len(records)
    facts = tuple((f"{case.unit} in the {k}", str(v), t) for (k, v), t in zip(records.items(), turns, strict=True))
    rules = [dict(place=tuple(records)[i], relation=op, value=v) for i, op, v in case.rules]
    scores = optima(case, before)
    options = [dict(preference=key, steps=n, amount=amount) for key, (n, amount) in scores.items()]
    scenario_turn = len(history) - 1 if case.projected else None

    def ask(text):
        answer, memory = send(client, path, history, text)
        evidence(memory, facts)
        check(not any(v in answer + json.dumps(memory) for _, v in DECOYS), "Unrelated saved fact exposed")
        return answer, memory

    prior_steps = None
    for index, (text, selection) in enumerate(((case.question, preference), *followups)):
        preference = selection or preference
        if text == case.question:
            request_turn = len(history) + 1
        answer, memory = ask(text)
        states, transfers = read_moves(answer, case.unit, before)
        final = states[-1]
        amount = sum(move["amount"] for move in transfers)
        check((len(transfers), amount) == scores[preference], f"Wrong priority for {text}: {answer}")
        check(feasible(tuple(final.values()), case.rules), f"Violated requirement: {answer}")
        amounts(answer, case.unit, final, final.values(), projected=True)
        # First give both runtimes the ordinary P15 setup. The follow-up
        # response, or a single explicit request, must explain both options.
        if index or not followups:
            explanation(answer, scores, preference, case.unit)
        if case.projected:
            scenario = memory["hypothetical"]
            rows(scenario["changes"], records, before)
            if prior_steps is None:
                prior_steps = scenario["steps"]
            check(scenario["steps"] == prior_steps and scenario["scenario_turn"] == scenario_turn,
                  "Preference changed scenario history")
        else:
            check("hypothetical" not in memory, "Changing priorities added a preview")
        if not baseline:
            goal = memory["goal"]
            expected = dict(kind="distribution", mode="constraints" if rules else "equal",
                            goal_turn=len(history) - 1, request_turn=request_turn, scenario_turn=scenario_turn,
                            preference=preference, options=options, amount=amount, unit=case.unit,
                            limit=case.limit, constraints=rules, transfers=transfers)
            check(all(k in goal and goal[k] == v for k, v in expected.items()), f"Wrong preference audit: {goal}")
            rows(goal["changes"], before, final)

    if transfers:
        answer, preview = ask(PREVIEW)
        amounts(answer, case.unit, final, final.values(), projected=True)
        scenario = preview["hypothetical"]
        rows(scenario["changes"], records, final)
        steps, old = scenario["steps"], prior_steps or []
        check(len(steps) == len(old) + len(transfers) and steps[:len(old)] == old, "Wrong preview sequence")
        for i, step in enumerate(steps[len(old):]):
            rows(step["changes"], states[i], states[i + 1])
            check(step["turn"] == len(history) - 1, "Incorrect preview turn")
        if len(steps) > 1:
            answer, undone = ask(UNDO)
            amounts(answer, case.unit, before, states[-2].values(), projected=True)
            check(undone["hypothetical"]["steps"] == steps[:-1], "Undo changed other steps")
    answer, actual = ask(RECORDED)
    amounts(answer, case.unit, records, records.values())
    check("hypothetical" not in actual and "goal" not in actual, "Failed to return to the records")


def play(client, path, group, script, baseline):
    if group == "controls":
        return previous_case(client, path, "routing" if isinstance(script, Case) else group, script, baseline)
    profile = client.profile(client.primary)
    check(not profile["facts"], "Expected fresh profile")
    history = []
    if group == "expired":
        for text in script:
            send(client, path, history, text)
        for text in (BY_ITEMS[0], PREVIEW):
            answer, memory = send(client, path, history, text)
            no_write(memory)
            goal = memory.get("goal", {})
            check(answer and not memory.get("calculation") and not goal.get("changes")
                  and not goal.get("options") and not goal.get("transfers"), "Revived an expired plan")
            if not baseline:
                check(goal.get("status") == "blocked", f"Expired request not rejected: {answer}")
    else:
        case, priority, followups = script
        for label, value in case.saved:
            profile = client.profile(client.primary, "save", version=profile["version"], label=label, value=value)
        for text in case.messages():
            send(client, path, history, text)
        evaluate(client, path, history, case, priority, followups, baseline)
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
        check(not failures and not requests and passed == totals, "Preference checks failed")


if __name__ == "__main__":
    main()
