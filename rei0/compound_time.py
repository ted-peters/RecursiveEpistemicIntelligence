"""Keep both parts of a dated observation or a named event boundary.

Only compare complete points. An absent qualifier, a range or an unrecognized
modifier cannot justify either an exact match or a switch to another point.
"""
from __future__ import annotations

from datetime import date
import re

from . import subgroup_limits as limits


_PERIOD = r"(?:morning|afternoon|evening|night)"
_HOLIDAY = (r"(?:new year['’]s (?:eve|day)|christmas(?: eve| day)?|halloween|thanksgiving(?: day)?|"
            r"easter(?: sunday)?|(?:labor|labour|memorial|independence|veterans|boxing|"
            r"presidents['’]?|valentine['’]s|may|canada|bastille|founders['’]?|festival) day)")
_OCCASION = r"(?:(?:opening|closing|preview|premiere|final|first|last) (?:night|day))"
_MONTHS = "january february march april may june july august september october november december".split()
MONTH = "(?:" + "|".join(_MONTHS) + ")"
_DAY_NUMBER = r"(?:0?[1-9]|[12]\d|3[01])"
_CALENDAR = rf"(?:{MONTH} {_DAY_NUMBER}|{_DAY_NUMBER} {MONTH})"
_YEAR = r"[1-9]\d{3}"
_DATE = rf"(?:{limits._DAY}(?: {_PERIOD})?|{_OCCASION}|(?:{_HOLIDAY}|{_CALENDAR})(?: {_YEAR})?)"
_HOUR = r"(?:[1-9]|1[0-2]|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
_SPOKEN = rf"(?:{_HOUR}(?: o['’]clock|:[0-5]\d)?|(?:half past|(?:a )?quarter (?:past|to)) {_HOUR})"
_CLOCK = (rf"(?:{_SPOKEN}(?: (?:that|in the) (?:morning|afternoon|evening))?|"
          rf"(?:[01]?\d|2[0-3]):[0-5]\d|{_HOUR}(?::[0-5]\d)? ?[ap](?:m|\.m\.))")
_CUE = (r"(?:(?:the )?(?:(?:first|last|final|opening|closing|starting) (?:bell|whistle|buzzer|gong)|"
        r"curtain (?:call|rise)|roll call|shift (?:change|handover)|change of shift|"
        r"(?:opening|closing|feeding|press|quitting|check-in|check-out) time))")
_PAUSE = r"(?:intermission|halftime|half-time|kickoff|the interval|the midpoint)"
_POINT = (rf"(?:{_CLOCK}|{_CUE}|{_PAUSE}|noon|midday|midnight|sunrise|sunset|dawn|dusk|daybreak|"
          r"changeover|lunchtime|breakfast|lunch|dinner|(?:the )?(?:lunch|coffee|tea) break|"
          rf"(?:the )?{limits._EVENT})")
# A bounded title ending in an event noun, never a free-form prefix.
_MODIFIER = (r"(?!(?:at|on|in|by|to|for|from|of|before|after|during|and|or|but|not|only|"
             r"another|different|other|possible|alleged|supposed|rumored|cancelled|canceled) )"
             r"[a-z][a-z'’-]{0,24}")
_EVENT = (rf"(?:{_MODIFIER} ){{0,3}}(?:show|concert|play|festival|performance|match|games?|"
          r"final|semifinal|tournament|rally|parade|fair|summit|conference|convention|"
          r"workshop|course|lecture|exam|drill|auction|tour|exhibition|ceremony|market|"
          r"sale|expo|forum|gala|banquet|reception|recital|opera|debate|hearing|"
          r"marathon|regatta|derby|championship|round|act|set|run|assembly|"
          rf"screening|season|broadcast|program|{limits._EVENT})")
