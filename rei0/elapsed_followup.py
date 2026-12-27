"""Select events in a user's account, then check their clocks locally."""

from dataclasses import dataclass
import re

from .timer_clock import EXPLICIT_CLOCK, MINUTE_WORDS, clock_minutes, duration_minutes

_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_DAY = re.compile(r"\b(?:" + "|".join(_WEEKDAYS) + r")\b", re.I)
_NEXT = re.compile(r"\b(?:(?:next|following) (?:day|morning|night|afternoon)|"
                   r"the day after|across midnight|into the next day)\b", re.I)
_SAME = re.compile(r"\b(?:same (?:day|morning|afternoon|evening)|later that day)\b", re.I)
_MERIDIEM = re.compile(r"(?<![a-z])([ap])\.\s?m\b", re.I)
_FALLBACK = re.compile(
    r"\b(?:otherwise|if [^.!?\n]{1,80}?)\s*,?\s*(?:reply(?: with)?|return|write|say|output|use) "
    r"""["“']?((?-i:[A-Z][A-Z_]{1,30})|[?–-])["”']?[.!]?\s*\Z""", re.I)

# A relation can name a second event between the offset and its clock,
# as in "five minutes before the doors opened at 09:10".
_RELATIVE = re.compile(
    rf"\b(?P<amount>{MINUTE_WORDS} minutes?|a minute) (?P<relation>before|after) "
    r"(?:(?:(?!(?:until|before|after|and|or|then|not)\b)[a-z'-]+ ){1,8}at |the )\Z", re.I)
_LINK = re.compile(
    rf"\b(?P<amount>{MINUTE_WORDS} minutes?|a minute) (?P<relation>before|after|later|earlier)\b"
    r"(?: (?P<event>[a-z'-]+(?: [a-z'-]+){1,7}?)(?=[.,;!]| and (?:ended|stopped|finished|began|started)\b|$))?", re.I)
_APPROX = re.compile(r"\b(?:about|around|roughly|at least|over|under|nearly) $", re.I)
_UNRELIABLE = re.compile(r"\b(?:scheduled|planned|expected|might|should|would|if|not|never|or|"
                         r"about|around|roughly|approximately|due|supposed)\b", re.I)
_IN_PROGRESS = re.compile(r"\b(?:already|still) (?:[a-z]+ing|in progress|underway|on)\b", re.I)
_TOTAL = re.compile(r"\b(?:total|full|entire|altogether|from (?:the )?start to (?:the )?finish|in all)\b", re.I)
_PART = re.compile(r"\b(?:since|after|from (?:when|the time)|remaining|longer|between)\b", re.I)

SYSTEM = (
    "Identify which two events bound the elapsed time the user asks about. "
    "Each clock in the account has a tag like [T1]. In basis briefly name the requested start and "
    "finish events and the evidence for their times, stating which time is unknown if any. "
    "Then select their clock tags as start and end. Use missing for each unknown or ambiguous time. "
    "A different event, a plan, or an estimate cannot fill a gap. For a wait until service begins, "
    "a service completion time cannot substitute for its start. "
    "Do not calculate the duration. Set status to known only when both events have unique, exact times. "
    "Otherwise set it to unclear. Return JSON with basis, start, end, status."
)


def _normalize(text):
    # Leave the final period intact for sentence splitting.
    return _MERIDIEM.sub(r"\1m", text)


def has_clock(text):
    return EXPLICIT_CLOCK.search(_normalize(text)) is not None


@dataclass(frozen=True)
class Reading:
    text: str
    minute: int
    weekday: str | None
    clause: str
    position: int


def _weekday(clause, match):
    """Prefer a day attached directly to the clock, then an unambiguous clause day."""
    after = clause[match.end():]
    before = clause[:match.start()]
    following = _DAY.match(after, re.match(r"\s*(?:on\s+)?", after, re.I).end())
    if following:
        return following[0].casefold()
    preceding = list(_DAY.finditer(before))
    if preceding and re.fullmatch(r"[,\s]*(?:at\s+)?", before[preceding[-1].end():], re.I):
        return preceding[-1][0].casefold()
    if _NEXT.search(clause):
        return None
    days = set(_DAY.findall(clause.casefold()))
    return next(iter(days)) if len(days) == 1 else None


