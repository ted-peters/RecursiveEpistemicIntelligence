"""Score both variants and distinguish invalid extractions from abstentions."""
import json
from collections import Counter, defaultdict
from pathlib import Path

rows = json.loads((Path(__file__).resolve().parent / "results/dependency_trial.json").read_text())["rows"]
for suite in ("previous", "new"):
    subset = [r for r in rows if r["suite"] == suite]
    for method in ("direct", "annotated", "candidate"):
        if method not in subset[0]:
            continue
        scores = Counter()
        pairs = defaultdict(list)
        for r in subset:
            answer = r[method].get("answer")
            correct = answer == r["expected"]
            scores[r["condition"]] += correct
            scores["correct"] += correct
            scores["missing_verdict"] += answer not in ("yes", "no", "uncertain")
            scores["false_certainty"] += r["expected"] == "uncertain" and answer in ("yes", "no")
            pairs[r["pair"]].append(correct)
        assert all(len(v) == 2 for v in pairs.values())
        print(suite, method, dict(scores), "pairs", sum(all(v) for v in pairs.values()))
