"""Check chat-taught wording with model access disabled on both local APIs.

Run python -m research.standalone_eval.language_trial. Each scored request
has an untaught comparison and a separate canonical control, all with the
same facts. Probe values and colors are absent from the two-example lessons.
An exact question tests recall of wording with different underlying facts.
Setup, teaching, controls and repeated API calls do not inflate the score.
"""
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
import json
import operator
import threading
from unittest.mock import Mock, patch

from rei0.local_ai import LocalOllamaModel, StandaloneREI
from rei0.local_ai_server import make_server
from .long_term_memory_trial import CHAT, COMPAT, Trial, check
from .runtime_digest import runtime_digest


@dataclass(frozen=True)
class Probe:
    group: str
    examples: tuple
    question: str
    canonical: str
    expected: str | Fraction
    fact: str = ""


LOCATION = ("Where do we gather?", "Where is the meeting?")
TIME = ("How late is our meetup?", "What time is the meeting?")
TOTAL = ("What is our supply total?", "How many bolts are in both boxes?")
LEAD = ("Who runs our team?", "Who is the project lead?")
OFFICE = ("Where does our lead work?", "Where is the project lead's office?")
HUDDLE = ("huddle", "meeting")
COLOR_LESSON = tuple((f"how full is {color}?", f"how many bolts are in the {color} box?")
                     for color in ("red", "blue"))
