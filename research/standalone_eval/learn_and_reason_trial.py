"""Offline Adaptive checks for a statement and question in one user turn.

Run python -m research.standalone_eval.learn_and_reason_trial. Add
--replay-baseline /path/to/previous/REI to check the preceding source tree.
Each case must pass through both HTTP interfaces with isolated profiles.
For controls, replay the questionable text as history and ask for the facts
it could have introduced. This checks retention without scoring model prose.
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

from .long_term_memory_trial import CHAT, COMPAT, Trial, check
from .natural_language_trial import (BLUE, COLOR, DAY, LAUNCH, LEAD, NAME, OFFICE,
                                     PLACE, RED, ROOM, TIME, WHEN, Step, ask, recall, teach)


PREVIOUS = "7a7bcf5b07c33f5eda4de7c92e3b3d396f7b8db6"
RUNTIME = "83938a80c9fb1e2e6825d8ac9cc6677748cbd57e5634a75cde898293fb3c1252"
BASELINE = dict(direct=0, links=0, schedules=0, counts=0, revisions=0, missing=0, selective_save=0, abstention=6)
COPPER, WHITE = "clips in the copper bin", "bolts in the white box"
A, B, C = ("clips in the bin " + name for name in "abc")
MANAGER, DARA, EZRA = "the team manager", "dara's office", "ezra's office"


@dataclass(frozen=True)
class Case:
    text: str
    learned: tuple[tuple[str, str], ...]
    # The answer may use only some new facts, plus saved (None) or earlier
    # chat facts. An omitted tuple means all the new facts and nothing else.
    used: tuple[tuple[str, str, int | None], ...] = ()
    saved: tuple[tuple[str, str], ...] = ()
    before: Step | None = None
    after: Step | None = None
    status: str = "current"
    operation: str = "recall"
    calculation: str = ""
    phrases: tuple[str, ...] = ()


SCRIPTS = {
    "direct": [
        Case("The launch date is Monday. When is the launch?", ((LAUNCH, "Monday"),)),
        Case("My name is Talia and my favorite color is teal. Which colour do I like best?",
             ((NAME, "Talia"), (COLOR, "teal")), ((COLOR, "teal", 1),),
             after=recall("What is my name?", (NAME, "Talia"))),
        Case("The copper bin holds 14 clips.\nHow many clips does the copper bin contain?",
             ((COPPER, "14"),), phrases=("14 clips",)),
    ],
    "links": [
        Case("Dara manages the team and her office is Fir. Who manages the team and where is their office?",
             ((MANAGER, "Dara"), (DARA, "Fir")), operation="related"),
        Case("Ezra’s office is Lime. " + OFFICE, ((EZRA, "Lime"),), ((LEAD, "Ezra", None), (EZRA, "Lime", 1)),
             saved=((LEAD, "Ezra"), (COLOR, "scarlet")), operation="related"),
        Case("Ezra leads the project. " + OFFICE, ((LEAD, "Ezra"),), ((LEAD, "Ezra", 1), (EZRA, "Hazel", None)),
             saved=((EZRA, "Hazel"), (DARA, "Fir")), operation="related"),
    ],
    "schedules": [
        Case("The meeting is Friday at 9 AM in Room Pine. " + WHEN,
             ((DAY, "Friday"), (TIME, "9 AM"), (ROOM, "Pine")), after=recall("And where?", (ROOM, "Pine"))),
        Case("The meeting is at 4 PM in Room Fir. " + WHEN, ((TIME, "4 PM"), (ROOM, "Fir")),
             ((DAY, "Monday", 1), (TIME, "4 PM", 3), (ROOM, "Fir", 3)),
             before=teach("The meeting day is Monday.", (DAY, "Monday"))),
        Case("The meeting is Thursday at noon. " + WHEN, ((DAY, "Thursday"), (TIME, "noon")),
             ((DAY, "Thursday", 1), (TIME, "noon", 1), (ROOM, "Plum", None)), saved=((ROOM, "Plum"),)),
    ],
    "counts": [
        Case("Bin A has 13 clips. Bin B holds 7 clips. Bin C contains 2 clips. How many clips are in bins B and C?",
             ((A, "13"), (B, "7"), (C, "2")), ((B, "7", 1), (C, "2", 1)), operation="total", calculation="7 + 2 = 9",
             phrases=("9 clips",), after=recall("How many clips are in bin A?", (A, "13"))),
        Case("The white box has 2 bolts and the red one has 16. Which box has more bolts?",
             ((WHITE, "2"), (RED, "16")), operation="greater", calculation="max(2, 16) = 16",
             phrases=("red box", "16 bolts")),
        Case("The blue box has 8 bolts. How many bolts are in the red and blue boxes combined?",
             ((BLUE, "8"),), ((RED, "5", None), (BLUE, "8", 1)), saved=((RED, "5"), (WHITE, "71")),
             operation="total", calculation="5 + 8 = 13", phrases=("13 bolts",)),
        Case("The blue box has 5 bolts. How many more bolts does the red box have than the blue box?",
             ((BLUE, "5"),), ((RED, "9", 1), (BLUE, "5", 3)), before=teach("The red box has 9 bolts.", (RED, "9")),
             operation="more", calculation="9 − 5 = 4", phrases=("red box", "4 more bolts", "blue box")),
    ],
    "revisions": [
        Case("Correction: the meeting room is Willow. Where are we meeting?", ((ROOM, "Willow"),),
             before=teach("The meeting room is Maple.", (ROOM, "Maple")),
             after=Step("Where is the meeting?", ((ROOM, "Willow", 3),))),
        Case("The meeting room is Willow. Where are we meeting?", ((ROOM, "Willow"),),
             ((ROOM, "Maple", 1), (ROOM, "Willow", 3)), before=teach("The meeting room is Maple.", (ROOM, "Maple")),
             status="conflict", phrases=("conflicting", "Maple", "Willow")),
        Case("The red box has 11 bolts. How many bolts are in both boxes?", ((RED, "11"),),
             ((RED, "11", 1), (BLUE, "3", None)), saved=((RED, "19"), (BLUE, "3")),
             operation="total", calculation="11 + 3 = 14", phrases=("14 bolts",)),
    ],
    "missing": [
        Case("The meeting is Thursday at noon. Where is the meeting?", ((DAY, "Thursday"), (TIME, "noon")),
             ((PLACE, "", None),), status="unknown", phrases=("confirmed",),
             after=recall("And when?", (DAY, "Thursday"), (TIME, "noon"))),
        Case("The blue box has 6 bolts. How many bolts are in the blue and red boxes?", ((BLUE, "6"),),
             ((BLUE, "6", 1), (RED, "", None)), status="unknown", operation="total", phrases=("how many bolts", "red box")),
    ],
    "selective_save": [
        Case("The meeting is on Tuesday at 3 PM in Room Clay. Where are we meeting?",
             ((DAY, "Tuesday"), (TIME, "3 PM"), (ROOM, "Clay")), ((ROOM, "Clay", 1),)),
    ],
}

CONTROLS = (
    'Translate "The meeting room is Birch. Where are we meeting?"',
    "Suppose the meeting room is Birch. Where are we meeting?",
    "The meeting room is Birch and the meeting time might be noon. Where are we meeting?",
    "The meeting room is Birch. Some seats are blocked. Where are we meeting?",
    "The meeting room is Birch. What is the capital of Canada?",
    "The meeting room is Birch. Where are we meeting? What time is the meeting?",
)


def check_fields(fields, expected, conflicts):
    check(sorted(f["label"] for f in fields) == sorted({k for k, _, _ in expected}), "Wrong field selection")
    missing = {k for k, v, _ in expected if not v}
    for fact in fields:
        state = "conflict" if fact["label"] in conflicts else "unknown" if fact["label"] in missing else "current"
        check(fact["status"] == state, "Wrong field status")
    active = [(f["label"], e["value"], e["turn"]) for f in fields for e in f["entries"] if "ended_turn" not in e]
    check(Counter(active) == Counter(row for row in expected if row[1]), f"Wrong active values: {active}")


def combined(client, path, case):
    history = []
    if case.before:
        ask(client, path, case.before, history)
    turn = len(history) + 1
    new = tuple((k, v, turn) for k, v in case.learned)
    used = case.used or new
    turns = sorted({n for _, _, n in used if n is not None})
    saved = [k for k, v, n in used if v and n is None]
    memory = client.ask(client.primary, case.text, path=path, history=history, status=case.status,
                        turns=turns, saved=saved)
    answer = history[-1]["content"]
    phrases = case.phrases or [v for _, v, _ in used if v]
    check(all(re.search(rf"\b{re.escape(value)}\b", answer, re.I) for value in phrases), f"Wrong answer: {answer}")
    conflicts = {k for k, _, _ in used if len({v for key, v, _ in used if key == k}) > 1}
    check_fields(memory["facts"], used, conflicts)
    check(memory["operation"] == case.operation, "Wrong reasoning operation")
    check(memory.get("calculation", "") == case.calculation, "Wrong calculation")
    check_fields(memory["learned"], new, conflicts)
    check(all(e["turn"] == turn for f in memory["learned"] for e in f["entries"]), "Old value shown as new")
    explanation = memory["explanation"]
    check(isinstance(explanation, str) and explanation.strip(), "Missing explanation")
    if case.status == "current":
        check(("saved" in explanation.casefold()) == bool(saved), "Wrong saved attribution in explanation")
    prior = set(case.saved)
    if case.before:
        prior.update((k, v) for k, v, _ in case.before.facts)
    for _, value in prior - {(k, v) for k, v, _ in used}:
        check(not re.search(rf"\b{re.escape(value)}\b", answer + " " + explanation, re.I), "Stale or unrelated value")
    candidates = [dict(label=k, value=v) for k, v in sorted(case.learned) if k not in conflicts]
    check("save_candidate" not in memory and
          sorted(memory.get("save_candidates", []), key=lambda f: f["label"]) == candidates, "Wrong save options")
    if case.after:
        ask(client, path, case.after, history)
    return memory


def play(client, path, group, script):
    from rei0.conversation_memory import Memory

    profile = client.profile(client.primary)
    check(not profile["facts"], "Expected a fresh profile")
    if group == "abstention":
        reader = Memory()
        reply = reader.apply(script, 1)
        check(not reader.facts and not (reply and (reply[1].get("learned") or reply[1].get("save_candidates")
                                                  or reply[1].get("save_candidate"))), "Spurious learning")
        for label in (ROOM, TIME):
            history = [dict(role="user", content=script)]
            ask(client, path, Step(f"What is {label}?", ((label, "", None),), "unknown"), history)
            check(not re.search(r"\b(?:Birch|noon)\b", history[-1]["content"], re.I), "Spurious recall")
    else:
        for label, value in script.saved:
            profile = client.profile(client.primary, "save", version=profile["version"], label=label, value=value)
        memory = combined(client, path, script)
    check(client.profile(client.primary) == profile, "Chat modified persistent memory")
    if group == "selective_save":
        chosen = next(f for f in memory["save_candidates"] if f["label"] == DAY)
        after = client.profile(client.primary, "save", version=profile["version"], **chosen)
        check(after["facts"] == [dict(label=DAY, value="Tuesday")], "Extra facts saved")
        ask(client, path, Step("What day is the meeting?", ((DAY, "Tuesday", None),)), [])
        for label in (TIME, ROOM):
            ask(client, path, Step(f"What is {label}?", ((label, "", None),), "unknown"), [])
        ask(client, path, Step("What day is the meeting?", ((DAY, "", None),), "unknown"), [], other=True)
        check(client.profile(client.primary) == after and not client.profile(client.other)["facts"], "Profile changed")


def run(groups):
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
                    for number, script in enumerate(scripts, 1):
                        errors = {}
                        for path in (CHAT, COMPAT):
                            client = Trial()
                            client.base = f"http://127.0.0.1:{server.server_port}"
                            calls = transport.call_count
                            try:
                                play(client, path, group, script)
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
    groups = {**SCRIPTS, "abstention": CONTROLS}
    passed, failures, replies, blocked = run(groups)
    totals = {group: len(scripts) for group, scripts in groups.items()}
    report = dict(runtime=runtime, previous_commit=PREVIOUS, baseline_passed=BASELINE,
                  passed=passed, cases=totals, replies=replies, blocked_model_requests=blocked)
    if failures:
        report["failures"] = failures
    print(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False))
    if args.replay_baseline:
        check(passed == BASELINE, "Earlier results changed")
    else:
        check(not failures and not blocked and passed == totals, "Learn and reason checks failed")


if __name__ == "__main__":
    main()
