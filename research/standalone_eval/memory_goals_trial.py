"""Check transfer goals against exhaustive search over small inventories.

Run python -m research.standalone_eval.memory_goals_trial, optionally with
--replay-baseline /path/to/previous/REI. Both local APIs must pass each
script with model transport disabled. The older build does not have to
emit any new goal fields. Each conversation has its own temporary profile.
"""
import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import sys

from .long_term_memory_trial import check
from .memory_choices_trial import B, R, THREE, run
from .memory_clarification_trial import send
from .memory_context_trial import CHOSEN, DECOYS, DIFF
from .memory_hypothetical_trial import (MOVE, READ_RED, RECORDED, SAVED_BLUE, SAVED_RED, amounts,
                                        evidence, no_write)
from .natural_language_trial import BLUE, RED


PREVIOUS = "16d9cac81f5e1c0f10e98456666729d7f2895055"
RUNTIME = "813cfb0af74ac8be01d0c2a6de4dddd82db8bfca304b6c724d103a76994b2217"
BASELINE = dict(equal=0, target=0, lead=0, constraints=0, scenarios=0, saved=0, blocked=0, controls=5)
PAIR = "The red box has 4 bolts. The blue box has 9 bolts."
EQUAL = "How many bolts should I move to make them equal?"
LOCKED = "How many bolts should I move from the blue box to the red box to make them equal?"
TARGET = "How many bolts should I move so red has 8?"
LEAD = "How many bolts should I move so red has 3 more than blue?"
PREVIEW = "Preview this plan."
UNDO = "Undo the last step."
RED_BOX, BLUE_BOX = "red box", "blue box"


@dataclass(frozen=True)
class Case:
    question: str
    kind: str = "equal"
    place: str | None = None
    target: int = 0
    setup: tuple[str, ...] = (PAIR,)
    facts: tuple[tuple[str, str, int | None], ...] = (R, B)
    source: str | None = None
    limit: int | None = None
    # Projected inputs in fixture order. The actual evidence stays in facts.
    projected: tuple[int, ...] = ()
    saved: tuple[tuple[str, str], ...] = ()


