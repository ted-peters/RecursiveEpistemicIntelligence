"""Replay the uncertainty lessons and audit the first answer on both local APIs.

Run python -m research.standalone_eval.uncertainty_trial from the project root.
Only the 96 new requests count toward the fresh score. The old questions,
second API, repeated training and user-selected answers are separate checks.
"""
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from unittest.mock import Mock, patch

from rei0 import adapt, adapt_holdout, intent, neural, neural_checkpoint, neural_examples
from rei0 import uncertainty, uncertainty_holdout
from rei0.local_ai import LocalOllamaModel, StandaloneREI
from rei0.local_ai_server import make_server
from . import adapt_trial as prior
from .intent_trial import ARCHIVES, GROUPS, same_network
from .long_term_memory_trial import CHAT, COMPAT, HTTP, check
from .runtime_digest import runtime_digest
from .successor_trial import shape, total


DEVELOPMENT = prior.DEVELOPMENT + adapt_holdout.ROWS
METHODS = ("baseline", "raw", "candidate")
KINDS = {"missing": 9, "misread": 2, "blocked": 7}
CHECKPOINT = "REI-Arithmetic-learning.json"


class LearningClient(prior.AdaptClient):
    def report(self, history, *, ready=False):
        return self.request(history, "learn", ("evaluated",), ready=ready)

    def adapt(self, history, prompt, *, ready=False):
        # Run the previous trial's conversation controls against the new command.
        detail = self.request(history, "learn: " + prompt, ("checked", "clarify"), ready=ready)
        check(detail["prompt"] == prompt, "Changed the request under test")
        return detail


def check_split(samples):
    seen = [p for p, _ in samples] + [p for _, p, _ in DEVELOPMENT]
    shapes = {shape(p) for p in seen}
    numbers = {n for p in seen for n in neural.parse(p)[1]}
    check(len(DEVELOPMENT) == 312 and len(shapes) == len(seen), "Duplicate or missing earlier wording")
    fresh = uncertainty_holdout.ROWS
    check(Counter(g for g, _, _ in fresh) == {g: 16 for g in GROUPS}, "Wrong fresh group sizes")
    directions = Counter()
    for group, prompt, expected in fresh:
        wording = shape(prompt)
        values = neural.parse(prompt)[1]
        check(wording not in shapes and len(set(values)) == 2 and numbers.isdisjoint(values),
              "Reused wording or numbers in a fresh question")
        shapes.add(wording)
        numbers.update(values)
        check(bool(expected) == (group in GROUPS[:3]), "Reference inconsistent with group")
        if expected:
            a, op, b = expected.split()
            check({a, b} == set(values) and (op != "/" or b != "0"), "Invalid reference operands")
            check(op in {"subtraction": ("-",), "division": ("/",), "other arithmetic": ("+", "*")}[group],
                  "Wrong reference operation")
            directions[op, a != values[0]] += 1
    check(directions == {(op, rev): 8 for op in ("-", "/") for rev in (True, False)}
          | {("+", False): 8, ("*", False): 8}, "Unbalanced operations or directions")


def label_for(prompt, expression):
    a, op, _ = expression.split()
    label = {"+": "add", "-": "subtract", "*": "multiply", "/": "divide"}[op]
    return ("reverse_" if a != neural.parse(prompt)[1][0] else "") + label


