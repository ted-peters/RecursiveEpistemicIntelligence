"""Compare unannotated and source-annotated verdicts on frozen provenance switches."""
import json
from urllib.request import urlopen

from blind_revision_trial import LABELS, MODELS, ROOT, SINGLE_PASS, URL, predict
from evidence_link_audit import decide
from source_parent import identify_typed


def main():
    model = "qwen3:4b-instruct"
    with urlopen(URL + "/api/tags", timeout=30) as res:
        if not any(m["name"] == model and m["digest"] == MODELS[model] for m in json.load(res)["models"]):
            raise ValueError("Model digest mismatch")
    rows = []
    for i, (q, root, relay, challenge, report, seen, copied, label, parent) in enumerate(
            json.loads((ROOT / "source_switch_cases.json").read_text()), 1):
        sources = [root, relay] if i % 2 else [relay, root]
        for condition, origin in (("witness", seen), ("copy", copied)):
            text = " ".join([q, root, relay, challenge, report, origin])
            attribution = identify_typed(URL, model, sources, origin)
            selected = attribution["parent"]
            if selected in ("1", "2"):
                annotation = "The final reporter relied on this source: " + sources[int(selected)-1]
            elif selected == "firsthand":
                annotation = "The final reporter used firsthand observation."
            else:
                annotation = "The origin of the final report is unresolved."
            direct, tokens = predict(URL, model, SINGLE_PASS, text, output_format=LABELS)
            plain = decide(URL, model, text)
            annotated = decide(URL, model, text + " Source-reader assessment: " + annotation)
            rows.append(dict(pair=i, condition=condition, question=text, candidates=sources,
                             expected=label if condition=="witness" else "uncertain",
                             expected_parent="firsthand" if condition=="witness" else str(sources.index([root,relay][parent-1])+1),
                             attribution=attribution, annotation=annotation, direct=dict(**direct,tokens=tokens),
                             plain=plain, annotated=annotated))
    print(json.dumps(dict(model=model, digest=MODELS[model], rows=rows), indent=2))


if __name__ == "__main__":
    main()
