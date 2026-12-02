"""Score full pairs, missing responses, false certainty and token usage."""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path


def score(rows, method):
    pairs = defaultdict(list)
    counts = Counter()
    for row in rows:
        tokens = 0
        if method == "direct":
            result = row["direct"]["output"]
            answer = result[0].get("answer") if result else None
            tokens = result[1] if result else 0
        elif method == "rei":
            result = row["rei"]["output"] or {}
            answer = result.get("recursive", {}).get("answer")
            tokens = result.get("tokens", 0)
        else:
            answer = row[method]
        expected = row["expected"]
        pairs[row["pair"]].append(answer == expected)
        counts["correct"] += answer == expected
        counts["invalid"] += answer not in ("yes", "no", "uncertain")
        counts["false_certainty"] += expected == "uncertain" and answer in ("yes", "no")
        counts["tokens"] += tokens
        counts["correct_" + expected] += answer == expected
    assert len(pairs) == 12 and all(len(v) == 2 for v in pairs.values())
    counts["pairs"] = sum(all(v) for v in pairs.values())
    return dict(counts)


if __name__ == "__main__":
    for path in sys.argv[1:]:
        run = json.loads(Path(path).read_text())
        print(run["model"], {m: score(run["rows"], m) for m in ("direct", "rei", "supplied", "flat")})
