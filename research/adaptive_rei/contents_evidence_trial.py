"""Score states and their supporting sentences against frozen passage labels."""
import json
from unittest.mock import patch
from urllib.request import urlopen

from blind_revision_trial import MODELS, ROOT, URL
from shared_contents import predict, read_contents


def load(name):
    return json.loads((ROOT / (name + ".json")).read_text())


def main():
    model = "qwen3:4b-instruct"
    with urlopen(URL + "/api/tags", timeout=30) as response:
        if not any(m["name"] == model and m["digest"] == MODELS[model] for m in json.load(response)["models"]):
            raise RuntimeError("Model digest mismatch")
    old = load("results/shared_contents_trial")["rows"]
    cases = [(c, t, p) for _, c, t, p, _ in load("contents_pairs")]
    cases.extend((c, t, p) for c, t, p, _ in load("shared_contents_cases"))
    evidence_lines = [1, 2, 2, 0, 1, 1, 0, 1, 1, 0, 0, 1, 2, 0, 0]
    rows = []
    for (c, t, p), row, line in zip(cases, old, evidence_lines, strict=True):
        assert row["container"] == c
        baseline = row["result"]
        cached = iter([(baseline["extraction"], baseline["tokens"])])
        def replay(*args, **kwargs):
            first = next(cached, None)
            return first if first is not None else predict(*args, **kwargs)
        with patch("shared_contents.predict", side_effect=replay):
            updated = read_contents(URL, model, c, t, p, verify=True)
        rows.append(dict(suite="prior", container=c, expected=row["expected"], line=line,
                         before=baseline, after=updated))
    for suite, controls in (("fresh", "contents_evidence_controls"), ("confirmation", "contents_evidence_confirmation"),
                           ("final", "contents_evidence_final")):
        for c, t, p, state, line in load(controls):
            updated = read_contents(URL, model, c, t, p, verify=True)
            with patch("shared_contents.predict", return_value=(updated["extraction"], 0)):
                baseline = read_contents(URL, model, c, t, p)
            rows.append(dict(suite=suite, container=c, expected=state, line=line,
                             before=dict(state=baseline["state"], extraction=baseline["extraction"]), after=updated))
    print(json.dumps(dict(model=model, digest=MODELS[model], rows=rows), indent=2))


if __name__ == "__main__":
    main()
