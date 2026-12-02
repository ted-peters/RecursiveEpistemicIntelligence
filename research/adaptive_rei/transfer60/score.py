"""Score the saved predictions without rerunning inference."""
from collections import Counter
import json
from math import comb
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DOMAINS = ("contents", "timing", "receipt")
MODES = ("direct", "direct_checked", "rei", "rei_checked")


def summary(rows, mode):
    pair = correct = definite = unknown = calls = tokens = errors = 0
    for row in rows:
        record = row["modes"][mode]
        answers = record["answers"]
        expected = row["expected"]
        assert len(answers) == len(expected) == 2
        pair += answers == expected
        for answer, label in zip(answers, expected):
            correct += answer == label
            unknown += label == "uncertain"
            definite += label == "uncertain" and answer in ("yes", "no")
            errors += answer not in ("yes", "no", "uncertain")
        calls += record["calls"]
        tokens += record["tokens"]
    return dict(passages=pair, answers=correct, unsupported=definite, uncertain_labels=unknown,
                invalid=errors, calls=calls, tokens=tokens)


def main():
    groups = {}
    for domain in DOMAINS:
        rows = [json.loads(s) for s in (ROOT / f"{domain}.jsonl").read_text().splitlines()]
        assert [r["id"] for r in rows] == list(range(1, 21))
        groups[domain] = rows
    all_rows = sum(groups.values(), [])
    groups["all"] = all_rows
    scores = {domain: {mode: summary(rows, mode) for mode in MODES} for domain, rows in groups.items()}
    paired = Counter((r["modes"]["rei_checked"]["answers"] == r["expected"],
                      r["modes"]["direct_checked"]["answers"] == r["expected"]) for r in all_rows)
    wins, losses = paired[True, False], paired[False, True]
    n = wins + losses
    p = min(1, 2 * sum(comb(n, i) for i in range(min(wins, losses)+1)) / 2**n)
    print(json.dumps(dict(scores=scores, checked_rei_only=wins, checked_direct_only=losses,
                          paired_two_sided_p=p), indent=2))


if __name__ == "__main__":
    main()
