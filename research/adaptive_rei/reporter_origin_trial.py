"""Isolate graph edits on archived extractions, then test newly extracted cases."""
import json
from urllib.request import urlopen

from blind_revision_trial import MODELS, ROOT, URL, LABELS, SINGLE_PASS, predict
from reporter_origin import bind_origins
from source_dependency import decide, resolve


def main():
    model = "qwen3:4b-instruct"
    with urlopen(URL + "/api/tags", timeout=30) as response:
        if not any(m["name"] == model and m["digest"] == MODELS[model] for m in json.load(response)["models"]):
            raise ValueError("Model digest mismatch")
    rows = []
    for file in ("dependency_trial", "dependency_replay"):
        for row in json.loads((ROOT / f"results/{file}.json").read_text())["rows"]:
            old = row["candidate"]
            changes = []
            answer = old.get("answer")
            if answer is not None:
                sources, changes = bind_origins(old["graph"]["sources"], old["lines"])
                answer = resolve(sources, old["lines"])["answer"]
            rows.append(dict(suite=row.get("suite", "broader"), pair=row["pair"], expected=row["expected"],
                             previous=old.get("answer"), current=answer, changes=changes))
    for i, (q, intro, copy, witness, label) in enumerate(json.loads((ROOT / "reporter_controls.json").read_text()), 1):
        for evidence, expected in ((copy, "uncertain"), (witness, label)):
            text = " ".join((q, intro, evidence))
            direct, tokens = predict(URL, model, SINGLE_PASS, text, output_format=LABELS)
            result = decide(URL, model, text)
            old = None if result.get("error") else resolve(result["graph"]["sources"], result["lines"])["answer"]
            rows.append(dict(suite="confirmation", pair=i, text=text, expected=expected, direct=direct,
                             direct_tokens=tokens, previous=old, current=result.get("answer"),
                             changes=result.get("origin_changes", []), result=result))
    print(json.dumps(dict(model=model, digest=MODELS[model], rows=rows), indent=2))


if __name__ == "__main__":
    main()
