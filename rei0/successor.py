"""A bounded correction loop. The independent comparison lives outside this module.

The original 48 test cases become labelled practice material. Recheck all of
them after each pass, so later rounds address the current model's errors.
"""
from __future__ import annotations

from dataclasses import dataclass

from . import neural, neural_examples, neural_holdout

PASSES = (2, 4, 6)
MAX_ROUNDS = len(PASSES)
MAX_ADDED = 32


@dataclass(frozen=True)
class Successor:
    model: neural.Network
    rounds: tuple
    development: dict


def target(prompt, expected):
    """Read a supervised class from the reference, never a model prediction."""
    parsed = neural.parse(prompt)
    if not parsed or len(set(parsed[1])) != 2:
        raise ValueError("Practice needs two distinct inputs")
    if expected == "":
        return "other"
    left, op, right = expected.split()
    if {left, right} != set(parsed[1]) or op not in ("+", "-", "*", "/"):
        raise ValueError("Reference must use both inputs exactly once")
    label = {"+": "add", "-": "subtract", "*": "multiply", "/": "divide"}[op]
    if left != parsed[1][0]:
        if op in ("+", "*"):
            raise ValueError("Use reading order for commutative labels")
        return "reverse_" + label
    return label


def _rewrite(prompt, label, round_number, index):
    # Keep both operands in their original positions. Adding request modifiers
    # changes the input features, unlike substituting numbers by themselves.
    shape, _ = neural.parse(prompt)
    a, b = str(2 + index % 7), str(1 + (index + 4) % 7)
    body = " ".join(shape).replace("#1", a).replace("#2", b)
    if label == "other":
        return (f"{body} or not", f"please tell me {body}", f"can you tell me {body}")[round_number - 1]
    if body.startswith(("what ", "how ", "which ")):
        return (f"{body} please", f"tell me {body}", f"please tell me {body}")[round_number - 1]
    return (f"{body} please", f"please {body}", f"can you {body} for me")[round_number - 1]


def _review(model):
    return [(prompt, expected, model.predict(prompt).expression)
            for _, prompt, expected in neural_holdout.ROWS]


def _mistakes(review):
    return {p for p, expected, observed in review if expected != observed}


def build(original):
    samples = list(neural_examples.examples())
    seen = {neural.parse(p)[0] for p, _ in samples}
    seen.update(neural.parse(p)[0] for _, p, _ in neural_holdout.ROWS)
    current, rounds = original, []
    review = _review(original)
    initial = _mistakes(review)
    total = len(review)
    for number in range(1, MAX_ROUNDS + 1):
        errors = _mistakes(review)
        if not errors:
            break
        generated = []
        for i, (prompt, expected, observed) in enumerate(review):
            if expected == observed:
                continue
            label = target(prompt, expected)
            text = _rewrite(prompt, label, number, i)
            parsed = neural.parse(text)
            if parsed is None or parsed[0] in seen:
                continue
            seen.add(parsed[0])
            generated.append(dict(prompt=text, label=label, source=prompt))
            if len(generated) == MAX_ADDED:
                break
        if not generated:
            break
        samples.extend((e["prompt"], e["label"]) for e in generated)
        current, training = neural.fit(samples, initial=current, epochs=PASSES[number - 1])
        review = _review(current)
        rounds.append(dict(round=number, errors=len(errors), added=len(generated), before=total - len(errors),
                           after=total - len(_mistakes(review)), total=total, examples=generated, training=training))
    remaining = _mistakes(review)
    return Successor(current, tuple(rounds),
                     dict(total=total, before=total - len(initial), after=total - len(remaining),
                          regressions=len(remaining - initial)))
