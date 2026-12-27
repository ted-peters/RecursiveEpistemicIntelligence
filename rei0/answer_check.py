"""Review elapsed-time claims against the user's account, before sending a draft."""

from dataclasses import dataclass
from hashlib import sha256
import operator
import re

from . import elapsed_followup as elapsed
from .compact_followup import read_fields
from .timer_clock import MINUTE_WORDS, SPAN, duration_minutes

_QUESTION = re.compile(r"(?:[.!]\s+|\n+)(?P<ask>[^.?!\n]+)\?\s*$")
_DURATION = re.compile(
    r"^(?:(?:exactly|for) )?(?:(?:can (?:we|i|you) (?:tell|determine|know)|do (?:we|i|you) know) (?:exactly )?)?"
    r"(?:how (?:long|many (?:elapsed )?minutes|much time)\b|"
    r"what (?:is|was) (?:the |its |my )?(?:actual |exact |total )*(?:duration|elapsed time|run time)\b)", re.I)
_COMPARE = {
    "longer than": operator.gt, "more than": operator.gt, "over": operator.gt,
    "at least": operator.ge, "no less than": operator.ge,
    "shorter than": operator.lt, "less than": operator.lt, "under": operator.lt,
    "at most": operator.le, "no more than": operator.le, "exactly": operator.eq,
}
_LIMIT = re.compile(rf"\b({'|'.join(_COMPARE)}) ({SPAN})$", re.I)
_SKIP = re.compile(
    r"\b(?:translate|rewrite|quote|copy|hypothetical|suppose|if|would|should|will|"
    r"set a timer|minus|subtract|deduct|time zones?|daylight saving|"
    r"working minutes|business hours|in seconds|in hours|round(?:ed)?|between dates)\b", re.I)
_PART = re.compile(
    r"\b(?:since|after|remaining|between|from when|how much longer|"
    r"spend (?:watching|observing|monitoring|listening)|"
    r"(?:did|could) (?:i|we|they|he|she) (?:watch|observe|monitor|listen)|"
    r"(?:my|our|the) observation (?:last|period))\b", re.I)
_PROGRESS = re.compile(r"\b(?:already|still) (?:[a-z]+ing|in progress|underway|on)\b", re.I)
_ESTIMATE = re.compile(r"\b(?:around|approximately|roughly|about|by|before|after|earlier than|later than)\s*$", re.I)
_PLAN = re.compile(r"\b(?:scheduled|expected|planned|listed|advertised|supposed|due)\b", re.I)
_ACTUAL = re.compile(r"\b(?:actually|in fact|instead|really)\b", re.I)
_EXCLUDE = re.compile(
    r"\b(?:excluding|without (?:counting|including)|not (?:counting|including)|minus|"
    r"(?:if (?:i|we|you) )?(?:leave out|ignore|subtract|deduct|don['’]t count)) "
    r"(?:(?:the|my|his|her|their|our|that|a|one) )?(?:break|pause|interruption)s?\b", re.I)
_BREAK = re.compile(r"\b(?:breaks?|pauses?|interruptions?|paused)\b", re.I)
_MEASURE = re.compile(
    r"\b(?:seconds?|minutes?|hours?|quarter|half|fraction|percent|none|zero|no break|"
    r"no pauses?|never|without|didn['’]t take|did not take)\b|[%/]", re.I)
_LATER_EVENT = re.compile(
    r"\b(?:after|once|when) (?:[\w'-]+ ){1,5}(?:ended|finished|stopped|was over)\b"
    r"(?!\s+(?:by|at|before|after|around)\b)[, ]+\w+ \w+", re.I)
_ADJUSTMENT = re.compile(
    rf"\b(?:{MINUTE_WORDS}[- ](?:minutes?|hours?)|an hour|half an hour|a minute)\b"
    r"(?! (?:later|earlier|before|after|past|to)\b)|\b(?:breaks?|pauses?|interruptions?|"
    r"excluding|interrupted|intermittently|paused|partway|halfway)\b", re.I)
_TRAVEL_START = re.compile(r"\b(?:left|departed|set off)\b", re.I)
_TRAVEL_END = re.compile(r"\b(?:arrived|reached|landed|docked|returned)\b", re.I)
_START = re.compile(r"\b(?:start(?:ed)?|began|begin|switched on|turned on|opened|arrived|entered)\b", re.I)
_END = re.compile(r"\b(?:end(?:ed)?|finish(?:ed)?|stopped|switched off|turned off|closed|left|exited)\b", re.I)
_UNKNOWN = re.compile(
    r"\b(?:unknown|unclear|undetermined|insufficient|impossible|ambiguous|not (?:known|enough|given|recorded|specified)|"
    r"(?:cannot|can't|can’t|couldn't|can not|don't|don’t|do not) (?:be |uniquely |reliably |precisely |accurately |"
    r"exactly )*(?:know|tell|say|determine\w*|establish\w*|calculate\w*|infer\w*|deduce\w*))\b", re.I)
