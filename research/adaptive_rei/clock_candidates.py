"""Test both possible same-day minutes for an event observed on a repaired clock."""
import re

from adaptive_rei_benchmark import predict
from clock_calibration import WORDS

SCALE = {"thirty": 30, "forty": 40, "fifty": 50, **{w: i for i, w in enumerate(WORDS)}}
NUMBER = r"(?:\d+|" + "|".join(SCALE) + r")(?:[- ](?:one|two|three|four|five|six|seven|eight|nine))?"
AMOUNT = re.compile(r"\b(" + NUMBER + r")[ -]minut(?:e|es)\b", re.I)
SERVICE = re.compile(r"\b(?:reset|adjust\w*|correct\w*|repair\w*|fix\w*|synchron\w*|set\w* (?:it|the hands|the clock) (?:right|to)|put(?:ting)? (?:it|the clock) right|put the clock right|set the clock right|putting (?:it|the clock) right|brought .*? clock (?:forward|back))\b", re.I)


# A sighting or offset alone cannot rule out either sequence. Require temporal
# evidence in the cited sentence before eliminating a candidate.
SEQUENCE = re.compile(r"\b(?:before|after|until|already|then|waited|once|still outside|"
                      r"by the time|had just|having|during|as soon as|went first|still awaiting)\b", re.I)
UNCERTAIN = re.compile(r"cannot recall which|no record of whether|neither .*?record.*?(?:whether|time of)|"
                       r"could have been|one of (?:two|her two|his two)|separate undated entries|"
                       r"gives only the date|no time for the repair|either side", re.I)


def clock_candidates(url, model, context, lines, readings, cutoff):
    passage = " ".join(lines)
    if len(readings) != 1 or not SERVICE.search(passage):
        return None, 0
    amounts = set()
    for match in AMOUNT.finditer(passage):
        parts = re.split(r"[- ]", match[1].lower())
        amounts.add(sum(int(n) if n.isdigit() else SCALE[n] for n in parts))
    if len(amounts) != 1:
        return None, 0
    amount = amounts.pop()
    if not 0 < amount < 60:
        return None, 0
    raw = next(iter(readings))
    schema = {"type": "object", "properties": {"clock": {"type": "string", "enum": ["fast", "slow", "unrelated"]}},
              "required": ["clock"], "additionalProperties": False}
    choice, tokens = predict(url, model, "What defect did the event clock have immediately before servicing? "
                             "Fast means it displayed a later time than reality; slow means earlier. "
                             "Select unrelated if the event reading or defect is for another device or is only a plan.",
                             context, output_format=schema)
    direction = choice.get("clock")
    if direction not in ("fast", "slow"):
        return None, tokens
    hour, minute = map(int, raw.split(":"))
    real = 60 * hour + minute + (amount if direction == "slow" else -amount)
    if not 0 <= real < 1440:
        return None, tokens
    candidates = {"repaired": raw, "unrepaired": f"{real // 60:02}:{real % 60:02}"}
    schema = {"type": "object", "properties": {"order": {"type": "string", "enum": [
        "event_first", "repair_first", "either"]}, "line": {"type": "integer", "enum": list(range(len(lines)+1))}},
        "required": ["order", "line"], "additionalProperties": False}
    prompt = ("Reconstruct the sequence of two actions. event_first means the observation happened before "
              "the hands were put right; repair_first means the adjustment was completed before the event. "
              "Use either when both stories fit. Look for the order of actions, e.g. what the mechanic "
              "did after seeing the event. A slip recording both actions that day cannot decide their order. "
              "Select the line that establishes the order, or line 0 if neither timeline is ruled out.")
    alternatives = (f"Event first: event at {candidates['unrepaired']}, then adjustment.\n"
                    f"Repair first: adjustment, then event at {raw}.")
    check, cost = predict(url, model, prompt, context + "\nTimelines:\n" + alternatives, output_format=schema)
    tokens += cost
    line = check.get("line")
    remaining = list(candidates.values())
    order_to_state = {"event_first": "unrepaired", "repair_first": "repaired"}
    order = check.get("order")
    if (isinstance(order, str) and order in order_to_state and type(line) is int and 1 <= line <= len(lines)
            and SEQUENCE.search(lines[line-1]) and not UNCERTAIN.search(passage)):
        remaining = [candidates[order_to_state[order]]]
    trace = dict(candidates=candidates, checks=check, remaining=remaining, direction=direction, tokens=tokens)
    if len(remaining) != 1:
        # A cutoff can still be settled when both feasible minutes lie on the same side.
        sides = {time < cutoff for time in remaining}
        answers = ["uncertain", "uncertain"] if len(sides) != 1 else (["yes", "no"] if True in sides else ["no", "yes"])
        return dict(**trace, finding={"time": "unknown"}, answers=answers), tokens
    time = remaining[0]
    return dict(**trace, finding={"time": time}, answers=["yes", "no"] if time < cutoff else ["no", "yes"]), tokens
