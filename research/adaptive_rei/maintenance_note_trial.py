"""Compare repair-order reading with a separate chronology extraction on maintenance notes."""
import json
from urllib.request import urlopen
from clock_calibration import OFFSET, REPAIR
from frozen_transfer_trial import FOLDER, MODEL, MODELS, ROOT, URL
from shared_event_time import read_event_time


def main():
    with urlopen(URL + "/api/tags", timeout=30) as response:
        if not any(m["name"] == MODEL and m["digest"] == MODELS[MODEL] for m in json.load(response)["models"]):
            raise RuntimeError("Model digest mismatch")
    sources = [s.split("|")[1:] for s in (FOLDER / "cases.tsv").read_text().splitlines() if s.startswith("timing|")]
    for name in ("event_time_controls", "time_status_controls", "time_status_confirmation", "time_status_final",
                 "timestamp_role_controls", "timestamp_role_confirmation", "rival_clock_controls",
                 "rival_clock_confirmation", "rival_clock_final", "calibration_controls", "calibration_confirmation",
                 "repair_order_controls", "repair_order_confirmation"):
        sources.extend(s.split("|") for s in (ROOT / (name + ".tsv")).read_text().splitlines())
    cases = {s[3]: s for s in sources}
    prior = json.loads((ROOT / "results/repair_order_trial.json").read_text())["rows"]
    rows = []
    for (event, cutoff, _, passage), row in zip(cases.values(), prior, strict=True):
        assert row["event"] == event
        before = row["after"]
        after = (read_event_time(URL, MODEL, event, cutoff, passage, read_note=True)
                 if REPAIR.search(passage) and OFFSET.search(passage) else before)
        rows.append(dict(suite="prior", event=event, expected=row["expected"], answers=row["answers"],
                         before=before, after=after))
    controls = (ROOT / "maintenance_note_controls.tsv").read_text().splitlines()
    confirmation = (ROOT / "maintenance_note_confirmation.tsv").read_text().splitlines()
    final = (ROOT / "maintenance_note_completion.tsv").read_text().splitlines()
    for i, case in enumerate(controls + confirmation + final):
        event, cutoff, key, passage = case.split("|")
        boundary = "12:00" if cutoff == "noon" else cutoff
        answers = ["uncertain", "uncertain"] if key == "unknown" else ["yes", "no"] if key < boundary else ["no", "yes"]
        rows.append(dict(suite="new" if i < len(controls) else "confirmation" if i < len(controls) + len(confirmation) else "final", event=event, expected=key, answers=answers,
                         before=read_event_time(URL, MODEL, event, cutoff, passage, repair_order=True),
                         after=read_event_time(URL, MODEL, event, cutoff, passage, read_note=True)))
    print(json.dumps(dict(model=MODEL, digest=MODELS[MODEL], rows=rows), indent=2))


if __name__ == "__main__":
    main()
