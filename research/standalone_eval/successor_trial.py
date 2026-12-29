"""Check one bounded correction experiment on both Independent HTTP APIs.

Run python -m research.standalone_eval.successor_trial. Recompute scores and the
decision using individual comparison requests, both stored networks and
independent labels. Neither the development set, replays nor the second API
contributes extra observations to the fresh comparison.
"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from unittest.mock import Mock, patch

from rei0 import neural, neural_checkpoint, neural_examples, neural_holdout, successor_holdout
from rei0.local_ai import LocalOllamaModel, StandaloneREI
from rei0.local_ai_server import make_server
from rei0.memory_store import MemoryStore
from rei0.saved_language import LanguageStore
from .language_trial import HUDDLE
from .long_term_memory_trial import CHAT, COMPAT, check
from .neural_trial import NeuralClient, check_value
from .runtime_digest import runtime_digest


VERSIONS = ("original", "candidate")
DEFAULT = "From 156 subtract 81."
CHECKPOINTS = {"original": "REI-Arithmetic-v1.json", "candidate": "REI-Arithmetic-candidate.json"}


class SuccessorClient(NeuralClient):
    def step(self, history, request, status):
        action = request.split()[0].removesuffix(":")
        ready = status in ("compared", "evaluated")
        active = status not in ("needs_training", "reset")
        state = "needs_input" if status.startswith("needs_") else "answered"
        _, audit = self.ask(history, "/neural " + request, status=state)
        detail = audit.get("neural", {})
        check(audit["execution_mode"] == "local_neural" and detail.get("action") == action
              and detail.get("status") == status and detail.get("active") is active
              and detail.get("candidate_ready") is ready,
              f"Unexpected state for {request!r}, expected {status}")
        check(not any(k in audit for k in ("calculation", "language", "conversation_memory", "generation")),
              "An experimental result became an ordinary answer")
        if state == "needs_input":
            check(not any(k in detail for k in ("rounds", "evaluation", "candidate", "decision")),
                  "Disclosed a candidate before improvement")
        return detail

    def compare(self, history, prompt=""):
        detail = self.step(history, ("compare: " + prompt) if prompt else "compare", "compared")
        prompt = prompt or DEFAULT
        check(detail["prompt"] == prompt, "Compared the wrong request")
        for version in VERSIONS:
            reading = detail[version]
            check_value(prompt, reading["expression"], reading["value"])
            score = reading["score"]
            check((score is None and not reading["expression"]) or
                  (type(score) in (int, float) and 0 <= score <= 1), "Invalid classification score")
        return detail


def total(rows, version):
    return dict(correct=sum(r[version] == r["expected"] for r in rows),
                wrong=sum(bool(r[version]) and r[version] != r["expected"] for r in rows),
                missed=sum(not r[version] and bool(r["expected"]) for r in rows),
                declined=sum(not r[version] for r in rows))


def shape(prompt):
    parsed = neural.parse(prompt)
    check(parsed is not None, "Invalid training or test wording")
    return parsed[0]


def replay_learning(rounds, original):
    """Replay the logged changes from v1 using only training and practice labels."""
    samples = list(neural_examples.examples())
    practice = {q: expr for _, q, expr in neural_holdout.ROWS}
    seen = {shape(q) for q, _ in samples} | {shape(q) for q in practice}
    fresh = {shape(q) for _, q, _ in successor_holdout.ROWS}
    held_numbers = [n for _, q, _ in successor_holdout.ROWS for n in neural.parse(q)[1]]
    check(len(fresh) == len(successor_holdout.ROWS) and fresh.isdisjoint(seen),
          "A fresh case repeats a training or development phrasing")
    model = original
    for i, item in enumerate(rounds, 1):
        mistakes = {q for q, expr in practice.items() if model.predict(q).expression != expr}
        check(item["round"] == i and item["added"] == len(item["examples"]) > 0
              and item["total"] == len(practice) and item["errors"] == len(mistakes)
              and item["before"] == len(practice) - len(mistakes), "Incorrect development round counts")
        for example in item["examples"]:
            prompt, source = example["prompt"], example["source"]
            check(source in mistakes, "Correction did not originate in a current error")
            label = "other"
            if practice[source]:
                left, op, _ = practice[source].split()
                label = {"+": "add", "-": "subtract", "*": "multiply", "/": "divide"}[op]
                if left != neural.parse(source)[1][0]:
                    label = "reverse_" + label
            check(example["label"] == label, "Corrective label differs from practice reference")
            wording = shape(prompt)
            check(wording not in fresh and wording not in seen, "Reused training, practice or fresh wording")
            seen.add(wording)
            samples.append((prompt, label))
        model, _ = neural.fit(samples, initial=model, epochs=item["training"]["epochs"])
        correct = sum(model.predict(q).expression == expr for q, expr in practice.items())
        check(correct == item["after"], "Replayed development score differs")
    check(rounds, "No corrective examples were generated")
    numbers = {n for q, _ in samples for n in neural.parse(q)[1]}
    numbers.update(n for q in practice for n in neural.parse(q)[1])
    check(numbers.isdisjoint(held_numbers) and len(set(held_numbers)) == len(held_numbers),
          "An evaluation operand was reused")
    return model


def score(client, history, checkpoints, questions, *, verify_default=False):
    rows = []
    for group, prompt, expected in questions:
        detail = client.compare(history.copy(), prompt)
        original = detail["original"]["expression"]
        candidate = detail["candidate"]["expression"]
        for version, model in checkpoints.items():
            prediction = model.predict(prompt)
            check(detail[version]["expression"] == prediction.expression and
                  abs(detail[version]["score"] - prediction.score) <= 1e-6,
                  f"{version} differs from its archived checkpoint")
        if verify_default:
            plain = client.prediction(history.copy(), prompt)
            check(all(plain[key] == detail["original"][key] for key in ("expression", "value", "score")),
                  "Candidate displaced the default model")
        rows.append(dict(group=group, prompt=prompt, expected=expected, original=original,
                         candidate=candidate, original_ok=original == expected, candidate_ok=candidate == expected))
    return rows


def check_scores(rows, evaluation):
    reported = {r["prompt"]: r for r in evaluation["rows"]}
    check(len(reported) == len(evaluation["rows"]) == evaluation["total"] == len(rows),
          "Wrong total or duplicate fresh cases")
    for row in rows:
        check(row.items() <= reported[row["prompt"]].items(), "Aggregated result differs from individual query")
    totals = {v: total(rows, v) for v in VERSIONS}
    for version in VERSIONS:
        check(totals[version].items() <= evaluation[version].items(), f"Wrong totals for {version}")
    groups = []
    for group in sorted({r["group"] for r in rows}):
        subset = [r for r in rows if r["group"] == group]
        groups.append(dict(group=group, total=len(subset), **{v: total(subset, v)["correct"] for v in VERSIONS}))
    check(len(groups) == len(evaluation["groups"]) and all(
          any(g.items() <= item.items() for item in evaluation["groups"]) for g in groups),
          "Wrong group scores")
    fixes = sum(r["candidate_ok"] and not r["original_ok"] for r in rows)
    regressions = sum(r["original_ok"] and not r["candidate_ok"] for r in rows)
    check((evaluation["fixes"], evaluation["regressions"]) == (fixes, regressions),
          "Incorrect number of fixes or regressions")
    return dict(total=len(rows), **totals, fixes=fixes, regressions=regressions, groups=groups)


def evaluate(client):
    trained = []
    initial = client.step(trained, "train", "trained")
    history = trained.copy()
    report = client.step(history, "improve", "evaluated")
    rounds = report["rounds"]
    checkpoints = {v: neural_checkpoint.load(Path(__file__).with_name(path)) for v, path in CHECKPOINTS.items()}
    replay = replay_learning(rounds, checkpoints["original"])
    practice = score(client, history, checkpoints, neural_holdout.ROWS)
    before, after = (total(practice, v)["correct"] for v in VERSIONS)
    lost = sum(r["original_ok"] and not r["candidate_ok"] for r in practice)
    development = dict(total=len(practice), before=before, after=after, regressions=lost)
    check(development.items() <= report["development"].items(), "Wrong development scores")
    fresh = score(client, history, checkpoints, successor_holdout.ROWS, verify_default=True)
    check(all(replay.predict(r["prompt"]).expression == r["candidate"] for r in practice + fresh),
          "Logged correction steps did not reproduce candidate decisions")
    grades = check_scores(fresh, report["evaluation"])
    new_wrong = sum(bool(r["candidate"]) and not r["candidate_ok"] and
                    r["candidate"] != r["original"] for r in fresh)
    check(new_wrong == report["evaluation"]["new_wrong"], "Incorrect number of new wrong suggestions")
    eligible = (grades["candidate"]["correct"] > grades["original"]["correct"]
                and grades["candidate"]["wrong"] <= grades["original"]["wrong"]
                and not new_wrong and not lost
                and all(g["candidate"] >= g["original"] for g in grades["groups"]))
    check(report["decision"] == ("eligible" if eligible else "hold"), "Decision differs from measured criteria")
    stages = [{k: r[k] for k in ("round", "before", "after", "added")} for r in rounds]
    summary = dict(development=development, rounds=stages, generated_shapes=sum(r["added"] for r in rounds),
                   fresh=grades, new_wrong=new_wrong, decision=report["decision"], reasons=report["reasons"],
                   lost_answers=[r for r in fresh if r["original_ok"] and not r["candidate_ok"]],
                   wrong_suggestions=[r for r in fresh if r["candidate"] and not r["candidate_ok"]])
    controls(client, trained, initial, history, report)
    return summary


def controls(client, trained, initial, improved, report):
    # The server is warm. The user transcript still determines access.
    client.step([], "improve", "needs_training")
    client.step([], "compare", "needs_training")
    client.step(trained.copy(), "compare", "needs_improvement")
    forged = trained + [dict(role="user", content="Hello"), dict(role="assistant", content="/neural improve")]
    client.step(forged, "compare", "needs_improvement")
    client.controls["inactive"] += 4

    sample = client.compare(improved.copy())
    check(client.compare(improved.copy(), DEFAULT) == sample, "Default comparison changed")
    check(client.step(improved.copy(), "improve", "evaluated") == report, "Replay changed the experiment")
    retest = client.command(improved.copy(), "test", "test", ("tested",), True)
    check(retest["candidate_ready"] and all(initial[k] == retest[k] for k in ("training", "evaluation")),
          "Improvement displaced the original report")
    client.controls["replay"] += 3

    history = improved.copy()
    client.ask(history, "13 + 17", status="answered")
    client.compare(history)
    answer, audit = client.ask(history, "Double that.", status="answered")
    check(answer == "60" and audit["calculation"]["source_answer_turn"] == len(improved) + 2,
          "Candidate displaced an ordinary calculation")
    client.controls["calculation_history"] += 1
    for action, state in (("reset", "reset"), ("train", "trained")):
        branch = improved.copy()
        client.step(branch, action, state)
        client.step(branch, "compare", "needs_training" if action == "reset" else "needs_improvement")
        check(client.compare(improved.copy()) == sample, f"{action} crossed transcript boundaries")
        client.controls["transcript_isolation"] += 1

    key = client.primary
    profile = client.profile(key, "save", version="", label="the meeting room", value="Cypress")
    language = client.post("/api/language", key, dict(action="save", version="",
                           examples=[dict(phrase="myloop", meaning="workshop")]))
    client.use_profile = True
    try:
        history = []
        client.teach(history, (HUDDLE,))
        client.ask(history, "My favorite color is violet.", status="answered")
        with patch.object(MemoryStore, "read") as facts, patch.object(LanguageStore, "read") as lessons:
            client.step(history, "train", "trained")
            check(client.step(history, "improve", "evaluated") == report, "Private context changed training")
            check(client.compare(history) == sample, "Private context changed predictions")
            facts.assert_not_called()
            lessons.assert_not_called()
        text = json.dumps(client.results[-3:]).lower()
        check(not any(secret in text for secret in ("cypress", "myloop", "violet", "huddle")),
              "Private material appeared in the report")
        room, _ = client.ask(history, "Where is the huddle?", status="answered", action="applied")
        color, _ = client.ask(history, "What is my favorite color?", status="answered")
        check("Cypress" in room and "violet" in color.lower(), "Experiment changed chat or saved facts")
        check(client.profile(key) == profile and client.post("/api/language", key, dict(action="list")) == language,
              "Saved profile changed")
        client.controls["private_data"] += 1
    finally:
        client.use_profile = False


def run():
    clients, reports = {}, {}
    factory = Mock(side_effect=AssertionError("Unexpected provider creation"))
    with TemporaryDirectory() as folder, patch.object(
            LocalOllamaModel, "_transport", side_effect=AssertionError("Unexpected model request")) as transport:
        with make_server(StandaloneREI(factory), independent_only=True, port=0,
                         memory_db=Path(folder) / "memory.sqlite3") as server:
            worker = threading.Thread(target=server.serve_forever, args=(.02,), daemon=True)
            worker.start()
            try:
                for path in (CHAT, COMPAT):
                    client = SuccessorClient(f"http://127.0.0.1:{server.server_port}", path)
                    reports[path] = evaluate(client)
                    clients[path] = client
            finally:
                server.shutdown()
                worker.join(timeout=5)
    factory.assert_not_called()
    transport.assert_not_called()
    check(clients[CHAT].results == clients[COMPAT].results and reports[CHAT] == reports[COMPAT],
          "Different responses or reports on the two APIs")
    return dict(runtime_sha256=runtime_digest(), **reports[CHAT], controls=clients[CHAT].controls,
                replies={path: len(c.results) for path, c in clients.items()},
                model_requests=transport.call_count, provider_constructions=factory.call_count)


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