_VALUE = re.compile(
    r"(?<![\d.:])(?:(?P<h>[0-9]{1,4})\s*(?:hours?|hrs?|h)(?:\s*(?:and )?)?)?"
    r"(?P<m>[0-9]{1,5})\s*(?:minutes?|mins?|m)\b|(?P<whole>[0-9]{1,4})\s*(?:hours?|hrs?)\b", re.I)
_VERDICT = re.compile(r"(?:^|\n|answer\s*:\s*|so,\s*|therefore,\s*)(yes|no)\b", re.I)


@dataclass(frozen=True)
class Target:
    question: str
    relation: str = ""
    limit: int | None = None
    missing_break: bool = False

    def verdict(self, minutes):
        return _COMPARE[self.relation](minutes, self.limit) if self.relation else None


def target_for(text):
    """Accept a single elapsed-time question. Preserve other tasks and formats."""
    if text.count("?") != 1 or not elapsed.has_clock(text):
        return None
    match = _QUESTION.search(text)
    if not match:
        return None
    question = match["ask"].strip()
    account = text[:match.start()]
    if _SKIP.search(account) or _SKIP.search(_EXCLUDE.sub("", question)):
        return None
    if re.search(r"\b(?:and (?:what|when|how|why|where|did|was)|explain|why|earliest|latest|"
                 r"at a minimum|at a maximum|at best|at worst|difference between|longer than the)\b", question, re.I):
        return None
    # An additional duration can change the requested total even if the
    # two clocks form a clear range. Don't silently include travel or breaks.
    if _EXCLUDE.search(question):
        if (_DURATION.match(question) and _BREAK.search(account) and not _MEASURE.search(account)
                and len(list(elapsed.EXPLICIT_CLOCK.finditer(elapsed._normalize(account)))) == 2):
            return Target(question, missing_break=True)
        return None
    if _ADJUSTMENT.search(account) or re.search(r"\bexcluding\b", text, re.I):
        return None
    if _DURATION.match(question):
        if re.search(r"\b(?:longer|shorter|more|less) (?:did|was|than)|\bhow long (?:until|before|ago)", question, re.I):
            return None
        return Target(question)
    if not re.match(r"^(?:did|was|were|has|is)\b", question, re.I):
        return None
    limit = _LIMIT.search(question)
    if not limit or re.search(r"\b(?:not|never|before|after|early|late|within|ahead|behind)\b",
                              question[:limit.start()], re.I):
        return None
    minutes = duration_minutes(limit[2].lower())
    if minutes is not None:
        return Target(question, limit[1].lower(), minutes)


def _duration(text):
    clean = text.replace("*", "").strip()
    if re.fullmatch(r"[0-9]{1,5}", clean):
        return int(clean)
    matches = list(_VALUE.finditer(clean))
    if matches:
        m = matches[-1]
        return 60 * int(m["h"] or m["whole"] or 0) + int(m["m"] or 0)


def _verdict(text):
    votes = _VERDICT.findall(text.replace("*", "").strip())
    return votes[-1].lower() == "yes" if votes else None


def _explicit_pair(clocks):
    """Skip a second model call for a literal range or two labeled endpoints."""
    if len(clocks) != 2:
        return False
    a, b = clocks.values()
    if a.text not in a.clause or b.text not in b.clause:
        return False
    if a.clause == b.clause:
        between = a.clause[a.position + len(a.text):b.position]
        if re.fullmatch(r"\s*(?:to|until|through|–|-)\s*", between, re.I):
            return True
        latter = between
    else:
        latter = b.clause[:b.position]
    if _LATER_EVENT.search(latter):
        return False
    first = a.clause[:a.position]
    return bool((_START.search(first) and _END.search(latter)) or
                (_TRAVEL_START.search(first) and _TRAVEL_END.search(latter)))


