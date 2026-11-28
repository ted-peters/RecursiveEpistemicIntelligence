"""Extract a cited observation and its applicability before evaluating the claim."""
import re

from adaptive_rei_benchmark import predict
from adaptive_rei_engine import Evidence, evaluate

INSTRUCTION = """Decide the question from the entire passage, including later corrections.
First identify the best surviving observation or record; count copies as one source.
Explain briefly what it actually shows, and why it does or does not apply to the
precise person, item, event and time asked about. Give its numbered line.
A corrected ID, date or invalidated source can defeat an inference without proving
the opposite event. Look for an independent observation that settles the event anyway.
Check if the opposite conclusion could still fit all reliable facts. Use status
verified when the surviving evidence settles the question, missing when a needed
link or observation is absent, disputed for unresolved conflict. Direction is the
answer implied by the selected observation if applicable. Use unknown for no direction.
Return fields in this order: observation, link, line, status, direction."""


def decide(url, model, text):
    question, separator, passage = text.partition("?")
    if not separator or not passage.strip():
        raise ValueError("Supply a question followed by the evidence passage")
    lines = re.split(r"(?<=[.!?])\s+(?=[A-Z])|\n+", passage.strip())
    numbered = "\n".join(f"{i}. {line}" for i, line in enumerate(lines, 1))
    schema = {"type": "object", "properties": {
        "observation": {"type": "string"}, "link": {"type": "string"},
        "line": {"type": "integer", "enum": list(range(1, len(lines) + 1))},
        "status": {"type": "string", "enum": ["verified", "missing", "disputed"]},
        "direction": {"type": "string", "enum": ["yes", "no", "unknown"]}},
        "required": ["observation", "link", "line", "status", "direction"],
        "additionalProperties": False}
    audit, tokens = predict(url, model, INSTRUCTION, question + "?\n" + numbered,
                            max_tokens=240, output_format=schema)
    status, direction, line = (audit.get(k) for k in ("status", "direction", "line"))
    if (status not in ("verified", "missing", "disputed") or direction not in ("yes", "no", "unknown")
            or type(line) is not int or not 1 <= line <= len(lines)):
        return dict(answer=None, error="Invalid audit", audit=audit, tokens=tokens)
    link = Evidence("yes" if status == "verified" else "gap", 2)
    target = Evidence("gap" if direction == "unknown" else direction, 2, ((1, "yes"),))
    decision = evaluate({1: (link,), 2: (target,)})[2]
    return dict(answer=decision.answer, state=decision.state, audit=audit, citation=lines[line - 1],
                tokens=tokens)
