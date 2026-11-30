"""Apply an explicitly stated same-day offset to a selected raw clock reading."""
import re

from adaptive_rei_benchmark import predict

WORDS = ("zero one two three four five six seven eight nine ten eleven twelve thirteen "
         "fourteen fifteen sixteen seventeen eighteen nineteen twenty").split()
OFFSET = re.compile(r"\b(?:was|were|is|ran|run|runs|clock|dial) (?:exactly )?(\d{1,3}|" + "|".join(WORDS) + r") minutes? (fast|slow)\b", re.I)
PROMPT = """Select the observed, uncorrected clock reading for the requested event from the choices.
Select a reading only if the stated offset applies to that reading on this occasion.
Do not calculate the true time. If the offset describes an unrelated clock, an earlier
calibration superseded by a repair, a hypothetical error, or an unresolved dispute, select none."""


REPAIR = re.compile(r"\b(?:repair(?:ed)?|reset|recalibrat(?:ed|ion)|resynchroni[sz]ed|"
                    r"adjusted|set right|set correctly)\b", re.I)
def repair_condition(lines, event, raw):
    """Recognize explicit event/repair order; otherwise preserve the ordinary reader."""
    event = event.strip().lower()
    if not event:
        return None
    verb = event.split()[-1]
    nominal = {"opened": "opening", "closed": "closure", "started": "start", "stopped": "stop",
               "arrived": "arrival", "departed": "departure"}.get(verb)
    targets = [re.escape(event)]
    if nominal:
        targets.append("the " + nominal)
    target = "(?:" + "|".join(targets) + ")"
    for index in range(len(lines) - 1, -1, -1):
        text = lines[index].lower().strip().rstrip(".")
        if re.fullmatch(r"(?:nobody knows|it is unknown) whether the (?:reset|repair) "
                        r"(?:preceded or followed|came before or after) " + target.replace("the ", "(?:the )?"), text):
            return "indeterminate", index + 1
        forward = re.fullmatch(r"the (?:repair restored accurate time|reset happened|repair took place) "
                               r"(before|after) " + target, text)
        reverse = re.fullmatch(target + r" (?:only |just )?(before|after) the clock was "
                               r"(?:repaired|reset) and (?:verified|checked)", text)
        if forward:
            return ("accurate" if forward[1] == "before" else "offset_active"), index + 1
        if reverse:
            return ("accurate" if reverse[1] == "after" else "offset_active"), index + 1
        # A successful reset followed by a reading on the same clock.
        if raw in text and (re.fullmatch(
                r"after it was (?:repaired|reset) and checked against the standard, it displayed "
                + re.escape(raw) + " when " + target, text) or re.fullmatch(
                r"it was checked after the reset and read " + re.escape(raw) + r" at "
                + re.escape(event.rsplit(" ", 1)[0]), text)):
            return "accurate", index + 1
    return None


def calibrated_minute(url, model, context, lines, readings, *, repair_order=False, event=""):
    offsets = [(i, m) for i, line in enumerate(lines, 1) for m in OFFSET.finditer(line)]
    reset = REPAIR.search(" ".join(lines))
    if len(offsets) != 1 or not readings or (reset and (not repair_order or len(readings) != 1)):
        return None, 0
    index, match = offsets[0]
    trace = {}
    if reset:
        raw = next(iter(readings))
        order = repair_condition(lines, event, raw)
        if order is None:
            return None, 0
        condition, order_line = order
        if condition == "indeterminate":
            return dict(time="unknown", line=0, condition=condition, order_line=order_line), 0
        trace["order_line"] = order_line
        tokens = 0
        trace["condition"] = condition
    else:
        schema = dict(type="object", properties={"reading": {"type": "string", "enum": ["none", *sorted(readings)]}},
                      required=["reading"], additionalProperties=False)
        choice, tokens = predict(url, model, PROMPT, context, output_format=schema)
        raw = choice.get("reading")
        if not isinstance(raw, str) or raw not in readings:
            return None, tokens
    amount = match[1].lower()
    delta = int(amount) if amount.isdigit() else WORDS.index(amount)
    if match[2].lower() == "fast":
        delta = -delta
    if trace.get("condition") == "accurate":
        delta = 0
    hour, minute = map(int, raw.split(":"))
    adjusted = hour * 60 + minute + delta
    if not 0 <= adjusted < 1440:
        return None, tokens
    corrected = f"{adjusted // 60:02d}:{adjusted % 60:02d}"
    if len(readings) > 1 and readings != {raw, corrected}:
        return None, tokens
    return dict(reading=raw, correction_minutes=delta, line=index, time=corrected, **trace), tokens
