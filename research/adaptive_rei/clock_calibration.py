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


def note_order(lines, offset_line, raw, event=""):
    """Use the note's account of the clock at the event, separate from its filing date."""
    if re.search(r"\b(?:unrelated|different|other|unused|office|lobby|workshop) (?:clock|dial|logger)\b",
                 " ".join(lines), re.I):
        return None
    subject = event.lower().removeprefix("the ").rpartition(" ")[0]
    completion = re.compile(
        r"(?:the (?:service diary|maintenance note|job card) says )?the technician had "
        r"(?P<progress>finished|not begun|begun but not finished) "
        r"(?:setting the " + re.escape(subject) + r" clock right|synchronizing the " + re.escape(subject) +
        r" clock) by the time " + re.escape(event.lower()) + r"[.!]?")
    evidence = []
    for i, sentence in enumerate(lines, 1):
        if i == offset_line or raw in sentence:
            continue
        text = sentence.lower()
        progress = completion.fullmatch(text)
        if subject and progress:
            states = {"finished": "accurate", "not begun": "offset_active", "begun but not finished": "indeterminate"}
            evidence.append((states[progress["progress"]], i))
        elif re.search(r"could have been on either side|(?:cannot|could not) (?:date|place) the (?:repair|work) relative|"
                     r"(?:unclear|unknown) which came first", text):
            evidence.append(("indeterminate", i))
        elif re.search(r"\b(?:not|never|possibly|perhaps|might|if)\b", text):
            continue
        elif not re.search(r"\b(?:when|at the|as the|watching|halt|trip|startup)\b", text):
            continue
        elif re.search(r"already (?:back on reference time|synchroni[sz]ed|corrected)|"
                       r"(?:after|following) yesterday's successful work", text):
            evidence.append(("accurate", i))
        elif re.search(r"still (?:awaiting|waiting for) the (?:reset|repair)|just before (?:she|he|they) "
                       r"synchroni[sz]ed|ahead of yesterday's successful work", text):
            evidence.append(("offset_active", i))
    states = {state for state, _ in evidence}
    return evidence[0] if len(states) == 1 else None


def calibrated_minute(url, model, context, lines, readings, *, repair_order=False, event="", read_note=False):
    offsets = [(i, m) for i, line in enumerate(lines, 1) for m in OFFSET.finditer(line)]
    reset = REPAIR.search(" ".join(lines))
    if len(offsets) != 1 or not readings or (reset and (not repair_order or len(readings) != 1)):
        return None, 0
    index, match = offsets[0]
    trace = {}
    tokens = 0
    if reset:
        raw = next(iter(readings))
        order = repair_condition(lines, event, raw)
        if order is None and read_note:
            order = note_order(lines, index, raw, event)
        if order is None:
            return None, tokens
        condition, order_line = order
        if condition == "indeterminate":
            return dict(time="unknown", line=0, condition=condition, order_line=order_line), tokens
        trace["order_line"] = order_line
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
