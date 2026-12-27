"""Shared wall-clock and schedule operations for local timer questions."""

from dataclasses import dataclass
import re

from .quantities import parse_count

_NUMERIC_TIME = r"(?:[01]?[0-9]|2[0-3]):[0-5][0-9](?: ?[ap]m)?"
DEVICE = r"(?:(?!(?:and|or|the|a|an)\b)[a-z]+ ){0,2}(?:lamp|light|fan|plug)"
_AMOUNT = r"(?:[0-9]{1,5}|[a-z]+(?:[- ][a-z]+)?)"
_LENGTH = re.compile(rf"({_AMOUNT})[- ](minute|hour)s?")
SPAN = rf"(?:{_AMOUNT}[- ](?:minute|hour)s?|half an hour|an hour|a minute)"
_HOUR = r"(?:[1-9]|1[01]|one|two|three|four|five|six|seven|eight|nine|ten|eleven)"
SPOKEN_HOUR = rf"{_HOUR} (?:in the|this|that) (?:morning|afternoon|evening)"
_TWELVE_HOUR = rf"(?:0[1-9]|{_HOUR}|12|twelve)"
_MERIDIEM_HOUR = re.compile(rf"({_TWELVE_HOUR}) ?([ap]m)")
_WHOLE_HOUR = rf"(?:noon|midnight|{SPOKEN_HOUR}|{_TWELVE_HOUR} ?[ap]m|(?:[01]?[0-9]|2[0-3]):00(?: ?[ap]m)?)"
# Unlike the schedule grammar, scanning prose cannot consume arbitrary words
# before "past" or "to". Match the entire offset, never just its anchor.
MINUTE_WORDS = (r"(?:[0-9]{1,5}|zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
                 r"thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|"
                 r"(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)(?:[- ](?:one|two|three|four|five|six|seven|eight|nine))?)")
_CLOCK_OFFSET = rf"(?:{MINUTE_WORDS}(?: minutes?)?|a minute|(?:a )?quarter|half)"
EXPLICIT_CLOCK = re.compile(
    rf"(?<![\w:])(?:{_CLOCK_OFFSET} (?:past|to|after|before) (?:{_NUMERIC_TIME}|{_WHOLE_HOUR})|"
    rf"{_NUMERIC_TIME}|{_WHOLE_HOUR})(?![\w:])", re.I)
_OFFSET = rf"(?:{_AMOUNT}(?: minutes?)?|(?:a )?quarter|half)"
TO_TIME = rf"{_OFFSET} to {_WHOLE_HOUR}"
TIME = rf"(?:{_NUMERIC_TIME}|{TO_TIME})"
OPENING_TIME = rf"(?:{TIME}|noon|midnight|{SPOKEN_HOUR})"
PAST_TIME = rf"{_OFFSET} past"
INHERITED_TIME = rf"(?:{PAST_TIME}|{_OFFSET} to {_TWELVE_HOUR})"


def _literal_minutes(text):
    if text in ("noon", "midnight"):
        return 720 if text == "noon" else 0
    if match := _MERIDIEM_HOUR.fullmatch(text):
        return 60 * (parse_count(match[1]) % 12 + (12 if match[2] == "pm" else 0))
    if re.fullmatch(SPOKEN_HOUR, text):
        words = text.split()
        return 60 * (parse_count(words[0]) + (0 if words[-1] == "morning" else 12))
    if not re.fullmatch(_NUMERIC_TIME, text):
        return None
    hour, tail = text.replace(" ", "").split(":")
    hour = int(hour)
    if tail.endswith(("am", "pm")):
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if tail.endswith("pm") else 0)
        tail = tail[:-2]
    return hour * 60 + int(tail)


def _minute_offset(amount):
    if amount == "a minute":
        return 1
    if amount in ("quarter", "a quarter", "half"):
        return 30 if amount == "half" else 15
    amount = re.sub(r" minutes?$", "", amount)
    minute = duration_minutes(amount + " minutes")
    return minute if minute is not None and 0 <= minute < 60 else None


def minute_past_hour(text):
    return _minute_offset(text.removesuffix(" past"))


def anchored_minutes(text, anchor):
    """Resolve an offset in the opening hour when the wording permits it."""
    if text.endswith(" past"):
        minute = minute_past_hour(text)
    else:
        amount, _, target = text.partition(" to ")
        if parse_count(target) != (anchor // 60) % 12 + 1:
            return None
        offset = _minute_offset(amount)
        minute = 60 - offset if offset else None
    if minute is None or minute < anchor % 60:
        return None
    return anchor - anchor % 60 + minute


def clock_minutes(text):
    """Return the minute of the day for an explicit local clock expression."""
    parts = re.split(r" (to|past|before|after) ", text, maxsplit=1)
    if len(parts) == 1:
        return _literal_minutes(text)
    amount, relation, target = parts
    offset = _minute_offset(amount)
    anchor = _literal_minutes(target)
    if offset is None or anchor is None or (relation in ("to", "past") and anchor % 60):
        return None
    return (anchor + (offset if relation in ("past", "after") else -offset)) % (24 * 60)


opening_minutes = clock_minutes


def duration_minutes(text):
    special = {"half an hour": 30, "an hour": 60, "a minute": 1}
    if text in special:
        return special[text]
    length = _LENGTH.fullmatch(text)
    if not length:
        return None
    amount = parse_count(length[1])
    if amount is None:
        parts = re.split(r"[- ]", length[1])
        if len(parts) != 2:
            return None
        tens, ones = map(parse_count, parts)
        if tens is None or tens < 20 or tens % 10 or ones is None or not 1 <= ones <= 9:
            return None
        amount = tens + ones
    return amount * (60 if length[2] == "hour" else 1)


@dataclass(frozen=True)
class Schedule:
    device: str
    anchor: int
    day: str | None
    initial: str | None
    events: tuple[tuple[int, str], ...]

    def state_at(self, minute):
        if minute < self.anchor:
            return None
        state = self.initial
        for when, new_state in self.events:
            if when > minute:
                break
            state = new_state
        return state