def _limitation(clock, role, question):
    clause = clock.clause
    before = clause[:clock.position]
    if role == "end" and _LATER_EVENT.search(before) and not _PART.search(question):
        return "later_event", f"The event at {clock.text} came after the finish. The finish time is missing."
    if _ESTIMATE.search(before):
        return "bounded_time", f"The account gives only a bound or estimate for the {role} time."
    if not _PART.search(question) and re.search(
            r"\b(?:was|were|appeared|seemed) (?:already |still )?(?:lit|dark|on|off|open|closed|empty|full)\b",
            clause, re.I) and not re.search(r"\b(?:from|until|turned|switched|became|went|started|ended|opened)\b", clause, re.I):
        return "state_observation", f"The observation at {clock.text} establishes a state, but the {role} time is missing."
    if len(list(elapsed.EXPLICIT_CLOCK.finditer(clause))) != 1:
        return None
    if _PROGRESS.search(clause) and not _PART.search(question):
        return "in_progress", f"The activity was in progress at {clock.text}. That observation does not establish its {role} time."
    if _PLAN.search(clause) and not _ACTUAL.search(before) and not _PLAN.search(question):
        return "plan_only", f"The listed {role} time does not establish the actual {role} time."
    return None


def _evidence(provider, text, target):
    task = {"kind": "elapsed_minutes", "user_messages": [text], "request": "Give me the elapsed time in minutes only."}
    prompt, clocks = elapsed.tagged_account(task)
    if not clocks:
        return None
    if target.missing_break:
        return None, {"method": "explicit_gap", "reason": "break_length"}, "The length of the break is missing."
    if (len(clocks) == 2 and re.search(r"\binside\b", target.question, re.I)
            and re.search(r"\b(?:before (?:entering|going in|getting in)|then went inside)\b", text, re.I)
            and re.search(r"\b(?:outside|outdoor|ticket|queue|line)\b", clocks["T1"].clause, re.I)
            and not _START.search(clocks["T1"].clause)):
        return None, {"method": "explicit_gap", "reason": "entry_time"}, "The first time precedes entry. The entry time is missing."
    # A clock near an unresolved offset is not necessarily an endpoint.
    # Do not use a second model opinion to replace an answer in that case.
    offsets = [m for m in elapsed._LINK.finditer(text)
               if m["event"] or m["relation"].lower() in ("later", "earlier")]
    if offsets and not any(elapsed._LINK.search(c.text) for c in clocks.values()):
        return None
    if _explicit_pair(clocks):
        selection = {"status": "known", "start": "T1", "end": "T2"}
        method = "explicit_pair"
    else:
        if not hasattr(provider, "complete_structured"):
            return None
        selection = read_fields(provider, elapsed.SYSTEM, prompt, elapsed.selection_schema(clocks))
        method = "source_selection"
    if not isinstance(selection, dict):
        return None
    # A malformed selection is a failed check, not proof of absence.
    for key in ("start", "end"):
        value = selection.get(key)
        if not isinstance(value, str) or (value != "missing" and value not in clocks):
            return None
    if selection.get("status") not in ("known", "unclear"):
        return None
    for role in ("start", "end"):
        reading = clocks.get(selection[role])
        if reading and (limit := _limitation(reading, role, target.question)):
            return None, {"method": method, "reason": limit[0]}, limit[1]
    if selection["status"] == "unclear":
        missing = [r for r in ("start", "end") if selection[r] == "missing"]
        reason = (f"The exact {missing[0]} time is missing." if len(missing) == 1 else
                  "The account does not establish a unique pair of start and finish times.")
        return None, {"method": method, "reason": "missing_or_ambiguous"}, reason
    value, status, details = elapsed.interval_answer(selection, clocks, task)
    if status != "calculated":
        return None
    return int(value), {"method": method, **details}, ""


def _answer(minutes, details, target):
    verdict = target.verdict(minutes)
    lead = "" if verdict is None else ("Yes. " if verdict else "No. ")
    start = details["start_minute"]
    end = details["end_minute"]
    suffix = " the next day" if details["day_offset"] else ""
    units = "minute" if minutes == 1 else "minutes"
    return (f"{lead}From {start // 60:02}:{start % 60:02} to {end // 60:02}:{end % 60:02}{suffix} "
            f"is {minutes} {units}.")


