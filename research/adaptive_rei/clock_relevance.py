"""Test whether either repair order contradicts the given record."""
from adaptive_rei_benchmark import predict


def review(url, model, event, passage, baseline):
    candidates = baseline.get("candidates", {})
    if baseline.get("error") or set(candidates) != {"repaired", "unrepaired"}:
        return dict(time=baseline.get("finding", {}).get("time"), tokens=0, checks=[])
    checks = []
    tokens = 0
    for state, timeline in (("repaired", "repair completed first, event occurred afterwards"),
                            ("unrepaired", "event occurred first, repair completed afterwards")):
        response, cost = predict(url, model,
            "Can the proposed timeline coexist with every fact in this record? Consider what actually happened. "
            "A missing minute is irrelevant if the order is established. A schedule alone cannot establish "
            "actual order. If a fact contradicts the timeline, copy its exact words. Otherwise return an empty "
            "quote. Decide if this timeline is possible.",
            f"Event: {event}\nRecord: {passage}\nProposed timeline: {timeline}",
            output_format={"type": "object", "properties": {"quote": {"type": "string"},
                           "possible": {"type": "boolean"}}, "required": ["quote", "possible"]})
        tokens += cost
        if type(response.get("possible")) is not bool or not isinstance(response.get("quote"), str):
            return dict(time=None, error="invalid review", checks=checks, tokens=tokens)
        quote = response["quote"].strip()
        excluded = response["possible"] is False and bool(quote) and quote in passage
        checks.append(dict(state=state, response=response, excluded=excluded))
    viable = [candidates[c["state"]] for c in checks if not c["excluded"]]
    return dict(time=viable[0] if len(viable) == 1 else "unknown", tokens=tokens, checks=checks)


def main():
    import argparse
    import json
    from urllib.request import urlopen
    from independent_notes_trial import MODEL, MODELS, ROOT, URL, read_event_time

    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("event", "cutoff", "passage"):
        parser.add_argument(name)
    args = parser.parse_args()
    policy = json.loads((ROOT / "results/clock_relevance_policy.json").read_text())
    with urlopen(URL + "/api/tags", timeout=30) as response:
        models = json.load(response)["models"]
    if (policy["model"] != MODEL or policy["digest"] != MODELS[MODEL] or
            not any(m["name"] == MODEL and m["digest"] == policy["digest"] for m in models)):
        raise ValueError("Unexpected model build")
    base = read_event_time(URL, MODEL, args.event, args.cutoff, args.passage, cite_actions=True)
    if policy["reader"] == "review" and not base.get("error"):
        result = review(URL, MODEL, args.event, args.passage, base)
    elif policy["reader"] in ("citations", "review"):
        result = base
    else:
        raise ValueError("Unknown saved reader")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
