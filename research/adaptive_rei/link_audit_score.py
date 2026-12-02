"""Reuse PR 80 scoring with the audit's returned verdict and measured cost."""
import json
import sys
from pathlib import Path

from blind_revision_score import score


def summarize(rows):
    formatted = []
    for row in rows:
        audit = row["candidate"]["output"] or {}
        rei = {"output": {"recursive": {"answer": audit.get("answer")}, "tokens": audit.get("tokens", 0)}}
        formatted.append(dict(**row, rei=rei))
    return {method: score(formatted, method) for method in ("direct", "rei")}


if __name__ == "__main__":
    for path in sys.argv[1:]:
        print(path, summarize(json.loads(Path(path).read_text())["rows"]))
