"""Evaluate frozen candidate checks on earlier and independently authored repair notes."""
import json
from urllib.request import urlopen

from independent_notes_trial import DIRECT, SCHEMA, MODEL, MODELS, ROOT, URL, predict, read_event_time


def main():
    with urlopen(URL + "/api/tags", timeout=30) as response:
        if not any(m["name"] == MODEL and m["digest"] == MODELS[MODEL] for m in json.load(response)["models"]):
            raise RuntimeError("Model digest mismatch")
    rows = []
    old = json.loads((ROOT / "results/independent_notes_trial.json").read_text())["rows"]
    for suite, filename in (("previous", "independent_notes.tsv"), ("fresh", "candidate_times_fresh.tsv"),
                           ("confirmation", "candidate_times_confirmation.tsv"), ("final", "candidate_times_final.tsv")):
        for i, case in enumerate((ROOT / filename).read_text().splitlines()):
            group, event, cutoff, key, condition, passage = case.split("|")
            if suite == "previous":
                assert old[i]["expected"] == key and old[i]["event"] == event
                direct = old[i]["modes"]["direct"]
                prior = old[i]["modes"]["notes"]
            else:
                reply, tokens = predict(URL, MODEL, DIRECT, f"Event: {event}\n{passage}", output_format=SCHEMA)
                direct = dict(finding=reply, tokens=tokens)
                prior = read_event_time(URL, MODEL, event, cutoff, passage, read_note=True)
            candidate = read_event_time(URL, MODEL, event, cutoff, passage, test_candidates=True)
            rows.append(dict(suite=suite, group=group, event=event, expected=key, condition=condition,
                             direct=direct, prior=prior, candidate=candidate))
    print(json.dumps(dict(model=MODEL,digest=MODELS[MODEL],rows=rows),indent=2))


if __name__ == "__main__":
    main()
