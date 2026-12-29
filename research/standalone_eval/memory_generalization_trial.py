"""Offline Adaptive memory checks through both HTTP interfaces.

Run python -m research.standalone_eval.memory_generalization_trial from this
checkout. Add --replay-baseline /path/to/previous/REI to check the earlier
results with the REI source tree from 28fccaa. No live model is used in
either run. Passing requires an exact set of chat and saved sources, the
expected answer and status, and no attempt to reach a model on either API.
Each dialogue is one case, including the 24-turn one.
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


PREVIOUS = "28fccaac896e98c46fb6f3924434b2a504327b39"
RUNTIME = "be95f2a76bf3208c290b02d05f2571b214c02035f7b286894f003dcd21d060fb"
# Reproduce these offline pass counts with --replay-baseline. A failed
# script stops at its first unsupported turn, with no fabricated replies.
BASELINE = dict(meeting=0, preferences=1, connections=0, selective_counts=0,
                controls=3, long_chat=0, fresh_chat=1)

ROOM, DAY, TIME = "the meeting room", "the meeting day", "the meeting time"
COLOR, FOOD = "your favorite color", "your favorite food"
LEAD, NORA, LUCA = "the project lead", "nora's office", "luca's office"
AMBER, VIOLET, INDIGO = [f"bolts in the {name} box" for name in ("amber", "violet", "indigo")]
FACTS = {
    ROOM: "Rowan", DAY: "Monday", TIME: "3 PM", "the workshop room": "Magnolia",
    COLOR: "maroon", FOOD: "pesto", LEAD: "Nora", NORA: "Bramble", LUCA: "Poppy",
    AMBER: "16", VIOLET: "7", INDIGO: "31",
}


@dataclass(frozen=True)
class Step:
    text: str
    phrases: tuple[str, ...]
    saved: tuple[str, ...] = ()
    turns: tuple[int, ...] = ()
    status: str = "current"
    calculation: str = ""
    use_profile: bool = True


ROOM_QUERY = Step("Which room is the meeting in?", ("Rowan",), (ROOM,))
TIME_QUERY = Step("What time is the meeting?", ("3 PM",), (TIME,))
COLOR_QUERY = Step("What's my favourite colour again?", ("maroon",), (COLOR,))
FOOD_QUERY = Step("What is my favorite food?", ("pesto",), (FOOD,))
OFFICE = "Where is the project lead’s office?"
LOGISTICS = "When and where is the meeting?"
TOTAL = "How many bolts are in the amber and violet boxes combined?"


LONG_CHAT = (
    Step("The meeting room is Juniper.", ("Juniper",), turns=(1,)),
    Step("My favorite food is risotto.", ("risotto",), turns=(3,)),
    Step("The project lead is Luca.", ("Luca",), turns=(5,)),
    Step("What is the meeting time?", ("3 PM",), (TIME,)),
    Step("The amber box has 13 bolts.", ("13 bolts",), turns=(9,)),
    Step("What is my favorite color?", ("maroon",), (COLOR,)),
    Step("Forget my favorite food.", ("stop using",), (), (13,), "withdrawn"),
    Step("What is the meeting day?", ("Monday",), (DAY,)),
    Step("Where are we meeting?", ("Juniper",), turns=(1,)),
    Step(OFFICE, ("Luca", "Poppy"), (LUCA,), (5,)),
    Step(TOTAL, ("20 bolts",), (VIOLET,), (9,), calculation="13 + 7 = 20"),
    Step("The meeting room is Spruce.", ("Juniper", "Spruce"), (), (1, 23), "conflict"),
    Step(ROOM_QUERY.text, ("Juniper", "Spruce"), (), (1, 23), "conflict"),
    Step("Correction: the meeting room is Willow.", ("Willow",), turns=(27,)),
    Step("The meeting time is 4 PM.", ("4 PM",), turns=(29,)),
    Step("Correction: the amber box has 4 bolts.", ("4 bolts",), turns=(31,)),
    Step("What is my favorite food?", ("withdrew",), (), (13,), "withdrawn"),
    Step(LOGISTICS, ("Monday", "4 PM", "Willow"), (DAY,), (27, 29)),
    COLOR_QUERY,
    Step(TOTAL, ("11 bolts",), (VIOLET,), (31,), calculation="4 + 7 = 11"),
    Step("What is the workshop room?", ("Magnolia",), ("the workshop room",)),
    Step(OFFICE, ("Luca", "Poppy"), (LUCA,), (5,)),
    Step("What is my favorite food?", ("withdrew",), (), (13,), "withdrawn"),
    Step(LOGISTICS, ("Monday", "4 PM", "Willow"), (DAY,), (27, 29)),
)

CASES = {
    "meeting": [
        (ROOM_QUERY,),
        (Step("Where are we meeting?", ("Rowan",), (ROOM,)),),
        (TIME_QUERY,),
        (Step("Remind me what day the meeting is on.", ("Monday",), (DAY,)),),
        (Step("What is the meeting day?", ("Monday",), (DAY,)),
         Step("And where?", ("Rowan",), (ROOM,))),
    ],
    "preferences": [
        (Step("Which color is my favorite?", ("maroon",), (COLOR,)),),
        (COLOR_QUERY,), (FOOD_QUERY,),
    ],
    "connections": [
        (Step(LOGISTICS, ("Monday", "3 PM", "Rowan"), (DAY, TIME, ROOM)),),
        (Step("What time and where is the meeting?", ("3 PM", "Rowan"), (TIME, ROOM)),),
        (Step(OFFICE, ("Nora", "Bramble"), (LEAD, NORA)),),
        (Step("The project lead is Luca.", ("Luca",), turns=(1,)),
         Step("What is the project lead's office?", ("Luca", "Poppy"), (LUCA,), (1,))),
    ],
    "selective_counts": [
        (Step(TOTAL, ("23 bolts",), (AMBER, VIOLET), calculation="16 + 7 = 23"),),
        (Step("What is the total number of bolts in the indigo box and the amber box?",
              ("47 bolts",), (INDIGO, AMBER), calculation="31 + 16 = 47"),),
        (Step("Which has more bolts, the violet box or the indigo box?",
              ("indigo box", "31 bolts"), (VIOLET, INDIGO), calculation="max(7, 31) = 31"),),
    ],
    "controls": [
        (Step("What is the appointment room?", ("confirmed",), status="unknown"),),
        (Step("What is my favorite sport?", ("confirmed",), status="unknown"),),
        (Step("What is the meeting room?", ("confirmed",), status="unknown", use_profile=False),),
        (Step("How many bolts are in the amber and sable boxes combined?",
              ("sable",), (AMBER,), status="unknown"),),
        (Step("Forget the meeting room.", ("stop using",), (), (1,), "withdrawn"),
         Step(ROOM_QUERY.text, ("withdrew",), (), (1,), "withdrawn")),
    ],
    "long_chat": [LONG_CHAT],
    "fresh_chat": [(FOOD_QUERY, Step("What is the meeting room?", ("Rowan",), (ROOM,)),
                    Step("What is the meeting time?", ("3 PM",), (TIME,)))],
}


def mentions(text, phrase):
    return bool(re.search(rf"\b{re.escape(phrase)}\b", text, re.I))


def play(client, path, steps, transport):
    history = []
    for number, step in enumerate(steps, 1):
        calls = transport.call_count
        try:
            key = client.primary if step.use_profile else None
            memory = client.ask(key, step.text, path=path, history=history,
                                status=step.status, saved=step.saved, turns=step.turns)
            check(transport.call_count == calls, "Model request")
            answer = history[-1]["content"]
            check(all(mentions(answer, phrase) for phrase in step.phrases), f"Unexpected reply: {answer}")
            check(memory.get("calculation", "") == step.calculation, "Wrong or unsupported calculation")
            for quantity in re.findall(r"\b\d+ bolts?\b", answer.casefold()):
                check(quantity in step.phrases, f"Unexpected count: {answer}")
            for value in (*FACTS.values(), "Juniper", "Spruce", "Willow", "risotto", "4 PM"):
                if not value.isdecimal() and mentions(answer, value):
                    check(value in step.phrases, f"Unrelated or stale value: {answer}")
        except AssertionError as error:
            return dict(turn=number, text=step.text, reason=str(error),
                        model_requested=transport.call_count > calls)


def run():
    # Import after selecting the runtime in main, so both builds use the same
    # trial and the exact same offline HTTP client.
    from rei0.local_ai import LocalAIError, LocalOllamaModel, StandaloneREI
    from rei0.local_ai_server import make_server

    client = Trial()
    passed, failures = Counter(), {}
    with TemporaryDirectory() as root, patch.object(
            LocalOllamaModel, "_transport", side_effect=LocalAIError("Offline trial")) as transport:
        with make_server(StandaloneREI(), port=0, memory_db=Path(root) / "trial.sqlite3") as server:
            client.base = f"http://127.0.0.1:{server.server_port}"
            worker = threading.Thread(target=server.serve_forever, args=(.02,), daemon=True)
            worker.start()
            try:
                state = client.profile(client.primary)
                for label, value in FACTS.items():
                    state = client.profile(client.primary, "save", version=state["version"], label=label, value=value)
                for group, scripts in CASES.items():
                    for index, script in enumerate(scripts, 1):
                        failed = {}
                        for path in (CHAT, COMPAT):
                            failure = play(client, path, script, transport)
                            if failure:
                                failed[path] = failure
                        if failed:
                            failures[f"{group}_{index}"] = failed
                        else:
                            passed[group] += 1
                check(client.profile(client.primary) == state, "Conversation modified saved facts")
            finally:
                server.shutdown()
                worker.join(timeout=5)
    summary = {group: passed[group] for group in CASES}
    return summary, failures, client.replies, transport.call_count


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
    totals = {group: len(scripts) for group, scripts in CASES.items()}
    report = dict(runtime=runtime, previous_commit=PREVIOUS, baseline_passed=BASELINE,
                  passed=passed, cases=totals, replies=replies, blocked_model_requests=blocked)
    if failures:
        report["failures"] = failures
    print(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False))
    if args.replay_baseline:
        check(passed == BASELINE, "Earlier results changed")
    else:
        check(not failures and not blocked and passed == totals, "Generalization checks failed")


if __name__ == "__main__":
    main()
