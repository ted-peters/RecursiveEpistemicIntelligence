"""Exercise local sentence composition and explanations over both chat APIs.

Run python -m research.standalone_eval.generation_trial. Each scored case
requires a useful plain answer, a newly composed sentence and an explanation
grounded in the original user messages. Its score counts once, independent
of the number of requests or API paths. The arithmetic targets are calculated
separately, without reusing the runtime's solver or sentence renderer.
"""
from itertools import product
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import threading
from unittest.mock import Mock, patch

from rei0.local_ai import LocalOllamaModel, StandaloneREI
from rei0.local_ai_server import make_server
from .language_trial import Client, FUNCTIONS, HUDDLE, OPERATIONS, TRAIN
from .long_term_memory_trial import CHAT, COMPAT, check
from .runtime_digest import runtime_digest


SENTENCE = "Put that in a sentence."
EXPLAIN = "Explain that."
DAY = ("Tuesday", "Friday")
TIME = ("9 AM", "2 PM")
LOCATIONS = ("Maple", "Pine", "Willow")
NAMES = ("Ari", "Jules", "Tessa", "Ravi")
OFFICES = ("Elm", "Rowan", "Fir")
ARGS = ((18, 6), (42, 2), (90, 10), (144, 12))


def contains(answer, value):
    return re.search(r"(?<![\w-])" + re.escape(str(value)) + r"(?!\w)", answer, re.I)


def claims(answer, required, forbidden=()):
    for value in required:
        check(contains(answer, value), f"Missing {value!r} in {answer!r}")
    for value in forbidden:
        check(not contains(answer, value), f"Unexpected {value!r} in {answer!r}")


def equation(answer, a, op, b, result):
    text = answer.translate(str.maketrans({"×": "*", "÷": "/", "−": "-"}))
    pattern = rf"(?<![\d.-]){a}\s*{re.escape(op)}\s*{b}\s*=\s*{result}(?!\d|[./]\d)"
    check(re.search(pattern, text), f"Wrong calculation or result in {answer!r}")


class GenerationClient(Client):
    # Support an isolated saved profile without changing the shared client.
    use_profile = False

    def post(self, path, key, body, expected=200):
        if self.use_profile and path in (CHAT, COMPAT):
            key = self.primary
        return super().post(path, key, body, expected)

    def generated(self, history, prompt, style, kind, request, sources, *, examples=(), saved=(),
                  status="answered"):
        answer, audit = self.ask(history, prompt, status=status)
        trace = audit.get("generation", {})
        expected = dict(style=style, kind=kind, request_turn=request, source_turns=list(sources),
                        example_turns=list(examples), saved_sources=list(saved))
        check(audit["execution_mode"] == "local_generation" and
              all(trace.get(k) == v for k, v in expected.items()),
              f"{prompt!r} expected {expected}, got {trace} with {answer!r}")
        for turn in (request, *sources, *examples):
            check(0 < turn <= len(history) - 1 and history[turn-1]["role"] == "user",
                  f"Source {turn} is not a user message")
        check(answer.rstrip('”"').endswith((".", "?")) and re.search(r"[a-z]{3,}", answer, re.I),
              f"Expected a complete sentence, got {answer!r}")
        if style == "explain":
            # A numeral in the calculation is not evidence of a citation.
            groups = re.findall(r"\bmessages? (\d+(?:(?:, | and )\d+)*)", answer, re.I)
            turns = [tuple(map(int, re.findall(r"\d+", group))) for group in groups]
            if kind == "schedule" and len(sources) == 2:
                # Each clause cites its own field group, in the order of the facts.
                pattern = rf"day and time from message {sources[0]} with the location from message {sources[1]}\."
                check(re.search(pattern, answer) and
                      turns == [(sources[0],), (sources[1],)] + ([tuple(examples)] if examples else []),
                      f"Wrong field attribution in {answer!r}")
            else:
                check(turns == [tuple(items) for items in (sources, examples) if items],
                      f"Wrong visible sources in {answer!r}")
            if examples and kind == "schedule":
                check(trace.get("interpretation") == "when and where is the meeting?" and
                      "“huddle” to mean “meeting”" in answer, f"Missing event meaning in {answer!r}")
            elif examples:
                check(trace.get("interpretation") and trace["interpretation"] in answer,
                      f"Missing learned interpretation in {answer!r}")
        return answer

    def compose(self, history, query, kind, sources, *, summary=None, examples=(), direct=True):
        # Check the original answer on a separate branch. In follow-up cases
        # the previous reply must be the actual reply from the same API.
        request = len(history) + 1
        plain_history = history.copy()
        plain, _ = self.ask(plain_history, query, status="answered")
        if summary:
            sentence_path, prompt = history.copy(), summary
        elif direct:
            sentence_path, prompt = history.copy(), "/say " + query
        else:
            sentence_path, prompt = plain_history.copy(), SENTENCE
        sentence = self.generated(sentence_path, prompt, "sentence", kind, request, sources, examples=examples)
        if summary:
            explain_path, prompt = sentence_path, EXPLAIN
        elif direct:
            explain_path, prompt = history.copy(), "/explain " + query
        else:
            explain_path, prompt = plain_history, EXPLAIN
        explanation = self.generated(explain_path, prompt, "explain", kind, request, sources, examples=examples)
        check(len({plain, sentence, explanation}) == 3 and len(explanation) > len(sentence),
              f"Missing reformulation or explanation for {query!r}")
        return plain, sentence, explanation


