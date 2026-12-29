"""Check what-if arithmetic and the original records through both local APIs.

Run python -m research.standalone_eval.memory_hypothetical_trial, optionally
with --replay-baseline /path/to/previous/REI. Each script must pass on both
endpoints, using temporary profiles and blocked model transport. The old
score requires the same visible behavior without the new scenario metadata.
"""
import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

from .learn_and_reason_trial import check_fields
from .long_term_memory_trial import check
from .memory_choices_trial import B, G, MIXED, R, THREE, run
from .memory_clarification_trial import send
from .memory_context_trial import CHOSEN, DECOYS, DIFF, EACH, NAMED, TOGETHER, expected
from .natural_language_trial import BLUE, RED


PREVIOUS = "7325357c3c306a18aae1219f0769b0672c1272d9"
RUNTIME = "32ad59e7c4fb9b6c8679e78c4ad771134c550cf4f439d0a428c0be0b6c9a20d2"
BASELINE = dict(transfers=0, boundaries=0, changes=0, saved=0, revisions=0, blocked=0, controls=5)
MOVE = "What if I moved 2 bolts from the blue box to the red box?"
SHORT = "What if I moved two bolts from blue to red?"
ADD = "What if I added 2 bolts to the red box?"
REMOVE = "What if I removed 3 bolts from the red box?"
MORE, FEWER = "Which would have more?", "Which would have fewer?"
PROJECTED_RED = "How many bolts would the red box have?"
OPERATIONS = {MORE: "greater", FEWER: "lesser", DIFF: "difference", TOGETHER: "total", EACH: "each",
              PROJECTED_RED: "recall"}
RECORDED = "What are the recorded counts?"
READ_BLUE = "How many bolts are in the blue box?"
READ_RED = "How many bolts are in the red box?"
SAVED_BLUE, SAVED_RED = (BLUE, "9", None), (RED, "4", None)


@dataclass(frozen=True)
class Case:
    before: tuple[str, ...]
    question: str
    amount: int
    # Independent recorded inputs, source first. None denotes a saved value.
    facts: tuple[tuple[str, str, int | None], ...]
    followups: tuple[str, ...] = ()
    action: str = "transfer"
    saved: tuple[tuple[str, str], ...] = ()


SCRIPTS = {
    "transfers": (
        Case(CHOSEN, SHORT, 2, (B, R), (MORE, DIFF, TOGETHER, EACH, PROJECTED_RED)),
        Case((THREE,), MOVE, 2, (B, R), (DIFF, FEWER)),
        Case((THREE, NAMED), "What if I moved 3 bolts from red to blue?", 3, (R, B), (MORE, EACH)),
        Case((MIXED,), "What if I moved 3 bolts from the green box to the red box?", 3, (G, R), (MORE, DIFF)),
        Case(("The blue box has 9 bolts.", "The red box has 4 bolts."), MOVE, 2,
             (B, (RED, "4", 3)), (TOGETHER,)),
    ),
    "boundaries": (
        Case(("The blue box has 8 bolts. The red box has 4 bolts.",), MOVE, 2,
             ((BLUE, "8", 1), R), (MORE, DIFF)),
        Case((THREE,), "What if I moved 9 bolts from the blue box to the red box?", 9, (B, R), (FEWER, DIFF)),
        Case(("Bin A has 2 clips. Bin B has 0 clips. Bin C has 80 clips.",),
             "What if I moved 1 clip from bin A to bin B?", 1,
             (("clips in the bin a", "2", 1), ("clips in the bin b", "0", 1)), (EACH, TOGETHER)),
    ),
    "changes": (
        Case((THREE,), ADD, 2, (R,), action="add"),
        Case((THREE,), REMOVE, 3, (R,), action="remove"),
        Case(CHOSEN, ADD, 2, (R, B), (MORE, DIFF, TOGETHER), "add"),
        Case(CHOSEN, REMOVE, 3, (R, B), (FEWER, TOGETHER), "remove"),
    ),
    "saved": (
        Case((), MOVE, 2, (SAVED_BLUE, SAVED_RED), (MORE, DIFF), saved=(*DECOYS, (BLUE, "9"), (RED, "4"))),
        Case(("The red box has 4 bolts.",), MOVE, 2, (SAVED_BLUE, R), (EACH, TOGETHER),
             saved=(*DECOYS, (BLUE, "9"))),
        Case(("The blue box now has 9 bolts.",), MOVE, 2, (B, SAVED_RED), (DIFF,),
             saved=(*DECOYS, (BLUE, "12"), (RED, "4"))),
    ),
    "revisions": (
        # A new hypothetical starts from the recorded inputs, even if the
        # preceding scenario would have left too few bolts to make the move.
        Case((THREE, MOVE), "What if I moved 8 bolts from the blue box to the red box?", 8, (B, R), (MORE,)),
        Case((THREE, MOVE, "Correction: the red box has 6 bolts."), MOVE, 2, (B, (RED, "6", 5)), (DIFF,)),
        Case((THREE, MOVE, READ_BLUE), MOVE, 2, (B, R), (EACH,)),
    ),
    "blocked": (
        ((THREE,), "What if I moved 10 bolts from the blue box to the red box?", B),
        ((THREE,), "What if I removed 5 bolts from the red box?", R),
        (("The blue box has 9 bolts.",), MOVE, B),
        (("The red box has 4 bolts.", "The blue box has some bolts."), MOVE, R),
        ((THREE, "The blue box has 10 bolts."), MOVE, R),
        ((THREE, "Forget the red box."), MOVE, B),
    ),
    "controls": ("real addition", "real removal", "assistant scenario", "quoted text", "start over"),
}


