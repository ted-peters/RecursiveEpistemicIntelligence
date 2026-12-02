"""Run direct, citation, two-check and joint readers on minimal reversals and deletions."""
import json
import re
from urllib.request import urlopen

from clock_relevance import review
from independent_notes_trial import DIRECT, SCHEMA, MODEL, MODELS, ROOT, URL, predict, read_event_time


def joint(event, passage, baseline):
    candidates = baseline.get("candidates") or {}
    if set(candidates) != {"repaired", "unrepaired"} or baseline.get("error"):
        return dict(time=(baseline.get("finding") or {}).get("time") if not baseline.get("error") else None,
                    tokens=0, fallback=True)
    lines = re.split(r"(?<=[.!?])\s+", passage)
    record = "\n".join(f"{n}. {s}" for n, s in enumerate(lines, 1))
    states = ("repair_first", "event_first", "undetermined")
    reply, cost = predict(URL, MODEL,
        "Decide the actual order of the requested event and the completed clock repair. Read the relation "
        "in both directions. Choose one order consistent with the record. If both orders fit, choose "
        "undetermined and line 0. Otherwise identify the sentence that makes the opposite order impossible.",
        f"Event: {event}\nRecord:\n{record}", output_format={"type":"object","properties":{
            "order":{"type":"string","enum":list(states)}, "line":{"type":"integer","enum":list(range(len(lines)+1))}},
            "required":["order","line"]})
    order, line = reply.get("order"), reply.get("line")
    valid = order in states and type(line) is int and 0 <= line <= len(lines)
    if not valid:
        answer = None
    elif order == "undetermined" or line == 0:
        answer = "unknown"
    else:
        answer = candidates["repaired" if order == "repair_first" else "unrepaired"]
    return dict(time=answer, response=reply, tokens=cost, citation=lines[line-1] if valid and line else "")


def main():
    with urlopen(URL + "/api/tags", timeout=30) as response:
        assert any(m["name"] == MODEL and m["digest"] == MODELS[MODEL] for m in json.load(response)["models"])
    rows = []
    for row in (ROOT / "joint_clock_groups.tsv").read_text().splitlines():
        group, event, cutoff, early, late, base, first, second = row.split("|")
        for tail, key in ((first, early), (second, late), ("", "unknown")):
            passage = (base + " " + tail).strip()
            reply, cost = predict(URL, MODEL, DIRECT, f"Event: {event}\n{passage}", output_format=SCHEMA)
            baseline = read_event_time(URL, MODEL, event, cutoff, passage, cite_actions=True)
            numbered = review(URL, MODEL, event, passage, baseline, numbered=True)
            combined = joint(event, passage, baseline)
            answers = dict(direct=reply.get("time"), citations=(baseline.get("finding") or {}).get("time"),
                           numbered=numbered["time"], joint=combined["time"])
            if baseline.get("error"):
                answers.update(citations=None, numbered=None, joint=None)
            rows.append(dict(group=group, expected=key, answers=answers, direct_tokens=cost,
                             baseline=baseline, numbered=numbered, joint=combined))
    scores = {}
    for name in rows[0]["answers"]:
        correct = [r for r in rows if r["answers"][name] == r["expected"]]
        scores[name] = dict(known=sum(r["expected"] != "unknown" for r in correct),
                            unknown=sum(r["expected"] == "unknown" for r in correct),
                            complete=sum(all(r["answers"][name] == r["expected"] for r in rows if r["group"] == g)
                                         for g in {r["group"] for r in rows}))
    print(json.dumps(dict(model=MODEL,digest=MODELS[MODEL],scores=scores,rows=rows), indent=2))


if __name__ == "__main__":
    main()
