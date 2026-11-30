"""Compare correction attribution using previous readings, fresh controls and broader cases."""
import json
from urllib.request import urlopen

from blind_revision_trial import LABELS, MODELS, ROOT, SINGLE_PASS, URL, predict
from source_dependency import decide


def read(name):
    return json.loads((ROOT / (name + ".json")).read_text())


def main():
    model = "qwen3:4b-instruct"
    with urlopen(URL + "/api/tags", timeout=30) as response:
        if not any(m["name"] == model and m["digest"] == MODELS[model] for m in json.load(response)["models"]):
            raise ValueError("Model digest mismatch")
    rows = []
    def compare(suite, text, expected, direct, previous):
        current = decide(URL, model, text, scope_corrections=True)
        rows.append(dict(suite=suite, text=text, expected=expected, direct=direct,
                         previous=previous, current=current))

    for row in read("results/link_recovery_trial")["fresh"]:
        compare("previous", row["text"], row["expected"], row["direct"], row["after"])
    for question, passage, label in read("correction_scope_cases"):
        text = question + " " + passage
        direct, _ = predict(URL, model, SINGLE_PASS, text, output_format=LABELS)
        compare("fresh", text, label, direct["answer"], decide(URL, model, text))
    cases = read("source_dispute_holdout")
    for row in read("results/dependency_replay")["rows"]:
        case = cases[row["pair"] - 1]
        branch = case[row["variant"]]
        text = " ".join((case["q"], case["shared"], branch["text"]))
        compare("broader", text, branch["label"], row["direct"]["answer"], decide(URL, model, text))
    print(json.dumps(dict(model=model, digest=MODELS[model], rows=rows), indent=2))


if __name__ == "__main__":
    main()
