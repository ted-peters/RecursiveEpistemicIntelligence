"""Measure the effect of clock context on the same two-action order question."""
import json
from urllib.request import urlopen

from independent_notes_trial import MODEL, MODELS, ROOT, URL, predict

ORDERS = ("event_first", "repair_first", "unknown")
SCHEMA = {"type": "object", "properties": {"first": {"type": "string", "enum": list(ORDERS)}},
          "required": ["first"], "additionalProperties": False}
PROMPT = ("Which happened first: the named event or the clock repair? "
          "Use event_first if the event happened first, repair_first if the repair happened first, "
          "or unknown if the text does not establish which happened first.")


def main():
    with urlopen(URL + "/api/tags", timeout=30) as response:
        if not any(m["name"] == MODEL and m["digest"] == MODELS[MODEL] for m in json.load(response)["models"]):
            raise ValueError("Expected pinned Qwen model")
    rows = []
    for row in (ROOT / "joint_clock_groups.tsv").read_text().splitlines():
        group, event, _, _, _, base, before, after = row.split("|")
        for expected, sentence in zip(ORDERS, (before, after, ""), strict=True):
            readings = {}
            for mode, text in (("sentence", sentence), ("passage", (base + " " + sentence).strip())):
                reply, tokens = predict(URL, MODEL, PROMPT, f"Event: {event}\nText: {text}", output_format=SCHEMA)
                readings[mode] = dict(reply=reply, tokens=tokens, correct=reply.get("first") == expected)
            rows.append(dict(group=group, expected=expected, **readings))
    print(json.dumps(dict(model=MODEL, digest=MODELS[MODEL], rows=rows), indent=2))


if __name__ == "__main__":
    main()
