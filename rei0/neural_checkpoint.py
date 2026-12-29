"""Export and reuse a native arithmetic classifier without running a server.

python -m rei0.neural_checkpoint train model.json
python -m rei0.neural_checkpoint predict model.json "combine 14 with 9"
python -m rei0.neural_checkpoint test model.json
python -m rei0.neural_checkpoint improve candidate.json
python -m rei0.neural_checkpoint verify intent.json
python -m rei0.neural_checkpoint check intent.json "Take 3 out of 10."
python -m rei0.neural_checkpoint adapt intent.json "What do I get for 43 minus 15?"
python -m rei0.neural_checkpoint adapt-report
python -m rei0.neural_checkpoint learn learning.json
python -m rei0.neural_checkpoint learned learning.json "What number is 12 less than 75?"
"""
from __future__ import annotations

import argparse
import json
from math import isfinite
from pathlib import Path

from . import adapt_review, intent, intent_review, neural, neural_chat, neural_examples, successor, successor_review

from . import uncertainty, uncertainty_review

_FORMAT = "rei-arithmetic-mlp-v1"
_LIMIT = 1_000_000


def save(model, path):
    """Create a new, data-only JSON checkpoint. Never replace an existing file."""
    data = dict(format=_FORMAT, labels=neural.LABELS, threshold=neural.MIN_SCORE,
                features=sorted(model.vocabulary, key=model.vocabulary.get),
                weights=model.weights, bias=model.bias, output=model.output, offset=model.offset)
    encoded = json.dumps(data, allow_nan=False, separators=(",", ":")) + "\n"
    with Path(path).open("x", encoding="utf-8") as stream:
        stream.write(encoded)


def load(path):
    """Read a bounded numeric checkpoint, without deserializing executable objects."""
    with Path(path).open("rb") as stream:
        raw = stream.read(_LIMIT + 1)
    if len(raw) > _LIMIT:
        raise ValueError("Checkpoint too large")
    data = json.loads(raw)
    if (not isinstance(data, dict) or set(data) != {
            "format", "labels", "threshold", "features", "weights", "bias", "output", "offset"}
            or data["format"] != _FORMAT or data["labels"] != list(neural.LABELS)
            or data["threshold"] != neural.MIN_SCORE):
        raise ValueError("Unsupported network format")
    features = data["features"]
    if (not isinstance(features, list) or not 2 <= len(features) <= 2048
            or not all(isinstance(f, str) and 0 < len(f) <= 96 for f in features)
            or len(set(features)) != len(features) or not {"#1", "#2"}.issubset(features)):
        raise ValueError("Invalid feature list")

    def vector(row, size):
        if (not isinstance(row, list) or len(row) != size or
                not all(type(v) in (int, float) and abs(v) <= 100 and isfinite(v) for v in row)):
            raise ValueError("Invalid network coefficients")
        return tuple(row)

    def matrix(rows, size):
        if not isinstance(rows, list) or len(rows) != size:
            raise ValueError("Invalid layer size")
        return tuple(vector(row, neural.HIDDEN) for row in rows)

    return neural.Network({f: i for i, f in enumerate(features)}, matrix(data["weights"], len(features)),
                          vector(data["bias"], neural.HIDDEN), matrix(data["output"], len(neural.LABELS)),
                          vector(data["offset"], len(neural.LABELS)))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("adapt-report")
    for verb in ("train", "test", "predict", "improve", "verify", "check", "adapt", "learn", "learned"):
        action = actions.add_parser(verb)
        action.add_argument("path", type=Path)
        if verb in ("predict", "check", "adapt", "learned"):
            action.add_argument("question")
    args = parser.parse_args(argv)
    try:
        if args.action == "train":
            model, summary = neural.fit(neural_examples.examples())
            save(model, args.path)
            print(json.dumps(summary, indent=2))
        elif args.action == "adapt-report":
            original, _ = neural.fit(neural_examples.examples())
            previous = successor.build(original)
            model, _ = intent.train(previous)
            print(json.dumps(adapt_review.review(previous, model), indent=2))
        elif args.action == "adapt":
            print(neural_chat.adaptive_answer(load(args.path), args.question)[0])
        elif args.action == "learned":
            print(neural_chat.adaptive_answer(load(args.path), args.question, checker=uncertainty.check)[0])
        elif args.action == "check":
            print(neural_chat.checked_answer(load(args.path), args.question)[0])
        elif args.action in ("improve", "verify", "learn"):
            # Always start with the reproducible baseline. Save a separate
            # research copy, including when the review result is a hold.
            original, _ = neural.fit(neural_examples.examples())
            candidate = successor.build(original)
            if args.action == "learn":
                parent, _ = intent.train(candidate)
                result = uncertainty.train(candidate, parent)
                model = result.model
                report = uncertainty_review.review(candidate, parent, result)
            elif args.action == "verify":
                model, training = intent.train(candidate)
                report = intent_review.review(original, candidate, model, training)
            else:
                model = candidate.model
                report = successor_review.review(original, candidate)
            save(model, args.path)
            print(json.dumps(report, indent=2))
        elif args.action == "test":
            print(json.dumps(neural_chat.evaluate(load(args.path)), indent=2))
        else:
            print(neural_chat.predict(load(args.path), args.question)[0])
    except (ValueError, OSError, RecursionError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
