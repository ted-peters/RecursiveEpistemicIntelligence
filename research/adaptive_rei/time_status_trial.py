"""Replay timing controls and evaluate evidence classification on new paired cases."""
import json
from urllib.request import urlopen

from frozen_transfer_trial import FOLDER, MODEL, MODELS, ROOT, URL
from shared_event_time import read_event_time


def main():
    with urlopen(URL + "/api/tags", timeout=30) as response:
        if not any(m["name"] == MODEL and m["digest"] == MODELS[MODEL] for m in json.load(response)["models"]):
            raise RuntimeError("Model digest mismatch")
    old = json.loads((ROOT / "results/event_time_trial.json").read_text())["rows"]
    cases = [s.split("|")[1:] for s in (FOLDER / "cases.tsv").read_text().splitlines() if s.startswith("timing|")]
    cases.extend(s.split("|") for s in (ROOT / "event_time_controls.tsv").read_text().splitlines())
    rows = []
    for (event, cutoff, _, passage), row in zip(cases, old, strict=True):
        assert event == row["event"]
        updated = read_event_time(URL, MODEL, event, cutoff, passage, assess_evidence=True)
        rows.append(dict(suite=row["suite"], event=event, expected=row["expected"],
                         previous=row["extraction"], current=updated))
    controls = (ROOT / "time_status_controls.tsv").read_text().splitlines()
    confirmation = (ROOT / "time_status_confirmation.tsv").read_text().splitlines()
    final = (ROOT / "time_status_final.tsv").read_text().splitlines()
    suites = ["new"] * len(controls) + ["confirmation"] * len(confirmation) + ["final"] * len(final)
    for suite, case in zip(suites, controls + confirmation + final, strict=True):
        event, cutoff, key, passage = case.split("|")
        unknown = key in ("conflict", "missing")
        boundary = "12:00" if cutoff == "noon" else cutoff
        expected = ["uncertain", "uncertain"] if unknown else ["yes", "no"] if key < boundary else ["no", "yes"]
        rows.append(dict(suite=suite, event=event, expected=expected, expected_status=key if unknown else "supported",
                         expected_time="unknown" if unknown else key,
                         previous=read_event_time(URL, MODEL, event, cutoff, passage),
                         current=read_event_time(URL, MODEL, event, cutoff, passage, assess_evidence=True)))
    print(json.dumps(dict(model=MODEL, digest=MODELS[MODEL], rows=rows), indent=2))


if __name__ == "__main__":
    main()
