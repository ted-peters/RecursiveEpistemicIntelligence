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


def clock_candidates(url, model, context, lines, readings, cutoff, *, action_order=False, cite_actions=False):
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
    # A minute lead means the dial is ahead; a lag means it is behind.
    # Use this shortcut only for a positive, unambiguous stated offset.
    directions = {"lead": "fast", "lag": "slow", "fast": "fast", "slow": "slow"}
    explicit = set()
    if action_order:
        for match in AMOUNT.finditer(passage):
            descriptor = re.match(r"\s+(lead|lag|fast|slow)\b", passage[match.end():], re.I)
            if descriptor:
                explicit.add(directions[descriptor[1].lower()])
    if len(explicit) == 1 and re.search(r"minutes? (?:lead|lag)\b", passage, re.I) and not re.search(r"\b(?:possibly|might|hypothetical|not|never)\b[^.!?]{0,30}"
                                            + AMOUNT.pattern, passage, re.I):
        direction = explicit.pop()
        tokens = 0
    else:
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
    if cite_actions:
        schema = {"type": "object", "properties": {
            "evidence": {"type": "array", "items": {"type": "integer", "enum": list(range(1, len(lines)+1))},
                         "maxItems": 3},
            "order": {"type": "string", "enum": ["either", "event_first", "repair_first"]}},
            "required": ["evidence", "order"], "additionalProperties": False}
        prompt = ("Select the smallest set of numbered sentences that together establishes the order of "
                  "the observed event and the completed repair. Follow objects, access, and prerequisites "
                  "across sentences. Cite both ends of the chain when necessary. A clock reading or error "
                  "amount alone cannot establish order. If neither order follows, select no sentences and "
                  "choose either. Otherwise choose which happened first: event_first or repair_first.")
        check, cost = predict(url, model, prompt, context, output_format=schema)
        refs = check.get("evidence")
        supported = (isinstance(refs, list) and 1 <= len(refs) <= 3 and
                     all(type(n) is int and 1 <= n <= len(lines) for n in refs) and len(set(refs)) == len(refs))
        check["citations"] = [lines[n-1] for n in refs] if supported else []
    elif action_order:
        schema = {"type": "object", "properties": {
            "quote": {"type": "string"}, "link": {"type": "string"},
            "order": {"type": "string", "enum": ["repair_first", "either", "event_first"]}},
            "required": ["quote", "link", "order"], "additionalProperties": False}
        prompt = ("Infer the order of the observation and the completed repair from the actions in the story. "
                  "Quote the shortest exact words showing a dependency, such as someone needing an object "
                  "or waiting for a space to clear. Explain in one short sentence which action required "
                  "the other to be finished. Choose repair_first if the repair enabled or preceded the "
                  "observed event; event_first if the event enabled or preceded repair. "
                  "If neither ordering is forced, leave the quote empty and choose either. "
                  "A displayed time and a historical offset alone cannot establish order.")
        check, cost = predict(url, model, prompt, context, output_format=schema, max_tokens=256)
        quote = check.get("quote")
        cited = isinstance(quote, str) and bool(quote.strip()) and quote.strip() in passage
        supported = cited and isinstance(check.get("link"), str) and bool(check["link"].strip()) and check["link"].strip() not in ("repair_first", "event_first", "either")
    else:
        check, cost = predict(url, model, prompt, context + "\nTimelines:\n" + alternatives, output_format=schema)
        line = check.get("line")
        supported = type(line) is int and 1 <= line <= len(lines) and SEQUENCE.search(lines[line-1])
    tokens += cost
    remaining = list(candidates.values())
    order_to_state = {"event_first": "unrepaired", "repair_first": "repaired"}
    order = check.get("order")
    if isinstance(order, str) and order in order_to_state and supported and not UNCERTAIN.search(passage):
        remaining = [candidates[order_to_state[order]]]
    trace = dict(candidates=candidates, checks=check, remaining=remaining, direction=direction, tokens=tokens)
    if len(remaining) != 1:
        # A cutoff can still be settled when both feasible minutes lie on the same side.
        sides = {time < cutoff for time in remaining}
        answers = ["uncertain", "uncertain"] if len(sides) != 1 else (["yes", "no"] if True in sides else ["no", "yes"])
        return dict(**trace, finding={"time": "unknown"}, answers=answers), tokens
    time = remaining[0]
    return dict(**trace, finding={"time": time}, answers=["yes", "no"] if time < cutoff else ["no", "yes"]), tokens
