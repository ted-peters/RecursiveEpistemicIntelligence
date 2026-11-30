"""Compare shared timing with direct paired reading and the frozen general readers."""
import json
from urllib.request import urlopen

from frozen_transfer_trial import FOLDER, MODEL, MODELS, ROOT, URL, direct_read, questions, rei_read
from shared_event_time import read_event_time


def main():
    with urlopen(URL + "/api/tags", timeout=30) as response:
        if not any(m["name"] == MODEL and m["digest"] == MODELS[MODEL] for m in json.load(response)["models"]):
            raise RuntimeError("Model digest mismatch")
    old = [json.loads(line) for line in (FOLDER / "timing.jsonl").read_text().splitlines()]
    cases = [line.split("|")[1:] for line in (FOLDER / "cases.tsv").read_text().splitlines() if line.startswith("timing|")]
    fresh = [line.split("|") for line in (ROOT / "event_time_controls.tsv").read_text().splitlines()]
    rows = []
    for i, (event, cutoff, key, passage) in enumerate(cases + fresh):
        qs = questions("timing", event, cutoff)
        shared = read_event_time(URL, MODEL, event, cutoff, passage)
        paired = direct_read(qs, passage, 128)[0]
        if i < len(cases):
            assert old[i]["questions"] == qs
            expected = old[i]["expected"]
            modes = old[i]["modes"]
        else:
            boundary = "12:00" if cutoff == "noon" else cutoff
            expected = (["uncertain", "uncertain"] if key == "unknown" else
                        ["yes", "no"] if key < boundary else ["no", "yes"])
            modes = {k: dict(answers=[], tokens=0, calls=0) for k in ("direct","direct_checked","rei","rei_checked")}
            for q in qs:
                reads = (*direct_read([q], passage, 768), *rei_read("timing", event, cutoff, [q], passage))
                for stats, (answers, cost, calls) in zip(modes.values(), reads, strict=True):
                    stats["answers"].extend(answers)
                    stats["tokens"] += cost
                    stats["calls"] += calls
        modes["paired_direct"] = dict(answers=paired[0], tokens=paired[1], calls=1)
        modes["shared_time"] = dict(answers=shared["answers"], tokens=shared["tokens"], calls=1)
        rows.append(dict(suite="earlier" if i < len(cases) else "fresh", event=event, expected=expected,
                         modes=modes, extraction=shared))
    print(json.dumps(dict(model=MODEL, digest=MODELS[MODEL], rows=rows), indent=2))


if __name__ == "__main__":
    main()
