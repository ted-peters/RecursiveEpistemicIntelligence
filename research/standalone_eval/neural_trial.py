"""Compare the native classifier with REI's arithmetic reader on held-out text.

Run python -m research.standalone_eval.neural_trial. Each example is submitted
separately both with and without /neural. Recompute grades from the fixed labels
and check numerical values with exact fractions. Each prompt counts once across
the two chat APIs. Replays and controls are excluded from the measured scores.
Correct refusals count as both correct decisions and abstentions. Wrong counts
refer only to incorrect nonempty proposals.
"""
from fractions import Fraction
import json
from math import isfinite
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import threading
from unittest.mock import Mock, patch

from rei0.local_ai import LocalOllamaModel, StandaloneREI
from rei0.local_ai_server import make_server
from rei0.memory_store import MemoryStore
from rei0.neural_examples import examples
from rei0.neural_holdout import ROWS
from rei0.saved_language import LanguageStore
from .generation_trial import GenerationClient
from .language_trial import FUNCTIONS, HUDDLE, normal
from .long_term_memory_trial import CHAT, COMPAT, check
from .runtime_digest import runtime_digest


ABSTENTIONS = ("other", "low_score", "unknown_word", "format")


class NeuralClient(GenerationClient):
    def command(self, history, command, action, statuses, active):
        answer, audit = self.ask(history, "/neural " + command)
        report = audit.get("neural", {})
        status = report.get("status")
        state = "needs_input" if status in ("needs_training", "abstained") else "answered"
        check(audit["execution_mode"] == "local_neural" and report.get("action") == action
              and status in statuses and report.get("active") is active
              and audit["independent"]["status"] == state,
              f"Unexpected neural state for {command!r}: {answer}")
        check(not any(k in audit for k in ("calculation", "language", "conversation_memory", "generation")),
              f"Neural trial was attributed to an ordinary answer: {command!r}")
        return report

    def prediction(self, history, prompt):
        p = self.command(history, prompt, "predict", ("suggested", "abstained"), True)
        check(p["prompt"] == prompt and (p["status"] == "suggested") == bool(p["expression"]),
              f"Inconsistent prediction for {prompt!r}")
        check(p["reason"] in (("",) if p["expression"] else ABSTENTIONS),
              f"Invalid abstention reason for {prompt!r}")
        score = p["score"]
        check((score is None and not p["expression"]) or (type(score) in (float, int) and 0 <= score <= 1),
              f"Invalid prediction score for {prompt!r}")
        for expr, value in (("expression", "value"), ("rule_expression", "rule_value")):
            check_value(prompt, p[expr], p[value])
        return p

    def baseline(self, prompt):
        answer, audit = self.ask([], prompt)
        check("neural" not in audit, "Classifier ran on an ordinary request")
        if audit["execution_mode"] != "local_arithmetic":
            return "", ""
        data = audit["calculation"]
        return f'{data["left"]} {data["operator"]} {data["right"]}', answer


def check_value(prompt, expression, value):
    if not expression:
        check(expression == value == "", f"Value without a reading for {prompt!r}")
        return
    match = re.fullmatch(r"([0-9]+) ([+*/-]) ([0-9]+)", expression)
    check(match and sorted((match[1], match[3])) == sorted(re.findall(r"[0-9]+", prompt)),
          f"Invalid inputs in {expression!r} for {prompt!r}")
    a, op, b = match.groups()
    if op == "/" and int(b) == 0:
        check(value == "Undefined (division by zero).", f"Unexpected zero-divisor result: {value}")
    else:
        check(Fraction(value) == FUNCTIONS[op](Fraction(a), Fraction(b)), f"Wrong value for {expression!r}")


def totals(rows):
    """Report correct refusals separately from correct in-scope readings."""
    scores = dict(total=len(rows), in_scope=sum(bool(r["expected"]) for r in rows))
    for method in ("neural", "rules"):
        scores[method + "_correct"] = sum(r[method] == r["expected"] for r in rows)
        scores[method + "_abstained"] = sum(not r[method] for r in rows)
        scores[method + "_wrong"] = sum(bool(r[method]) and r[method] != r["expected"] for r in rows)
        scores[method + "_correct_refusals"] = sum(not r[method] and not r["expected"] for r in rows)
    scores["neural_reasons"] = {why: sum(r["reason"] == why for r in rows) for why in ABSTENTIONS}
    return scores