_PHASE = r"(?:start|end|beginning|opening|closing|close|conclusion)"
_OWNER = rf"(?:the|{limits._DAY}['’]s)"
_EDGE = rf"(?:the {_PHASE} of|{_PAUSE} (?:of|in|during)) {_OWNER} {_EVENT}"
PHRASE = rf"at (?:(?:{_POINT}|{_EDGE}) on {_DATE}|{_EDGE})"
FULL = re.compile(PHRASE)
FRONT = re.compile(rf"({PHRASE}), (.+)", re.I)
TIMED = re.compile(rf"({PHRASE}) (that .+)")
_BOUNDARY = re.compile(rf"at (the {_PHASE} of|{_PAUSE} (?:of|in|during)) ({_OWNER}) ({_EVENT})")


def _calendar_key(day):
    a, b = day.split()
    month, number = (b, a) if a.isdigit() else (a, b)
    return _MONTHS.index(month) + 1, int(number)


def supported(phrase):
    """Validate calendar ranges, including leap days when a year is supplied."""
    if not FULL.fullmatch(phrase):
        return False
    suffix = phrase.partition(" on ")[2]
    if m := re.fullmatch(rf"({_CALENDAR})(?: ({_YEAR}))?", suffix):
        try:
            date(int(m[2] or 2000), *_calendar_key(m[1]))
        except ValueError:
            return False
    return True


def _day_key(day):
    """Do not infer a date change from spelling differences or common aliases."""
    day = day.replace("’", "'").replace("'", "").replace("labour", "labor")
    return {"christmas day": "christmas", "thanksgiving day": "thanksgiving",
            "easter sunday": "easter", "premiere night": "opening night",
            "first night": "opening night", "last night": "closing night",
            "final night": "closing night", "first day": "opening day",
            "last day": "closing day", "final day": "closing day"}.get(day, day)


def switched(observed, requested):
    """Is there one explicit day, clock or named event change?

    This permits an unrestricted knowledge range, never a transferred count.
    Refuse to infer a change from a shorter description of the same point.
    """
    if observed == requested or not supported(observed) or not supported(requested):
        return False
    a, _, day_a = observed.partition(" on ")
    b, _, day_b = requested.partition(" on ")
    if day_a != day_b:
        if a != b or _day_key(day_a) == _day_key(day_b):
            return False
        if re.fullmatch(limits._DAY, day_a.split(" ")[0]) and re.fullmatch(limits._DAY, day_b.split(" ")[0]):
            return day_a.partition(" ")[2] == day_b.partition(" ")[2]
        for kind, key in ((_HOLIDAY, _day_key), (_CALENDAR, _calendar_key), (_OCCASION, _day_key)):
            x, y = [re.fullmatch(rf"({kind})(?: ({_YEAR}))?", day) for day in (day_a, day_b)]
            if x and y:
                return bool(x[2]) == bool(y[2]) and (key(x[1]), x[2]) != (key(y[1]), y[2])
        return False
    left, right = _BOUNDARY.fullmatch(a), _BOUNDARY.fullmatch(b)
    if left and right:
        if left[2] != right[2]:
            return (left[1] == right[1] and left[3] == right[3] and "the" not in (left[2], right[2])
                    and left[2][:-2] != right[2][:-2])
        if left[3] == right[3]:
            starts = {"the start of", "the beginning of", "the opening of"}
            ends = {"the end of", "the closing of", "the close of", "the conclusion of"}
            return (left[1] in starts and right[1] in ends) or (right[1] in starts and left[1] in ends)
        x, y = left[3].split(), right[3].split()
        return left[1] == right[1] and len(x) == len(y) and x[-1] == y[-1]
    if {a, b} in ({"at opening time", "at closing time"}, {"at sunrise", "at sunset"},
                  {"at dawn", "at dusk"}, {"at noon", "at midnight"}):
        return True
    # Compare clocks with the same explicit notation, not e.g. noon vs 12 PM.
    clocks = [re.fullmatch(r"at (\d{1,2}):(\d{2})(.*)", part) for part in (a, b)]
    if all(clocks) and clocks[0][3] == clocks[1][3]:
        return len({(int(m[1]), int(m[2])) for m in clocks}) == 2
    hours = [re.fullmatch(rf"at ({_HOUR})\b(.*)", part) for part in (a, b)]
    if all(hours) and hours[0][2] == hours[1][2]:
        return hours[0][1].isdigit() == hours[1][1].isdigit() and hours[0][1] != hours[1][1]
    return False
