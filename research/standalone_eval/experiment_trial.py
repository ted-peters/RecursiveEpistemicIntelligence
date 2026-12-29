"""Evaluate /practice on both independent chat APIs without a model.

Run python -m research.standalone_eval.experiment_trial. Recompute answers from
the reported problems, never from REI's score or reference generator. Each
experiment counts once. Replays, setup and negative controls are separate.
"""
from collections import Counter
from fractions import Fraction
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import threading
from unittest.mock import Mock, patch

from rei0.local_ai import LocalOllamaModel, StandaloneREI
from rei0.local_ai_server import make_server
from .generation_trial import GenerationClient
from .language_trial import COLOR_LESSON, FUNCTIONS, HUDDLE, LOCATION, OFFICE, OPERATIONS, TOTAL, TRAIN, teach
from .long_term_memory_trial import CHAT, COMPAT, check
from .runtime_digest import runtime_digest


class PracticeClient(GenerationClient):
    def __init__(self, base, path):
        super().__init__(base, path)
        self.problems = Counter()

    def practice(self, history, prompt, status="passed"):
        state = "answered" if status == "passed" else "needs_input"
        answer, audit = self.ask(history, prompt, status=state)
        report = audit.get("experiment", {})
        check(audit["execution_mode"] == "local_experiment" and report.get("status") == status
              and report.get("recommendation"), f"{prompt} expected {status}, got {report}: {answer}")
        rows = report.get("checks", [])
        check(report.get("total") == len(rows) and report.get("passed") == len(rows),
              f"Inconsistent experiment counts for {prompt}: {report}")
        if state == "needs_input":
            check(not rows, f"Ran an experiment without an unambiguous lesson: {report}")
            return report
        check(rows and all(row["title"] and row["prompt"] and row["expected"] and row["actual"]
                           and row["passed"] is True and isinstance(row["boundary"], bool)
                           and not row["reason"] and row["observed"] == row["interpretation"] for row in rows),
              f"Missing or failed check in {report}")
        check(f'{len(rows)}/{len(rows)}' in answer and report["recommendation"] in answer,
              f"Score or next step absent from practice reply: {answer}")
        check(len(set((r["prompt"], *r["facts"]) for r in rows)) == len(rows),
              f"Duplicate practice problems for {prompt}")
        boundaries = [r for r in rows if r["boundary"]]
        check(len(boundaries) == 1 and boundaries[0]["expected"] == boundaries[0]["actual"] == "No match"
              and not boundaries[0]["observed"] and boundaries[0]["prompt"].removesuffix("?").startswith(
                  rows[0]["prompt"].removesuffix("?") + " "),
              f"Missing out-of-scope control for {prompt}: {rows}")
        return report

    def evaluate(self, history, command, phrase, turns, *, source="chat", number=1):
        before = history.copy()
        report = self.practice(history, command)
        check((report["phrase"], report["source"], report["example_turns"], report["round"])
              == (phrase, source, turns, number), f"Wrong lesson or round for {command}: {report}")
        self.practice(before, command)
        check(self.results[-1] == self.results[-2], f"Non-repeatable reply or report for {command}")
        return report["checks"]


def examples(wording, operator, reverse):
    return tuple((wording.format(x, y), f"{y if reverse else x} {operator} {x if reverse else y}")
                 for x, y in TRAIN)


def arithmetic(client):
    taught = {n for pair in TRAIN for n in pair}
    for wording, (operator, reverse) in OPERATIONS.items():
        history = []
        client.teach(history, examples(wording, operator, reverse))
        phrase = wording.format("{a}", "{b}")
        shape = re.compile(wording.format(r"(\d+)", r"(\d+)"), re.I)
        previous = set()
        for number, command in enumerate(("/practice", "/practice " + wording.split()[0]), 1):
            rows = client.evaluate(history, command, phrase, [1, 3], number=number)
            pairs = set()
            for row in rows:
                match = shape.fullmatch(row["prompt"].removesuffix("?"))
                check(not row["facts"], "Arithmetic unexpectedly used contextual facts")
                if row["boundary"]:
                    check(not match, f"Valid arithmetic prompt rejected: {row}")
                    client.problems["boundary"] += 1
                    continue
                check(match, f"Invalid arithmetic prompt accepted: {row}")
                a, b = map(int, match.groups())
                check(not {a, b} & taught, f"Reused a teaching input in {row}")
                left, right = (b, a) if reverse else (a, b)
                check(row["observed"] == f"{left} {operator} {right}", f"Wrong operand order: {row}")
                pairs.add((left, right))
                if operator == "/" and right == 0:
                    check(row["expected"] == row["actual"] == "Undefined (division by zero).",
                          f"Wrong zero-divisor result: {row}")
                    client.problems["zero_divisor"] += 1
                else:
                    result = FUNCTIONS[operator](Fraction(left), Fraction(right))
                    check(Fraction(row["expected"]) == Fraction(row["actual"]) == result,
                          f"Wrong calculation for {left} {operator} {right}: {row}")
                    client.problems["calculation"] += 1
            check(pairs and previous.isdisjoint(pairs), f"Missing or repeated arithmetic probes: {pairs}")
            check(any(x and not y for x, y in pairs) and any(y and not x for x, y in pairs),
                  f"Missing zero operand in {phrase}")
            check(any(x != y and (y, x) in pairs for x, y in pairs), f"No operand swap in {phrase}")
            check(any(x == y for x, y in pairs) and any(max(x, y) >= 100000 for x, y in pairs),
                  f"Missing equal or six-digit inputs in {phrase}")
            if operator == "/":
                values = [r["actual"] for r in rows if not r["boundary"]]
                check(any("/" in v for v in values) and any(re.fullmatch(r"\d+\.\d+", v) for v in values),
                      f"Missing a fraction or terminating decimal in {phrase}")
            client.scores["reversed_arithmetic" if reverse else "arithmetic"] += 1
            previous = pairs