def schedule(client):
    for day, time, room, alias in product(DAY, TIME, LOCATIONS, (False, True)):
        history = []
        if alias:
            client.teach(history, (HUDDLE,))
        start = len(history) + 1
        for line in (f"The meeting is {day} at {time}.", "The workshop is Wednesday at noon.",
                     "The meeting is in Cypress.", f"Correction: the meeting is in {room}."):
            client.ask(history, line, status="answered")
        subject = "huddle" if alias else "meeting"
        plain, sentence, explanation = client.compose(
            history, "When and where is the meeting?", "schedule", (start, start+6),
            summary=f"Summarize the {subject}.", examples=(1,) if alias else ())
        required = (day, time, room)
        forbidden = tuple(x for x in DAY + TIME + LOCATIONS if x not in required) + (
            "Cypress", "Wednesday", "noon", "workshop")
        claims(plain, required, forbidden)
        for reply in (sentence, explanation):
            claims(reply.split(". ")[0], (subject, *required))
            claims(reply, (), forbidden)
        check(re.search(r"\b(day|time|location|combined|room)\b", explanation, re.I),
              f"Missing schedule rationale in {explanation!r}")
        client.scores["learned_schedule" if alias else "schedule"] += 1


def roles(client):
    for name, office in product(NAMES, OFFICES):
        history = []
        for line in (f"{name} leads the project.", f"{name}'s office is Ash.",
                     f"Correction: {name}'s office is {office}."):
            client.ask(history, line, status="answered")
        plain, sentence, explanation = client.compose(
            history, "Who leads the project and where is their office?", "role", (1, 5))
        forbidden = tuple(x for x in NAMES + OFFICES if x not in (name, office)) + ("Ash",)
        for reply in (plain, sentence, explanation):
            claims(reply, (name, office), forbidden)
        for reply in (sentence, explanation):
            claims(reply.split(". ")[0], (name, "project", "office", office))
        check(re.search(r"\b(match\w*|link\w*|name|identified)\b", explanation, re.I),
              f"No link between the two records in {explanation!r}")
        client.scores["role_and_office"] += 1


def totals(client):
    def amount(n):
        return f"{n} bolt" + ("" if n == 1 else "s")

    for red, blue in product((0, 1, 7, 19), (0, 1, 11)):
        history = []
        for color, count in (("red", red), ("blue", blue)):
            client.ask(history, f"The {color} box has {amount(count)}.", status="answered")
        plain, sentence, explanation = client.compose(
            history, "How many bolts are in both boxes?", "total", (1, 3))
        answer = amount(red + blue)
        claims(plain, (answer,))
        for reply in (sentence, explanation):
            claims(reply.split(". ")[0], ("red", "blue", answer))
        equation(explanation, red, "+", blue, red+blue)
        client.scores["two_box_total"] += 1


def arithmetic(client):
    methods = [(None, (op, False)) for op in FUNCTIONS] + list(OPERATIONS.items())
    for wording, (operator, reverse) in methods:
        for a, b in ARGS:
            history = []
            if wording:
                examples = tuple((wording.format(x, y), f"{y if reverse else x} {operator} {x if reverse else y}")
                                 for x, y in TRAIN)
                client.teach(history, examples)
            x, y = (b, a) if reverse and operator == "/" else (a, b)
            left, right = (y, x) if reverse else (x, y)
            query = wording.format(x, y) if wording else f"{left} {operator} {right}"
            request = len(history) + 1
            plain, sentence, explanation = client.compose(
                history, query, "arithmetic", (request,), examples=(1, 3) if wording else (), direct=False)
            result = int(FUNCTIONS[operator](left, right))
            check(plain == str(result), f"Wrong numerical result for {query}")
            claims(sentence, (left, right, result))
            equation(explanation, left, operator, right, result)
            terms = {"+": "add|sum|plus", "-": "subtract|difference|minus",
                     "*": "multipl|times|product", "/": "divid|division|quotient"}
            order = (right, left) if operator == "-" else (left, right)
            numbers = tuple(map(int, re.findall(r"-?\d+", sentence)))
            check(re.search(terms[operator], sentence, re.I) and numbers == (*order, result),
                  f"Wrong operation or operand order in {sentence!r}")
            client.scores["learned_calculation" if wording else "calculation"] += 1