def no_write(memory):
    check(not any(memory.get(k) for k in ("learned", "save_candidate", "save_candidates")),
          "An imagined change was learned or offered for saving")


def evidence(memory, facts):
    check_fields(memory["facts"], facts, set())
    turns = sorted({n for _, _, n in facts if n is not None})
    saved = sorted(k for k, _, n in facts if n is None)
    check(memory["source_turns"] == turns and sorted(memory["saved_sources"]) == saved,
          "Wrong recorded sources")
    no_write(memory)


def amounts(answer, unit, places, values, *, projected=False):
    for place, value in zip(places, values, strict=True):
        noun = unit[:-1] if value == 1 else unit
        verb = "would have" if projected else "has"
        check(re.search(rf"\b{re.escape(place)} {verb} {value} {noun}\b", answer, re.I),
              f"Expected {place} with {value} {noun}, got {answer}")


def project(client, path, case, baseline):
    history = []
    for text in case.before:
        answer, memory = send(client, path, history, text)
        if text == READ_BLUE:
            evidence(memory, (B,))
            check("9 bolts" in answer and "hypothetical" not in memory, "Explicit lookup used the projection")
    turn = len(history) + 1
    labels = [k.split(" in the ", 1) for k, _, _ in case.facts]
    unit, places = labels[0][0], [p for _, p in labels]
    before = [int(v) for _, v, _ in case.facts]
    after = before.copy()
    after[0] += case.amount if case.action == "add" else -case.amount
    if case.action == "transfer":
        after[1] += case.amount
    changes = [dict(place=p, before=a, after=b) for p, a, b in zip(places, before, after, strict=True)]
    for text in (case.question, *case.followups):
        answer, memory = send(client, path, history, text)
        evidence(memory, case.facts)
        check(re.search(r"\b(scenario|hypothetical|would|what if)\b", answer, re.I), "Unmarked hypothetical")
        operation = "hypothetical" if text == case.question else OPERATIONS[text]
        if operation in ("hypothetical", "each"):
            amounts(answer, unit, places, after, projected=True)
            if operation == "hypothetical":
                for start, end in zip(before, after, strict=True):
                    if start != end:
                        sign = "+" if end > start else "−"
                        equation = f"{start} {sign} {case.amount} = {end}"
                        check(equation in memory.get("calculation", ""), f"Missing calculation {equation}")
        elif operation == "recall":
            amounts(answer, unit, ["red box"], [after[places.index("red box")]], projected=True)
        else:
            calculation, words = expected(operation, places, unit, after)
            check(all(re.search(rf"\b{re.escape(w)}\b", answer, re.I) for w in words), f"Wrong {operation}: {answer}")
            check(memory.get("calculation") == calculation, f"Expected {calculation}")
        if not baseline:
            check(memory["operation"] == operation, f"Wrong operation for {text}")
            scenario = memory["hypothetical"]
            required = dict(status="projected", scenario_turn=turn, unit=unit, action=case.action,
                            amount=case.amount, changes=changes)
            check(all(scenario.get(k) == v for k, v in required.items()), f"Incorrect scenario: {scenario}")
            check([f["label"] for f in memory["facts"]] == [k for k, _, _ in case.facts],
                  "The recorded inputs and proposed values use different orders")
        if case.saved:
            check(not any(v in answer + json.dumps(memory) for _, v in DECOYS), "Saved distractor exposed")
    answer, memory = send(client, path, history, RECORDED)
    evidence(memory, case.facts)
    amounts(answer, unit, places, before)
    check("hypothetical" not in memory, "Did not return to the actual records")


def blocked_case(client, path, case, baseline):
    setup, question, fact = case
    history = []
    for text in setup:
        send(client, path, history, text)
    answer, memory = send(client, path, history, question)
    no_write(memory)
    scenario = memory.get("hypothetical", {})
    check(answer and not memory.get("calculation") and not scenario.get("changes"), "Unexpected projection")
    if not baseline:
        check(scenario.get("status") == "blocked", f"Did not block {question}")
    _, memory = send(client, path, history, READ_BLUE if fact == B else READ_RED)
    evidence(memory, (fact,))


def control(client, path, action):
    history = []
    send(client, path, history, THREE)
    if action == "assistant scenario":
        history[-1]["content"] = MOVE + " The red box now has 6 bolts."
    elif action == "quoted text":
        # Inspect retention only, without scoring an unrelated writing task.
        history.extend([dict(role="user", content=f'Quote "{MOVE}"'), dict(role="assistant", content=MOVE)])
    else:
        update = {"real addition": "I added 2 bolts to the red box.",
                  "real removal": "I removed 3 bolts from the red box.", "start over": "Start over."}
        _, memory = send(client, path, history, update[action])
        check("hypothetical" not in memory, "Mistook an actual update for a scenario")
    answer, memory = send(client, path, history, READ_RED)
    check("hypothetical" not in memory, "Invented a scenario")
    if action == "start over":
        check(memory["status"] == "unknown" and not memory["source_turns"], "A cleared count survived")
    else:
        amount = {"real addition": 6, "real removal": 1}.get(action, 4)
        amounts(answer, "bolts", ["red box"], [amount])


def play(client, path, group, case, baseline):
    profile = client.profile(client.primary)
    check(not profile["facts"], "Expected a fresh profile")
    if group == "controls":
        control(client, path, case)
    elif group == "blocked":
        blocked_case(client, path, case, baseline)
    else:
        for label, value in case.saved:
            profile = client.profile(client.primary, "save", version=profile["version"], label=label, value=value)
        project(client, path, case, baseline)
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
        check(runtime == RUNTIME, f"Expected the source tree from {PREVIOUS}")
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
        check(not failures and not blocked and passed == totals, "Hypothetical reasoning checks failed")


if __name__ == "__main__":
    main()