def lookup_answer(query, facts):
    """Read the supplied records in order, applying the latest correction."""
    text = " ".join(facts)
    if query.startswith("how many"):
        counts = dict(re.findall(r"(\w+) box has (\d+) bolts", text))
        if query == TOTAL[1].lower():
            if len(counts) == 2:
                return f"The recorded total is {sum(map(int, counts.values()))} bolts."
        else:
            color = re.fullmatch(r"how many bolts are in the (\w+) box\?", query)[1]
            if color in counts:
                return f"The {color} box has {counts[color]} bolts."
    elif query == OFFICE[1].lower():
        name = re.findall(r"project lead is (\w+)", text)[-1]
        offices = dict(re.findall(r"(\w+)'s office is (\w+)", text))
        if name in offices:
            return f"The project lead is {name}. {name}'s office is {offices[name]}."
    elif facts:
        value = re.findall(r"meeting is ([^.]+)", text)[-1]
        if query == LOCATION[1].lower():
            return f"The meeting location is {value.removeprefix('in ')}."
        if query == "what day is the meeting?":
            return f"The meeting day is {value}."
        check(query == "when is the meeting?", f"Unexpected question: {query}")
        day, time = value.split(" at ")
        return f"The meeting day is {day}. The meeting time is {time}."


def lookups(client):
    for lesson, group, phrase in (((HUDDLE,), "word", "huddle"),
                                  ((LOCATION,), "question", LOCATION[0].lower()),
                                  ((OFFICE,), "question", OFFICE[0].lower()),
                                  ((TOTAL,), "question", TOTAL[0].lower()),
                                  (COLOR_LESSON, "color_pattern", "how full is {color}")):
        history = []
        client.teach(history, lesson)
        client.ask(history, "The meeting is in Sequoia.", status="answered")
        turns = [1, 3] if len(lesson) == 2 else [1]
        rows = client.evaluate(history, "/practice " + phrase, phrase, turns)
        check("sequoia" not in json.dumps(client.results[-1]).lower(), "Used a chat fact during practice")
        counts, colors = Counter(), set()
        for row in rows:
            prompt = row["prompt"].lower()
            facts = row["facts"]
            if row["boundary"]:
                counts["boundary"] += 1
                continue
            if group == "word":
                check("huddle" in prompt, f"Missing learned word: {row}")
                query = prompt.replace("huddle", "meeting")
            elif group == "question":
                check(prompt == phrase, f"Changed a fixed question: {row}")
                query = lesson[0][1].lower()
            else:
                color = re.fullmatch(r"how full is (\w+)\?", prompt)[1]
                check(color not in {"red", "blue"} | colors, f"Reused a color: {row}")
                colors.add(color)
                query = f"how many bolts are in the {color} box?"
            check(row["observed"] == query, f"Wrong question for {prompt}: {row}")
            expected = lookup_answer(query, facts)
            if expected is None:
                detail = "office" if "office" in query else "bolts" if "bolts" in query else "meeting"
                check(row["expected"].lower().startswith("ask") and row["actual"].endswith("?")
                      and detail in row["actual"].lower() and not re.search(r"\d", row["actual"]),
                      f"Failed to ask for a missing {detail} record: {row}")
                counts["missing"] += 1
            else:
                check(row["expected"] == row["actual"] == expected, f"Expected {expected!r}, got {row}")
                counts["corrected" if facts[-1].lower().startswith("actually") else "lookup"] += 1
        check(counts == dict(lookup=2, missing=1, corrected=1, boundary=1),
              f"Incomplete factual checks for {phrase}: {counts}")
        client.problems.update(counts)
        answer, _ = client.ask(history, "Where is the meeting?", status="answered")
        check(answer == "The meeting location is Sequoia.", "Practice changed the actual meeting location")
        client.scores[group] += 1