def check_draft(provider, text, draft, target):
    """Compare the draft with a fresh reading which never receives that draft."""
    finding = {"scope": "elapsed_time", "draft_sha256": sha256(draft.strip().encode()).hexdigest(),
               "action": "unchecked"}
    checked = _evidence(provider, text, target)
    if checked is None:
        return draft, finding
    minutes, details, reason = checked
    finding.update(details, checked_minutes=minutes)
    claimed = _duration(draft)
    verdict = _verdict(draft)
    conclusion = re.split(r"\b(?:final )?answer\s*:\s*", draft, flags=re.I)[-1]
    uncertain = bool(_UNKNOWN.search(conclusion))
    finding.update(draft_minutes=None if target.relation or uncertain else claimed, draft_verdict=verdict)
    if minutes is None:
        if uncertain or (claimed is None and verdict is None):
            finding["action"] = "retained"
            return draft, finding
        if target.relation:
            # A known bound may still settle a threshold.
            return draft, finding
        finding["action"] = "withdrew"
        return f"The exact duration is unknown. {reason}", finding
    if target.relation:
        expected = target.verdict(minutes)
        finding.update(relation=target.relation, limit_minutes=target.limit, checked_verdict=expected)
        if verdict is None:
            return draft, finding
        agrees = verdict == expected
    else:
        if claimed is None or uncertain:
            return draft, finding
        agrees = claimed == minutes
    if not agrees and details["method"] == "source_selection" and not target.relation:
        # A second selection is not proof that the first was wrong. Preserve a
        # duration another pair of stated clocks could support.
        _, clocks = elapsed.tagged_account({"user_messages": [text], "request": ""})
        if any(a != b and (b.minute - a.minute) % 1440 == claimed
               for a in clocks.values() for b in clocks.values()):
            finding.update(action="unchecked", reason="competing_intervals")
            return draft, finding
    finding["action"] = "retained" if agrees else "corrected"
    return (draft if agrees else _answer(minutes, details, target)), finding


# A new statement can replace one endpoint of the immediately preceding
# interval. Never use clocks from the old assistant reply as inputs.
_UPDATE = re.compile(
    r"(?:(?:actually|correction|update|sorry|it turns out|i was wrong|i just checked)[,:.!]?\s+)?"
    r"(?:(?:the|our|my|its) |(?P<subject>it|i|we|(?:the|our|my) [\w'-]+(?: [\w'-]+)??) )?"
    r"(?:(?:actually|really|corrected|actual|correct) )?"
    r"(?P<role>start(?:ed| time)?|began|finish(?:ed| time)?|end(?:ed| time)?|stopped|departed|arrived|"
    r"left(?: the [a-z'-]+)?|departure(?: time)?|arrival(?: time)?)"
    r"\s+(?:(?:is|was|should be) )?(?:actually |really )?(?:at )?(?P<value>.+)", re.I)
_RETRACT = re.compile(
    r"(?:(?:just|only|actually) )?(?:(?:an?|my|our) (?:best )?(?:estimate|guess|approximation)|estimated|unknown|"
    r"unrecorded|not (?:known|recorded|confirmed|exact)|wrong|incorrect|unreliable)", re.I)


_CORRECTION_NOTE = re.compile(
    r"^(?:i|we) (?:misread|misheard|mistyped|checked|rechecked|got|read|looked up|wrote down) [^.!?]+[.!]\s+", re.I)
_REPLACED = re.compile(r"\b(?:guess|estimate|estimated|estimating|unconfirmed|inaccurate|wrong|incorrect|"
                       r"not (?:exact|accurate|recorded|confirmed)|already (?:over|finished|ended))\b", re.I)
_CONFIRM = re.compile(r"^(?:it|the (?:record|calendar|log|schedule)) (?:gives|shows|lists|confirms) "
                      r"(?:the )?(start|end|finish)(?: time)? (?:as |at )?", re.I)


