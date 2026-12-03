"""Fit a clock-review choice, save it, and evaluate it in a separate process."""
import argparse
import json
from urllib.request import urlopen

from clock_relevance import review
from independent_notes_trial import MODEL, MODELS, ROOT, URL, read_event_time
from learned_clock_trial import KEYS

RESULTS = ROOT / "results"
POLICY = RESULTS / "clock_relevance_policy.json"


def cases(stage):
    if stage == "fit":
        archive = {}
        for line in (RESULTS / "learned_clock_holdout.jsonl").read_text().splitlines():
            row = json.loads(line)
            archive[row["group"], row["index"]] = row["readers"][1]
        for line in (ROOT / "learned_clock_holdout.tsv").read_text().splitlines():
            group, event, cutoff, base, *tails = line.split("|")
            for i, (key, tail) in enumerate(zip((*KEYS[group], "unknown"), tails, strict=True)):
                yield group, event, cutoff, base + " " + tail, key, archive[group, i]
    else:
        for line in (ROOT / "clock_relevance_fresh.tsv").read_text().splitlines():
            group, event, cutoff, base, *pairs = line.split("|")
            for key, tail in zip(pairs[::2], pairs[1::2], strict=True):
                yield group, event, cutoff, base + " " + tail, key, None


def scores(rows, mode):
    return [sum(r[mode] == r["key"] for r in rows if (r["key"] == "unknown") == unknown)
            for unknown in (False, True)]


def improves(old, new):
    return sum(new) > sum(old) and all(a >= b for a, b in zip(new, old))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("fit", "test"))
    stage = parser.parse_args().stage
    with urlopen(URL + "/api/tags", timeout=30) as response:
        if not any(m["name"] == MODEL and m["digest"] == MODELS[MODEL] for m in json.load(response)["models"]):
            raise ValueError("Model digest mismatch")
    selected = None if stage == "fit" else json.loads(POLICY.read_text())["reader"]
    rows = []
    for group, event, cutoff, passage, key, cached in cases(stage):
        base = cached or read_event_time(URL, MODEL, event, cutoff, passage, cite_actions=True)
        candidate = review(URL, MODEL, event, passage, base)
        baseline = None if base.get("error") else (base.get("finding") or {}).get("time")
        rows.append(dict(group=group, key=key, citations=baseline, review=candidate["time"]
                         if not base.get("error") else None, baseline=base, check=candidate))
    old, new = (scores(rows, mode) for mode in ("citations", "review"))
    if stage == "fit":
        selected = "review" if improves(old, new) else "citations"
        POLICY.write_text(json.dumps(dict(reader=selected, model=MODEL, digest=MODELS[MODEL]), indent=2) + "\n")
    summary = dict(citations=old, review=new, selected=selected, selected_scores=scores(rows, selected),
                   passed=improves(old, scores(rows, selected)))
    (RESULTS / f"clock_relevance_{stage}.json").write_text(json.dumps(dict(summary=summary, rows=rows), indent=2) + "\n")
    print(summary, flush=True)


if __name__ == "__main__":
    main()
