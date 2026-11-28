"""Frozen paired comparison of direct reading, REI extraction and supplied graphs."""
import json
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

from adaptive_rei_benchmark import SINGLE_PASS, benchmark_rei, predict
from adaptive_rei_engine import Evidence, evaluate

ROOT = Path(__file__).resolve().parent
URL = "http://127.0.0.1:11434"
MODELS = {"llama3.2:1b": "baf6a787fdffd633537aa2eb51cfd54cb93ff08e28040095462bb63daf552878",
          "qwen3:4b-instruct": "0edcdef34593eac1aa2be9c7d06c432dcf81945adca5eca2f27662c18f168ba0"}
LABELS = {"type": "object", "properties": {"answer": {"type": "string",
          "enum": ["yes", "no", "uncertain"]}}, "required": ["answer"], "additionalProperties": False}


def with_retry(call):
    errors = []
    for attempt in range(2):
        try:
            return dict(output=call(), errors=errors)
        except HTTPError as error:
            if error.code != 500:
                raise
            errors.append(error.read().decode(errors="replace"))
    return dict(output=None, errors=errors)


def main():
    model = sys.argv[1]
    with urlopen(URL + "/api/tags", timeout=30) as response:
        if not any(m["name"] == model and m["digest"] == MODELS[model]
                   for m in json.load(response)["models"]):
            raise ValueError("Model digest mismatch")
    cases = json.loads((ROOT / "blind_revision_cases.json").read_text())
    rows = []
    for index, case in enumerate(cases, 1):
        for variant in ("a", "b"):
            branch = case[variant]
            text = " ".join([case["q"], case["shared"], branch["text"]])
            direct = with_retry(lambda: predict(URL, model, SINGLE_PASS, text, output_format=LABELS))
            # Expected labels in benchmark_rei are used only in scoring.
            rei = with_retry(lambda: benchmark_rei(URL, model, [(text, branch["label"])])["results"][0])
            claims = {i: [Evidence(role, strength, tuple(map(tuple, requires)), target)
                          for role, strength, requires, target in items]
                      for i, items in enumerate(branch["items"], 1)}
            target = len(claims)
            rows.append(dict(pair=index, variant=variant, expected=branch["label"], direct=direct,
                             rei=rei, supplied=evaluate(claims)[target].answer,
                             flat=evaluate(claims, recursive=False)[target].answer))
            print(f"{model} {index}{variant}", file=sys.stderr, flush=True)
    print(json.dumps(dict(model=model, digest=MODELS[model], rows=rows), indent=2))


if __name__ == "__main__":
    main()
