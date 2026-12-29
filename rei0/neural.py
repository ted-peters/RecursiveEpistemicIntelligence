"""Small CPU-only classifier for the operation and direction in a request.

Training uses only the examples supplied to fit(). No model files, chat state,
test examples, language providers or arithmetic rules enter the optimizer.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import exp, log, sqrt, tanh
from random import Random
import re

LABELS = ("add", "subtract", "reverse_subtract", "multiply", "divide", "reverse_divide", "other")
HIDDEN = 16
EPOCHS = 36
SEED = 3271
MIN_SCORE = 0.70
_TOKEN = re.compile(r"[a-z]+|[+*/-]|0|[1-9][0-9]{0,5}")


def parse(text):
    """Extract two operands in text order. The network never sees their values."""
    if not isinstance(text, str) or not 1 <= len(text) <= 96 or not text.isascii() or not text.isprintable():
        return None
    terms = re.sub(r"[?.]$", "", text.strip().lower()).split()
    if len(terms) > 20 or any(not _TOKEN.fullmatch(t) for t in terms):
        return None
    values = []
    for i, term in enumerate(terms):
        if term.isdigit():
            values.append(term)
            terms[i] = f"#{len(values)}"
    if len(values) != 2:
        return None
    return tuple(terms), tuple(values)


def _features(terms):
    # Binary features use a smaller weight for phrases than for individual
    # words. The local word order lets "by" and "from" behave differently.
    features = dict.fromkeys(terms, 1.0)
    features.update({f"{a} {b}": 0.65 for a, b in zip(terms, terms[1:])})
    return features


def _encode(features, vocabulary):
    active = [(vocabulary[f], x) for f, x in features.items() if f in vocabulary]
    norm = sqrt(sum(x*x for _, x in active)) or 1
    return [(i, weight / norm) for i, weight in active]


def _forward(inputs, weights, bias, output, offset):
    hidden = list(bias)
    for i, x in inputs:
        for j, weight in enumerate(weights[i]):
            hidden[j] += x * weight
    hidden = [tanh(x) for x in hidden]
    logits = [b + sum(w*h for w, h in zip(row, hidden)) for row, b in zip(output, offset)]
    top = max(logits)
    scores = [exp(z - top) for z in logits]
    total = sum(scores)
    return hidden, [s / total for s in scores]


def _update(inputs, target, rate, weights, bias, output, offset):
    """Backpropagate the softmax cross-entropy gradient through both layers."""
    hidden, delta = _forward(inputs, weights, bias, output, offset)
    delta[target] -= 1
    # Compute the hidden gradient against the original output weights.
    back = [(1 - h*h) * sum(d*row[j] for row, d in zip(output, delta))
            for j, h in enumerate(hidden)]
    for k, d in enumerate(delta):
        offset[k] -= rate*d
        row = output[k]
        for j, h in enumerate(hidden):
            row[j] -= rate*d*h
    for j, d in enumerate(back):
        bias[j] -= rate*d
    for i, x in inputs:
        row = weights[i]
        for j, d in enumerate(back):
            row[j] -= rate*x*d


@dataclass(frozen=True)
class Prediction:
    label: str
    score: float | None
    expression: str
    reason: str


@dataclass(frozen=True)
class Network:
    vocabulary: dict
    weights: tuple
    bias: tuple
    output: tuple
    offset: tuple

    def predict(self, text):
        parsed = parse(text)
        if not parsed:
            return Prediction("", None, "", "format")
        terms, (a, b) = parsed
        inputs = _encode(_features(terms), self.vocabulary)
        _, scores = _forward(inputs, self.weights, self.bias, self.output, self.offset)
        best = max(range(len(scores)), key=scores.__getitem__)
        label, score = LABELS[best], scores[best]
        reason = ""
        if label == "other":
            reason = "other"
        elif score < MIN_SCORE:
            reason = "low_score"
        elif any(word not in self.vocabulary for word in terms):
            reason = "unknown_word"
        if reason:
            return Prediction(label, score, "", reason)
        if label.startswith("reverse_"):
            a, b = b, a
        op = {"add": "+", "subtract": "-", "multiply": "*", "divide": "/"}[label.removeprefix("reverse_")]
        return Prediction(label, score, f"{a} {op} {b}", "")


def fit(examples, *, initial=None, epochs=EPOCHS):
    """Learn a sparse-input tanh network with seeded stochastic gradient descent."""
    rows = []
    for text, label in examples:
        parsed = parse(text)
        if not parsed or label not in LABELS:
            raise ValueError("Invalid training example")
        rows.append((_features(parsed[0]), LABELS.index(label)))
    if len({target for _, target in rows}) != len(LABELS):
        raise ValueError("Training requires examples of all seven classes")
    vocabulary = {f: i for i, f in enumerate(sorted({key for features, _ in rows for key in features}))}
    samples = [(_encode(features, vocabulary), target) for features, target in rows]
    rng = Random(SEED)

    def matrix(size):
        return [[rng.uniform(-0.32, 0.32) for _ in range(HIDDEN)] for _ in range(size)]

    if initial is None:
        weights, bias = matrix(len(vocabulary)), [0.0]*HIDDEN
        output, offset = matrix(len(LABELS)), [0.0]*len(LABELS)
    else:
        # New phrases can move existing features in sorted order. Copy by
        # feature name, never by row number, and start new inputs at zero.
        if not initial.vocabulary.keys() <= vocabulary.keys():
            raise ValueError("Refinement must retain the parent vocabulary")
        weights = [[0.0]*HIDDEN for _ in vocabulary]
        for name, i in initial.vocabulary.items():
            weights[vocabulary[name]] = list(initial.weights[i])
        bias = list(initial.bias)
        output, offset = list(map(list, initial.output)), list(initial.offset)

    def metrics():
        loss = correct = 0
        for inputs, target in samples:
            _, scores = _forward(inputs, weights, bias, output, offset)
            loss -= log(scores[target])
            correct += max(range(len(scores)), key=scores.__getitem__) == target
        return round(loss / len(samples), 6), correct

    initial_loss, initial_correct = metrics()
    indices = list(range(len(samples)))
    for epoch in range(epochs):
        rng.shuffle(indices)
        rate = 0.22 / (1 + epoch / 20)
        for i in indices:
            _update(*samples[i], rate, weights, bias, output, offset)
    final_loss, correct = metrics()
    model = Network(vocabulary, tuple(map(tuple, weights)), tuple(bias), tuple(map(tuple, output)), tuple(offset))
    summary = dict(examples=len(samples), features=len(vocabulary), hidden=HIDDEN, outputs=len(LABELS),
                   parameters=(len(vocabulary)+1)*HIDDEN + (HIDDEN+1)*len(LABELS), epochs=epochs,
                   initial_loss=initial_loss, final_loss=final_loss, initial_correct=initial_correct,
                   correct=correct, seed=SEED, threshold=MIN_SCORE)
    return model, summary