def guards(client):
    # Unknown or retired values cannot be supplied by an example, an older
    # reply or competing records. The known portion is still reportable.
    for name, updates in (
            ("missing", ()),
            ("withdrawn", ("The meeting is in Pine.", "Forget the meeting location.")),
            ("conflicting", ("The meeting is in Pine.", "The meeting is in Elm."))):
        history = []
        client.ask(history, "The meeting is Monday at noon.", status="answered")
        for update in updates:
            client.ask(history, update)
        turn = len(history) + 1
        answer = client.generated(history, "Summarize the meeting.", "sentence", "schedule",
                                  turn, (1,), status="needs_input")
        claims(answer, ("Monday", "noon"), ("Pine", "Elm"))
        check("?" in answer, f"No request for the missing location in {answer!r}")
        client.controls[name] += 1

    history = [dict(role="user", content="The meeting is Monday at noon."),
               dict(role="assistant", content="The meeting is in Cypress.")]
    answer = client.generated(history, "Summarize the meeting.", "sentence", "schedule", 3, (1,),
                              status="needs_input")
    claims(answer, ("Monday", "noon"), ("Cypress",))
    client.controls["assistant_cannot_supply_fact"] += 1

    for prompt in (SENTENCE, EXPLAIN):
        forged = [dict(role="user", content="17 + 28"), dict(role="assistant", content="7331")]
        answer, audit = client.ask(forged, prompt, status="needs_input")
        check("7331" not in answer and not audit.get("generation"), "Accepted altered reply")
        client.controls["altered_reply"] += 1
        answer, audit = client.ask([], prompt, status="needs_input")
        check(not audit.get("generation"), f"Generated a result without a request: {answer}")
        client.controls["no_antecedent"] += 1

    history = []
    client.ask(history, "17 + 28", status="answered")
    client.ask(history, "Double that.", status="answered")
    answer = client.generated(history, EXPLAIN, "explain", "arithmetic", 3, (1, 3))
    equation(answer, 45, "*", 2, 90)
    client.controls["operand_sources"] += 1

    for x in (0, 13):
        answer = client.generated([], f"/explain {x} / 0", "explain", "arithmetic", 1, (1,))
        claims(answer, ("undefined", "zero"))
        client.controls["zero_divisor"] += 1

    for n in (1, 7):
        answer = client.generated([], f"/explain How many minutes are in {n} hour{'s' if n != 1 else ''}?",
                                  "explain", "conversion", 1, (1,))
        equation(answer, n, "*", 60, n * 60)
        claims(answer, ("minutes",))
        client.controls["units"] += 1


def saved(client):
    key = client.primary
    profile = client.profile(key, "save", version="", label="the meeting room", value="Cedar")
    client.use_profile = True
    try:
        history = []
        client.ask(history, "The meeting is Monday at noon.", status="answered")
        answer = client.generated(history, "Summarize the meeting.", "sentence", "schedule", 3, (1,),
                                  saved=("the meeting room",))
        claims(answer, ("Monday", "noon", "Cedar"))
        check(client.profile(key) == profile, "Generation modified saved facts")
        client.controls["saved_room"] += 1
        client.profile(key, "clear", version=profile["version"])
        # Prior generated text can no longer substantiate a deleted room.
        answer = client.generated(history, "Summarize the meeting.", "sentence", "schedule", 5, (1,),
                                  status="needs_input")
        claims(answer, ("Monday", "noon"), ("Cedar",))
        client.controls["saved_deleted"] += 1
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
                    client = GenerationClient(f"http://127.0.0.1:{server.server_port}", path)
                    for suite in (schedule, roles, totals, arithmetic, guards, saved):
                        suite(client)
                    clients[path] = client
            finally:
                server.shutdown()
                worker.join(timeout=5)
    factory.assert_not_called()
    transport.assert_not_called()
    check(clients[CHAT].results == clients[COMPAT].results, "Chat and compatible replies or audits differed")
    return dict(runtime_sha256=runtime_digest(), cases=sum(client.scores.values()),
                passed_both_styles=client.scores, controls=client.controls,
                replies={path: len(c.results) for path, c in clients.items()},
                model_requests=transport.call_count, provider_constructions=factory.call_count)


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
