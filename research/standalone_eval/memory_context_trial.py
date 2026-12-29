"""Repeat short follow-up chains against both local Adaptive HTTP APIs.

Run python -m research.standalone_eval.memory_context_trial. Add
--replay-baseline /path/to/previous/REI to score the previous source on the
same questions, calculations and sources without requiring new metadata.
The shared runner uses a temporary database and blocks model transport.
"""
import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

from .learn_and_reason_trial import check_fields
from .long_term_memory_trial import check
from .memory_choices_trial import ASK, B, G, GREEN, MIXED, PAIR, R, THREE, run
from .memory_clarification_trial import send
from .natural_language_trial import BLUE, COLOR, RED


PREVIOUS = "ef03a8bbf009850640c9888180d03a63c9555f0d"
RUNTIME = "a15dffd063eb673b195be2e2bf9545a4cf9cce81fa2d8586d91b142fd4e51382"
BASELINE = dict(selected=0, named=1, boundaries=0, updates=0, saved=0, controls=7)
NAMED = "How many bolts are in the red and blue boxes?"
CHOSEN = (PAIR, "Red and blue.")
MORE, FEWER = "Which has more?", "Which has fewer?"
DIFF, BY, HOW = "What's the difference?", "By how much?", "How many more?"
SUM, TOGETHER, EACH = "What's the total?", "And together?", "How many in each?"
OPERATIONS = {MORE: "greater", FEWER: "lesser", DIFF: "difference", HOW: "difference",
              BY: "difference", SUM: "total", TOGETHER: "total", EACH: "each",
              "Which of them has more?": "greater", "How many bolts altogether?": "total",
              "What's the difference between them?": "difference"}
A, C = "clips in the bin a", "clips in the bin c"
DECOYS = ((GREEN, "3917"), (COLOR, "orchid"))


@dataclass(frozen=True)
class Chain:
    before: tuple[str, ...]
    # Independent expected inputs, in the order the user specified.
    # A missing turn denotes a saved value.
    used: tuple[tuple[str, str, int | None], ...]
    followups: tuple[str, ...]
    question_turn: int = 1
    selection_turn: int | None = None
    saved: tuple[tuple[str, str], ...] = ()


SCRIPTS = {
    "selected": (
        Chain(CHOSEN, (R, B), (MORE, DIFF, EACH, TOGETHER), selection_turn=3),
        Chain((PAIR, "First and third."), (R, G), (FEWER, HOW), selection_turn=3),
        Chain((THREE + " Which box has fewer bolts?", "Blue and green."), (B, G),
              (BY, SUM), selection_turn=3),
        Chain((PAIR, "Blue.", "Blue and red."), (B, R), (SUM, MORE), selection_turn=5),
        Chain((MIXED, "What's the total in the red and blue boxes?", "Bolts."), (R, B),
              (DIFF, "How many bolts altogether?"), question_turn=3, selection_turn=5),
    ),
    "named": (
        Chain((THREE + " " + NAMED,), (R, B), (SUM, FEWER, DIFF)),
        Chain((THREE, "Which has more bolts, the blue box or the red box?"), (B, R),
              (HOW, "Which of them has more?", TOGETHER), question_turn=3),
        Chain((*CHOSEN, "How many bolts are in the blue and green boxes?"), (B, G),
              (SUM, MORE, BY), question_turn=5),
        # Even the old reader can get the right total when no distractor exists.
        Chain(("The red box has 4 bolts. The blue box has 9 bolts. " + NAMED,), (R, B), (SUM,)),
    ),
    "boundaries": (
        Chain(("Bin A has 5 clips. Bin B has 19 clips. Bin C has 5 clips. How many clips are in both bins?",
               "Bins A and C."), ((A, "5", 1), (C, "5", 1)), (MORE, DIFF, FEWER), selection_turn=3),
        Chain(("Bin A has 0 clips. Bin B has 19 clips. Bin C has 1 clip. How many clips in bins A and C?",),
              ((A, "0", 1), (C, "1", 1)), (FEWER, DIFF, EACH, TOGETHER)),
        Chain(("The red box has 4 bolts.", "The blue box has 9 bolts.", "The green box has 5 bolts.", ASK,
               "Red and green."), (R, (GREEN, "5", 5)), (MORE, SUM), question_turn=7, selection_turn=9),
    ),
    "updates": (
        Chain((*CHOSEN, "Correction: the red box has 12 bolts."), ((RED, "12", 5), B),
              (MORE, DIFF, SUM), selection_turn=3),
        Chain((THREE, NAMED, "I added 2 bolts to the red box."), ((RED, "6", 5), B),
              (SUM, "What's the difference between them?"), question_turn=3),
        Chain(("The red box has 4 bolts. The green box has 5 bolts.", NAMED, "9 bolts."),
              (R, (BLUE, "9", 5)), (DIFF, TOGETHER), question_turn=3),
        Chain(("The red box has 4 bolts. The blue box has 9 bolts.", "The green box has some bolts.", ASK,
               "Red and green.", "6 bolts."), (R, (GREEN, "6", 9)), (SUM, FEWER, BY),
              question_turn=5, selection_turn=7),
    ),
    "saved": (
        Chain((NAMED,), ((RED, "4", None), (BLUE, "9", None)), (SUM, MORE, DIFF),
              saved=(*DECOYS, (RED, "4"), (BLUE, "9"))),
        Chain(("The red box has 4 bolts. " + ASK, "Red and blue."), (R, (BLUE, "9", None)),
              (DIFF, FEWER), selection_turn=3, saved=(*DECOYS, (BLUE, "9"))),
        Chain((NAMED, "The blue box now has 11 bolts."), ((RED, "4", None), (BLUE, "11", 3)),
              (SUM, MORE), saved=(*DECOYS, (RED, "4"), (BLUE, "9"))),
    ),
    "controls": (
        "fresh chat", "Start over.", "My nickname is Lee.", "How many bolts are in the green box?",
        "How many bolts are in all boxes?", "Which box has the most bolts?", "Forget the red box.",
    ),
}