def _updated_field(update, original, clocks):
    """Bind a correction to a labeled endpoint or a unique withdrawn reading."""
    if "?" in update or re.search(r"\b(?:if|maybe|perhaps|either|or|would|might|could)\b", update, re.I):
        return None
    times = list(elapsed.EXPLICIT_CLOCK.finditer(elapsed._normalize(update)))
    if len(times) > 1:
        return None
    if not times:
        withdrawn = re.fullmatch(
            r"(?:i|we) (?:only |just )?(?:guessed|estimated|take back|withdraw|retract) the (start|end|finish) time"
            r"(?:[.!] (?:i|we) (?:don['’]t|do not) know (?:when|what time) [^.!?]+)?[.!]?", update, re.I)
        if withdrawn:
            return ("start" if withdrawn[1].lower() == "start" else "end"), None
    if times and _REPLACED.search(update):
        prefix = elapsed._normalize(update)[:times[0].start()].strip()
        identifies_clock = re.fullmatch(
            r"(?:(?:actually|correction|sorry)[,:]?\s*)?(?:(?:the |my )?(?:start|end|finish) time (?:of|was))?",
            prefix, re.I)
        identifies_error = re.fullmatch(
            r"(?:i got the (start|end|finish) time wrong[.!] at|"
            r"the (end|finish) time was (?:inaccurate|incorrect|wrong)[.!] it was already (?:finished|over) at)",
            prefix, re.I)
        minute = elapsed.clock_minutes(times[0][0].casefold())
        roles = [role for role, clock in zip(("start", "end"), clocks.values()) if clock.minute == minute]
        if len(roles) == 1 and (identifies_clock or identifies_error):
            label = re.search(r"\b(start|end|finish) time\b", prefix, re.I)
            if label and (label[1].lower() == "start") != (roles[0] == "start"):
                return None
            return roles[0], None
    note = _CORRECTION_NOTE.match(update)
    if note and not elapsed.has_clock(note[0]):
        update = update[note.end():]
    update = _CONFIRM.sub(r"\1 time was ", update)
    change = _UPDATE.fullmatch(update.rstrip(".!"))
    if not change:
        return None
    subject = (change["subject"] or "").casefold()
    if subject and subject != "it" and not re.search(r"\b" + re.escape(subject) + r"\b", original, re.I):
        return None
    verb = change["role"].lower()
    if verb.startswith(("left", "arriv", "depart")):
        # Arrival starts a visit, but ends a journey. Use the original action.
        action = "arrived" if verb.startswith("arriv") else "departed" if verb.startswith("depart") else verb
        matches = [role for role, c in zip(("start", "end"), clocks.values())
                   if re.search(r"\b" + re.escape(action) + r"\b", c.clause[:c.position].split(" and ")[-1], re.I)]
        if len(matches) != 1:
            return None
        role = matches[0]
    else:
        role = "start" if verb.startswith(("start", "began")) else "end"
    value = change["value"]
    return role, None if _RETRACT.fullmatch(value) else value


def update_reply(messages):
    """Recalculate or withdraw a previous interval after an unsolicited fact update."""
    if [m["role"] for m in messages] != ["user", "assistant", "user"]:
        return None
    original, prior, update = (m["content"] for m in messages)
    if not (target := target_for(original)) or target.missing_break:
        return None
    task = {"user_messages": [original], "request": ""}
    _, clocks = elapsed.tagged_account(task)
    if not _explicit_pair(clocks) or any(
            _limitation(c, r, target.question) for c, r in zip(clocks.values(), ("start", "end"))):
        return None
    # Only handle literal pairs, never reuse a time derived from a corrected anchor.
    if any(elapsed.EXPLICIT_CLOCK.fullmatch(c.text) is None for c in clocks.values()):
        return None
    field = _updated_field(update, original, clocks)
    if field is None:
        return None
    role, value = field
    key = "T1" if role == "start" else "T2"
    audit = {"scope": "elapsed_time", "method": "user_update", "endpoint": role,
             "superseded": clocks[key].text, "prior_minutes": _duration(prior)}
    if value is None:
        audit.update(action="withdrew", checked_minutes=None)
        return (f"The exact duration is now unknown. We need a confirmed {role} time.", audit)
    value = elapsed._normalize(value).rstrip(".")
    if not elapsed.EXPLICIT_CLOCK.fullmatch(value):
        return None
    minute = elapsed.clock_minutes(value.casefold())
    if minute is None:
        return None
    old = clocks[key]
    clause = old.clause[:old.position] + value + old.clause[old.position + len(old.text):]
    for tag, reading in clocks.items():
        if tag != key and reading.clause == old.clause:
            pos = reading.position + (len(value) - len(old.text) if reading.position > old.position else 0)
            clocks[tag] = elapsed.Reading(reading.text, reading.minute, reading.weekday, clause, pos)
    clocks[key] = elapsed.Reading(value, minute, old.weekday, clause, old.position)
    number, status, details = elapsed.interval_answer(
        {"start": "T1", "end": "T2", "status": "known"}, clocks, task)
    if status != "calculated":
        audit.update(action="withdrew", checked_minutes=None)
        return ("I can't establish the duration with the revised times. Which day was each time on?", audit)
    minutes = int(number)
    unchanged = (_verdict(prior) == target.verdict(minutes) if target.relation
                 else audit["prior_minutes"] == minutes)
    audit.update(details, action="retained" if unchanged else "revised", checked_minutes=minutes)
    return _answer(minutes, details, target), audit
