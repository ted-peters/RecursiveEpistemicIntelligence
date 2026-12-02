import json
from urllib.request import urlopen

from blind_revision_trial import ROOT, URL, MODELS, LABELS, SINGLE_PASS, predict
from source_dependency import decide

if __name__ == "__main__":
    model = "qwen3:4b-instruct"
    digest = MODELS[model]
    with urlopen(URL + "/api/tags", timeout=30) as response:
        if not any(m["name"] == model and m["digest"] == digest for m in json.load(response)["models"]):
            raise ValueError("Model digest mismatch")
    rows = []
    for x in json.loads((ROOT / "results/source_switch.json").read_text())["rows"]:
        rows.append(dict(suite="previous", pair=x["pair"], condition=x["condition"], text=x["question"],
                         expected=x["expected"], direct=x["direct"], annotated=x["annotated"]))
    controls = json.loads((ROOT / "dependency_controls.json").read_text())
    for i, (q, body, bad, good, label) in enumerate(controls, 1):
        for condition, update, expected in (("invalid", bad, "uncertain"), ("verified", good, label)):
            text = " ".join((q, body, update))
            result, tokens = predict(URL, model, SINGLE_PASS, text, output_format=LABELS)
            rows.append(dict(suite="new", pair=i, condition=condition, text=text,
                             expected=expected, direct=dict(**result, tokens=tokens)))
    for row in rows:
        row["candidate"] = decide(URL, model, row["text"])
    print(json.dumps(dict(model=model, digest=digest, rows=rows), indent=2))
