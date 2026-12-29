"""Exercise sequences of imagined changes through both local Adaptive APIs.

Run python -m research.standalone_eval.memory_scenario_steps_trial. Use
--replay-baseline /path/to/previous/REI for the same user messages and
visible outcomes without requiring the new step trail. The shared runner
blocks model requests and gives each conversation an isolated profile.
"""
import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

from .long_term_memory_trial import check
from .memory_choices_trial import B, MIXED, R, THREE, run
from .memory_clarification_trial import send
from .memory_context_trial import CHOSEN, DECOYS, DIFF, EACH, TOGETHER, expected
from .memory_hypothetical_trial import (ADD, FEWER, MORE, MOVE, OPERATIONS, PROJECTED_RED, READ_BLUE,
                                        RECORDED, SAVED_BLUE, SAVED_RED, SHORT, amounts, evidence, no_write)
from .natural_language_trial import BLUE, RED


PREVIOUS = "68fd2d062df1d5be7b5ea069a8ae38b72e69e416"
RUNTIME = "6a7363ebfc1e1d8409f12c3f37df9b8d28ca5b35f03a47ef2806606dfcc125f6"
BASELINE = dict(transfers=0, changes=0, comparisons=0, undo=0, blocked=0, saved=0, controls=6)


@dataclass(frozen=True)
class Step:
    text: str
    # Hand-calculated outcomes in the original row order. An empty tuple
    # means the attempted step must be refused without losing the last one.
    after: tuple[int, ...] = ()


@dataclass(frozen=True)
class Case:
    script: tuple[Step | str, ...]
    setup: tuple[str, ...] = (THREE,)
    facts: tuple[tuple[str, str, int | None], ...] = (B, R)
    saved: tuple[tuple[str, str], ...] = ()


START = Step(MOVE, (7, 6))
BACK = Step("Then move one bolt back.", (8, 5))
PLUS = Step("Then add three bolts to red.", (7, 9))
MINUS = Step("Then remove two bolts from blue.", (5, 9))
SINGLE = Step(ADD, (6,))
UNDO, REWIND = "Undo the last step.", "Go back one step."
FIRST, SECOND = "What changed since step 1?", "What changed since step 2?"
ORDINAL = "What changed since the first step?"
COMPARE = {FIRST: 1, ORDINAL: 1, SECOND: 2}
SCRIPTS = {
    "transfers": (
        Case((Step(SHORT, (7, 6)), BACK, MORE, DIFF, TOGETHER), CHOSEN),
        Case((START, DIFF, Step("Then move three bolts from red to blue.", (10, 3)),
              Step("Then move one bolt back.", (9, 4)), EACH)),
        # This is possible only because red gained two in step one.
        Case((START, Step("What if I then moved six bolts from red to blue?", (13, 0)), FEWER, TOGETHER)),
        Case((Step("What if I moved 2 clips from bin A to bin B?", (0, 2)),
              Step("Then move 1 clip back.", (1, 1)), MORE, DIFF),
             ("Bin A has 2 clips. Bin B has 0 clips. Bin C has 80 clips.",),
             (("clips in the bin a", "2", 1), ("clips in the bin b", "0", 1))),
    ),
    "changes": (
        Case((START, PLUS, MINUS, PROJECTED_RED, FEWER, DIFF, TOGETHER), (MIXED,)),
        Case((START, Step("Then add one bolt to the red box.", (7, 7)), MORE, DIFF)),
        Case((Step(ADD, (6, 9)), Step("Then move five bolts from red to blue.", (1, 14)), EACH),
             CHOSEN, (R, B)),
        Case((SINGLE, Step("Then remove six bolts from red.", (0,)),
              Step("Then add a bolt to red.", (1,)), PROJECTED_RED), facts=(R,)),
    ),
    "comparisons": (
        Case((START, BACK, FIRST, DIFF)),
        Case((START, PLUS, ORDINAL, MINUS, SECOND, FIRST, TOGETHER)),
        Case((SINGLE, Step("Then remove two bolts from red.", (4,)), FIRST), facts=(R,)),
        Case((START, Step("Then move two bolts back.", (9, 4)), FIRST, EACH)),
    ),
    "undo": (
        Case((START, BACK, UNDO, DIFF, TOGETHER)),
        Case((START, PLUS, MINUS, REWIND, UNDO, BACK, FIRST)),
        Case((START, PLUS, UNDO, UNDO)),
        Case((SINGLE, Step("Then add 4 bolts to the red box.", (10,)), UNDO,
              Step("Then remove 5 bolts from red.", (1,))), facts=(R,)),
    ),
    "blocked": (
        # Eight is available in the records but not in the projected blue box.
        Case((START, Step("Then move 8 bolts from blue to red."), DIFF, BACK)),
        Case((START, Step("Then move one bolt from blue to green."), EACH, PLUS)),
        Case((START, Step("Then add 2 nuts to red."), TOGETHER, BACK), (MIXED,)),
        Case((START, PLUS, Step("Then move one bolt back."), DIFF, MINUS)),
        Case((SINGLE, Step("Then remove 7 bolts from the red box."), PROJECTED_RED), facts=(R,)),
        Case((START, BACK, Step("What changed since step 8?"), UNDO, EACH)),
    ),
    "saved": (
        Case((START, BACK, FIRST, UNDO), (), (SAVED_BLUE, SAVED_RED), (*DECOYS, (BLUE, "9"), (RED, "4"))),
        Case((START, PLUS, MINUS, TOGETHER), ("The red box has 4 bolts.",), (SAVED_BLUE, R),
             (*DECOYS, (BLUE, "9"))),
        Case((START, BACK, DIFF), ("The blue box now has 9 bolts.",), (B, SAVED_RED),
             (*DECOYS, (BLUE, "12"), (RED, "4"))),
    ),
    "controls": ("restart", "real removal", "correction", "cancel", "assistant step", "start over"),
}