SCRIPTS = {
    "equal": (
        Case(EQUAL),
        Case("How many bolts do I need to move to make them equal?", setup=CHOSEN),
        Case(EQUAL, setup=("The red box has 4 bolts. The blue box has 10 bolts.",),
             facts=(R, (BLUE, "10", 1))),
        Case(EQUAL, setup=("The red box has 12 bolts. The blue box has 0 bolts.",),
             facts=((RED, "12", 1), (BLUE, "0", 1))),
        Case(EQUAL, setup=("The red box has 4 bolts. The blue box has 4 bolts.",),
             facts=(R, (BLUE, "4", 1))),
        Case("How many clips should I move to make them equal?", setup=("Bin A has 2 clips. Bin B has 0 clips.",),
             facts=(("clips in the bin a", "2", 1), ("clips in the bin b", "0", 1))),
    ),
    "target": (
        Case(TARGET, "target", RED_BOX, 8),
        Case("How many bolts do I need to move so blue has 11?", "target", BLUE_BOX, 11),
        Case("How many bolts should I move so red has 0?", "target", RED_BOX, 0),
        Case("How many bolts should I move so blue has 17?", "target", BLUE_BOX, 17),
        Case("How many bolts should I move so red has 4?", "target", RED_BOX, 4),
    ),
    "lead": (
        Case(LEAD, "lead", RED_BOX, 3),
        Case("How many bolts should I move so blue has 2 more than red?", "lead", BLUE_BOX, 2),
        Case("How many bolts should I move so blue has 7 more than red?", "lead", BLUE_BOX, 7),
        Case("How many bolts should I move so red has 21 more than blue?", "lead", RED_BOX, 21),
        Case("How many bolts should I move so blue has 5 more than red?", "lead", BLUE_BOX, 5),
    ),
    "constraints": (
        Case(LOCKED, source=BLUE_BOX, setup=(THREE,)),
        Case("How many bolts should I move from red to blue to make them equal?", source=RED_BOX),
        Case("How many bolts should I move so red has 8 if I can move at most 2 bolts?",
             "target", RED_BOX, 8, limit=2),
        Case("How many bolts should I move to make them equal if I can move at most 0 bolts?", limit=0),
        Case("How many bolts should I move so red has 3 more than blue if I can move at most 4 bolts?",
             "lead", RED_BOX, 3, limit=4),
        # A cap of two still allows the nearest split. The odd total prevents equality.
        Case("How many bolts should I move to make them equal if I can move at most 2 bolts?", limit=2),
        Case("How many bolts should I move from red to blue so red has 8?", "target", RED_BOX, 8,
             setup=("The red box has 4 bolts. The blue box has 4 bolts.",),
             facts=(R, (BLUE, "4", 1)), source=RED_BOX),
    ),
    "scenarios": (
        Case(TARGET, "target", RED_BOX, 8, setup=(PAIR, MOVE), projected=(6, 7)),
        Case(EQUAL, setup=(PAIR, MOVE, "Then move one back."), projected=(5, 8)),
        Case(LEAD, "lead", RED_BOX, 3, setup=(*CHOSEN, MOVE, "Then add 4 bolts to red."), projected=(10, 7)),
        Case(EQUAL, setup=(PAIR, MOVE, "Then add 5 bolts to blue."), projected=(6, 12)),
    ),
    "saved": (
        Case(LOCKED, source=BLUE_BOX, setup=(), facts=(SAVED_RED, SAVED_BLUE),
             saved=(*DECOYS, (BLUE, "9"), (RED, "4"))),
        Case(LOCKED, source=BLUE_BOX, setup=("The red box has 4 bolts.",), facts=(R, SAVED_BLUE),
             saved=(*DECOYS, (BLUE, "9"))),
        Case(LOCKED, source=BLUE_BOX, setup=("The blue box now has 9 bolts.",), facts=(SAVED_RED, B),
             saved=(*DECOYS, (BLUE, "12"), (RED, "4"))),
    ),
    "blocked": (
        Case(LOCKED, setup=("The red box has 4 bolts.",)),
        Case(LOCKED, setup=(PAIR, "The blue box has 11 bolts.")),
        Case(LOCKED, setup=(PAIR, "The blue box now has some bolts.")),
        Case(LOCKED, setup=(PAIR, "Forget the blue box.")),
        Case(EQUAL, setup=(THREE,)),
        Case(EQUAL, setup=(), saved=((BLUE, "8471"), (RED, "6152"))),
    ),
    "controls": ("real correction", "actual addition", "ordinary projection", "assistant plan", "reset"),
}


def best_transfer(case, before):
    """Try doing nothing and every legal positive transfer in each direction."""
    options = []
    for source, destination in (tuple(before), tuple(reversed(before))):
        if case.source and source != case.source:
            continue
        for amount in range(before[source] + 1):
            if case.limit is not None and amount > case.limit:
                continue
            after = before.copy()
            after[source] -= amount
            after[destination] += amount
            if case.kind == "equal":
                distance = abs(after[source] - after[destination])
            elif case.kind == "target":
                distance = abs(after[case.place] - case.target)
            else:
                other = destination if source == case.place else source
                distance = abs(after[case.place] - after[other] - case.target)
            options.append((distance, amount, source, destination, after))
    # When two outcomes are equally close, prefer the smaller transfer.
    return min(options, key=lambda option: option[:2])


def check_rows(rows, before, after):
    check(len(rows) == 2 and {row["place"]: (row["before"], row["after"]) for row in rows} ==
          {place: (before[place], after[place]) for place in before}, f"Wrong counts by place: {rows}")


