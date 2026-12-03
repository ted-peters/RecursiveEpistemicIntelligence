"""Compare one shared observation with question-by-question reading."""
import json
from urllib.request import urlopen

from blind_revision_trial import ROOT, URL, MODELS, predict, LABELS, SINGLE_PASS
from shared_contents import read_contents
from source_dependency import decide


def main():
    model = "qwen3:4b-instruct"
    with urlopen(URL + "/api/tags", timeout=30) as response:
        if not any(m["name"] == model and m["digest"] == MODELS[model] for m in json.load(response)["models"]):
            raise RuntimeError("Model digest mismatch")
    frozen = json.loads((ROOT / "results/contents_pair_trial.json").read_text())["rows"]
    previous = json.loads((ROOT / "contents_pairs.json").read_text())
    fresh = json.loads((ROOT / "shared_contents_cases.json").read_text())
    labels = {"yes": "empty", "no": "occupied", "uncertain": "unknown"}
    cases = [(c, t, p, labels[e]) for _, c, t, p, e in previous] + fresh
    rows = []
    for i, (container, time, passage, expected) in enumerate(cases):
        result = read_contents(URL, model, container, time, passage)
        direct, ordinary = [], []
        for j, q in enumerate((f"Was the {container} empty {time}?", f"Did the {container} contain anything {time}?")):
            if i < len(previous):
                baseline = frozen[2*i+j]
                assert baseline["question"] == q
                direct.append(baseline["direct"])
                ordinary.append(baseline["ordinary"])
            else:
                text = q + " " + passage
                response, _ = predict(URL, model, SINGLE_PASS, text, output_format=LABELS)
                direct.append(response.get("answer"))
                ordinary.append(decide(URL, model, text)["answer"])
        rows.append(dict(suite="previous" if i < len(previous) else "fresh", container=container,
                         expected=expected, result=result, direct=direct, ordinary=ordinary))
    print(json.dumps(dict(model=model, digest=MODELS[model], rows=rows), indent=2))


if __name__ == "__main__":
    main()
