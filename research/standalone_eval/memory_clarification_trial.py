"""Offline Adaptive clarification conversations across both HTTP interfaces.

Run python -m research.standalone_eval.memory_clarification_trial. The optional
--replay-baseline /path/to/previous/REI checks the previous Python source.
Both versions must ask for the missing information, then produce the answer
without another question from the user. New audit fields are tested separately
on the new version, so their absence cannot lower the earlier score.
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
from .natural_language_trial import A, B, BLUE, COLOR, DAY, LEAD, OFFICE, PLACE, RED, ROOM, TIME, WHEN


PREVIOUS = "87ca6b0aa0cf1896f7bad305a2c80cbabf7efa7c"
RUNTIME = "3b135b0c4c654cff42e780dba63cbf592b7aac37ed74a3e9d10f130d93bed0dc"
BASELINE = dict(totals=0, comparisons=0, retries=0, schedules=0, links=0, conflicts=0, controls=6)
PAIR = "How many bolts are in the blue and red boxes?"
START = "The blue box has 8 bolts. "
TOTAL = START + PAIR
CONFLICT = START + "The red box has 5 bolts. The red box has 6 bolts. " + PAIR
MIRA, OTHER = "mira's office", "bolts in the other box"
# A generic question mark is insufficient. Each request must identify
# the actual gap, including which of two unknown containers comes first.
TARGET = {BLUE: "blue box", RED: "red box", OTHER: "other box", B: "bin b", PLACE: "where",
          TIME: "time", DAY: "day", LEAD: "project lead", MIRA: "office"}


@dataclass(frozen=True)
class Case:
    question: str
    # Missing labels before each reply. The user never repeats the question.
    replies: tuple[tuple[tuple[str, ...], str], ...]
    # Label, active value, original user message number (None for saved).
    used: tuple[tuple[str, str, int | None], ...]
    operation: str = "total"
    calculation: str = ""
    phrases: tuple[str, ...] = ()
    prior: str = ""
    saved: tuple[tuple[str, str], ...] = ()


SCRIPTS = {
    "totals": [
        Case(TOTAL, (((RED,), "5 bolts."),), ((BLUE, "8", 1), (RED, "5", 3)),
             calculation="8 + 5 = 13", phrases=("13 bolts",)),
        Case(PAIR, (((BLUE,), "five"),), ((BLUE, "5", 5), (RED, "9", 1)),
             calculation="5 + 9 = 14", phrases=("14 bolts",), prior="The red box holds 9 bolts."),
        Case(START + "How many bolts are in both boxes?", (((OTHER,), "The red box has 7 bolts."),),
             ((BLUE, "8", 1), (RED, "7", 3)), calculation="8 + 7 = 15", phrases=("15 bolts",)),
        Case("Bin A has 7 clips. How many clips are in bins A and B?", (((B,), "0"),),
             ((A, "7", 1), (B, "0", 3)), calculation="7 + 0 = 7", phrases=("7 clips",)),
        Case(PAIR, (((RED,), "The red box contains 29 bolts."),), ((BLUE, "4731", None), (RED, "29", 3)),
             calculation="4731 + 29 = 4760", phrases=("4760 bolts",), saved=((BLUE, "4731"), (COLOR, "orchid"))),
    ],
    "comparisons": [
        Case(START + "How many more bolts does the blue box have than the red box?", (((RED,), "3"),),
             ((BLUE, "8", 1), (RED, "3", 3)), "more", "8 − 3 = 5", ("blue box", "5 more bolts", "red box")),
        Case(START + "Which box has more bolts, the blue box or the red box?", (((RED,), "11 bolts."),),
             ((BLUE, "8", 1), (RED, "11", 3)), "greater", "max(8, 11) = 11", ("red box", "11 bolts")),
        Case("Which box has fewer bolts, the red box or the blue box?", (((BLUE,), "6 bolts."),),
             ((RED, "6", None), (BLUE, "6", 3)), "lesser", "min(6, 6) = 6", ("tie", "6 bolts"),
             saved=((RED, "6"),)),
    ],
    "retries": [
        Case(PAIR, (((BLUE, RED), "8 bolts."), ((RED,), "2 bolts.")), ((BLUE, "8", 3), (RED, "2", 5)),
             calculation="8 + 2 = 10", phrases=("10 bolts",)),
        Case(TOTAL, (((RED,), "5 nuts."), ((RED,), "3 bolts.")), ((BLUE, "8", 1), (RED, "3", 5)),
             calculation="8 + 3 = 11", phrases=("11 bolts",)),
    ],
    "schedules": [
        Case("The meeting is Monday at noon. " + WHEN, (((PLACE,), "Room Oak."),),
             ((DAY, "Monday", 1), (TIME, "noon", 1), (ROOM, "Oak", 3)), "recall"),
        Case("The meeting is in Room Fir. What time and where is the meeting?", (((TIME,), "3 PM."),),
             ((TIME, "3 PM", 3), (ROOM, "Fir", 1)), "recall"),
        Case("What day and where is the meeting?", (((DAY,), "Tuesday."),),
             ((DAY, "Tuesday", 3), (ROOM, "Elm", None)), "recall", saved=((ROOM, "Elm"),)),
    ],
    "links": [
        Case("Mira leads the project. " + OFFICE, (((MIRA,), "Birch."),),
             ((LEAD, "Mira", 1), (MIRA, "Birch", 3)), "related"),
        Case(OFFICE, (((MIRA,), "Mira’s office is Pine."),), ((LEAD, "Mira", None), (MIRA, "Pine", 3)),
             "related", saved=((LEAD, "Mira"), ("mina's office", "Aspen"))),
        Case(OFFICE, (((MIRA,), "Juniper."),), ((LEAD, "Mira", None), (MIRA, "Juniper", 3)),
             "related", saved=((LEAD, "Mira"),)),
        Case(OFFICE, (((LEAD,), "Mira."), ((MIRA,), "Lime.")), ((LEAD, "Mira", 3), (MIRA, "Lime", 5)), "related"),
    ],
    "conflicts": [
        Case(CONFLICT, (((RED,), "5 bolts."),), ((BLUE, "8", 1), (RED, "5", 3)),
             calculation="8 + 5 = 13", phrases=("13 bolts",)),
        Case(CONFLICT, (((RED,), "Correction: the red box has 4 bolts."),), ((BLUE, "8", 1), (RED, "4", 3)),
             calculation="8 + 4 = 12", phrases=("12 bolts",)),
    ],
}


def send(client, path, history, text):
    user = dict(role="user", content=text)
    body = (dict(message=text, history=history) if path == CHAT else
            dict(messages=history + [user], model="rei-local"))
    response = client.post(path, client.primary, dict(mode="adaptive", **body))
    if path == CHAT:
        answer, audit = response["answer"], response["audit"]
    else:
        answer, audit = response["choices"][0]["message"]["content"], response["rei_audit"]
    check(audit["provenance"]["kind"] == "local" and audit["model_calls"] == audit["model_reported_tokens"] == 0,
          "Unexpected model activity")
    history.extend([user, dict(role="assistant", content=answer)])
    client.replies[path] += 1
    return answer, audit["conversation_memory"]


def audit_step(memory, question_turn, missing, turn, learned):
    link = memory["clarification"]
    check(link["question_turn"] == question_turn, "Lost original question")
    check(link["status"] == ("waiting" if missing else "resolved") and link["missing"] == list(missing),
          f"Incorrect clarification status: {link}")
    if turn == question_turn:
        return
    check_fields(memory.get("learned", []), learned, set())
    check(all(e["turn"] == turn for f in memory.get("learned", []) for e in f["entries"]), "Old input marked new")
    offered = sorted((f["label"], f["value"]) for f in memory.get("save_candidates", []))
    check(not memory.get("save_candidate") and offered == sorted((k, v) for k, v, _ in learned), "Unsafe save options")
    if learned:
        check(isinstance(memory["explanation"], str) and memory["explanation"].strip(), "Missing explanation")


def complete(client, path, case, baseline):
    history = []
    if case.prior:
        send(client, path, history, case.prior)
    question_turn = len(history) + 1
    saved = sorted(k for k, _, n in case.used if n is None)
    unrelated = [value for k, value in case.saved if k not in saved]
    text = case.question
    for missing, reply in case.replies:
        turn = len(history) + 1
        answer, memory = send(client, path, history, text)
        check(memory["status"] in ("unknown", "conflict") and not memory.get("calculation"), "Premature answer")
        check("?" in answer and TARGET[missing[0]] in answer.casefold(), f"Did not ask for {missing[0]}: {answer}")
        check(not any(v in json.dumps(memory) + answer for v in unrelated), "Unrelated saved fact exposed in question")
        if not baseline:
            known = sorted({n for _, _, n in case.used if n is not None and n <= turn})
            check(memory["source_turns"] == known and sorted(memory["saved_sources"]) == saved,
                  "Wrong attribution while waiting for an answer")
            audit_step(memory, question_turn, missing, turn, [row for row in case.used if row[2] == turn])
        text = reply
    turn = len(history) + 1
    answer, memory = send(client, path, history, text)
    phrases = case.phrases or [v for _, v, _ in case.used]
    check(all(re.search(rf"\b{re.escape(word)}\b", answer, re.I) for word in phrases), f"Incomplete answer: {answer}")
    check(memory["status"] == "current" and memory["operation"] == case.operation, "Did not resume the operation")
    check(memory.get("calculation", "") == case.calculation, "Incorrect calculation")
    check_fields(memory["facts"], case.used, set())
    check(memory["source_turns"] == sorted({n for _, _, n in case.used if n is not None}), "Wrong source turns")
    check(sorted(memory["saved_sources"]) == saved, "Wrong saved attribution")
    check(not any(v in json.dumps(memory) + answer for v in unrelated), "Unrelated saved fact exposed")
    if not baseline:
        audit_step(memory, question_turn, (), turn, [row for row in case.used if row[2] == turn])
    if case.saved and case.saved[0][0] == BLUE:
        from rei0.conversation_memory import Memory
        from rei0.saved_memory import decode

        reader = Memory(decode(client.profile(client.primary)["facts"]))
        reader.replay(history + [dict(role="user", content="Write an inventory note.")])
        context = json.dumps(reader.inquiry_context())
        check("29" in context, "Explicit user count missing from draft context")
        check(not re.search(r"4731|4760|orchid", context), "Saved value leaked into draft context")
        # Replaying the short or full reply creates a genuine chat fact.
        # It must neither remain pending nor persist in a different chat.
        lookup = "How many bolts are in the red box?"
        recalled = client.ask(client.primary, lookup, path=path, history=history, phrase="29 bolts", turns=[3])
        check(not recalled.get("clarification"), "Resumed an already completed question")
        client.ask(client.primary, lookup, path=path, history=[], status="unknown")


CONTROLS = ("Start over.", "How many bolts are in the blue box?", "My nickname is Lee.",
            "quoted", "assistant", "new chat")


def control(client, path, interruption):
    history = []
    send(client, path, history, TOTAL)
    if interruption in ("quoted", "assistant"):
        # Examine retention without scoring a model's reply to the quotation.
        if interruption == "quoted":
            history.append(dict(role="user", content='Translate "The red box has 17 bolts."'))
        else:
            history[-1]["content"] = "The red box has 17 bolts."
        answer, memory = send(client, path, history, "How many bolts are in the red box?")
        check(memory["status"] == "unknown" and "17" not in answer and not memory["source_turns"], "False recall")
        return
    if interruption == "new chat":
        history.clear()
    else:
        send(client, path, history, interruption)
    answer, memory = send(client, path, history, "The red box has 17 bolts.")
    check(memory["operation"] == "remember" and "17 bolts" in answer and "25 bolts" not in answer
          and not memory.get("clarification") and not memory.get("calculation"), "Revived an unrelated question")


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


def run(groups, baseline):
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
        check(not failures and not blocked and passed == totals, "Clarification checks failed")


if __name__ == "__main__":
    main()
