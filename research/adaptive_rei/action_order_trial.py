"""Compare frozen candidate and action-order readers on independent notes."""
import json
from urllib.request import urlopen

from independent_notes_trial import DIRECT, SCHEMA, MODEL, MODELS, ROOT, URL, predict, read_event_time


def main():
    with urlopen(URL + "/api/tags", timeout=30) as response:
        if not any(m["name"] == MODEL and m["digest"] == MODELS[MODEL] for m in json.load(response)["models"]):
            raise RuntimeError("Model digest mismatch")
    old = iter(json.loads((ROOT / "results/candidate_times_trial.json").read_text())["rows"])
    rows = []
    for filename in ("independent_notes", "candidate_times_fresh", "candidate_times_confirmation",
                     "candidate_times_final", "action_order_fresh", "action_order_confirmation"):
        for case in (ROOT / (filename + ".tsv")).read_text().splitlines():
            group, event, cutoff, key, condition, passage = case.split("|")
            if filename.startswith("action_order_"):
                response, tokens = predict(URL, MODEL, DIRECT, f"Event: {event}\n{passage}", output_format=SCHEMA)
                direct = dict(finding=response, tokens=tokens)
                before = read_event_time(URL, MODEL, event, cutoff, passage, test_candidates=True)
            else:
                previous = next(old)
                assert (previous["group"], previous["event"], previous["expected"]) == (group, event, key)
                direct, before = previous["direct"], previous["candidate"]
            after = read_event_time(URL, MODEL, event, cutoff, passage, action_order=True)
            rows.append(dict(suite=filename, group=group, event=event, expected=key, condition=condition,
                             direct=direct, before=before, after=after))
    print(json.dumps(dict(model=MODEL, digest=MODELS[MODEL], rows=rows), indent=2))


if __name__ == "__main__":
    main()
