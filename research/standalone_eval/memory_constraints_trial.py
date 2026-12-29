"""Check count requirements against every legal transfer on small inventories.

Run python -m research.standalone_eval.memory_constraints_trial, optionally
with --replay-baseline /path/to/previous/REI. Both Adaptive endpoints must
pass each conversation with model transport disabled and isolated profiles.
The previous source is scored without requiring any new metadata.
"""
import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import sys

from .long_term_memory_trial import check
from .memory_choices_trial import B, R, THREE, run
from .memory_clarification_trial import send
from .memory_context_trial import CHOSEN, DECOYS
from .memory_goals_trial import (BLUE_BOX, PAIR, PREVIEW, RED_BOX, UNDO, check_rows, control)
from .memory_hypothetical_trial import (MOVE, READ_RED, RECORDED, SAVED_BLUE, SAVED_RED,
                                        amounts, evidence, no_write)
from .natural_language_trial import BLUE, RED


PREVIOUS = "30ca077109a407ccb238217ba93bdf00b27ea12a"
RUNTIME = "e6a9f333dfa0a783fb06ac717b93bae1d0d1b104636c51bad43282679a794077"
BASELINE = dict(bounds=0, combined=0, conflicts=0, restrictions=0, scenarios=0, saved=0, blocked=6, controls=5)
REVISE = "Use the suggested limits."
ASK = "How many bolts should I move so "
ENOUGH = "red has at least 7 and blue has at least 5?"
SHORT = "red has at least 8 and blue has at least 6?"
NAMED = "How many bolts should I move from the blue box to the red box so "
LOW, HIGH, IS = "at_least", "at_most", "exactly"
MINIMUMS = ((RED_BOX, LOW, 7), (BLUE_BOX, LOW, 5))
SHORTFALL = ((RED_BOX, LOW, 8), (BLUE_BOX, LOW, 6))


@dataclass(frozen=True)
class Case:
    question: str
    rules: tuple[tuple[str, str, int], ...] = ()
    setup: tuple[str, ...] = (PAIR,)
    facts: tuple[tuple[str, str, int | None], ...] = (R, B)
    direction: str | None = None
    limit: int | None = None
    projected: tuple[int, ...] = ()
    saved: tuple[tuple[str, str], ...] = ()


