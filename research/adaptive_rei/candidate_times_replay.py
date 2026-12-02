"""Replay earlier calibration notes where the two-candidate branch can run."""
import argparse
import json
from urllib.request import urlopen

from clock_candidates import AMOUNT, SERVICE
from frozen_transfer_trial import FOLDER, MODEL, MODELS, ROOT, URL
from shared_event_time import read_event_time


def main(*, action_order=False):
    with urlopen(URL + "/api/tags", timeout=30) as response:
        if not any(m["name"] == MODEL and m["digest"] == MODELS[MODEL] for m in json.load(response)["models"]):
            raise RuntimeError("Model digest mismatch")
    cases = [s.split("|")[1:] for s in (FOLDER / "cases.tsv").read_text().splitlines() if s.startswith("timing|")]
    for name in ("event_time_controls", "time_status_controls", "time_status_confirmation", "time_status_final",
                 "timestamp_role_controls", "timestamp_role_confirmation", "rival_clock_controls",
                 "rival_clock_confirmation", "rival_clock_final", "calibration_controls", "calibration_confirmation",
                 "repair_order_controls", "repair_order_confirmation", "maintenance_note_controls",
                 "maintenance_note_confirmation", "maintenance_note_completion"):
        cases.extend(s.split("|") for s in (ROOT / (name + ".tsv")).read_text().splitlines())
    cases = {row[3]: row for row in cases}
    archive = json.loads((ROOT / "results/maintenance_note_trial.json").read_text())["rows"]
    rows = []
    for (event, cutoff, _, passage), row in zip(cases.values(), archive, strict=True):
        assert event == row["event"]
        before = row["after"]
        eligible = SERVICE.search(passage) and AMOUNT.search(passage)
        after = read_event_time(URL, MODEL, event, cutoff, passage, test_candidates=True, action_order=action_order) if eligible else before
        rows.append(dict(event=event, expected=row["expected"], before=before["finding"], after=after["finding"],
                         rerun=bool(eligible), checks=after.get("checks")))
    print(json.dumps(dict(model=MODEL, digest=MODELS[MODEL], rows=rows), indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--action-order", action="store_true")
    main(**vars(parser.parse_args()))
