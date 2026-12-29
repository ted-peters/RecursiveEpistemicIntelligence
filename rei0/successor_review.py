"""Evaluate a frozen candidate. This module neither trains nor promotes it."""
from __future__ import annotations

from copy import deepcopy

from . import neural, neural_examples, neural_holdout, successor_holdout

_GROUPS = {"standard": 12, "new wording": 36, "outside scope": 24}


def _validate_split(rounds):
    used = [p for p, _ in neural_examples.examples()]
    used.extend(p for _, p, _ in neural_holdout.ROWS)
    used.extend(e["prompt"] for r in rounds for e in r["examples"])
    seen = {neural.parse(p)[0] for p in used}
    numbers = {n for p in used for n in neural.parse(p)[1]}
    if len(seen) != len(used):
        raise ValueError("Duplicate practice wording")
    counts = dict.fromkeys(_GROUPS, 0)
    for group, prompt, expected in successor_holdout.ROWS:
        parsed = neural.parse(prompt)
        if group not in counts or not parsed or parsed[0] in seen or numbers.intersection(parsed[1]):
            raise ValueError("Evaluation must use distinct held-out inputs and wording")
        if bool(expected) != (group != "outside scope") or len(set(parsed[1])) != 2:
            raise ValueError("Invalid evaluation label")
        if expected:
            left, op, right = expected.split()
            if op not in ("+", "-", "*", "/") or {left, right} != set(parsed[1]):
                raise ValueError("Evaluation reference must preserve both inputs")
        seen.add(parsed[0])
        numbers.update(parsed[1])
        counts[group] += 1
    if counts != _GROUPS:
        raise ValueError("Incomplete independent evaluation")


def score(rows):
    def totals(side):
        return dict(correct=sum(row[side + "_ok"] for row in rows),
                    wrong=sum(bool(row[side]) and not row[side + "_ok"] for row in rows),
                    missed=sum(not row[side] and bool(row["expected"]) for row in rows),
                    declined=sum(not row[side] for row in rows))

    groups = []
    for name in _GROUPS:
        group = [r for r in rows if r["group"] == name]
        groups.append(dict(group=name, total=len(group), original=sum(r["original_ok"] for r in group),
                           candidate=sum(r["candidate_ok"] for r in group)))
    return dict(total=len(rows), original=totals("original"), candidate=totals("candidate"),
                fixes=sum(not r["original_ok"] and r["candidate_ok"] for r in rows),
                regressions=sum(r["original_ok"] and not r["candidate_ok"] for r in rows),
                new_wrong=sum(bool(r["candidate"]) and not r["candidate_ok"] and r["original"] != r["candidate"]
                              for r in rows), groups=groups, rows=rows)


def decide(evaluation, development):
    """The conditions in SUCCESSOR_PROTOCOL.md are conjunctive."""
    old, new = evaluation["original"], evaluation["candidate"]
    reasons = []
    if new["correct"] <= old["correct"]:
        reasons.append("Overall accuracy did not improve.")
    if new["wrong"] > old["wrong"]:
        reasons.append("The candidate made more wrong suggestions.")
    if evaluation["new_wrong"]:
        count = evaluation["new_wrong"]
        noun = "suggestion" if count == 1 else "suggestions"
        reasons.append(f"The candidate made {count} new incorrect {noun} on the separate test set.")
    for group in evaluation["groups"]:
        if group["candidate"] < group["original"]:
            reasons.append(f'The score fell for the {group["group"]} group.')
    if development["regressions"]:
        reasons.append("The candidate lost a previously correct practice answer.")
    if reasons:
        return "hold", reasons
    return "eligible", ["Accuracy improved without a lower group score, a new wrong suggestion or a lost practice answer."]


def review(original, result):
    _validate_split(result.rounds)
    rows = []
    for group, prompt, expected in successor_holdout.ROWS:
        base = original.predict(prompt).expression
        trial = result.model.predict(prompt).expression
        rows.append(dict(group=group, prompt=prompt, expected=expected, original=base, candidate=trial,
                         original_ok=base == expected, candidate_ok=trial == expected))
    evaluation = score(rows)
    decision, reasons = decide(evaluation, result.development)
    # Reports can be modified by a direct Python caller. Never expose the
    # cached training trace or reuse an earlier response as decision input.
    return dict(rounds=deepcopy(list(result.rounds)), development=result.development.copy(), evaluation=evaluation,
                decision=decision, reasons=reasons)