def changes(places, before, after):
    return [dict(place=p, before=a, after=b) for p, a, b in zip(places, before, after, strict=True)]


def step_record(turn, places, before, after):
    """Infer the expected action from the fixture, independently of the reader."""
    delta = [b - a for a, b in zip(before, after, strict=True)]
    transfer = all(delta) and sum(delta) == 0
    index = delta.index(min(delta)) if transfer else next(i for i, value in enumerate(delta) if value)
    action = "transfer" if transfer else "add" if delta[index] > 0 else "remove"
    return dict(turn=turn, action=action, amount=abs(delta[index]), place=places[index],
                changes=changes(places, before, after))


def comparison(answer, memory, unit, places, start, end):
    equations = []
    for place, a, b in zip(places, start, end, strict=True):
        n = abs(b - a)
        if n:
            direction = "more" if b > a else "fewer"
            phrase = f"{place} would have {n} {direction} {unit[:-1] if n == 1 else unit} ({a} to {b})"
        else:
            phrase = f"{place} would still have {b} {unit[:-1] if b == 1 else unit}"
        check(phrase in answer.casefold(), f"Expected {phrase}, got {answer}")
        equations.append(f"{b} − {a} = {b - a}".replace("-", "−"))
    check(memory.get("calculation") == " · ".join(equations), "Wrong step comparison arithmetic")


