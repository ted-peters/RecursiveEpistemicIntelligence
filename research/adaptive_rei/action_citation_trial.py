"""Score the time, cited evidence coverage, and direction of the inferred order separately."""
import json
from urllib.request import urlopen

from independent_notes_trial import MODEL, MODELS, ROOT, URL, read_event_time


def grade(result, key, condition, alternatives, passage):
    check = result.get("checks") or {}
    citations = check.get("citations", [check.get("quote", "")])
    text = " ".join(c.lower() for c in citations if c and c in passage)
    coverage = any(all(anchor.lower() in text for anchor in group) for group in alternatives)
    order = {"accurate": "repair_first", "offset_active": "event_first", "indeterminate": "either"}[condition]
    exact = not result.get("error") and (result.get("finding") or {}).get("time") == key
    return dict(exact=exact, evidence=coverage, supported_order=coverage and check.get("order") == order,
                supported_time=coverage and check.get("order") == order and exact)


def main():
    with urlopen(URL + "/api/tags", timeout=30) as response:
        if not any(m["name"] == MODEL and m["digest"] == MODELS[MODEL] for m in json.load(response)["models"]):
            raise RuntimeError("Model digest mismatch")
    archive = json.loads((ROOT / "results/action_order_trial.json").read_text())["rows"]
    old = {(r["group"], r["condition"]): r for r in archive if r["suite"].startswith("action_order_")}
    keys = json.loads((ROOT / "action_citation_keys.json").read_text())
    rows = []
    for name in ("action_order_fresh", "action_order_confirmation", "action_citation_controls"):
        for case in (ROOT / (name + ".tsv")).read_text().splitlines():
            group, event, cutoff, key, condition, passage = case.split("|")
            alternatives = [] if condition == "indeterminate" else keys[f"{group}:{condition}"]
            assert all(word in passage for option in alternatives for word in option)
            before = old.get((group, condition))
            before = before["after"] if before else read_event_time(URL, MODEL, event, cutoff, passage, action_order=True)
            after = read_event_time(URL, MODEL, event, cutoff, passage, cite_actions=True)
            rows.append(dict(group=group, condition=condition, expected=key, before=before, after=after,
                             grades={k: grade(r,key,condition,alternatives,passage)
                                     for k,r in (("before",before),("after",after))}))
    print(json.dumps(dict(model=MODEL,digest=MODELS[MODEL],rows=rows),indent=2))


if __name__ == "__main__":
    main()
