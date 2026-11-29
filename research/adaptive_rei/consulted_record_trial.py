"""Run the actual CLI reader from a specified checkout on the same source pairs."""
import json
from pathlib import Path
import sys
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(Path(sys.argv[1]).resolve() / "research/adaptive_rei"))
from source_parent import identify_typed
from blind_revision_trial import MODELS, URL

model = "qwen3:4b-instruct"
with urlopen(URL + "/api/tags", timeout=30) as response:
    if not any(m["name"] == model and m["digest"] == MODELS[model] for m in json.load(response)["models"]):
        raise ValueError("Model digest mismatch")
rows = []
for suite in ("source_parent_confirmation", "consulted_record_cases"):
    for case, (root, relay, *targets) in enumerate(json.loads((ROOT / (suite + ".json")).read_text()), 1):
        for kind, target in zip(("root", "relay", "firsthand", "unknown"), targets, strict=True):
            for order in ((root, relay), (relay, root)):
                key = {"root": str(order.index(root)+1), "relay": str(order.index(relay)+1)}.get(kind, kind)
                rows.append(dict(suite=suite, case=case, kind=kind, target=target, statements=order,
                                 expected=key, result=identify_typed(URL, model, order, target)))
print(json.dumps(dict(model=model, digest=MODELS[model], rows=rows), indent=2))
