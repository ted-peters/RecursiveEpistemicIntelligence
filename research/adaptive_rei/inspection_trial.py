"""Compare a scoped source-direction prompt to the unchanged dependency reader."""
import json
from urllib.request import urlopen

from blind_revision_trial import LABELS, MODELS, ROOT, SINGLE_PASS, URL, predict
from source_dependency import INSPECTION_QUESTION, decide


def reporter_controls(model):
    old = json.loads((ROOT / "results/reporter_origin_trial.json").read_text())["rows"]
    return [dict(suite="reporter", text=r["text"], expected=r["expected"], direct=r["direct"]["answer"],
                 previous=r["result"], current=decide(URL, model, r["text"], inspect_direction=True))
            for r in old if r["suite"] == "confirmation"
            and INSPECTION_QUESTION.fullmatch(r["text"].partition("?")[0])]


def main():
    model = "qwen3:4b-instruct"
    with urlopen(URL + "/api/tags", timeout=30) as response:
        if not any(m["name"] == model and m["digest"] == MODELS[model] for m in json.load(response)["models"]):
            raise RuntimeError("Model digest mismatch")
    rows = []
    cases = json.loads((ROOT / "inspection_cases.json").read_text())
    for q, passage, expected in cases:
        text = q + " " + passage
        direct, _ = predict(URL, model, SINGLE_PASS, text, output_format=LABELS)
        rows.append(dict(suite="fresh", text=text, expected=expected, direct=direct["answer"],
                         previous=decide(URL, model, text), current=decide(URL, model, text, inspect_direction=True)))
    prior = json.loads((ROOT / "results/presence_trial.json").read_text())["rows"]
    cases = json.loads((ROOT / "presence_cases.json").read_text())
    for row in prior:
        case = cases[row["pair"] - 1]
        text = case[row["variant"]] + " " + case["passage"]
        rows.append(dict(suite="previous", text=text, expected=row["expected"], direct=row["direct"],
                         previous=row["previous"], current=decide(URL, model, text, inspect_direction=True)))
    rows.extend(reporter_controls(model))
    print(json.dumps(dict(model=model, digest=MODELS[model], rows=rows), indent=2))


if __name__ == "__main__":
    main()
