"""Offline Adaptive selection trials over both local HTTP APIs.

Run python -m research.standalone_eval.memory_choices_trial. Add
--replay-baseline /path/to/previous/REI to measure the previous source.
The old score uses the actual prompts, answers and provenance, without
requiring any of the new choice or selection fields.
"""
import argparse
from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import threading
from unittest.mock import patch

from .learn_and_reason_trial import check_fields
from .long_term_memory_trial import CHAT, COMPAT, Trial, check
from .memory_clarification_trial import send
from .natural_language_trial import BLUE, COLOR, DAY, RED, ROOM


PREVIOUS = "39b57c1aa2a0153e15d4dfb0879a34857b9308bf"
RUNTIME = "46800f24bd92aab82ae08e7a5790e14a591278ed5d3029df136f96c5731db485"
BASELINE = dict(pairs=0, comparisons=0, items=0, meetings=2, followups=0, retries=0, controls=6)
BOXES = ("red box", "blue box", "green box")
BINS = ("bin a", "bin b", "bin c")
ITEMS = ("bolts", "nuts")
MEETINGS = ("the meeting", "our meeting")
GREEN = "bolts in the green box"
R, B, G = (RED, "4", 1), (BLUE, "9", 1), (GREEN, "5", 1)
A, C = ("clips in the bin a", "5", 1), ("clips in the bin c", "5", 1)
OROOM, ODAY = "our meeting room", "our meeting day"
ASK = "How many bolts are in both boxes?"
MORE = "Which box has more bolts?"
WHERE = "Where are we meeting?"
BOTH = "When and where are we meeting?"
THREE = "The red box has 4 bolts. The blue box has 9 bolts. The green box has 5 bolts."
MIXED = THREE + " The red box has 2 nuts."
TWO = "The meeting is Monday in Room Elm. Our meeting is Tuesday in Room Oak."
PAIR = THREE + " " + ASK


@dataclass(frozen=True)
class Case:
    question: str
    options: tuple[str, ...]
    reply: str
    selected: tuple[str, ...]
    # Expected evidence, independent of both the menu and the answer.
    # Message numbers include assistant replies. None denotes a saved fact.
    used: tuple[tuple[str, str, int | None], ...]
    phrases: tuple[str, ...]
    calculation: str = ""
    kind: str = "pair"
    operation: str = "total"
    prior: tuple[str, ...] = ()
    saved: tuple[tuple[str, str], ...] = ()
    retry: str = ""
    # A selection fixes the scope but may still leave a value missing.
    missing: tuple[str, str, str] | None = None


