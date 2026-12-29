"""First replies only. No user-assisted answer can raise these scores."""
from __future__ import annotations

from . import adapt, adapt_holdout, intent, intent_holdout, intent_review, neural_holdout, successor_holdout


def _read(model, questions):
    rows = []
    for group, prompt, expected in questions:
        raw = model.predict(prompt).expression
        strict = intent.verify(model, prompt).expression
        result = adapt.check(model, prompt)
        if result.expression not in ("", raw) or (result.expression and result.choices):
            raise ValueError("Adaptive verification cannot invent or replace a proposal")
        rows.append(dict(group=group, prompt=prompt, expected=expected, raw=raw, strict=strict,
                         adaptive=result.expression, reason=result.reason))
    return rows


def decide(evaluation, development):
    checked = evaluation["adaptive"]
    reasons = []
    if checked["correct"] <= evaluation["strict"]["correct"]:
        reasons.append("The adaptive check did not beat the strict check.")
    if checked["wrong"]:
        reasons.append("A wrong suggestion passed the adaptive check.")
    if any(g["adaptive"] < g["strict"] for g in evaluation["groups"]):
        reasons.append("At least one group scored lower than before.")
    if development["regressions"]:
        reasons.append("An earlier correct response was lost.")
    if not development["recovered"]:
        reasons.append("None of the earlier blocked answers was recovered.")
    return ("hold" if reasons else "eligible"), reasons


def review(previous, model):
    earlier = neural_holdout.ROWS + successor_holdout.ROWS
    practice = earlier + intent_holdout.ROWS
    fresh = adapt_holdout.ROWS
    intent_review.validate_split(intent.samples(previous), practice, fresh, expected_practice=216)
    rows = _read(model, practice)
    blocked = [r for r in rows[len(earlier):] if r["expected"] and r["raw"] == r["expected"] and not r["strict"]]
    if len(blocked) != 12:
        raise ValueError("Unexpected change to the earlier network or strict check")
    development = dict(total=len(rows), strict=sum(r["strict"] == r["expected"] for r in rows),
                       adaptive=sum(r["adaptive"] == r["expected"] for r in rows),
                       regressions=sum(r["strict"] == r["expected"] != r["adaptive"] for r in rows),
                       blocked=len(blocked), recovered=sum(r["adaptive"] == r["expected"] for r in blocked),
                       earlier_blocked=blocked)
    cases = _read(model, fresh)
    evaluation = intent_review.score(cases, ("raw", "strict", "adaptive"), checked="adaptive")
    evaluation["clarifications"] = sum(r["reason"] == "clarify" for r in cases)
    decision, reasons = decide(evaluation, development)
    return dict(development=development, evaluation=evaluation, decision=decision, reasons=reasons)
