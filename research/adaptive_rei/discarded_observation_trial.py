"""Replay the frozen default extractions, running only the optional observation check live."""
import json
from unittest.mock import patch
from urllib.request import urlopen

from blind_revision_trial import ROOT, URL, LABELS, SINGLE_PASS, predict
from source_dependency import decide


def main():
    prior = json.loads((ROOT / "results/correction_scope_trial.json").read_text())
    model = prior["model"]
    with urlopen(URL + "/api/tags", timeout=30) as response:
        if not any(m["name"] == model and m["digest"] == prior["digest"] for m in json.load(response)["models"]):
            raise RuntimeError("Model digest mismatch")
    rows = []
    for row in prior["rows"]:
        previous = row["previous"]
        outputs = iter([(previous["graph"], previous["tokens"])])
        def replay(*args, **kwargs):
            cached = next(outputs, None)
            return cached if cached is not None else predict(*args, **kwargs)
        with patch("source_dependency.predict", side_effect=replay):
            current = decide(URL, prior["model"], row["text"], review_discarded=True)
        rows.append(dict(suite=row["suite"], text=row["text"], expected=row["expected"],
                         before=previous["answer"], after=current["answer"], review=current.get("observation_review")))
    controls = json.loads((ROOT / "observation_review_controls.json").read_text())
    for q, passage, expected in controls:
        text = q + " " + passage
        direct, _ = predict(URL, model, SINGLE_PASS, text, output_format=LABELS)
        current = decide(URL, model, text, review_discarded=True)
        with patch("source_dependency.predict", return_value=(current["graph"], 0)):
            previous = decide(URL, model, text)
        rows.append(dict(suite="confirmation", text=text, expected=expected, direct=direct["answer"],
                         before=previous["answer"], after=current["answer"], review=current.get("observation_review"),
                         result=current))
    print(json.dumps(dict(model=model, digest=prior["digest"], rows=rows), indent=2))


if __name__ == "__main__":
    main()