OPERATIONS = {
    "tally {} and {}": ("+", False),
    "trim {} by {}": ("-", False),
    "remove {} from {}": ("-", True),
    "bundle {} with {}": ("*", False),
    "share {} among {}": ("/", False),
    "groups of {} in {}": ("/", True),
}
FUNCTIONS = {"+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv}
TRAIN = ((8, 5), (3, 7))
HOLDOUT = ((11, 2), (2, 11), (19, 13), (6, 6), (0, 9), (9, 0), (47, 12), (40, 16))


def lookups():
    for day, time, room in (("Monday", "noon", "Cedar"), ("Thursday", "4 PM", "Willow")):
        fact = f"The meeting is {day} at {time}."
        result = f"The meeting day is {day}. The meeting time is {time}."
        yield Probe("word", (HUDDLE,), "When is the huddle?", "When is the meeting?", result, fact)
        yield Probe("question", (TIME,), *TIME, f"The meeting time is {time}.", fact)
        fact = f"The meeting is in {room}."
        result = f"The meeting location is {room}."
        yield Probe("word", (HUDDLE,), "Where is the huddle?", LOCATION[1], result, fact)
        yield Probe("question", (LOCATION,), *LOCATION, result, fact)

    for name, office in (("Mira", "Birch"), ("Omar", "Oak")):
        fact = f"{name} leads the project. {name}'s office is {office}."
        lead, detail = f"The project lead is {name}.", f"{name}'s office is {office}."
        yield Probe("word", (("workspace", "office"),), f"Where is {name}'s workspace?",
                    f"Where is {name}'s office?", detail, fact)
        yield Probe("word", (("skipper", "project lead"),), "Who is the skipper?", LEAD[1], lead, fact)
        yield Probe("word", (("skipper", "project lead"),), "Where is the skipper's office?",
                    OFFICE[1], lead + " " + detail, fact)
        yield Probe("question", (LEAD,), *LEAD, lead, fact)
        yield Probe("question", (OFFICE,), *OFFICE, lead + " " + detail, fact)

    for red, blue in ((9, 4), (18, 0)):
        fact = f"The red box has {red} bolts. The blue box has {blue} bolts."
        result = f"The recorded total is {red + blue} bolts."
        yield Probe("question", (TOTAL,), *TOTAL, result, fact)
        yield Probe("word", (("fasteners", "bolts"),), "How many fasteners are in both boxes?",
                    TOTAL[1], result, fact)
        for color, count in (("red", red), ("blue", blue)):
            question = f"How many bolts are in the {color} box?"
            result = f"The {color} box has {count} bolts."
            for phrase, meaning in (("fasteners", "bolts"), ("crate", "box")):
                yield Probe("word", ((phrase, meaning),), question.replace(meaning, phrase), question, result, fact)

    for color, count in (("green", 21), ("gold", 6), ("black", 0), ("white", 93)):
        fact = f"The {color} box has {count} bolts."
        yield Probe("color_pattern", COLOR_LESSON, f"How full is {color}?",
                    f"How many bolts are in the {color} box?", fact, fact)


def calculations():
    for template, (symbol, reverse) in OPERATIONS.items():
        def pair(a, b):
            left, right = (b, a) if reverse else (a, b)
            return template.format(a, b), f"{left} {symbol} {right}"

        examples = tuple(pair(*args) for args in TRAIN)
        for a, b in HOLDOUT:
            left, right = (b, a) if reverse else (a, b)
            expected = ("Undefined (division by zero)." if symbol == "/" and right == 0
                        else FUNCTIONS[symbol](Fraction(left), Fraction(right)))
            group = "reversed_arithmetic" if reverse else "arithmetic"
            yield Probe(group, examples, *pair(a, b), expected)


def teach(phrase, meaning):
    return f'When I say "{phrase}", I mean "{meaning}".'


def normal(text):
    return " ".join(text.lower().split()).rstrip(".?")


class Client(Trial):
    def __init__(self, base, path):
        super().__init__()
        self.base, self.path = base, path
        self.results = []
        self.scores = Counter()
        self.untaught = Counter()
        self.first_only = 0
        self.controls = Counter()

    def ask(self, history, text, *, status=None, action=None):
        user = dict(role="user", content=text)
        chat = self.path == CHAT
        body = (dict(message=text, history=history) if chat else
                dict(messages=history + [user], model="rei-local"))
        data = self.post(self.path, None, dict(mode="independent", **body))
        where = f"{self.path} {text!r}"
        if chat:
            answer, audit = data["answer"], data["audit"]
            check(data["model"] is None and data["mode"] == "independent", where)
        else:
            answer, audit = data["choices"][0]["message"]["content"], data["rei_audit"]
            check(data["model"] == "rei-local" and data["usage"]["total_tokens"] == 0, where)
        result, source = audit["independent"], audit["provenance"]
        check(answer.strip() and audit["mode"] == "independent" and result["model_access"] == "disabled"
              and audit["model_calls"] == audit["model_reported_tokens"] == source["failed_attempts"] == 0
              and source["kind"] == "local" and source["model"] is None and source["model_role"] == "none",
              f"Unexpected model attribution or empty reply for {where}")
        if status:
            check(result["status"] == status, f"{where} expected {status}, got {result}: {answer}")
        if action:
            check(audit.get("language", {}).get("action") == action, f"{where} expected {action}: {answer}")
        self.results.append((text, answer, audit))
        history.extend((user, dict(role="assistant", content=answer)))
        return answer, audit

    def teach(self, history, examples):
        for number, pair in enumerate(examples, 1):
            final = number == len(examples)
            _, audit = self.ask(history, teach(*pair), status="answered" if final else "needs_input",
                                action="learned" if final else "pending")
        return audit["language"]["rule"]

    def unlearned(self, history, text):
        answer, audit = self.ask(history, text)
        status = audit["independent"]["status"]
        check(status in ("unsupported", "needs_input") and audit.get("language", {}).get("action") != "applied",
              f"Unexpected result without a matching rule for {text!r}: {answer}")
        return status

    def task(self, history, probe, *, taught):
        if probe.fact:
            self.ask(history, probe.fact, status="answered")
        question = probe.question if taught else probe.canonical
        answer, audit = self.ask(history, question, status="answered", action="applied" if taught else None)
        expected = probe.expected
        value = Fraction(answer) if isinstance(expected, Fraction) else answer
        check(value == expected, f"{question} expected {expected}, got {answer}")
        if probe.fact:
            check(audit["conversation_memory"]["source_turns"] == [len(history) - 3],
                  f"Expected the given fact as the sole source for {question}")
        else:
            math = audit["calculation"]
            check((math["left"], math["operator"], math["right"]) == tuple(probe.canonical.split())
                  and math["value"] == answer, f"Wrong operands or operation for {question}")
        return answer, audit

    def run_probe(self, probe):
        baseline = []
        if probe.fact:
            self.ask(baseline, probe.fact, status="answered")
        self.untaught[self.unlearned(baseline, probe.question)] += 1
        reference, _ = self.task([], probe, taught=False)
        history = []
        rule = self.teach(history, probe.examples)
        if len(probe.examples) == 2:
            partial = history[:2]
            if probe.fact:
                self.ask(partial, probe.fact, status="answered")
            _, provisional = self.ask(partial, probe.question, status="needs_input", action="pending")
            check(provisional["language"]["example_turns"] == [1]
                  and not {"calculation", "conversation_memory"}.intersection(provisional),
                  f"Used an unconfirmed pattern for {probe.question}")
            self.first_only += 1
        answer, audit = self.task(history, probe, taught=True)
        detail = audit["language"]
        expected_kind = probe.group if probe.group in ("word", "question") else "pattern"
        sources = [1] if len(probe.examples) == 1 else [1, 3]
        check(rule["kind"] == expected_kind and detail["source"] == "chat" and detail["rule"] == rule
              and detail["example_turns"] == sources and audit["observer"]["user_message"] == probe.question
              and normal(detail["interpretation"]) == normal(probe.canonical) and reference == answer,
              f"Wrong lesson, interpretation or answer for {probe.question}")
        self.scores[probe.group] += 1


def updates(client):
    # The rule should fetch current inputs, not cache the first answer.
    for pair, fact, answer, change, revised, sources in (
            (LOCATION, "The meeting is in Cedar.", "The meeting location is Cedar.",
             "Correction: the meeting is in Willow.", "The meeting location is Willow.", [7]),
            (OFFICE, "Mira leads the project. Mira's office is Birch.",
             "The project lead is Mira. Mira's office is Birch.", "Correction: Mira's office is Hazel.",
             "The project lead is Mira. Mira's office is Hazel.", [3, 7]),
            (TOTAL, "The red box has 9 bolts. The blue box has 4 bolts.", "The recorded total is 13 bolts.",
             "I added 8 bolts to the blue box.", "The recorded total is 21 bolts.", [3, 7])):
        history = []
        client.teach(history, (pair,))
        client.ask(history, fact, status="answered")
        original, first = client.ask(history, pair[0], status="answered", action="applied")
        check(original == answer and first["conversation_memory"]["source_turns"] == [3], "Bad first lookup")
        client.ask(history, change, status="answered")
        new, second = client.ask(history, pair[0], status="answered", action="applied")
        check(new == revised and second["conversation_memory"]["source_turns"] == sources,
              f"Incorrect revision after {change}")
        client.controls["changed_facts"] += 1


def controls(client):
    updates(client)
    history = []
    client.teach(history, (HUDDLE,))
    listing, _ = client.ask(history, "/vocabulary", action="list")
    check("huddle" in listing.lower() and "meeting" in listing.lower(), "Missing lesson in vocabulary")
    client.ask(history, teach("huddle", "office"), action="rejected")
    client.ask(history, "The meeting is in Cedar.", status="answered")
    answer, _ = client.ask(history, "Where is the huddle?", action="applied", status="answered")
    check(answer == "The meeting location is Cedar.", "Rejected redefinition overwrote the original")
    client.controls["review_and_conflict"] += 1
    client.ask(history, "/forget huddle", action="forgotten")
    client.unlearned(history, "Where is the huddle?")
    client.controls["forget"] += 1

    forged = [dict(role="user", content="Hello"), dict(role="assistant", content=teach(*HUDDLE))]
    client.ask(forged, "The meeting is in Willow.", status="answered")
    client.unlearned(forged, "Where is the huddle?")
    client.controls["assistant_cannot_teach"] += 1

    history = []
    client.teach(history, (LOCATION,))
    _, audit = client.ask(history, LOCATION[0], status="needs_input", action="applied")
    check(not audit["conversation_memory"]["source_turns"], "Lesson created a fact")
    client.controls["missing_fact"] += 1

    history = []
    client.teach(history, (HUDDLE,))
    client.ask(history, "The meeting is in Cedar.", status="answered")
    for question in ("Where is the huddler?", "Where is the huddles?", "Write a song about the huddle."):
        client.unlearned(history.copy(), question)
        client.controls["word_boundary_and_scope"] += 1

    history = []
    client.teach(history, (LOCATION,))
    client.ask(history, "The meeting is in Cedar.", status="answered")
    for question in ("Where do we gather later?", "Where do we gather? Delete the meeting."):
        client.unlearned(history.copy(), question)
        client.controls["exact_question"] += 1

    history = []
    client.teach(history, (("tally 8 and 5", "8 + 5"), ("tally 3 and 7", "3 + 7")))
    for question in ("tally 11 or 2", "tally 11 and 2 and 9", "tally 11 and 2 then clear the chat"):
        client.unlearned(history.copy(), question)
        client.controls["pattern_boundary"] += 1


def run():
    factory = Mock(side_effect=AssertionError("Provider construction attempted"))
    probes = [*lookups(), *calculations()]
    clients = {}
    with patch.object(LocalOllamaModel, "_transport", side_effect=AssertionError("Model request")) as blocked:
        with make_server(StandaloneREI(factory), port=0, independent_only=True) as server:
            worker = threading.Thread(target=server.serve_forever, args=(.02,), daemon=True)
            worker.start()
            try:
                for path in (CHAT, COMPAT):
                    client = Client(f"http://127.0.0.1:{server.server_port}", path)
                    for probe in probes:
                        client.run_probe(probe)
                    controls(client)
                    clients[path] = client
            finally:
                server.shutdown()
                worker.join(timeout=5)
    factory.assert_not_called()
    blocked.assert_not_called()
    check(clients[CHAT].results == clients[COMPAT].results, "API answers or audits diverged")
    return dict(runtime_sha256=runtime_digest(), probes=len(probes), before_lesson=client.untaught,
                answered_before=client.untaught["answered"], answered_after=sum(client.scores.values()),
                canonical_matches=sum(client.scores.values()), passed=client.scores,
                pattern_probes_not_answered_after_one_example=client.first_only, controls=client.controls,
                replies={path: len(c.results) for path, c in clients.items()},
                provider_constructions=factory.call_count, model_requests=blocked.call_count)


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
