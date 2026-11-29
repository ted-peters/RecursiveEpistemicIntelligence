"""Score direct Qwen, the first audit, and the reviewed audit on identical rows."""
import json
import sys
from pathlib import Path

from link_audit_score import summarize


def scores(rows):
    reviewed = summarize(rows)
    previous = summarize([dict(row, candidate=row["original"]) for row in rows])
    return {"direct": reviewed["direct"], "previous": previous["rei"], "reviewed": reviewed["rei"]}


if __name__ == "__main__":
    for path in sys.argv[1:]:
        print(path, scores(json.loads(Path(path).read_text())["rows"]))
