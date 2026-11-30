"""Compare the frozen relation extractor with PR 86 and direct Qwen."""
import json
from urllib.request import urlopen

from blind_revision_trial import ROOT, URL, MODELS, LABELS, SINGLE_PASS, predict
from source_dependency import decide


def main():
    model = "qwen3:4b-instruct"
    with urlopen(URL + "/api/tags", timeout=30) as response:
        if not any(m["name"] == model and m["digest"] == MODELS[model] for m in json.load(response)["models"]):
            raise ValueError("Model digest mismatch")
    rows = []
    cases = json.loads((ROOT / "source_dispute_holdout.json").read_text())
    for row in json.loads((ROOT / "results/dependency_replay.json").read_text())["rows"]:
        case = cases[row["pair"] - 1]
        text = " ".join((case["q"], case["shared"], case[row["variant"]]["text"]))
        rows.append(dict(suite="broader", pair=row["pair"], text=text, expected=row["expected"],
                         direct=row["direct"], previous=row["candidate"]))
    for row in json.loads((ROOT / "results/dependency_trial.json").read_text())["rows"]:
        if row["suite"] == "previous":
            rows.append(dict(suite="source_switch", pair=row["pair"], text=row["text"], expected=row["expected"],
                             direct=row["direct"], previous=row["candidate"]))
    for i, (q, shared, a, b, la, lb) in enumerate(json.loads((ROOT / "event_relation_controls.json").read_text()), 1):
        for variant, label in ((a, la), (b, lb)):
            text = " ".join((q, shared, variant))
            direct, tokens = predict(URL, model, SINGLE_PASS, text, output_format=LABELS)
            rows.append(dict(suite="new", pair=i, text=text, expected=label, direct=dict(**direct, tokens=tokens),
                             previous=decide(URL, model, text)))
    for row in rows:
        row["candidate"] = decide(URL, model, row["text"], event_relation=True)
    print(json.dumps(dict(model=model, digest=MODELS[model], rows=rows), indent=2))


if __name__ == "__main__":
    main()
