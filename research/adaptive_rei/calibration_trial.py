"""Score exact time and cutoff verdict separately, reusing unaffected archived reads."""
import json
from urllib.request import urlopen
from clock_calibration import OFFSET
from frozen_transfer_trial import FOLDER, MODEL, MODELS, ROOT, URL
from shared_event_time import read_event_time


def main():
    with urlopen(URL + "/api/tags", timeout=30) as response:
        if not any(m["name"] == MODEL and m["digest"] == MODELS[MODEL] for m in json.load(response)["models"]):
            raise RuntimeError("Model digest mismatch")
    old = json.loads((ROOT / "results/rival_clock_trial.json").read_text())["rows"]
    cases = [s.split("|")[1:] for s in (FOLDER / "cases.tsv").read_text().splitlines() if s.startswith("timing|")]
    keys = "11:53 12:08 missing 12:00 11:54 conflict 11:56 12:17 missing 11:59 12:00 missing 11:54 12:03 missing 11:48 12:02 missing 12:03 11:51".split()
    for case, key in zip(cases, keys, strict=True):
        case[2] = key
    for name in ("event_time_controls", "time_status_controls", "time_status_confirmation", "time_status_final",
                 "timestamp_role_controls", "timestamp_role_confirmation", "rival_clock_controls",
                 "rival_clock_confirmation", "rival_clock_final"):
        cases.extend(s.split("|") for s in (ROOT / (name + ".tsv")).read_text().splitlines())
    assert len(cases) == len(old)
    cases.extend(s.split("|") for s in (ROOT / "calibration_controls.tsv").read_text().splitlines())
    confirmation_start = len(cases)
    cases.extend(s.split("|") for s in (ROOT / "calibration_confirmation.tsv").read_text().splitlines())
    seen = set()
    rows = []
    for i, (event, cutoff, key, passage) in enumerate(cases):
        if passage in seen:
            continue
        seen.add(passage)
        expected = key if ":" in key else "unknown"
        boundary = "12:00" if cutoff == "noon" else cutoff
        answers = ["uncertain", "uncertain"] if expected == "unknown" else ["yes","no"] if key < boundary else ["no","yes"]
        if i < len(old):
            assert old[i]["event"] == event and old[i]["expected"] == answers
            before = old[i]["after"]
        else:
            before = read_event_time(URL, MODEL, event, cutoff, passage, compare_observations=True)
        after = read_event_time(URL, MODEL, event, cutoff, passage, calibrate=True) if OFFSET.search(passage) else before
        rows.append(dict(suite="prior" if i < len(old) else "new" if i < confirmation_start else "confirmation", event=event, expected=expected, answers=answers,
                         before=before, after=after))
    print(json.dumps(dict(model=MODEL,digest=MODELS[MODEL],rows=rows), indent=2))


if __name__ == "__main__":
    main()