def expected(operation, places, unit, values):
    """Derive the expected words and arithmetic from the fixture, never the reply."""
    a, b = values
    if operation == "each":
        return None, [f"{place} has {value} {unit[:-1] if value == 1 else unit}"
                      for place, value in zip(places, values)]
    if operation == "total":
        amount, expression, words = a + b, f"{a} + {b}", []
    elif operation == "difference":
        amount, expression, words = abs(a - b), f"{max(a, b)} − {min(a, b)}", list(places)
    else:
        fn = max if operation == "greater" else min
        amount, expression = fn(a, b), f"{fn.__name__}({a}, {b})"
        words = [place for place, value in zip(places, values) if value == amount]
    if operation != "total" and a == b:
        words.append("tie")
    words.append(f"{amount} {unit[:-1] if amount == 1 else unit}")
    return f"{expression} = {amount}", words


def chain(client, path, history, case, baseline):
    for text in case.before:
        _, memory = send(client, path, history, text)
        check("pair_context" not in memory, "Used an earlier pair during setup or replacement")
    check(memory["status"] == "current", "The original question or update was not resolved")
    labels = [k.split(" in the ", 1) for k, _, _ in case.used]
    unit, places = labels[0][0], [place for _, place in labels]
    context = dict(places=places, unit=unit, question_turn=case.question_turn)
    if case.selection_turn is not None:
        context["selection_turn"] = case.selection_turn
    turns = sorted({turn for _, _, turn in case.used if turn is not None})
    saved = sorted(k for k, _, turn in case.used if turn is None)
    for text in case.followups:
        answer, memory = send(client, path, history, text)
        operation = OPERATIONS[text]
        calculation, words = expected(operation, places, unit, [int(v) for _, v, _ in case.used])
        check(memory["status"] == "current" and memory["operation"] == operation, f"Wrong operation for {text}")
        check(memory.get("calculation") == calculation, f"Expected {calculation}, got {memory.get('calculation')}")
        check(all(re.search(rf"\b{re.escape(w)}\b", answer, re.I) for w in words), f"Wrong answer for {text} {answer}")
        check_fields(memory["facts"], case.used, set())
        check(memory["source_turns"] == turns and sorted(memory["saved_sources"]) == saved,
              "The reply attributed counts to the wrong messages or saved facts")
        check(not any(memory.get(k) for k in ("learned", "save_candidate", "save_candidates", "clarification")),
              "The follow-up wrote facts or reopened a completed question")
        if case.saved:
            check(not any(value in answer + json.dumps(memory) for _, value in DECOYS), "Saved distractor leaked")
        if not baseline:
            check(memory.get("pair_context") == context, f"Wrong pair origin: {memory.get('pair_context')}")


def control(client, path, history, action):
    """After a new topic or broader scope a short question must not revive the pair."""
    from rei0.conversation_memory import Memory

    for text in CHOSEN:
        send(client, path, history, text)
    if action == "fresh chat":
        history.clear()
    else:
        _, memory = send(client, path, history, action)
        check("pair_context" not in memory, "An explicit request inherited the pair")
        if action == "How many bolts are in all boxes?":
            check(memory.get("calculation") == "4 + 9 + 5 = 18", "Explicit all was narrowed")
        if action == "Which box has the most bolts?":
            check(memory.get("calculation") == "max(4, 9, 5) = 9", "Superlative was narrowed")
    # Inspect an unsupported fragment locally without allowing a model fallback.
    result = Memory().replay(history + [dict(role="user", content=DIFF)])
    if result:
        check(not result[1].get("calculation") and "pair_context" not in result[1], "Stale difference")
    cleared = action in ("fresh chat", "Start over.")
    _, memory = send(client, path, history, "How many bolts are in the red box?" if cleared else SUM)
    check("pair_context" not in memory, "Revived a stale pair")
    if cleared or action == "Forget the red box.":
        check(memory["status"] == ("unknown" if cleared else "withdrawn") and "calculation" not in memory,
              "Reused a cleared or withdrawn count")
    else:
        check(memory.get("calculation") == "4 + 9 + 5 = 18", "Expected all three counts after interruption")


def play(client, path, group, case, baseline):
    profile = client.profile(client.primary)
    check(not profile["facts"], "Expected an empty temporary profile")
    if group == "controls":
        control(client, path, [], case)
    else:
        for label, value in case.saved:
            profile = client.profile(client.primary, "save", version=profile["version"], label=label, value=value)
        chain(client, path, [], case, baseline)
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
        check(passed == BASELINE, "Earlier results changed")
    else:
        check(not failures and not blocked and passed == totals, "Context follow-up checks failed")


if __name__ == "__main__":
    main()