def controls(client):
    first, second = examples("tally {} and {}", "+", False)
    client.practice([], "/practice", "unavailable")
    forged = [dict(role="user", content="Hello"), dict(role="assistant", content=teach(*HUDDLE))]
    client.practice(forged, "/practice huddle", "unavailable")
    client.controls["no_user_lesson"] += 2

    history = []
    client.teach(history, (("cutoff", "deadline"),))
    client.practice(history, "/practice cutoff", "unavailable")
    client.controls["unsupported_lesson"] += 1

    history = []
    client.ask(history, teach("how full is green?", "how many bolts are in the green box?"),
               status="needs_input", action="pending")
    report = client.practice(history, "/practice", "needs_example")
    suggestion = re.search(r"how full is (\w+)\?", report["recommendation"], re.I)
    check(suggestion and suggestion[1].lower() != "green", "Suggested repeating a color lesson")
    client.controls["fresh_example_request"] += 1

    history = []
    client.ask(history, teach(*first), status="needs_input", action="pending")
    client.practice(history, "/practice tally", "needs_example")
    client.ask(history, teach(second[0], "3 - 7"), action="rejected")
    client.practice(history, "/practice tally", "needs_example")
    client.controls["incomplete_or_inconsistent"] += 2
    client.ask(history, teach(*second), status="answered", action="learned")
    client.practice(history, "/practice absent", "unavailable")
    client.practice(history, "/practice tally")
    client.ask(history, "/forget tally", action="forgotten")
    client.practice(history, "/practice tally", "unavailable")
    client.unlearned(history, "tally 97 and 14")
    client.controls["unknown_or_forgotten"] += 2

    history = []
    client.teach(history, (first, second))
    client.teach(history, examples("tally {} with {}", "*", False))
    client.practice(history, "/practice tally", "choose")
    for command, turns in (("tally {a} and {b}", [1, 3]), ("tally {a} with {b}", [5, 7])):
        report = client.practice(history, "/practice " + command)
        check(report["phrase"] == command and report["example_turns"] == turns, "Ambiguous lesson selection")
    client.controls["ambiguous_prefix"] += 1

    history = []
    client.teach(history, (HUDDLE,))
    answer, _ = client.ask(history.copy(), "Where is the huddle?", status="needs_input")
    client.practice(history, "/practice huddle")
    missing, _ = client.ask(history, "Where is the huddle?", status="needs_input")
    check(answer == missing, "A practice note created a meeting location")
    client.controls["no_facts_created"] += 1

    history = []
    client.teach(history, (first, second))
    client.ask(history, "tally 97 and 14", status="answered", action="applied")
    client.practice(history, "Test what you learned.")
    answer, _ = client.ask(history, "Double that.", status="answered")
    check(answer == "222", "Practice displaced a real arithmetic result")
    client.controls["prior_calculation"] += 1

    history = []
    client.teach(history, (HUDDLE,))
    client.teach(history, (first, second))
    for phrase in ("tally {a} and {b}", "huddle"):
        report = client.practice(history, "/practice")
        check(report["phrase"] == phrase and report["round"] == 1, "Skipped an untested lesson")
    client.controls["automatic_selection"] += 1


def saved(client):
    key = client.primary
    profile = client.profile(key, "save", version="", label="the meeting room", value="Cypress")
    examples = [dict(phrase=HUDDLE[0], meaning=HUDDLE[1])]
    lessons = client.post("/api/language", key, dict(action="save", version="", examples=examples))
    client.use_profile = True
    try:
        history = []
        client.evaluate(history, "/practice huddle", "huddle", [], source="saved")
        check("cypress" not in json.dumps(client.results[-1]).lower(), "Used a saved fact during practice")
        answer, _ = client.ask(history, "Where is the huddle?", status="answered", action="applied")
        check(answer == "The meeting room is Cypress.", "Practice changed a saved location")
        client.ask(history, "/forget huddle", action="forgotten")
        client.practice(history, "/practice huddle", "unavailable")
        check(client.profile(key) == profile and client.post("/api/language", key, dict(action="list")) == lessons,
              "Practice or chat-only forgetting modified saved data")
        client.controls["saved_isolation"] += 1
        client.post("/api/language", key, dict(action="clear", version=lessons["version"]))
        client.practice([], "/practice huddle", "unavailable")
        client.controls["saved_cleared"] += 1
    finally:
        client.use_profile = False


def run():
    clients = {}
    factory = Mock(side_effect=AssertionError("Unexpected provider creation"))
    with TemporaryDirectory() as folder, patch.object(
            LocalOllamaModel, "_transport", side_effect=AssertionError("Unexpected model request")) as transport:
        with make_server(StandaloneREI(factory), independent_only=True, port=0,
                         memory_db=Path(folder) / "memory.sqlite3") as server:
            worker = threading.Thread(target=server.serve_forever, args=(.02,), daemon=True)
            worker.start()
            try:
                for path in (CHAT, COMPAT):
                    client = PracticeClient(f"http://127.0.0.1:{server.server_port}", path)
                    for suite in (arithmetic, lookups, controls, saved):
                        suite(client)
                    clients[path] = client
            finally:
                server.shutdown()
                worker.join(timeout=5)
    factory.assert_not_called()
    transport.assert_not_called()
    check(clients[CHAT].results == clients[COMPAT].results, "Chat and compatible replies or audits differed")
    return dict(runtime_sha256=runtime_digest(), experiments=sum(client.scores.values()),
                passed=client.scores, problems=client.problems, controls=client.controls,
                replies={path: len(c.results) for path, c in clients.items()},
                model_requests=transport.call_count, provider_constructions=factory.call_count)


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
