"""Replay the unchanged reader on the broader PR 82 source-dispute benchmark."""
import json
from urllib.request import urlopen

from blind_revision_trial import ROOT, URL, MODELS
from source_dependency import decide


def main():
    model = "qwen3:4b-instruct"
    with urlopen(URL + "/api/tags", timeout=30) as response:
        if not any(m["name"] == model and m["digest"] == MODELS[model] for m in json.load(response)["models"]):
            raise ValueError("Model digest mismatch")
    cases = json.loads((ROOT / "source_dispute_holdout.json").read_text())
    prior = json.loads((ROOT / "results/dispute_holdout.json").read_text())["rows"]
    rows = []
    for old in prior:
        case = cases[old["pair"] - 1]
        item = case[old["variant"]]
        assert old["expected"] == item["label"]
        text = " ".join((case["q"], case["shared"], item["text"]))
        rows.append(dict(pair=old["pair"], variant=old["variant"], expected=item["label"],
                         direct=old["direct"]["output"][0], candidate=decide(URL, model, text)))
    print(json.dumps(dict(model=model, digest=MODELS[model], rows=rows), indent=2))


if __name__ == "__main__":
    main()