SCRIPTS = {
    "bounds": (
        Case(ASK + ENOUGH, MINIMUMS),
        Case(ASK + "red has at most 2 and blue has at least 10?", ((RED_BOX, HIGH, 2), (BLUE_BOX, LOW, 10))),
        Case(ASK + "blue has at most 8 bolts and red has at most 7 bolts?", ((BLUE_BOX, HIGH, 8), (RED_BOX, HIGH, 7))),
        Case(ASK + "red has at least 4 and blue has at most 9?", ((RED_BOX, LOW, 4), (BLUE_BOX, HIGH, 9))),
        Case(ASK + "red has at least 6?", ((RED_BOX, LOW, 6),), setup=CHOSEN),
        Case(ASK + "blue has at most 0?", ((BLUE_BOX, HIGH, 0),)),
        Case("How many clips should I move so bin A has at least 1 clip and bin B has at least 1 clip?",
             (("bin a", LOW, 1), ("bin b", LOW, 1)), setup=("Bin A has 0 clips. Bin B has 2 clips.",),
             facts=(("clips in the bin a", "0", 1), ("clips in the bin b", "2", 1))),
    ),
    "combined": (
        Case(ASK + "red has exactly 8 and blue has at least 5?", ((RED_BOX, IS, 8), (BLUE_BOX, LOW, 5))),
        Case(ASK + "red has 3 and blue has 10?", ((RED_BOX, IS, 3), (BLUE_BOX, IS, 10))),
        Case(ASK + "red has at least 6 and red has at most 8?", ((RED_BOX, LOW, 6), (RED_BOX, HIGH, 8))),
        Case(ASK + ENOUGH, MINIMUMS, setup=(THREE,)),
        Case("How many bolts do I need to move between red and blue so red has at least 5 and "
             "blue has at most 7 and red has at most 8?",
             ((RED_BOX, LOW, 5), (BLUE_BOX, HIGH, 7), (RED_BOX, HIGH, 8)), setup=(THREE,)),
        Case(ASK + "red has at least 5 and blue has at most 8 and blue has at least 4 and "
             "red has at most 8 and blue has exactly 6 and red has at least 6?",
             ((RED_BOX, LOW, 5), (BLUE_BOX, HIGH, 8), (BLUE_BOX, LOW, 4),
              (RED_BOX, HIGH, 8), (BLUE_BOX, IS, 6), (RED_BOX, LOW, 6))),
    ),
    "conflicts": (
        Case(ASK + SHORT, SHORTFALL),
        Case(ASK + "red has at most 5 and blue has at most 6?", ((RED_BOX, HIGH, 5), (BLUE_BOX, HIGH, 6))),
        Case(ASK + "red has at least 8 and red has at most 5?", ((RED_BOX, LOW, 8), (RED_BOX, HIGH, 5))),
        Case(ASK + "red has 9 and blue has 3?", ((RED_BOX, IS, 9), (BLUE_BOX, IS, 3))),
        Case(ASK + "red has at least 14 and blue has at least 1?", ((RED_BOX, LOW, 14), (BLUE_BOX, LOW, 1))),
        Case(ASK + "red has at least 15 and blue has at least 16?", ((RED_BOX, LOW, 15), (BLUE_BOX, LOW, 16))),
        # Two distinct upper bounds compete with one lower bound. Changing
        # just the lower bound is preferred over relaxing both upper bounds.
        Case(ASK + "red has at least 9 and red has at most 6 and blue has at least 6?",
             ((RED_BOX, LOW, 9), (RED_BOX, HIGH, 6), (BLUE_BOX, LOW, 6))),
    ),
    "restrictions": (
        Case("How many bolts should I move from blue to red so " + ENOUGH, MINIMUMS, direction=BLUE_BOX),
        Case("How many bolts should I move from red to blue so " + ENOUGH, MINIMUMS, direction=RED_BOX),
        Case(ASK + ENOUGH[:-1] + " if I can move at most 3 bolts?", MINIMUMS, limit=3),
        Case(ASK + ENOUGH[:-1] + " if I can move at most 2 bolts?", MINIMUMS, limit=2),
        Case(ASK + SHORT[:-1] + " if I can move at most 0 bolts?", SHORTFALL, limit=0),
        Case(NAMED + "red has at least 9 and blue has at most 5 if I can move at most 3 bolts?",
             ((RED_BOX, LOW, 9), (BLUE_BOX, HIGH, 5)), direction=BLUE_BOX, limit=3),
    ),
    "scenarios": (
        Case(ASK + ENOUGH, MINIMUMS, setup=(PAIR, MOVE), projected=(6, 7)),
        Case(ASK + SHORT, SHORTFALL, setup=(PAIR, MOVE), projected=(6, 7)),
        Case(ASK + ENOUGH, MINIMUMS, setup=(*CHOSEN, MOVE, "Then move one back."), projected=(5, 8)),
        Case(ASK + SHORT, SHORTFALL, setup=(PAIR, MOVE, "Then add 1 bolt to red."), projected=(7, 7)),
    ),
    "saved": (
        Case(NAMED + ENOUGH, MINIMUMS, setup=(), facts=(SAVED_RED, SAVED_BLUE), direction=BLUE_BOX,
             saved=(*DECOYS, (BLUE, "9"), (RED, "4"))),
        Case(NAMED + SHORT, SHORTFALL, setup=("The red box has 4 bolts.",), facts=(R, SAVED_BLUE),
             direction=BLUE_BOX, saved=(*DECOYS, (BLUE, "9"))),
        Case(NAMED + ENOUGH, MINIMUMS, setup=("The blue box now has 9 bolts.",), facts=(SAVED_RED, B),
             direction=BLUE_BOX, saved=(*DECOYS, (BLUE, "12"), (RED, "4"))),
    ),
    "blocked": (
        Case(NAMED + ENOUGH, setup=("The red box has 4 bolts.",)),
        Case(ASK + ENOUGH, setup=(PAIR, "The blue box has 12 bolts.")),
        Case(ASK + ENOUGH, setup=(PAIR, "Forget the blue box.")),
        Case(ASK + "red has at least 7 bolts and blue has at least 5 nuts?"),
        # The confirmed green case is now a positive in memory_distribution_trial.
        # An unconfirmed third count must still block the entire request.
        Case(ASK + "red has at least 7 and blue has at least 5 and gold has at least 1?", setup=(THREE,)),
        Case(ASK + "red has at least 7 and blue has at least 5 or blue has 4?"),
    ),
    "controls": ("real correction", "actual addition", "ordinary projection", "assistant plan", "reset"),
}


def best_splits(case, before):
    """Enumerate transfers, accepting every outcome tied for best score."""
    first, second = before
    choices = []
    for n in range(sum(before.values()) + 1):
        after = {first: n, second: sum(before.values()) - n}
        moved = abs(before[first] - n)
        if case.limit is not None and moved > case.limit:
            continue
        if case.direction and after[case.direction] > before[case.direction]:
            continue
        edits = {}
        for i, (place, relation, value) in enumerate(case.rules):
            actual = after[place]
            if {LOW: actual < value, HIGH: actual > value, IS: actual != value}[relation]:
                edits[i] = actual
        score = len(edits), sum(abs(case.rules[i][2] - v) for i, v in edits.items()), moved
        choices.append((score, edits, after))
    best = min(score for score, _, _ in choices)
    return [(edits, after) for score, edits, after in choices if score == best]


