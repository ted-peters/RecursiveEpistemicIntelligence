"""Summarize verdicts and source links independently."""
import json
from collections import Counter
from pathlib import Path

rows = json.loads((Path(__file__).resolve().parent / "results/source_switch.json").read_text())["rows"]
assert len(rows) == 16 and len({(r["pair"], r["condition"]) for r in rows}) == 16
for method in ("direct", "plain", "annotated"):
    counts = Counter()
    for row in rows:
        result = row[method]
        correct = result.get("answer") == row["expected"]
        counts[row["condition"]] += correct
        counts["tokens"] += result["tokens"]
        if method == "annotated":
            counts["tokens"] += row["attribution"]["tokens"]
        if row["condition"] == "copy":
            counts["false_certainty"] += result.get("answer") in ("yes", "no")
    counts["pairs"] = sum(all(x[method].get("answer") == x["expected"] for x in rows if x["pair"] == pair)
                          for pair in {x["pair"] for x in rows})
    print(method, dict(counts))
print("correct origins", Counter(r["condition"] for r in rows if r["attribution"]["parent"] == r["expected_parent"]))