def _linked_offsets(clauses, index):
    """Bind a named event to a single timed assertion, or 'later' to one prior clock."""
    clause = clauses[index]
    for shift in _LINK.finditer(clause):
        if _APPROX.search(clause[:shift.start()]):
            continue
        named = shift["relation"].lower() in ("after", "before")
        if named:
            if not shift["event"]:
                continue
            # Only match a repeated actor + action. Avoid linking "after the
            # train left" to a timetable or a different train's departure.
            name = re.sub(r"^(?:the |that |this )?(?:next )?", "", shift["event"].casefold())
            if len(name.split()) < 2:
                continue
            pattern = re.compile(r"\b" + re.escape(name) + r"\b", re.I)
            anchors = [c for n, c in enumerate(clauses)
                       if n != index and pattern.search(c) and not c.rstrip().endswith("?")]
            before = clause[:shift.start()]
            if pattern.search(before):
                anchors.append(before)
        else:
            before = clause[:shift.start()].strip()
            # "X happened five minutes later" can be relative to the
            # preceding sentence even when X is the first subject here.
            if not has_clock(before) and index and not re.search(r"[,;]|\b(?:and|then|or)\b", before, re.I):
                before = clauses[index - 1]
            anchors = [before]
        if len(anchors) != 1 or _UNRELIABLE.search(anchors[0]) or anchors[0].endswith("?"):
            continue
        anchor = anchors[0]
        matches = list(EXPLICIT_CLOCK.finditer(anchor))
        if len(matches) != 1:
            continue
        match = matches[0]
        if named and not pattern.search(re.split(r"[,;]|\band\b", anchor[:match.start()], flags=re.I)[-1]):
            continue
        minute = clock_minutes(match[0].casefold())
        if minute is None:
            continue
        yield shift, minute, _weekday(anchor, match), f"{shift[0]} ({match[0]})"


def _readings(clauses, index):
    clause = clauses[index]
    items = []
    offsets = list(_linked_offsets(clauses, index))
    cursor = 0
    for match in EXPLICIT_CLOCK.finditer(clause):
        minute = clock_minutes(match[0].casefold())
        if minute is None:
            continue
        day = _weekday(clause, match)
        shift = _RELATIVE.search(clause, cursor, match.start())
        if shift and not _APPROX.search(clause[:shift.start()]):
            offsets.append((shift, minute, day, clause[shift.start():match.end()]))
        items.append((match.end(), "", Reading(match[0], minute, day, clause, match.start())))
        cursor = match.end()
    for shift, anchor, day, source in offsets:
        delta = duration_minutes(shift["amount"].casefold())
        if delta is None:
            continue
        minute = anchor + (delta if shift["relation"].lower() in ("after", "later") else -delta)
        # Crossing midnight needs extra evidence about the day of the shifted event.
        if 0 <= minute < 1440:
            prefix = ("At" if not shift.start() else "at") + f" {minute // 60:02}:{minute % 60:02}"
            items.append((shift.start(), prefix, Reading(source, minute, day, clause, shift.start())))
    return sorted(items, key=lambda item: item[0])


def tagged_account(task):
    """Tag asserted times by occurrence. Keep questions visible but out of the evidence."""
    clocks = {}

    def message(text):
        # An abbreviation can precede a day label in the middle of a sentence.
        text = re.sub(r"\b([apAP][mM])\.(?=\s+(?:[a-z]|Monday|Tuesday|Wednesday|Thursday|"
                      r"Friday|Saturday|Sunday))", r"\1", _normalize(text))
        clauses = re.split(r"(?<=[.!?])\s+|\n+", text)
        tagged = []
        for index, clause in enumerate(clauses):
            if clause.rstrip().endswith("?"):
                tagged.append(clause)
                continue
            pieces = []
            cursor = 0
            for pos, prefix, reading in _readings(clauses, index):
                key = f"T{len(clocks) + 1}"
                clocks[key] = reading
                pieces.append(clause[cursor:pos])
                pieces.append(f"{prefix} [{key}], " if prefix else f" [{key}]")
                cursor = pos
            pieces.append(clause[cursor:])
            tagged.append("".join(pieces))
        return " ".join(tagged)

    marked = {"user_messages": [message(m) for m in task["user_messages"]],
              "request": message(task["request"])}
    return marked, clocks