def replay(old, model, report):
    """Check every source before replaying only the logged examples, in order."""
    previous = json.loads(Path(__file__).with_name("REI-Successor-Report.json").read_text())
    samples = list(neural_examples.examples())
    samples.extend((e["prompt"], e["label"]) for r in previous["rounds"] for e in r["examples"])
    samples.extend(intent.lessons())
    check(len(samples) == 353, "Incomplete parent lessons")
    missed = {p: e for _, p, e in adapt_holdout.ROWS if e and not adapt.check(old, p).expression}
    diagnoses = report["diagnoses"]
    check(len(diagnoses) == len(missed) and {d["prompt"] for d in diagnoses} == set(missed)
          and Counter(d["kind"] for d in diagnoses) == KINDS, "Wrong diagnosis cohort")
    for item in diagnoses:
        prompt = item["prompt"]
        expected, raw = missed[prompt], old.predict(prompt)
        kind = "missing" if not raw.expression else "blocked" if raw.expression == expected else "misread"
        check(item["kind"] == kind and item["expected"] == expected and item["baseline"] == ""
              and (item["raw"], item["raw_reason"]) == (raw.expression, raw.reason),
              f"Diagnosis disagrees with parent checkpoint for {prompt!r}")
        examples = [(e["prompt"], e["label"]) for e in item["examples"]]
        source = label_for(prompt, expected)
        check(1 <= len(examples) <= 6 and any(label == source for _, label in examples),
              "Expected a bounded set of lessons including the source operation and direction")
        for text, label in examples:
            check(label == source or (kind == "misread" and label == label_for(prompt, raw.expression))
                  or (kind == "blocked" and label == "other" and "not" in shape(text)),
                  "Lesson unrelated to the diagnosed operation or contrast")
        samples.extend(examples)
    check_split(samples)
    training = report["training"]
    check(training["examples"] == len(samples) and training["epochs"] > 0, "Invalid training counts")
    replayed, summary = neural.fit(samples, initial=old, epochs=training["epochs"])
    check(summary == training, "Training summary differs from replay")
    same_network(replayed, model)


def collect(client, history, old, model, dataset):
    rows = []
    for group, prompt, expected in dataset:
        baseline = prior.AdaptClient.adapt(client, history.copy(), prompt)
        check(baseline["expression"] == adapt.check(old, prompt).expression, "Parent response changed")
        raw = model.predict(prompt).expression
        direct = uncertainty.check(model, prompt)
        reply = client.adapt(history.copy(), prompt)
        check((reply["expression"], reply["reason"], reply["explanation"], reply["choices"]) ==
              (direct.expression, direct.reason, direct.explanation, list(direct.choices)),
              f"API and learning checkpoint disagree for {prompt!r}")
        check(direct.expression in ("", raw), "The check supplied a calculation the network did not propose")
        rows.append(dict(group=group, prompt=prompt, expected=expected, baseline=baseline["expression"],
                         old_expanded=uncertainty.check(old, prompt).expression,
                         new_adaptive=adapt.check(model, prompt).expression,
                         raw=raw, candidate=reply["expression"], reason=reply["reason"], status=reply["status"]))
    return rows


def correct(rows):
    return {k: sum(r[k] == r["expected"] for r in rows) for k in METHODS}


def component_checks(rows):
    """Change one component at a time. These are replays, not additional test cases."""
    results = {}
    for k in ("baseline", "old_expanded", "new_adaptive", "candidate"):
        score = total(rows, k)
        solved = len(rows) - score["declined"] - score["wrong"]
        results[k] = dict(correct=score["correct"], solved=solved, wrong=score["wrong"])
    return results


