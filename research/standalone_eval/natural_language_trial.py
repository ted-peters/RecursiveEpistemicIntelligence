"""Offline scenarios for learning multiple facts through both Adaptive APIs.

Run python -m research.standalone_eval.natural_language_trial. To reproduce
the previous score add --replay-baseline /path/to/previous/REI. Each script
must pass on both endpoints. Model access is blocked even on the old build.
For abstention controls the original statement is history for a lookup, with
no invented assistant answer. Evaluate what was learned, not fallback prose.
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


PREVIOUS = "995f10a64f593056c4f38d734793eb677c737498"
RUNTIME = "67a6c1bcc18122958c6a46db1a43ccbeed69e850d891509e474a978d8ba0e524"
BASELINE = dict(singles=2, sentences=0, paragraphs=0, schedules=0, updates=0, selective_save=0, abstention=5)
ROOM, DAY, TIME, PLACE = ("the meeting " + field for field in ("room", "day", "time", "location"))
LEAD, LAUNCH, BACKUP = "the project lead", "the launch date", "the backup date"
NAME, COLOR = "your name", "your favorite color"
WHEN = "When and where is the meeting?"
OFFICE = "Where is the project lead’s office?"


@dataclass(frozen=True)
class Step:
    text: str
    # Expected label, value and original message number. None denotes saved
    # memory. An empty value denotes a missing or withdrawn fact.
    facts: tuple[tuple[str, str, int | None], ...]
    status: str = "current"
    offer: bool = False
    calculation: str = ""
    result: str = ""


def teach(text, *pairs, turn=1):
    return Step(text, tuple((key, value, turn) for key, value in pairs), offer=True)


def recall(text, *pairs):
    return Step(text, tuple((key, value, 1) for key, value in pairs))


EVENT = teach("The meeting is on Tuesday at 3 PM in Cedar.", (DAY, "Tuesday"), (TIME, "3 PM"), (PLACE, "Cedar"))
RED, BLUE = "bolts in the red box", "bolts in the blue box"
A, B, C = ("clips in the bin " + name for name in "abc")

SCRIPTS = {
    "singles": [
        [teach("The launch date is Friday.", (LAUNCH, "Friday")), recall("When is the launch?", (LAUNCH, "Friday"))],
        [teach("The copper bin holds 4 clips.", ("clips in the copper bin", "4")),
         recall("How many clips are in the copper bin?", ("clips in the copper bin", "4"))],
    ],
    "sentences": [
        [teach("The meeting room is Ash and the meeting time is noon.", (ROOM, "Ash"), (TIME, "noon")),
         recall(WHEN, (TIME, "noon"), (ROOM, "Ash"))],
        [teach("My name is Talia and my favorite color is teal.", (NAME, "Talia"), (COLOR, "teal")),
         recall("Which colour do I like best?", (COLOR, "teal")), recall("What is my name?", (NAME, "Talia"))],
        [teach("Mira leads the project and her office is Birch.", (LEAD, "Mira"), ("mira's office", "Birch")),
         recall(OFFICE, (LEAD, "Mira"), ("mira's office", "Birch"))],
        [teach("The red box has 6 bolts and the blue box has 9 bolts.", (RED, "6"), (BLUE, "9")),
         Step("How many bolts are in the red and blue boxes combined?", ((RED, "6", 1), (BLUE, "9", 1)),
              calculation="6 + 9 = 15", result="15 bolts")],
    ],
    "paragraphs": [
        [teach("The launch date is Friday. The backup date is Monday.\nThe project name is Atlas.",
               (LAUNCH, "Friday"), (BACKUP, "Monday"), ("the project name", "Atlas")),
         recall("When is the launch?", (LAUNCH, "Friday")), recall("What is the backup date?", (BACKUP, "Monday")),
         recall("What is the project called?", ("the project name", "Atlas"))],
        [teach("The project name is Aurora. The project budget is 15000. The project lead is Rowan. "
               "Rowan’s office is Birch. The launch date is Monday. The backup date is Friday. "
               "My favorite color is turquoise. My name is Amar.",
               ("the project name", "Aurora"), ("the project budget", "15000"), (LEAD, "Rowan"),
               ("rowan's office", "Birch"), (LAUNCH, "Monday"), (BACKUP, "Friday"),
               (COLOR, "turquoise"), (NAME, "Amar")),
         recall(OFFICE, (LEAD, "Rowan"), ("rowan's office", "Birch")),
         recall("What is my name?", (NAME, "Amar"))],
        [teach("Bin A contains 3 clips. Bin B holds 2 clips. Bin C has 9 clips.", (A, "3"), (B, "2"), (C, "9")),
         Step("How many clips in bins A and B?", ((A, "3", 1), (B, "2", 1)),
              calculation="3 + 2 = 5", result="5 clips")],
    ],
    "schedules": [
        [EVENT, Step(WHEN, EVENT.facts)],
        [teach("We’re meeting Friday at 2:30 PM in Room Pine.", (DAY, "Friday"), (TIME, "2:30 PM"), (ROOM, "Pine")),
         recall("Where are we meeting?", (ROOM, "Pine")), recall("And when?", (DAY, "Friday"), (TIME, "2:30 PM"))],
        [teach("Our meeting is at 4 PM in Aspen on Monday.", ("our meeting time", "4 PM"),
               ("our meeting location", "Aspen"), ("our meeting day", "Monday")),
         recall("What time and where is our meeting?", ("our meeting time", "4 PM"), ("our meeting location", "Aspen"))],
    ],
    "updates": [
        [teach("The meeting room is Birch and the meeting day is Monday.", (ROOM, "Birch"), (DAY, "Monday")),
         teach("Correction: the meeting room is Pine.", (ROOM, "Pine"), turn=3),
         Step(WHEN, ((DAY, "Monday", 1), (ROOM, "Pine", 3))),
         Step("Forget the meeting room.", ((ROOM, "", 7),), "withdrawn"),
         Step("What is the meeting room?", ((ROOM, "", 7),), "withdrawn"),
         recall("What day is the meeting?", (DAY, "Monday"))],
        [teach("The meeting day is Tuesday and the meeting room is Elm.", (DAY, "Tuesday"), (ROOM, "Elm")),
         Step("The meeting room is Pine.", ((ROOM, "Elm", 1), (ROOM, "Pine", 3)), "conflict"),
         Step("Where are we meeting?", ((ROOM, "Elm", 1), (ROOM, "Pine", 3)), "conflict"),
         recall("What day is the meeting?", (DAY, "Tuesday")),
         teach("Correction: the meeting room is Cypress.", (ROOM, "Cypress"), turn=9),
         Step(WHEN, ((DAY, "Tuesday", 1), (ROOM, "Cypress", 9)))],
    ],
    "selective_save": [[EVENT]],
}

# A complete pair inside a quotation, proposal or hypothetical must not
# become two independent user assertions when punctuation is split.
CONTROLS = (
    'Translate "The meeting room is Birch. The meeting time is noon." into French.',
    "If the meeting room is Pine and the meeting time is noon, remind me.",
    "Maybe the meeting room is Birch and the meeting time is noon.",
    "Is the meeting room Birch and the meeting time noon?",
    "The meeting room is either Birch or Pine. The meeting time might be noon.",
)


def ask(client, path, step, history, *, other=False):
    expected = [(k, v, n) for k, v, n in step.facts if v]
    saved = [k for k, v, n in expected if n is None]
    turns = sorted({n for _, _, n in step.facts if n is not None})
    memory = client.ask(client.other if other else client.primary, step.text, path=path, history=history,
                        status=step.status, saved=saved, turns=turns)
    facts = memory["facts"]
    check(sorted(f["label"] for f in facts) == sorted({k for k, _, _ in step.facts}), "Wrong fields")
    check(all(f["status"] == step.status for f in facts), "Wrong field status")
    actual = [(f["label"], e["value"], e["turn"]) for f in facts for e in f["entries"]
              if "ended_turn" not in e and e["state"] in ("current", "conflict")]
    check(Counter(actual) == Counter(expected), f"Wrong active facts: {actual}")
    check(memory.get("calculation", "") == step.calculation, "Wrong calculation")
    answer = history[-1]["content"]
    phrases = [step.result] if step.calculation else [v for _, v, _ in expected]
    check(all(re.search(rf"\b{re.escape(value)}\b", answer, re.I) for value in phrases), f"Wrong reply: {answer}")
    for fact in facts:
        for entry in fact["entries"]:
            if "ended_turn" in entry:
                check(entry["value"].casefold() not in answer.casefold(), "Outdated value in reply")
    if step.offer:
        candidates = [dict(label=k, value=v) for k, v, _ in expected]
        if len(candidates) == 1:
            check(memory.get("save_candidate") == candidates[0], "Wrong individual save option")
        else:
            check("save_candidate" not in memory and
                  sorted(memory.get("save_candidates", []), key=lambda f: f["label"]) ==
                  sorted(candidates, key=lambda f: f["label"]), "Wrong multi-fact save options")
    else:
        check(not memory.get("save_candidates") and not memory.get("save_candidate"), "Unexpected save option")
    return memory


def play(client, path, group, script):
    from rei0.conversation_memory import Memory

    before = client.profile(client.primary)
    check(not before["facts"], "Expected an empty profile")
    if group == "abstention":
        reader = Memory()
        reply = reader.apply(script, 1)
        check(not any(f.status in ("current", "conflict") for f in reader.facts.values()), "False assertion")
        check(not reply or not (reply[1].get("save_candidate") or reply[1].get("save_candidates")), "False save option")
        for label in (ROOM, TIME):
            history = [dict(role="user", content=script)]
            ask(client, path, Step(f"What is {label}?", ((label, "", None),), "unknown"), history)
            check(not re.search(r"\b(?:Birch|Pine|noon)\b", history[-1]["content"], re.I), "False recall")
    else:
        history = []
        for step in script:
            memory = ask(client, path, step, history)
    check(client.profile(client.primary) == before, "Chat wrote to saved memory")
    if group == "selective_save":
        chosen = next(f for f in memory["save_candidates"] if f["label"] == DAY)
        after = client.profile(client.primary, "save", version=before["version"], **chosen)
        check(after["facts"] == [dict(label=DAY, value="Tuesday")], "Unexpected additional saved facts")
        ask(client, path, Step("What day is the meeting?", ((DAY, "Tuesday", None),)), [])
        for label in (TIME, PLACE):
            ask(client, path, Step(f"What is {label}?", ((label, "", None),), "unknown"), [])
        ask(client, path, Step("What day is the meeting?", ((DAY, "", None),), "unknown"), [], other=True)
        check(client.profile(client.primary) == after and not client.profile(client.other)["facts"], "Profile changed")


def run():
    from rei0.local_ai import LocalAIError, LocalOllamaModel, StandaloneREI
    from rei0.local_ai_server import make_server

    passed, failures, replies = Counter(), {}, Counter()
    with TemporaryDirectory() as root, patch.object(
            LocalOllamaModel, "_transport", side_effect=LocalAIError("Offline trial")) as transport:
        with make_server(StandaloneREI(), port=0, memory_db=Path(root) / "trial.sqlite3") as server:
            worker = threading.Thread(target=server.serve_forever, args=(.02,), daemon=True)
            worker.start()
            try:
                for group, scripts in {**SCRIPTS, "abstention": CONTROLS}.items():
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
    return {group: passed[group] for group in BASELINE}, failures, dict(replies), transport.call_count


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
    passed, failures, replies, blocked = run()
    totals = {group: len(scripts) for group, scripts in SCRIPTS.items()}
    totals["abstention"] = len(CONTROLS)
    report = dict(runtime=runtime, previous_commit=PREVIOUS, baseline_passed=BASELINE,
                  passed=passed, cases=totals, replies=replies, blocked_model_requests=blocked)
    if failures:
        report["failures"] = failures
    print(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False))
    if args.replay_baseline:
        check(passed == BASELINE, "Earlier results changed")
    else:
        check(not failures and not blocked and passed == totals, "Natural language checks failed")


if __name__ == "__main__":
    main()
