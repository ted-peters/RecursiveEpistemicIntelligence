"""Compare one supported event time with a same-day cutoff."""
import argparse
import json
import re

from adaptive_rei_benchmark import predict

CLOCK = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
PROMPT = """Recover the actual time of the specified event on the day described.
Return the true local time as HH:MM (24-hour clock). Correct a fast or slow clock.
Use the time of the event itself, not the plan, another event, or a later filing.
If no reliable actual time to the minute can be established, or equally credible
records disagree, return unknown. Cite the numbered sentence giving the event
time or anchoring its calculation. Use 0 for unknown."""
SCHEMA = {"type": "object", "properties": {"line": {"type": "integer"},
          "time": {"type": "string"}}, "required": ["line", "time"], "additionalProperties": False}


def read_event_time(url, model, event, cutoff, passage):
    boundary = "12:00" if cutoff.strip().lower() == "noon" else cutoff.strip()
    if not CLOCK.fullmatch(boundary) or not event.strip() or not passage.strip():
        raise ValueError("Supply an event, passage and cutoff in HH:MM or noon")
    lines = re.split(r"(?<=[.!?])\s+|\n+", passage.strip())
    numbered = "\n".join(f"{i}. {line}" for i, line in enumerate(lines, 1))
    finding, tokens = predict(url, model, PROMPT, f"Event: {event}\n{numbered}",
                              output_format=SCHEMA)
    moment = finding.get("time")
    line = finding.get("line")
    result = dict(finding=finding, tokens=tokens)
    if moment == "unknown" and type(line) is int and line == 0:
        return dict(**result, answers=["uncertain", "uncertain"])
    if not isinstance(moment, str) or not CLOCK.fullmatch(moment) or type(line) is not int or not 1 <= line <= len(lines):
        return dict(**result, answers=[None, None], error="Invalid event time or citation")
    answers = ["yes", "no"] if moment < boundary else ["no", "yes"]
    return dict(**result, answers=answers, citation=lines[line-1])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("event", "cutoff", "passage"):
        parser.add_argument("--" + field, required=True)
    parser.add_argument("--model", default="qwen3:4b-instruct")
    parser.add_argument("--url", default="http://127.0.0.1:11434")
    print(json.dumps(read_event_time(**vars(parser.parse_args())), indent=2))
