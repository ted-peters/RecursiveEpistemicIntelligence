"""Read a complete schedule statement without borrowing context from other turns."""
from __future__ import annotations

from datetime import date
import re

from .memory_questions import _EVENT
from .timer_clock import clock_minutes


_HEADER = re.compile(
    rf"(?:(the|our|my) ({_EVENT})(?:'s| is(?: now)?(?: scheduled for| taking place| being held)?|"
    r" takes place| will (?:take place|be held)| starts)|we(?:'re meeting| are meeting| meet| will meet)) ",
    re.I | re.ASCII)
_DAYS = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()
_MONTHS = "January February March April May June July August September October November December".split()
_MONTH = {name.casefold(): i for i, name in enumerate(_MONTHS, 1)}
_WORD = r"[a-z0-9](?:[a-z0-9-]{0,22}[a-z0-9])?"
_PROPER = r"(?-i:[A-Z](?:[A-Za-z-]{0,22}[A-Za-z])?)"
_PART = re.compile(
    rf"(?:on )?(?P<day>{'|'.join(_DAYS)})"
    rf"|(?:on )?(?P<date>(?:{'|'.join(_MONTHS)}) [0-9]{{1,2}}|[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}})"
    r"|(?:at )?(?P<time>noon|midnight|[0-9]{1,2}(?::[0-9]{2})?(?: ?[ap]m)?)"
    rf"|in (?:the )?(?:room (?P<room>{_WORD})|(?P<named>{_WORD}) room)"
    rf"|in (?P<location>{_PROPER}(?: {_PROPER})?)",
    re.I | re.ASCII)
_JOIN = re.compile(r",? (?:and )?", re.I)
_UNSPECIFIED = frozenset("""
    maybe possibly probably likely unlikely unknown undecided pending tentative uncertain unconfirmed
    unclear unsure tbd tba somewhere there here town person office virtual online remote zoom
    teams webex room another any either some my your our their the an this that at in on
    and or not no yes if unless about around instead now next today tomorrow yesterday
    never is was were are has had but would could should might supposedly perhaps apparently
    tentatively approximately say says said whether think guess proposed rumored ignore
    canceled cancelled postponed delayed later
    noon midnight evening afternoon morning am pm utc gmt
    """.split()) | set(_MONTH) | {day.casefold() for day in _DAYS}


def _valid_date(value):
    try:
        if " " in value:
            month, day = value.split()
            # Check the calendar without inventing a year for the stored value.
            date(2000, _MONTH[month.casefold()], int(day))
        else:
            date.fromisoformat(value)
    except ValueError:
        return False
    return True


def statement(text):
    """Return (field, value) pairs in source order, or reject the whole clause.

    A bare proper place is a location. Only a room descriptor establishes a
    room. Repeated time, calendar or place slots can signal an alternative,
    multiple events or a range and need clarification before any are used.
    """
    if len(text) > 200:
        return None
    text = " ".join(text.replace("’", "'").split())
    header = _HEADER.match(text)
    if not header:
        return None
    if header[1]:
        owner = header[1].casefold()
        subject = ("your" if owner == "my" else owner) + " " + header[2].casefold()
    else:
        subject = "the meeting"

    result = []
    slots = set()
    start = header.end()
    while len(result) < 3:
        part = _PART.match(text, start)
        if not part:
            return None
        field, value = part.lastgroup, part[part.lastgroup]
        if field in ("day", "date"):
            if field == "date" and not _valid_date(value):
                return None
            slot = "calendar"
        elif field == "time":
            if clock_minutes(value.casefold()) is None:
                return None
            slot = "time"
        else:
            slot = "place"
            if field == "named" and value.casefold() == "a":
                return None  # "in a room" does not name Room A.
            if field == "named":
                field = "room"
            words = re.split(r"[ -]", value.casefold())
            if _UNSPECIFIED.intersection(words) or (field == "location" and "a" in words):
                return None
        if slot in slots:
            return None
        slots.add(slot)
        result.append((f"{subject} {field}", value))
        if part.end() == len(text):
            return tuple(result)
        join = _JOIN.match(text, part.end())
        if not join:
            return None
        start = join.end()
    return None
