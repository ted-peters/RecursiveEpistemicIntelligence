"""Evaluate four readings of a fixed dataset. This module cannot promote a model."""
from __future__ import annotations

from collections import Counter

from . import intent, intent_holdout, neural, neural_holdout, successor_holdout

GROUPS = ("subtraction", "division", "other arithmetic", "negation", "comparison", "unclear")
VERSIONS = ("original", "previous", "raw", "verified")


def validate_split(samples, practice, fresh, *, expected_practice):
    """Reject overlap or bad reference data before taking any measurements."""
    used = [q for q, _ in samples] + [q for _, q, _ in practice]
    shapes = {neural.parse(q)[0] for q in used}
    numbers = {n for q in used for n in neural.parse(q)[1]}
    if len(shapes) != len(used) or len(practice) != expected_practice:
        raise ValueError("Incomplete or repeated development material")
    if Counter(group for group, _, _ in fresh) != {group: 16 for group in GROUPS}:
        raise ValueError("Incomplete intent evaluation")
    directions = Counter()
    for group, prompt, expected in fresh:
        parsed = neural.parse(prompt)
        if not parsed or parsed[0] in shapes or numbers.intersection(parsed[1]) or len(set(parsed[1])) != 2:
            raise ValueError("Evaluation wording and numbers must be new")
        shape, operands = parsed
        numbers.update(operands)
        shapes.add(shape)
        if (group in GROUPS[:3]) != bool(expected):
            raise ValueError("Reference does not match the group")
        if expected:
            a, op, b = expected.split()
            if (op not in {"subtraction": ("-",), "division": ("/",), "other arithmetic": ("+", "*")}[group]
                    or {a, b} != set(operands) or (op == "/" and b == "0") or f"{a} {op} {b}" != expected):
                raise ValueError("Invalid arithmetic reference")
            directions[op, a != operands[0]] += 1
    if directions != {(op, rev): 8 for op in ("-", "/") for rev in (True, False)} | {
            ("+", False): 8, ("*", False): 8}:
        raise ValueError("Unbalanced reference directions")


def _read(models, questions):
    rows = []
    for group, prompt, expected in questions:
        readings = {k: m.predict(prompt).expression for k, m in models.items()}
        checked = intent.verify(models["raw"], prompt)
        if checked.expression and checked.expression != readings["raw"]:
            raise ValueError("A check cannot supply a different calculation")
        rows.append(dict(group=group, prompt=prompt, expected=expected, **readings,
                         verified=checked.expression, reason=checked.reason))
    return rows


def _correct(rows, versions=VERSIONS):
    return {k: sum(r[k] == r["expected"] for r in rows) for k in versions}


def score(rows, versions=VERSIONS, *, checked="verified"):
    groups = []
    for group in GROUPS:
        part = [r for r in rows if r["group"] == group]
        groups.append(dict(group=group, total=len(part), **_correct(part, versions)))
    score = {}
    for k, correct in _correct(rows, versions).items():
        score[k] = dict(correct=correct, wrong=sum(bool(r[k]) and r[k] != r["expected"] for r in rows),
                        missed=sum(not r[k] and bool(r["expected"]) for r in rows),
                        declined=sum(not r[k] for r in rows))
    dropped = [r for r in rows if r["raw"] and not r[checked]]
    prevented = sum(r["raw"] != r["expected"] for r in dropped)
    return dict(total=len(rows), **score, groups=groups, rows=rows,
                vetoes=dict(prevented=prevented, lost=len(dropped) - prevented))


def decide(evaluation, development):
    """Apply the criteria in INTENT_PROTOCOL.md. Eligibility only triggers review."""
    reasons = []
    checked = evaluation["verified"]
    if checked["correct"] <= max(evaluation[v]["correct"] for v in ("original", "previous")):
        reasons.append("The checked score did not beat both earlier networks.")
    if checked["wrong"]:
        reasons.append("At least one wrong suggestion passed the check.")
    lower = [g["group"] for g in evaluation["groups"] if g["verified"] < max(g["original"], g["previous"])]
    if lower:
        reasons.append("The checked score fell behind an earlier network on " + ", ".join(lower) + ".")
    if development["regressions"]:
        reasons.append("The check lost at least one previously correct practice response.")
    return ("hold" if reasons else "eligible"), reasons


def review(original, previous, raw, training):
    practice = neural_holdout.ROWS + successor_holdout.ROWS
    fresh = intent_holdout.ROWS
    validate_split(intent.samples(previous), practice, fresh, expected_practice=120)
    models = dict(original=original, previous=previous.model, raw=raw)
    rows = _read(models, practice)
    lost = sum(r["verified"] != r["expected"] and r["expected"] in (r["original"], r["previous"])
               for r in rows)
    development = dict(total=len(rows), **_correct(rows), regressions=lost)
    evaluation = score(_read(models, fresh))
    decision, reasons = decide(evaluation, development)
    return dict(training=training.copy(), development=development, evaluation=evaluation,
                decision=decision, reasons=reasons)
