"""Run the production reader over saved raw model outputs, with and without recovery."""
import json
from unittest.mock import patch

from urllib.request import urlopen

from blind_revision_trial import ROOT, URL, SINGLE_PASS, LABELS, predict
from source_dependency import decide


def main():
    prior = json.loads((ROOT / "results/inspection_trial.json").read_text())
    rows = []
    for row in prior["rows"]:
        for reader, inspect in (("previous", False), ("current", True)):
            saved = row[reader]
            with patch("source_dependency.predict", return_value=(saved["graph"], saved["tokens"])):
                before = decide("", "", row["text"], inspect_direction=inspect, recover_links=False)
                after = decide("", "", row["text"], inspect_direction=inspect)
            if before != saved:
                raise ValueError("Original extraction replay mismatch")
            rows.append(dict(text=row["text"], reader="inspection" if inspect else "default",
                             expected=row["expected"], direct=row["direct"], before=before["answer"],
                             after=after["answer"], actions=after.get("link_recoveries", [])))
    model = prior["model"]
    with urlopen(URL + "/api/tags", timeout=30) as response:
        if not any(m["name"] == model and m["digest"] == prior["digest"] for m in json.load(response)["models"]):
            raise ValueError("Model digest mismatch")
    fresh = []
    for question, passage, expected in json.loads((ROOT / "link_recovery_cases.json").read_text()):
        text = question + " " + passage
        direct, _ = predict(URL, model, SINGLE_PASS, text, output_format=LABELS)
        after = decide(URL, model, text)
        with patch("source_dependency.predict", return_value=(after["graph"], after["tokens"])):
            before = decide("", "", text, recover_links=False)
        fresh.append(dict(text=text, expected=expected, direct=direct["answer"], before=before["answer"], after=after))
    print(json.dumps(dict(model=model, digest=prior["digest"], rows=rows, fresh=fresh), indent=2))


if __name__ == "__main__":
    main()