SCRIPTS = {
    "pairs": (
        Case(PAIR, BOXES, "Red and blue.", BOXES[:2], (R, B), ("13 bolts",), "4 + 9 = 13"),
        Case(ASK, BOXES, "The red and green boxes.", BOXES[::2], (R, (GREEN, "5", 5)), ("9 bolts",),
             "4 + 5 = 9", prior=("The red box has 4 bolts.", "The blue box has 9 bolts.", "The green box has 5 bolts.")),
        Case(ASK, BOXES, "The blue box and the green box.", BOXES[1:], ((BLUE, "9", None), G),
             ("14 bolts",), "9 + 5 = 14", prior=("The green box has 5 bolts.",),
             saved=((RED, "4731"), (BLUE, "9"), (COLOR, "orchid"))),
        Case(PAIR, BOXES, "First and third.", BOXES[::2], (R, G), ("9 bolts",), "4 + 5 = 9"),
        Case("Bin A holds 5 clips. Bin B has 24 clips. Bin C has 5 clips. How many clips are in both bins?",
             BINS, "Bins A and C.", BINS[::2], (A, C), ("10 clips",), "5 + 5 = 10"),
    ),
    "comparisons": (
        Case(THREE + " " + MORE, BOXES, "Red and green.", BOXES[::2], (R, G),
             ("green box", "5 bolts"), "max(4, 5) = 5", operation="greater"),
        Case(THREE + " Which box has fewer bolts?", BOXES, "The blue and green boxes.", BOXES[1:], (B, G),
             ("green box", "5 bolts"), "min(9, 5) = 5", operation="lesser"),
        Case("Bin A has 5 clips. Bin B has 2 clips. Bin C has 5 clips. Which bin has more clips?",
             BINS, "First and third.", BINS[::2], (A, C), ("tie", "5 clips"), "max(5, 5) = 5", operation="greater"),
    ),
    "items": (
        Case("What's the total?", ITEMS, "Bolts.", ("bolts",), (R, B, G), ("18 bolts",),
             "4 + 9 + 5 = 18", "item", prior=(MIXED,)),
        Case("What's the total?", ITEMS, "Nuts.", ("nuts",), (("nuts in the red box", "2", 1),),
             ("2 nuts",), "2 = 2", "item", prior=(MIXED,)),
        Case("What's the total in the red and blue boxes?", ITEMS, "Bolts.", ("bolts",),
             (R, B), ("13 bolts",), "4 + 9 = 13", "item", prior=(MIXED,)),
        Case("What is the red box?", ITEMS, "Nuts.", ("nuts",), (("nuts in the red box", "2", 1),),
             ("red box", "2 nuts"), kind="item", operation="recall", prior=(MIXED,)),
    ),
    "meetings": (
        Case(WHERE, MEETINGS, "Our meeting.", (MEETINGS[1],), ((OROOM, "Oak", 1),), ("Oak",),
             kind="meeting", operation="recall", prior=(TWO,)),
        Case(BOTH, MEETINGS, "The second one.", (MEETINGS[1],), ((ODAY, "Tuesday", 1), (OROOM, "Oak", 1)),
             ("Tuesday", "Oak"), kind="meeting", operation="recall", prior=(TWO,)),
        Case("Our meeting is on Tuesday in Room Oak. " + WHERE, MEETINGS, "The meeting.", (MEETINGS[0],),
             ((ROOM, "Elm", None),), ("Elm",), kind="meeting", operation="recall",
             saved=((ROOM, "Elm"), (COLOR, "orchid"))),
    ),
    "followups": (
        Case(ASK, BOXES, "Red and green.", BOXES[::2], (R, (GREEN, "6", 9)), ("10 bolts",),
             "4 + 6 = 10", prior=("The red box has 4 bolts. The blue box has 9 bolts.", "The green box has some bolts."),
             missing=(GREEN, "green box", "6 bolts.")),
        Case(BOTH, MEETINGS, "Our meeting.", (MEETINGS[1],), ((ODAY, "Tuesday", 1), (OROOM, "Birch", 7)),
             ("Tuesday", "Birch"), kind="meeting", operation="recall",
             prior=("The meeting is Monday in Room Elm. Our meeting is Tuesday.",),
             missing=("our meeting location", "where", "Room Birch.")),
    ),
    "retries": (
        Case(PAIR, BOXES, "Blue and green.", BOXES[1:], (B, G), ("14 bolts",), "9 + 5 = 14",
             retry="Red and red."),
        Case(PAIR, BOXES, "Red and blue.", BOXES[:2], (R, B), ("13 bolts",), "4 + 9 = 13", retry="Blue."),
    ),
}
CONTROLS = ("Start over.", "My nickname is Lee.", "How many bolts are in the red box?",
            "quoted selection", "assistant choice", "fresh chat", "cancel")


def no_input(memory):
    check(not any(memory.get(k) for k in ("learned", "save_candidate", "save_candidates")),
          "A selection was treated as a new fact")


def prompt(memory, answer, case, question_turn, baseline):
    check(memory["status"] == "unknown" and "?" in answer and not memory.get("calculation"),
          f"Expected a choice question, got {answer}")
    if baseline:
        return
    link = memory["clarification"]
    check(link["status"] == "waiting" and link["question_turn"] == question_turn, "Lost original question")
    choice = link["choice"]
    check(choice["kind"] == case.kind and choice["required"] == len(case.selected), "Wrong type of choice")
    check(choice["options"] == list(case.options), f"Unexpected options {choice['options']}")
    positions = [answer.casefold().find(label) for label in case.options]
    check(min(positions) >= 0 and positions == sorted(positions), "Spoken and displayed option order differ")
    check(not memory["facts"] and not memory["saved_sources"] and not memory["source_turns"],
          "Used candidates as evidence before selecting")
    check(not any(value in answer + json.dumps(memory) for _, value in case.saved),
          "Exposed a saved value before selecting")


def selection(memory, case, question_turn, selection_turn, missing=()):
    link = memory["clarification"]
    check(link["question_turn"] == question_turn and link["selection_turn"] == selection_turn,
          "Lost the question or selection turn")
    check(link["selected"] == list(case.selected), "Wrong selected labels")
    check(link["status"] == ("waiting" if missing else "resolved") and link["missing"] == list(missing)
          and not link.get("choice"), "Selection did not advance the task")


