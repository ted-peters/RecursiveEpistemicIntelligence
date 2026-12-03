"""Replay the previous timestamp-role suite and compare matched rival-reading controls."""
import json
from urllib.request import urlopen

from frozen_transfer_trial import FOLDER, MODEL, MODELS, ROOT, URL
from shared_event_time import explicit_rivalry, read_event_time
import re


def main():
    with urlopen(URL + "/api/tags", timeout=30) as response:
        if not any(m["name"] == MODEL and m["digest"] == MODELS[MODEL] for m in json.load(response)["models"]):
            raise RuntimeError("Model digest mismatch")
    cases = [s.split("|")[1:] for s in (FOLDER / "cases.tsv").read_text().splitlines() if s.startswith("timing|")]
    for name in ("event_time_controls", "time_status_controls", "time_status_confirmation", "time_status_final",
                 "timestamp_role_controls", "timestamp_role_confirmation"):
        cases.extend(s.split("|") for s in (ROOT / (name + ".tsv")).read_text().splitlines())
    prior = json.loads((ROOT / "results/timestamp_role_trial.json").read_text())["rows"]
    rows = []
    for (event, cutoff, _, passage), row in zip(cases, prior, strict=True):
        assert event == row["event"]
        before = row["after"]
        lines = re.split(r"(?<=[.!?])\s+|\n+", passage.strip())
        after = (read_event_time(URL, MODEL, event, cutoff, passage, compare_observations=True)
                 if explicit_rivalry(lines, event, "12:00" if cutoff == "noon" else cutoff) else before)
        rows.append(dict(suite="prior", event=event, expected=row["expected"], before=before, after=after))
    controls = (ROOT / "rival_clock_controls.tsv").read_text().splitlines()
    confirmation = (ROOT / "rival_clock_confirmation.tsv").read_text().splitlines()
    final = (ROOT / "rival_clock_final.tsv").read_text().splitlines()
    for i, case in enumerate(controls + confirmation + final):
        event, cutoff, key, passage = case.split("|")
        boundary = "12:00" if cutoff == "noon" else cutoff
        expected = (["uncertain", "uncertain"] if key in ("missing", "conflict") else
                    ["yes", "no"] if key < boundary else ["no", "yes"])
        rows.append(dict(suite="known" if i == 0 else "fresh" if i < len(controls) else "confirmation" if i < len(controls) + len(confirmation) else "final", event=event, expected=expected, key=key,
                         before=read_event_time(URL, MODEL, event, cutoff, passage, timestamp_roles=True),
                         after=read_event_time(URL, MODEL, event, cutoff, passage, compare_observations=True)))
    print(json.dumps(dict(model=MODEL, digest=MODELS[MODEL], rows=rows), indent=2))


if __name__ == "__main__":
    main()
