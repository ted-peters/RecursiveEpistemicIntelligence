"""Predeclared test: more fully correct pairs and fewer definite errors on uncertain cases."""
import json
import sys
from urllib.request import urlopen

from blind_revision_trial import LABELS, MODELS, ROOT, SINGLE_PASS, URL, predict, with_retry
from evidence_link_audit import decide
from source_dispute_review import review


def main():
    model = "qwen3:4b-instruct"
    with urlopen(URL + "/api/tags", timeout=30) as res:
        if not any(m["name"] == model and m["digest"] == MODELS[model] for m in json.load(res)["models"]):
            raise ValueError("Model digest mismatch")
    cases = json.loads((ROOT / sys.argv[1]).read_text())
    rows = []
    for i, case in enumerate(cases, 1):
        for variant in ("a", "b"):
            branch = case[variant]
            text = " ".join([case["q"], case["shared"], branch["text"]])
            direct = with_retry(lambda: predict(URL, model, SINGLE_PASS, text, output_format=LABELS))
            candidate = with_retry(lambda: decide(URL, model, text))
            original = candidate
            if original["output"] is not None:
                candidate = with_retry(lambda: review(URL, model, text, original["output"]))
            rows.append(dict(pair=i, variant=variant, expected=branch["label"],
                             direct=direct, original=original, candidate=candidate))
    print(json.dumps(dict(model=model, digest=MODELS[model], rows=rows), indent=2))


if __name__ == "__main__":
    main()
