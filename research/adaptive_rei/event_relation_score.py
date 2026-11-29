"""Summarize accuracy, complete pairs, invalid responses and false certainty."""
import json
from collections import defaultdict
from pathlib import Path

rows = json.loads((Path(__file__).resolve().parent / "results/event_relation_trial.json").read_text())["rows"]
for suite in ("broader", "source_switch", "new"):
    selected = [row for row in rows if row["suite"] == suite]
    for method in ("direct", "previous", "candidate"):
        pairs = defaultdict(list)
        invalid = false_certainty = 0
        for row in selected:
            verdict = row[method].get("answer")
            pairs[row["pair"]].append(verdict == row["expected"])
            invalid += verdict not in ("yes", "no", "uncertain")
            false_certainty += row["expected"] == "uncertain" and verdict in ("yes", "no")
        assert all(len(pair) == 2 for pair in pairs.values())
        print(suite, method, "correct", sum(map(sum, pairs.values())),
              "pairs", sum(map(all, pairs.values())), "invalid", invalid, "false certainty", false_certainty)
