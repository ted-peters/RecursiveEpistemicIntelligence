"""Compare quote and numbered timeline checks with separate evidence and answer scores."""
import json
import re
from urllib.request import urlopen

from clock_relevance import review
from clock_relevance_trial import cases
from independent_notes_trial import MODEL, MODELS, ROOT, URL, read_event_time


def run():
    with urlopen(URL + "/api/tags", timeout=30) as response:
        if not any(m["name"] == MODEL and m["digest"] == MODELS[MODEL] for m in json.load(response)["models"]):
            raise ValueError("Model digest mismatch")
    folder = ROOT / "results"
    archive = json.loads((folder / "clock_relevance_test.json").read_text())["rows"]
    rows = []
    for case, old in zip(cases("test"), archive, strict=True):
        group, event, cutoff, passage, key, _ = case
        assert (group, key) == (old["group"], old["key"])
        idx = {"bell": (4, 3), "tray": (3, 3), "curtain": (3, 3), "cast": (4, 3)}
        i = len(rows) % 3
        rows.append((group, event, cutoff, passage, key, idx[group][i] if i < 2 else 0, old))
    for line in (ROOT / "numbered_clock_cases.tsv").read_text().splitlines():
        group, event, cutoff, key, index, passage = line.split("|")
        rows.append((group, event, cutoff, passage, key, int(index), None))
    results = []
    for group, event, cutoff, passage, key, index, old in rows:
        base = old["baseline"] if old else read_event_time(URL, MODEL, event, cutoff, passage, cite_actions=True)
        quote = old["check"] if old else review(URL, MODEL, event, passage, base)
        numbered = review(URL, MODEL, event, passage, base, numbered=True)
        lines = re.split(r"(?<=[.!?])\s+", passage)
        grades = {}
        for name, result in (("quote", quote), ("numbered", numbered)):
            checks = result["checks"]
            raw = len(checks) == 2 and all(c["response"]["possible"] == (
                key == "unknown" or base["candidates"][c["state"]] == key) for c in checks)
            supported = False
            if index:
                for c in checks:
                    snippet = c.get("citation", c["response"].get("quote", "")).strip()
                    if (base["candidates"][c["state"]] != key and c["excluded"]
                            and snippet and snippet in lines[index-1]):
                        supported = True
            grades[name] = dict(exact=result["time"] == key, judgments=raw, evidence=supported,
                                grounded=raw and supported and result["time"] == key)
        results.append(dict(group=group, suite="prior" if old else "fresh", expected=key, index=index,
                            baseline=base, quote=quote, numbered=numbered, grades=grades))
    print(json.dumps(dict(model=MODEL, digest=MODELS[MODEL], rows=results), indent=2))


if __name__ == "__main__":
    run()
