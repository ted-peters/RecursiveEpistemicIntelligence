"""Evaluate the frozen maintenance-note reader on separately authored repair timelines."""
from collections import defaultdict
import json
from urllib.request import urlopen

from frozen_transfer_trial import MODEL, MODELS, ROOT, URL, predict
from shared_event_time import read_event_time

DIRECT = ("Determine the actual same-day time of the requested event from the passage. "
          "Account for the state of the clock at the event. Return HH:MM in 24-hour time, "
          "or unknown if the evidence cannot establish an exact minute.")
SCHEMA = {"type": "object", "properties": {"time": {"type": "string"}}, "required": ["time"],
          "additionalProperties": False}


def main():
    with urlopen(URL + "/api/tags", timeout=30) as response:
        if not any(m["name"] == MODEL and m["digest"] == MODELS[MODEL] for m in json.load(response)["models"]):
            raise RuntimeError("Model digest mismatch")
    rows = []
    for case in (ROOT / "independent_notes.tsv").read_text().splitlines():
        group, event, cutoff, key, condition, passage = case.split("|")
        reply, tokens = predict(URL, MODEL, DIRECT, f"Event: {event}\n{passage}", output_format=SCHEMA)
        modes = {"direct": {"finding": reply, "tokens": tokens},
                 "previous": read_event_time(URL, MODEL, event, cutoff, passage, repair_order=True),
                 "notes": read_event_time(URL, MODEL, event, cutoff, passage, read_note=True)}
        rows.append(dict(group=group, event=event, expected=key, condition=condition, modes=modes))
    scores = {}
    for mode in ("direct", "previous", "notes"):
        groups = defaultdict(list)
        by_condition = defaultdict(list)
        tokens = 0
        for row in rows:
            output = row["modes"][mode]
            correct = not output.get("error") and (output.get("finding") or {}).get("time") == row["expected"]
            groups[row["group"]].append(correct)
            by_condition[row["condition"]].append(correct)
            tokens += output["tokens"]
        scores[mode] = dict(exact=sum(sum(v) for v in groups.values()), complete_groups=sum(all(v) for v in groups.values()),
                            by_condition={k: sum(v) for k,v in by_condition.items()}, tokens=tokens)
    print(json.dumps(dict(model=MODEL, digest=MODELS[MODEL], scores=scores, rows=rows), indent=2))


if __name__ == "__main__":
    main()