def selection_schema(clocks):
    choice = {"type": "string", "enum": [*clocks, "missing"]}
    props = {"basis": {"type": "string", "maxLength": 200}, "start": choice, "end": choice,
             "status": {"type": "string", "enum": ["known", "unclear"]}}
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def _resolve(value, clocks):
    if not isinstance(value, str):
        return None
    if value in clocks:
        return value
    # Plain JSON providers may still quote a clock. Require a unique intact occurrence.
    def key(s):
        return _normalize(s).casefold().replace(" ", "").rstrip(".")
    matches = [tag for tag, clock in clocks.items() if key(value) == key(clock.text)]
    return matches[0] if len(matches) == 1 else None


def _day_offset(start, end):
    # A day label in a question or an unrelated sentence cannot add a day.
    facts = " ".join((start.clause, end.clause))
    same = _SAME.search(facts)
    # "The next day we ran from X to Y" puts both times on one day.
    # "We ran from X to Y the next day" moves only the finish.
    offset = start.position + len(start.text) if start.clause == end.clause else 0
    rollover = _NEXT.search(end.clause, offset) or (
        end.minute < start.minute and re.search(r"\b(?:overnight|(?:past|after) midnight)\b", facts, re.I))
    if same and rollover:
        return None
    if start.weekday and end.weekday:
        days = (_WEEKDAYS.index(end.weekday) - _WEEKDAYS.index(start.weekday)) % 7
        if days > 1 or (days and same) or (not days and rollover):
            return None
        return days
    if len(set(_DAY.findall(facts.casefold()))) > 1:
        return None
    return int(bool(rollover))


def _observation_only(start, task):
    """An activity already in progress at a check began before that check."""
    if not _IN_PROGRESS.search(start.clause):
        return False
    # Keep a later question about just the observed portion distinct.
    request = task["request"]
    if _PART.search(request):
        return False
    question = re.search(r"[^.?!]*\?\s*$", task["user_messages"][-1])
    scope = request if _TOTAL.search(request) else (question[0] if question else "")
    if not _TOTAL.search(scope) or _PART.search(scope):
        return False
    # Avoid attaching a status to a different time in a multi-event sentence.
    return len(list(EXPLICIT_CLOCK.finditer(start.clause))) == 1


def interval_answer(data, clocks, task):
    """Reject missing, recycled, unsupported or out-of-order endpoints."""
    fallback = _FALLBACK.search(task["request"])
    unknown = fallback[1] if fallback else "Unknown"
    if not isinstance(data, dict) or data.get("status") != "known":
        status = "unclear" if isinstance(data, dict) and data.get("status") == "unclear" else "unconfirmed"
        return unknown, status, {}
    i, j = (_resolve(data.get(field), clocks) for field in ("start", "end"))
    if i is None or j is None or i == j:
        return unknown, "unconfirmed", {}
    start, end = clocks[i], clocks[j]
    if _observation_only(start, task):
        return unknown, "unclear", {"reason": "observed_in_progress"}
    days = _day_offset(start, end)
    if days is None or (days == 0 and end.minute < start.minute):
        return unknown, "unconfirmed", {}
    # In a mixed range like 3:00 to 4:00 pm the first time could also be pm.
    # Do not turn that ambiguity into a thirteen-hour duration.
    elapsed = days * 1440 + end.minute - start.minute
    if elapsed >= 720:
        bare = r"(?:0?[1-9]|1[0-2]):[0-5]\d"
        marked = r"\d ?[ap]m$"
        if any(re.fullmatch(bare, x.text) and re.search(marked, y.text, re.I)
               for x, y in ((start, end), (end, start))):
            return unknown, "unconfirmed", {}
    detail = {"start": start.text, "end": end.text, "day_offset": days,
              "start_minute": start.minute, "end_minute": end.minute}
    return str(elapsed), "calculated", detail
