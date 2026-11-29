"""Score accuracy at each position and require both orders to pass per report."""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path


def score(rows, mode):
    kinds = Counter()
    pairs = defaultdict(list)
    tokens = 0
    for row in rows:
        answer = row[mode]
        correct = answer["parent"] == row["expected"]
        kinds[row["kind"]] += correct
        pairs[row["case"], row["kind"]].append(correct)
        tokens += answer["tokens"]
    assert all(len(p) == 2 for p in pairs.values())
    return dict(correct=sum(kinds.values()), both=sum(map(all, pairs.values())), by_kind=kinds, tokens=tokens)


if __name__ == "__main__":
    for file in sys.argv[1:]:
        rows = json.loads(Path(file).read_text())["rows"]
        print(file, {k: score(rows, k) for k in ("direct", "traced", "typed") if k in rows[0]})