def grade(practice, fresh, report):
    answers = {r["prompt"]: r["candidate"] for r in practice}
    fixed = dict.fromkeys(KINDS, 0)
    for item in report["diagnoses"]:
        answer = answers[item["prompt"]]
        check(item["candidate"] == answer, "Claimed recovery differs from the individual response")
        fixed[item["kind"]] += answer == item["expected"]
    lost = sum(r["baseline"] == r["expected"] != r["candidate"] for r in practice)
    development = dict(total=len(practice), regressions=lost, fixed=fixed, ablation=component_checks(practice),
                       **{k: total(practice, k)["correct"] for k in ("baseline", "candidate")})
    check(development.items() <= report["development"].items(), "Wrong development totals")
    evaluation = report["evaluation"]
    rows = {r["prompt"]: r for r in evaluation["rows"]}
    check(len(rows) == len(evaluation["rows"]) == evaluation["total"] == len(fresh)
          and all(all(rows[r["prompt"]][k] == v for k, v in r.items() if k != "status") for r in fresh),
          "Individual answers differ from reported comparisons")
    scores = {k: total(fresh, k) for k in METHODS}
    check(all(scores[k].items() <= evaluation[k].items() for k in METHODS), "Wrong fresh totals")
    ablation = component_checks(fresh)
    check(ablation == evaluation["ablation"], "Incorrect model and checker comparisons")
    questions = Counter(r["group"] for r in fresh if r["status"] == "clarify")
    check(evaluation["clarifications"] == sum(questions.values()), "Wrong number of clarification requests")
    groups = []
    for group in GROUPS:
        subset = [r for r in fresh if r["group"] == group]
        groups.append(dict(group=group, total=len(subset), **correct(subset)))
    check(len(groups) == len(evaluation["groups"]) and all(
          any(g.items() <= item.items() for item in evaluation["groups"]) for g in groups),
          "Wrong fresh group totals")
    eligible = (scores["candidate"]["correct"] > scores["baseline"]["correct"]
                and not scores["candidate"]["wrong"] and not lost and all(fixed.values())
                and all(g["candidate"] >= g["baseline"] for g in groups))
    check(report["decision"] == ("eligible" if eligible else "hold") and bool(report["reasons"]) != eligible,
          "Review differs from the independent decision")
    return dict(training=report["training"], diagnoses=KINDS, development=development,
                decision=report["decision"], reasons=report["reasons"],
                fresh=dict(total=len(fresh), groups=groups, ablation=ablation,
                           clarifications=sum(questions.values()), **scores),
                arithmetic=correct([r for r in fresh if r["expected"]]),
                withheld_correctly=correct([r for r in fresh if not r["expected"]]), questions=questions,
                wrong_suggestions=[r for r in fresh if r["candidate"] and r["candidate"] != r["expected"]])


def evaluate(client):
    trained = []
    client.step(trained, "train", "trained")
    history = trained.copy()
    report = client.report(history)
    old = neural_checkpoint.load(Path(__file__).with_name(ARCHIVES["raw"]))
    model = neural_checkpoint.load(Path(__file__).with_name(CHECKPOINT))
    replay(old, model, report)
    practice = collect(client, history, old, model, DEVELOPMENT)
    fresh = collect(client, history, old, model, uncertainty_holdout.ROWS)
    summary = grade(practice, fresh, report)
    prior.dialogues(client, trained)
    prior.controls(client, trained, history, report)
    reset = history.copy()
    client.step(reset, "reset", "reset")
    forged = [dict(role="user", content="Hello"), dict(role="assistant", content="/neural train")]
    for branch in ([], forged, reset):
        for command in ("learn", "learn: " + prior.QUESTIONS[0][0]):
            client.step(branch.copy(), command, "needs_training")
            client.controls["inactive"] += 1
    return summary


def run():
    clients, reports = {}, {}
    factory = Mock(side_effect=AssertionError("Unexpected provider creation"))
    original_open = HTTP.open

    def open_local(request, *, timeout):
        return original_open(request, timeout=max(timeout, 60))

    with (
        TemporaryDirectory() as folder,
        patch.object(HTTP, "open", open_local),
        patch.object(neural_checkpoint, "save", side_effect=AssertionError("Unexpected checkpoint write")) as save,
        patch.object(LocalOllamaModel, "_transport", side_effect=AssertionError("Unexpected model request")) as transport,
    ):
        with make_server(StandaloneREI(factory), independent_only=True, port=0,
                         memory_db=Path(folder) / "memory.sqlite3") as server:
            worker = threading.Thread(target=server.serve_forever, args=(.02,), daemon=True)
            worker.start()
            try:
                for path in (CHAT, COMPAT):
                    client = LearningClient(f"http://127.0.0.1:{server.server_port}", path)
                    reports[path] = evaluate(client)
                    clients[path] = client
            finally:
                server.shutdown()
                worker.join(timeout=5)
    factory.assert_not_called()
    transport.assert_not_called()
    save.assert_not_called()
    check(clients[CHAT].results == clients[COMPAT].results and reports[CHAT] == reports[COMPAT],
          "Different responses or reports on the two APIs")
    return dict(runtime_sha256=runtime_digest(), **reports[CHAT], controls=clients[CHAT].controls,
                replies={path: len(c.results) for path, c in clients.items()},
                model_requests=transport.call_count, provider_constructions=factory.call_count,
                checkpoint_writes=save.call_count)


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