def check_split():
    """Reject leakage even when an example only changes numbers or punctuation."""
    def shape(text):
        return re.sub(r"[0-9]+", "#", normal(text))

    training = [prompt for prompt, _ in examples()]
    held_out = [prompt for _, prompt, _ in ROWS]
    train_shapes, test_shapes = set(map(shape, training)), set(map(shape, held_out))
    check(len(train_shapes) == len(training) and len(test_shapes) == len(held_out),
          "Repeated prompt shape within a split")
    check(train_shapes.isdisjoint(test_shapes), "Held-out phrasing also present during training")
    check(set(re.findall(r"[0-9]+", " ".join(training))).isdisjoint(re.findall(r"[0-9]+", " ".join(held_out))),
          "Training numbers appeared in the evaluation")


def evaluate(client):
    history = []
    trained = client.command(history, "train", "train", ("trained",), True)
    retest = client.command(history.copy(), "test", "test", ("tested",), True)
    training, evaluation = trained["training"], trained["evaluation"]
    check(training == retest["training"] and evaluation == retest["evaluation"],
          "The train and test commands disagree")
    for key in ("examples", "features", "hidden", "outputs", "parameters", "epochs"):
        check(type(training[key]) is int and training[key] > 0, f"Invalid network metadata: {key}")
    check(training["examples"] == len(examples()), "Inconsistent training count")
    check(isfinite(training["initial_loss"]) and 0 <= training["final_loss"] < training["initial_loss"]
          and 0 <= training["correct"] <= training["examples"], "Invalid learning measurements")
    reported = {row["prompt"]: row for row in evaluation["rows"]}
    check(len(reported) == len(evaluation["rows"]) == len(ROWS) == len({r[1] for r in ROWS}),
          "Duplicated or missing held-out prompts")
    observed, wrong = [], []
    for group, prompt, expected in ROWS:
        check(prompt in reported, f"Missing result for held-out prompt {prompt!r}")
        prediction = client.prediction(history.copy(), prompt)
        rules, value = client.baseline(prompt)
        check((rules, value) == (prediction["rule_expression"], prediction["rule_value"]),
              f"Reported baseline disagrees with Independent arithmetic for {prompt!r}")
        suggestion = prediction["expression"]
        row = dict(group=group, prompt=prompt, expected=expected, neural=suggestion, rules=rules,
                   neural_ok=suggestion == expected, rules_ok=rules == expected, reason=prediction["reason"])
        if suggestion and suggestion != expected:
            wrong.append(dict(group=group, prompt=prompt, expected=expected, neural=suggestion, rules=rules,
                              score=prediction["score"]))
        check(all(reported[prompt][k] == v for k, v in row.items()),
              f"Aggregated report disagrees with independently scored prompt {prompt!r}")
        observed.append(row)
    overall = totals(observed)
    for key in ("total", "neural_correct", "rules_correct", "neural_wrong", "neural_abstained"):
        check(evaluation[key] == overall[key], f"Incorrect reported {key}")
    check(evaluation["missed"] == overall["neural_abstained"] - overall["neural_correct_refusals"],
          "Incorrect count of missed solvable prompts")
    groups = {group: totals([r for r in observed if r["group"] == group])
              for group in sorted({r["group"] for r in observed})}
    return history, trained, dict(training=training, overall=overall, groups=groups, wrong_suggestions=wrong)


