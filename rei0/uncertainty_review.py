"""Evaluate a frozen network with both wording checks. No training or promotion."""
from __future__ import annotations

from copy import deepcopy

from . import adapt, intent, intent_review, uncertainty, uncertainty_holdout


def _read(parent, model, questions):
    rows = []
    for group, prompt, expected in questions:
        raw = model.predict(prompt).expression
        result = uncertainty.check(model, prompt)
        if result.expression not in ("", raw) or (result.expression and result.choices):
            raise ValueError("The candidate must agree with its network")
        rows.append(dict(group=group, prompt=prompt, expected=expected,
                         baseline=adapt.check(parent, prompt).expression,
                         old_expanded=uncertainty.check(parent, prompt).expression,
                         new_adaptive=adapt.check(model, prompt).expression,
                         raw=raw, candidate=result.expression, reason=result.reason))
    return rows


def _comparison(rows):
    return {k: dict(correct=sum(r[k] == r["expected"] for r in rows),
                    solved=sum(bool(r[k]) and r[k] == r["expected"] for r in rows),
                    wrong=sum(bool(r[k]) and r[k] != r["expected"] for r in rows))
            for k in ("baseline", "old_expanded", "new_adaptive", "candidate")}


def decide(evaluation, development):
    reasons = []
    if evaluation["candidate"]["correct"] <= evaluation["baseline"]["correct"]:
        reasons.append("No improvement over the previous adaptive check on fresh questions.")
    if evaluation["candidate"]["wrong"]:
        reasons.append("An incorrect calculation passed the new check.")
    if any(g["candidate"] < g["baseline"] for g in evaluation["groups"]):
        reasons.append("A fresh group fell below its previous score.")
    if development["regressions"]:
        reasons.append("At least one previously correct practice response was lost.")
    if not all(development["fixed"].get(k) for k in uncertainty.KINDS):
        reasons.append("Some failure types have no successful correction.")
    return ("hold" if reasons else "eligible"), reasons


def review(previous, parent, result):
    practice = uncertainty.development()
    fresh = uncertainty_holdout.ROWS
    samples = intent.samples(previous) + uncertainty.examples(result.diagnoses)
    intent_review.validate_split(samples, practice, fresh, expected_practice=312)
    rows = _read(parent, result.model, practice)
    answers = {r["prompt"]: r["candidate"] for r in rows}
    diagnoses = deepcopy(list(result.diagnoses))
    fixed = dict.fromkeys(uncertainty.KINDS, 0)
    for d in diagnoses:
        d["candidate"] = answers[d["prompt"]]
        fixed[d["kind"]] += d["candidate"] == d["expected"]
    development = dict(total=len(rows), baseline=sum(r["baseline"] == r["expected"] for r in rows),
                       candidate=sum(r["candidate"] == r["expected"] for r in rows),
                       regressions=sum(r["baseline"] == r["expected"] != r["candidate"] for r in rows),
                       fixed=fixed, ablation=_comparison(rows))
    cases = _read(parent, result.model, fresh)
    evaluation = intent_review.score(cases, ("baseline", "raw", "candidate"), checked="candidate")
    evaluation["clarifications"] = sum(r["reason"] == "clarify" for r in cases)
    evaluation["ablation"] = _comparison(cases)
    decision, reasons = decide(evaluation, development)
    return dict(training=result.training.copy(), diagnoses=diagnoses, development=development,
                evaluation=evaluation, decision=decision, reasons=reasons)