def plan(client, path, history, case, baseline):
    unit = case.facts[0][0].split()[0]
    records = {label.split(" in the ")[1]: int(v) for label, v, _ in case.facts}
    before = dict(zip(records, case.projected, strict=True)) if case.projected else records
    winners = best_splits(case, before)
    rules = [dict(place=p, relation=r, value=v) for p, r, v in case.rules]
    scenario_turn = len(history) - 1 if case.projected else None

    def ask(text):
        answer, audit = send(client, path, history, text)
        evidence(audit, case.facts)
        check(not any(v in answer + json.dumps(audit) for _, v in DECOYS), "Unrelated saved fact exposed")
        return answer, audit

    def advise(text):
        answer, audit = ask(text)
        if scenario_turn:
            check_rows(audit["hypothetical"]["changes"], records, before)
            check(audit["hypothetical"]["scenario_turn"] == scenario_turn, "Plan advanced the scenario")
        else:
            check("hypothetical" not in audit, "Unrequested preview")
        goal = audit.get("goal", {})
        if not baseline:
            required = dict(kind="constraints", goal_turn=len(history) - 1, unit=unit, limit=case.limit,
                            direction=case.direction, constraints=rules, scenario_turn=scenario_turn)
            check(all(k in goal and goal[k] == v for k, v in required.items()), f"Wrong requirements: {goal}")
        return answer, goal

    answer, goal = advise(case.question)
    edits, after = winners[0]
    if edits:
        check("conflict" in answer.casefold() and "change" in answer.casefold(), f"Missing conflict: {answer}")
        check(not goal.get("changes") and "amount" not in goal, "Infeasible goal supplied a transfer")
        if not baseline:
            check(goal["status"] == "conflict", "Failed to identify conflict")
            check(len(goal["inputs"]) == 2 and {r["place"]: r["value"] for r in goal["inputs"]} == before,
                  "Incorrect conflict inputs")
            changed = {a["index"]: a["value"] for a in goal["adjustments"]}
            matches = [(e, a) for e, a in winners if e == changed]
            check(matches and len(changed) == len(goal["adjustments"]), f"Nonminimal revision: {goal}")
            edits, after = matches[0]
        for i, value in edits.items():
            check(rules[i]["place"] in answer.casefold() and str(value) in answer, "Missing proposed limit")
            rules[i]["value"] = value
        answer, goal = advise(REVISE)

    amount = max(before[p] - after[p] for p in before)
    source = max(before, key=lambda p: before[p] - after[p]) if amount else None
    destination = max(before, key=lambda p: after[p] - before[p]) if amount else None
    if amount:
        noun = unit[:-1] if amount == 1 else unit
        check(f"move {amount} {noun} from the {source} to the {destination}" in answer.casefold(),
              f"Wrong transfer: {answer}")
    else:
        check("no move is needed" in answer.casefold(), f"Unnecessary transfer: {answer}")
    amounts(answer, unit, after, after.values(), projected=True)
    if not baseline:
        expected = dict(status="exact" if amount else "already", amount=amount, source=source,
                        destination=destination, target=0, place=None)
        check(all(k in goal and goal[k] == v for k, v in expected.items()), f"Wrong transfer metadata: {goal}")
        check_rows(goal["changes"], before, after)
    if amount:
        answer, preview = ask(PREVIEW)
        amounts(answer, unit, after, after.values(), projected=True)
        check_rows(preview["hypothetical"]["changes"], records, after)
        check_rows(preview["hypothetical"]["steps"][-1]["changes"], before, after)
        if case.projected:
            answer, undone = ask(UNDO)
            amounts(answer, unit, before, before.values(), projected=True)
            check_rows(undone["hypothetical"]["changes"], records, before)
    answer, actual = ask(RECORDED)
    amounts(answer, unit, records, records.values())
    check("hypothetical" not in actual and "goal" not in actual, "Did not return to records")


def play(client, path, group, case, baseline):
    profile = client.profile(client.primary)
    check(not profile["facts"], "Expected an empty profile")
    if group == "controls":
        control(client, path, case)
    else:
        for label, value in case.saved:
            profile = client.profile(client.primary, "save", version=profile["version"], label=label, value=value)
        history = []
        for text in case.setup:
            send(client, path, history, text)
        if group == "blocked":
            answer, memory = send(client, path, history, case.question)
            no_write(memory)
            goal = memory.get("goal", {})
            check(answer and not memory.get("calculation") and not memory.get("hypothetical") and
                  not goal.get("changes") and not goal.get("adjustments"), "Unexpected partial plan")
            if not baseline:
                check(goal.get("status") == "blocked", "Did not reject this request")
            _, actual = send(client, path, history, READ_RED)
            evidence(actual, (R,))
        else:
            plan(client, path, history, case, baseline)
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
        check(not failures and not requests and passed == totals, "Constraint checks failed")


if __name__ == "__main__":
    main()
