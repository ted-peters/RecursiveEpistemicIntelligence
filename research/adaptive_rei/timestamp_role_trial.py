"""Compare timestamp role filtering with the frozen evidence-assessment reader."""
import json
from urllib.request import urlopen

from frozen_transfer_trial import FOLDER, MODEL, MODELS, ROOT, URL
from shared_event_time import read_event_time


def main():
    with urlopen(URL + "/api/tags", timeout=30) as response:
        if not any(m["name"] == MODEL and m["digest"] == MODELS[MODEL] for m in json.load(response)["models"]):
            raise RuntimeError("Model digest mismatch")
    cases = [s.split("|")[1:] for s in (FOLDER / "cases.tsv").read_text().splitlines() if s.startswith("timing|")]
    for name in ("event_time_controls", "time_status_controls", "time_status_confirmation", "time_status_final"):
        cases.extend(s.split("|") for s in (ROOT / (name + ".tsv")).read_text().splitlines())
    prior = json.loads((ROOT / "results/time_status_trial.json").read_text())["rows"]
    rows = []
    for (event, cutoff, _, passage), row in zip(cases, prior, strict=True):
        assert event == row["event"]
        rows.append(dict(suite="prior", event=event, expected=row["expected"], before=row["current"],
                         after=read_event_time(URL, MODEL, event, cutoff, passage, timestamp_roles=True)))
    controls = (ROOT / "timestamp_role_controls.tsv").read_text().splitlines()
    confirmation = (ROOT / "timestamp_role_confirmation.tsv").read_text().splitlines()
    for i, case in enumerate(controls + confirmation):
        event, cutoff, key, passage = case.split("|")
        boundary = "12:00" if cutoff == "noon" else cutoff
        expected = (["uncertain", "uncertain"] if key in ("conflict", "missing") else
                    ["yes", "no"] if key < boundary else ["no", "yes"])
        rows.append(dict(suite="fresh" if i < len(controls) else "confirmation", event=event, expected=expected, expected_time=key,
                         before=read_event_time(URL, MODEL, event, cutoff, passage, assess_evidence=True),
                         after=read_event_time(URL, MODEL, event, cutoff, passage, timestamp_roles=True)))
    print(json.dumps(dict(model=MODEL, digest=MODELS[MODEL], rows=rows), indent=2))


if __name__ == "__main__":
    main()
