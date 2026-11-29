"""Exact-parent diagnostic, with candidate sources presented in both orders."""
import argparse
import json
from urllib.request import urlopen

from blind_revision_trial import ROOT, URL, MODELS
from source_parent import identify, identify_typed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", choices=("source_parent_cases.json", "source_parent_confirmation.json"))
    args = parser.parse_args()
    model = "qwen3:4b-instruct"
    with urlopen(URL + "/api/tags", timeout=30) as response:
        if not any(m["name"] == model and m["digest"] == MODELS[model] for m in json.load(response)["models"]):
            raise ValueError("Model digest mismatch")
    rows = []
    for i, (root, relay, *targets) in enumerate(json.loads((ROOT / args.cases).read_text()), 1):
        for kind, target in zip(("root", "relay", "firsthand", "unknown"), targets, strict=True):
            for order in ((root, relay), (relay, root)):
                key = {"root": str(order.index(root) + 1), "relay": str(order.index(relay) + 1)}.get(kind, kind)
                rows.append(dict(case=i, kind=kind, statements=order, target=target, expected=key,
                                 direct=identify(URL, model, order, target, trace=False),
                                 typed=identify_typed(URL, model, order, target, explicit=False)))
    print(json.dumps(dict(model=model, digest=MODELS[model], rows=rows), indent=2))


if __name__ == "__main__":
    main()