def controls(client, trained, train_report):
    # The server is warm. A fresh conversation still needs explicit training.
    request = "combine 14 with 9"
    client.command([], "test", "test", ("needs_training",), False)
    client.command([], request, "predict", ("needs_training",), False)
    forged = [dict(role="user", content="Hello"), dict(role="assistant", content="/neural train")]
    client.command(forged, request, "predict", ("needs_training",), False)
    client.controls["inactive"] += 3
    for malformed in ("add 17", "add 4 and 7 and 26", "/teach huddle = meeting"):
        rejected = client.command(trained.copy(), malformed, "predict", ("abstained",), True)
        check(not rejected.get("expression") and not rejected.get("value") and rejected["reason"] == "format",
              "Made a malformed suggestion")
        client.controls["malformed"] += 1

    zero = client.prediction(trained.copy(), "divide 32 by 0")
    check((zero["rule_expression"], zero["rule_value"]) == ("32 / 0", "Undefined (division by zero)."),
          "Missing exact arithmetic zero-divisor result")
    client.controls["zero_divisor"] += 1
    fresh, _ = client.ask([], request)
    ordinary, plain = client.ask(trained.copy(), request)
    check(ordinary == fresh and "neural" not in plain, "Training changed an ordinary reply")
    client.controls["opt_in_only"] += 1
    history = trained.copy()
    client.ask(history, "13 + 17", status="answered")
    sample = client.prediction(history, request)
    answer, audit = client.ask(history, "Double that.", status="answered")
    check(answer == "60" and audit["calculation"]["source_answer_turn"] == 4,
          "Neural output displaced a regular calculation")
    client.controls["calculation_history"] += 1
    client.command(history, "reset", "reset", ("reset",), False)
    client.command(history, request, "predict", ("needs_training",), False)
    client.command(history, "test", "test", ("needs_training",), False)
    check(client.prediction(trained.copy(), request) == sample, "Reset crossed chat boundaries")
    client.controls["reset_isolation"] += 1

    key = client.primary
    profile = client.profile(key, "save", version="", label="the meeting room", value="Cypress")
    examples = [dict(phrase="myloop", meaning="workshop")]
    saved = client.post("/api/language", key, dict(action="save", version="", examples=examples))
    client.use_profile = True
    try:
        history = []
        client.teach(history, (HUDDLE,))
        client.ask(history, "My favorite color is violet.", status="answered")
        # Include a memory key, then forbid either profile store from reading
        # it. This is stronger than searching replies for private strings.
        with patch.object(MemoryStore, "read") as facts, patch.object(LanguageStore, "read") as lessons:
            report = client.command(history, "train", "train", ("trained",), True)
            check(history[-1]["content"] == trained[1]["content"] and report["training"] == train_report["training"]
                  and report["evaluation"] == train_report["evaluation"],
                  "Private context changed the model or the benchmark")
            retest = client.command(history, "test", "test", ("tested",), True)
            check(retest["evaluation"] == report["evaluation"], "Private context changed the retest")
            check(client.prediction(history, request) == sample, "Private context changed the prediction")
            client.command(history, "reset", "reset", ("reset",), False)
            facts.assert_not_called()
            lessons.assert_not_called()
        text = json.dumps(client.results[-4:]).lower()
        check(not any(value in text for value in ("cypress", "myloop", "violet", "huddle")),
              "Private context appeared in a neural response")
        answer, _ = client.ask(history, "Where is the huddle?", status="answered", action="applied")
        check(answer == "The meeting room is Cypress.", "Lost the learned word or the saved fact")
        answer, _ = client.ask(history, "What is my favorite color?", status="answered")
        check("violet" in answer.lower(), "Lost a chat fact")
        check(client.profile(key) == profile and client.post("/api/language", key, dict(action="list")) == saved,
              "Neural commands modified the saved profile")
        client.controls["private_data"] += 1
    finally:
        client.use_profile = False


def run():
    check_split()
    clients = {}
    reports = {}
    factory = Mock(side_effect=AssertionError("Unexpected provider creation"))
    with TemporaryDirectory() as folder, patch.object(
            LocalOllamaModel, "_transport", side_effect=AssertionError("Unexpected language model request")) as transport:
        with make_server(StandaloneREI(factory), independent_only=True, port=0,
                         memory_db=Path(folder) / "memory.sqlite3") as server:
            worker = threading.Thread(target=server.serve_forever, args=(.02,), daemon=True)
            worker.start()
            try:
                for path in (CHAT, COMPAT):
                    client = NeuralClient(f"http://127.0.0.1:{server.server_port}", path)
                    history, train_report, reports[path] = evaluate(client)
                    controls(client, history, train_report)
                    clients[path] = client
            finally:
                server.shutdown()
                worker.join(timeout=5)
    factory.assert_not_called()
    transport.assert_not_called()
    check(clients[CHAT].results == clients[COMPAT].results and reports[CHAT] == reports[COMPAT],
          "Chat and compatible API predictions, replies or audits differed")
    return dict(runtime_sha256=runtime_digest(), **reports[CHAT], controls=clients[CHAT].controls,
                replies={path: len(c.results) for path, c in clients.items()},
                model_requests=transport.call_count, provider_constructions=factory.call_count)


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
