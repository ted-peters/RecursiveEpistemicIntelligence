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


def calibrated_minute(url, model, context, lines, readings):
    offsets = [(i, m) for i, line in enumerate(lines, 1) for m in OFFSET.finditer(line)]
    # If the clock changed, leave the temporal ordering to the ordinary evidence reader.
    reset = re.search(r"\b(?:repair(?:ed)?|reset|recalibrat(?:ed|ion)|resynchroni[sz]ed|"
                      r"adjusted|set right|set correctly)\b", " ".join(lines), re.I)
    if len(offsets) != 1 or not readings or reset:
        return None, 0
    index, match = offsets[0]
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
    hour, minute = map(int, raw.split(":"))
    adjusted = hour * 60 + minute + delta
    if not 0 <= adjusted < 1440:
        return None, tokens
    corrected = f"{adjusted // 60:02d}:{adjusted % 60:02d}"
    if len(readings) > 1 and readings != {raw, corrected}:
        return None, tokens
    return dict(reading=raw, correction_minutes=delta, line=index, time=corrected), tokens