def chain(client, path, case, baseline):
    history, trail = [], []
    for text in case.setup:
        send(client, path, history, text)
    unit = case.facts[0][0].split()[0]
    places = [k.split(" in the ", 1)[1] for k, _, _ in case.facts]
    records = tuple(int(v) for _, v, _ in case.facts)
    values = [records]
    for prompt in (*case.script, RECORDED):
        if prompt == RECORDED and not trail:  # Undoing the first step already returned to the records.
            break
        text = prompt.text if isinstance(prompt, Step) else prompt
        turn = len(history) + 1
        answer, memory = send(client, path, history, text)
        check(not any(v in answer + json.dumps(memory) for _, v in DECOYS), "Unrelated saved fact exposed")
        if isinstance(prompt, Step):
            if not prompt.after:
                no_write(memory)
                refused = memory.get("hypothetical", {})
                check("unchanged" in answer.casefold() and not memory.get("calculation") and not refused.get("changes"),
                      f"Unexpected result for {text}")
                if not baseline:
                    check(refused.get("status") == "blocked", f"Did not refuse {text}")
                continue
            trail.append(step_record(turn, places, values[-1], prompt.after))
            values.append(prompt.after)
        elif text in (UNDO, REWIND):
            trail.pop()
            values.pop()
        evidence(memory, case.facts)
        if text == RECORDED or not trail:
            check("hypothetical" not in memory, "Did not leave the scenario")
            amounts(answer, unit, places, records)
            continue
        after = values[-1]
        if text in COMPARE:
            check(f"step {COMPARE[text]} to step {len(trail)}" in answer, "Wrong comparison steps")
            comparison(answer, memory, unit, places, values[COMPARE[text]], after)
        elif text == PROJECTED_RED:
            amounts(answer, unit, ["red box"], [after[places.index("red box")]], projected=True)
        elif text in OPERATIONS and text != EACH:
            calculation, words = expected(OPERATIONS[text], places, unit, after)
            check(all(re.search(rf"\b{re.escape(w)}\b", answer, re.I) for w in words), f"Wrong {text}: {answer}")
            check(memory.get("calculation") == calculation, f"Expected {calculation}")
        else:
            amounts(answer, unit, places, after, projected=True)
        if not baseline:
            last = trail[-1]
            required = dict(status="projected", unit=unit, scenario_turn=last["turn"], steps=trail,
                            action=last["action"], amount=last["amount"], changes=changes(places, records, after))
            if text in COMPARE:
                required["compare_step"] = COMPARE[text]
            trial = memory["hypothetical"]
            check(all(trial.get(k) == v for k, v in required.items()), f"Incorrect trail for {text}: {trial}")


def control(client, path, action, baseline):
    if action == "restart":
        # This second proposal is possible only from the actual count of nine.
        chain(client, path, Case((Step("What if I moved eight bolts from blue to red?", (1, 12)), DIFF),
                                 (THREE, MOVE)), baseline)
        return
    history = []
    for text in (THREE, MOVE):
        send(client, path, history, text)
    if action == "assistant step":
        history[-1]["content"] = BACK.text
        _, memory = send(client, path, history, DIFF)
        check(memory.get("calculation") == "7 − 6 = 1", "Used an assistant proposal")
    else:
        message = {"real removal": "I removed three bolts from the blue box.",
                   "correction": "Correction: the blue box has 12 bolts.",
                   "cancel": "Cancel.", "start over": "Start over."}
        _, memory = send(client, path, history, message[action])
        check("hypothetical" not in memory, "Unexpected projection")
    answer, memory = send(client, path, history, READ_BLUE)
    check("hypothetical" not in memory, "Did not return to the records")
    if action == "start over":
        check(memory["status"] == "unknown" and not memory["source_turns"], "A cleared value survived")
    else:
        value = {"real removal": 6, "correction": 12}.get(action, 9)
        amounts(answer, "bolts", ["blue box"], [value])


def play(client, path, group, case, baseline):
    profile = client.profile(client.primary)
    check(not profile["facts"], "Expected a fresh profile")
    if group == "controls":
        control(client, path, case, baseline)
    else:
        for label, value in case.saved:
            profile = client.profile(client.primary, "save", version=profile["version"], label=label, value=value)
        chain(client, path, case, baseline)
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
    passed, failures, replies, blocked = run(SCRIPTS, bool(args.replay_baseline), play=play)
    totals = {group: len(scripts) for group, scripts in SCRIPTS.items()}
    report = dict(runtime=runtime, previous_commit=PREVIOUS, baseline_passed=BASELINE,
                  passed=passed, cases=totals, replies=replies, blocked_model_requests=blocked)
    if failures:
        report["failures"] = failures
    print(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False))
    if args.replay_baseline:
        check(passed == BASELINE, "Previous score changed")
    else:
        check(not failures and not blocked and passed == totals, "Scenario step checks failed")


if __name__ == "__main__":
    main()