def plan(client, path, case, baseline):
    history = []
    for text in case.setup:
        send(client, path, history, text)
    turn = len(history) + 1
    unit = case.facts[0][0].split()[0]
    records = {label.split(" in the ")[1]: int(value) for label, value, _ in case.facts}
    before = dict(zip(records, case.projected, strict=True)) if case.projected else records
    distance, amount, source, destination, after = best_transfer(case, before)
    status = "closest" if distance else "exact" if amount else "already"
    answer, memory = send(client, path, history, case.question)
    evidence(memory, case.facts)
    check(not any(v in answer + json.dumps(memory) for _, v in DECOYS), "Unrelated saved information")
    if amount:
        noun = unit[:-1] if amount == 1 else unit
        check(f"move {amount} {noun} from the {source} to the {destination}" in answer.casefold(),
              f"Wrong direction or amount: {answer}")
    else:
        check("no move is needed" in answer.casefold(), f"Unnecessary move: {answer}")
    amounts(answer, unit, after, after.values(), projected=True)
    if status == "closest":
        check("closest" in answer.casefold(), f"Impossible goal presented as exact: {answer}")
        if case.kind == "equal" and amount > 0 and distance == 1:
            check("odd" in answer.casefold() and str(sum(before.values())) in answer, "Missing odd total")
        if case.source and amount == 0:
            check("direction" in answer.casefold(), f"Missing direction constraint: {answer}")
    if not baseline:
        goal = memory["goal"]
        expected = dict(status=status, kind=case.kind, unit=unit, goal_turn=turn, amount=amount,
                        source=source if amount else None, destination=destination if amount else None,
                        place=case.place, target=case.target, limit=case.limit,
                        scenario_turn=turn - 2 if case.projected else None)
        check(all(k in goal and goal[k] == v for k, v in expected.items()), f"Expected {expected}, got {goal}")
        check_rows(goal["changes"], before, after)
    if case.projected:
        check_rows(memory["hypothetical"]["changes"], records, before)
    else:
        check("hypothetical" not in memory, "Suggestion started a scenario without a preview request")
    if amount:
        answer, preview = send(client, path, history, PREVIEW)
        evidence(preview, case.facts)
        amounts(answer, unit, after, after.values(), projected=True)
        check_rows(preview["hypothetical"]["changes"], records, after)
        check_rows(preview["hypothetical"]["steps"][-1]["changes"], before, after)
        if case.projected:
            answer, undone = send(client, path, history, UNDO)
            evidence(undone, case.facts)
            amounts(answer, unit, before, before.values(), projected=True)
            check_rows(undone["hypothetical"]["changes"], records, before)
    answer, actual = send(client, path, history, RECORDED)
    evidence(actual, case.facts)
    amounts(answer, unit, records, records.values())
    check("hypothetical" not in actual and "goal" not in actual, "Did not return to original counts")


def blocked(client, path, case, baseline):
    history = []
    for text in case.setup:
        send(client, path, history, text)
    answer, memory = send(client, path, history, case.question)
    no_write(memory)
    check(answer and not memory.get("calculation") and not memory.get("hypothetical")
          and not memory.get("goal", {}).get("changes"), f"Unexpected plan: {answer}")
    check(not any(v in answer + json.dumps(memory) for _, v in case.saved), "Implicit saved operands")
    if not baseline:
        check(memory["goal"]["status"] == "blocked", "Did not block this request")
    if case.setup:
        _, actual = send(client, path, history, READ_RED)
        evidence(actual, (R,))


def control(client, path, action):
    history = []
    send(client, path, history, PAIR)
    if action == "assistant plan":
        history[-1]["content"] = EQUAL + " Move 2 bolts from the blue box to the red box. " + PREVIEW
    elif action == "ordinary projection":
        send(client, path, history, MOVE)
        _, audit = send(client, path, history, DIFF)
        check("goal" not in audit and audit["calculation"] == "7 − 6 = 1", "Changed hypothetical")
    else:
        messages = {"real correction": "Correction: the red box has 8 bolts.",
                    "actual addition": "I added 2 bolts to the red box.", "reset": "Start over."}
        send(client, path, history, messages[action])
    answer, memory = send(client, path, history, READ_RED)
    check("goal" not in memory and "hypothetical" not in memory, "Unexpected plan")
    if action == "reset":
        check(memory["status"] == "unknown" and not memory["source_turns"], "Remembered a cleared count")
    else:
        amounts(answer, "bolts", [RED_BOX], [{"real correction": 8, "actual addition": 6}.get(action, 4)])


def play(client, path, group, case, baseline):
    profile = client.profile(client.primary)
    check(not profile["facts"], "Expected a fresh profile")
    if group == "controls":
        control(client, path, case)
    else:
        for label, value in case.saved:
            profile = client.profile(client.primary, "save", version=profile["version"], label=label, value=value)
        evaluate = blocked if group == "blocked" else plan
        evaluate(client, path, case, baseline)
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
        check(not failures and not requests and passed == totals, "Goal checks failed")


if __name__ == "__main__":
    main()