def complete(client, path, case, baseline):
    history = []
    for text in case.prior:
        send(client, path, history, text)
    question_turn = len(history) + 1
    answer, memory = send(client, path, history, case.question)
    prompt(memory, answer, case, question_turn, baseline)
    if case.retry:
        answer, memory = send(client, path, history, case.retry)
        prompt(memory, answer, case, question_turn, baseline)
        no_input(memory)
    selection_turn = len(history) + 1
    answer, memory = send(client, path, history, case.reply)
    no_input(memory)
    if case.missing:
        missing, cue, reply = case.missing
        check(memory["status"] == "unknown" and not memory.get("calculation") and "?" in answer
              and cue in answer.casefold(), f"Expected a request for {missing}, got {answer}")
        if not baseline:
            selection(memory, case, question_turn, selection_turn, [missing])
        answer, memory = send(client, path, history, reply)
        if not baseline:
            new = [row for row in case.used if row[2] == len(history) - 1]
            check_fields(memory["learned"], new, set())
            check(memory["save_candidates"] == [dict(label=k, value=v) for k, v, _ in new],
                  "Only the new detail may be offered for saving")
    check(memory["status"] == "current" and memory["operation"] == case.operation, "Wrong resumed operation")
    check(all(re.search(rf"\b{re.escape(v)}\b", answer, re.I) for v in case.phrases), f"Incomplete answer: {answer}")
    check(memory.get("calculation", "") == case.calculation, f"Wrong calculation: {memory.get('calculation')}")
    check_fields(memory["facts"], case.used, set())
    check(memory["source_turns"] == sorted({n for _, _, n in case.used if n is not None}),
          "A source turn was lost or a selection was counted as evidence")
    saved = sorted(k for k, _, n in case.used if n is None)
    check(sorted(memory["saved_sources"]) == saved, "Wrong saved sources")
    check(not any(v in answer + json.dumps(memory) for k, v in case.saved if k not in saved),
          "Unselected saved detail exposed in final reply")
    if not baseline:
        selection(memory, case, question_turn, selection_turn)


def control(client, path, action):
    """Check that an abandoned or untrusted choice cannot produce a stale answer."""
    from rei0.conversation_memory import Memory

    history = []
    send(client, path, history, PAIR)
    if action == "fresh chat":
        history.clear()
    elif action == "assistant choice":
        history[-1]["content"] = "Red and blue."
    elif action == "quoted selection":
        history.append(dict(role="user", content='Translate "Red and blue."'))
    elif action == "cancel":
        _, memory = send(client, path, history, "Cancel.")
        check(memory["operation"] == "cancel", "Question was not cancelled")
    else:
        send(client, path, history, action)
    if action not in ("assistant choice", "quoted selection"):
        history.append(dict(role="user", content="Red and blue."))
    # Examine retention without asking a model to respond to stray text.
    reader = Memory()
    result = reader.replay(history)
    if result:
        check(not result[1].get("calculation") and result[1].get("clarification", {}).get("status") != "resolved",
              "Revived an unrelated question")
    answer, memory = send(client, path, history, "How many bolts are in the red box?")
    cleared = action in ("Start over.", "fresh chat")
    check(memory["status"] == ("unknown" if cleared else "current") and memory["operation"] == "recall"
          and ("4 bolts" in answer) != cleared and not memory.get("calculation"), "Unexpected recall after interruption")


def play(client, path, group, case, baseline):
    profile = client.profile(client.primary)
    check(not profile["facts"], "Expected a fresh profile")
    if group == "controls":
        control(client, path, case)
    else:
        for label, value in case.saved:
            profile = client.profile(client.primary, "save", version=profile["version"], label=label, value=value)
        complete(client, path, case, baseline)
    check(client.profile(client.primary) == profile and not client.profile(client.other)["facts"], "Profile changed")


def run(groups, baseline, *, play=play):
    from rei0.local_ai import LocalAIError, LocalOllamaModel, StandaloneREI
    from rei0.local_ai_server import make_server

    passed, failures, replies = Counter(), {}, Counter()
    with TemporaryDirectory() as root, patch.object(
            LocalOllamaModel, "_transport", side_effect=LocalAIError("Offline trial")) as transport:
        with make_server(StandaloneREI(), port=0, memory_db=Path(root) / "trial.sqlite3") as server:
            worker = threading.Thread(target=server.serve_forever, args=(.02,), daemon=True)
            worker.start()
            try:
                for group, scripts in groups.items():
                    for number, case in enumerate(scripts, 1):
                        errors = {}
                        for path in (CHAT, COMPAT):
                            client = Trial()
                            client.base = f"http://127.0.0.1:{server.server_port}"
                            calls = transport.call_count
                            try:
                                play(client, path, group, case, baseline)
                                check(transport.call_count == calls, "Model request")
                            except (AssertionError, KeyError) as exc:
                                errors[path] = str(exc)
                            replies.update(client.replies)
                        if errors:
                            failures[f"{group}_{number}"] = errors
                        else:
                            passed[group] += 1
            finally:
                server.shutdown()
                worker.join(timeout=5)
    return {group: passed[group] for group in groups}, failures, dict(replies), transport.call_count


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
    groups = {**SCRIPTS, "controls": CONTROLS}
    passed, failures, replies, blocked = run(groups, bool(args.replay_baseline))
    totals = {group: len(scripts) for group, scripts in groups.items()}
    report = dict(runtime=runtime, previous_commit=PREVIOUS, baseline_passed=BASELINE,
                  passed=passed, cases=totals, replies=replies, blocked_model_requests=blocked)
    if failures:
        report["failures"] = failures
    print(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False))
    if args.replay_baseline:
        check(passed == BASELINE, "Earlier results changed")
    else:
        check(not failures and not blocked and passed == totals, "Ambiguity resolution checks failed")


if __name__ == "__main__":
    main()
