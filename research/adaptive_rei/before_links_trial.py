"""Identify the earlier and later participants in one explicit before relation."""
import json
from urllib.request import urlopen

from order_context_trial import MODEL, MODELS, ROOT, URL, ORDERS, PROMPT, SCHEMA, predict

ROLES = ("event", "repair", "other")
ROLE_SCHEMA = {"type": "object", "properties": {
    role: {"type": "string", "enum": list(ROLES)} for role in ("earlier", "later")},
    "required": ["earlier", "later"], "additionalProperties": False}
ROLE_PROMPT = ("Read the clause containing 'before'. Identify the action or state on each side in "
               "chronological order. In 'Before X, Y', Y is earlier. In 'X before Y', X is earlier. "
               "Label the named event itself event, the actual clock repair or adjustment repair, "
               "and anything else other. Mentioning an object used at an event is not the event.")


def interpret(reply):
    pair = reply.get("earlier"), reply.get("later")
    if any(role not in ROLES for role in pair):
        return None
    return {("event", "repair"): "event_first", ("repair", "event"): "repair_first"}.get(pair, "unknown")


def main():
    with urlopen(URL + "/api/tags", timeout=30) as response:
        if not any(m["name"] == MODEL and m["digest"] == MODELS[MODEL] for m in json.load(response)["models"]):
            raise ValueError("Expected pinned Qwen model")
    rows = []
    for line in (ROOT / "before_links.tsv").read_text().splitlines():
        group, event, base, *variants = line.split("|")
        for expected, sentence in zip(ORDERS, variants, strict=True):
            text = f"Event: {event}\nText: {base} {sentence}"
            direct, first_cost = predict(URL, MODEL, PROMPT, text, output_format=SCHEMA)
            roles, second_cost = predict(URL, MODEL, ROLE_PROMPT, text, output_format=ROLE_SCHEMA)
            rows.append(dict(group=group, expected=expected, direct=direct, roles=roles, rei=interpret(roles),
                             direct_tokens=first_cost, rei_tokens=second_cost))
    print(json.dumps(dict(model=MODEL, digest=MODELS[MODEL], rows=rows), indent=2))


if __name__ == "__main__":
    main()
