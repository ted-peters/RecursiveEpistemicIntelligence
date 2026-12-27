"""Ask for one missing elapsed-time input, then calculate from the user's reply."""
from dataclasses import replace
import re

from . import answer_check as check
from . import elapsed_followup as elapsed
from .timer_clock import EXPLICIT_CLOCK, MINUTE_WORDS, clock_minutes, duration_minutes

_QUESTIONS = {"start": "What time did it actually start?", "end": "What time did it actually finish?",
              "break": "How many minutes did the break last?"}
_DECLINE = re.compile(r"\b(?:don['’]t know|do not know|no idea|not sure|unknown|unavailable|never recorded|"
                      r"can(?:not|['’]t) (?:recall|remember|tell|find)|didn['’]t (?:record|check|note|time))\b", re.I)
_START = r"start(?:ed| time)?|began|came on|turned on|switched on|opened|departed|set off"
_END = r"finish(?:ed| time)?|end(?:ed| time)?|stopped|went off|turned off|switched off|closed|shut (?:off|down)"
_LABELED = re.compile(rf"\b({_START}|{_END})\b", re.I)
_BREAK = re.compile(r"(?:(?:the |my |our )?(?:it|break|pause|interruption) (?:was |took |lasted )?)?"
                    rf"(?:exactly )?(?P<length>{MINUTE_WORDS}(?:[- ](?:minutes?|mins?|hours?))?|"
                    r"an hour|half an hour|a minute)(?: long)?", re.I)
_DAY = re.compile(r"\s+(?:(?:the )?(?:same|following|next|that) (?:day|morning|afternoon|evening|night)|"
                  r"(?:on )?(?:mon|tues|wednes|thurs|fri|satur|sun)day)$", re.I)


def _clocks(text):
    return elapsed.tagged_account({"user_messages": [text], "request": ""})[1]


def _gap(original, target, clocks):
    """Limit an observation or plan to the part of its clause containing that clock."""
    if not 1 <= len(clocks) <= 2 or any(not EXPLICIT_CLOCK.fullmatch(c.text) for c in clocks.values()):
        return None
    if any(re.search(r"\b(?:probably|maybe|possibly|around|about|roughly|not sure|approximately|might)\b",
                     clock.clause, re.I) for clock in clocks.values()):
        return None
    if target.missing_break:
        if check._explicit_pair(clocks) and not re.search(r"\b(?:breaks|pauses|interruptions)\b", original, re.I):
            return "break", list(clocks.values()), None
        return None
    if check._PART.search(target.question) or check._PLAN.search(target.question):
        return None
    known, limited = [], []
    for clock in clocks.values():
        left = clock.clause[:clock.position]
        right = clock.clause[clock.position + len(clock.text):]
        if len(list(EXPLICIT_CLOCK.finditer(clock.clause))) > 1:
            left = re.split(r"[,;]|\b(?:and|but|then)\b", left, flags=re.I)[-1]
            right = re.split(r"[,;]|\b(?:and|but|then)\b", right, flags=re.I)[0]
            clock = replace(clock, clause=left + clock.text + right, position=len(left))
        words = list(_LABELED.finditer(left))
        if not words and re.fullmatch(r"\s*(?:at\s+)?", left, re.I):
            words = list(_LABELED.finditer(right))
        role = None
        if words:
            role = "start" if re.fullmatch(_START, words[-1][0], re.I) else "end"
        if limit := check._limitation(clock, role or "start", target.question):
            limited.append((clock, limit[0]))
        elif role and not re.search(r"\b(?:never|not|might|could|maybe|possibly|or|\w+n['’]t)\b", left, re.I):
            known.append((role, clock))
        else:
            return None
    if len(known) == 1:
        return ("end" if known[0][0] == "start" else "start", [known[0][1]], limited[0] if limited else None)


def _reply_time(text, original, role):
    note = check._CORRECTION_NOTE.match(text)
    if note and not elapsed.has_clock(note[0]):
        text = text[note.end():]
    text = check._CONFIRM.sub(r"\1 time was ", text)
    clocks = _clocks(text)
    if len(clocks) != 1:
        return None
    clock = clocks["T1"]
    clean = _DAY.sub("", elapsed._normalize(text).rstrip(".!"))
    if not clean.endswith(clock.text):
        return None
    prefix = clean[:-len(clock.text)].strip()
    if re.fullmatch(r"(?:(?:it was|actually|exactly|at)\s*){0,2}", prefix, re.I):
        return clock
    label = _START if role == "start" else _END
    match = re.fullmatch(
        rf"(?:(?:the|my|our) )?(?:(?P<subject>[\w'-]+(?: [\w'-]+)??) )?"
        rf"(?:(?:actual|actually) )?(?:{label})(?: (?:is|was))?(?: actually)?(?: at)?", prefix, re.I)
    if match:
        subject = match["subject"] or ""
        if subject.casefold() in ("", "it", "i", "we", "actual", "actually") or re.search(
                r"\b" + re.escape(subject) + r"\b", original, re.I):
            return clock


def resolve(original: str, updates: list[str]):
    """Only handle an incomplete duration. Complete accounts use normal routing."""
    target = check.target_for(original)
    if not target or target.relation or elapsed.has_clock(target.question):
        return None
    gap = _gap(original, target, _clocks(original))
    if not gap:
        return None
    missing, known, limited = gap
    question = _QUESTIONS[missing]
    detail = dict(kind="elapsed_time", status="ask", question=question, value=None, missing=missing)
    if missing != "break":
        detail["known_time"] = known[0].text
    if not updates:
        return question, detail
    update = updates[-1].strip()
    if any("?" in u for u in updates):
        return None
    if len(updates) > 1:
        prior = resolve(original, updates[:-1])
        if not prior or prior[1]["status"] == "resolved":
            return None
        if (missing == "end" and prior[1]["question"] == "Which day was each time on?"
                and re.fullmatch(r"(?:the )?(?:next|following) day[.!]?", update, re.I)):
            update = updates[-2].rstrip(".!") + " the next day"
    if _DECLINE.search(update):
        detail["status"] = "unavailable"
        return "The exact duration is still unknown without that information.", detail

    detail["status"] = "ambiguous"
    pause = 0
    if missing == "break":
        match = _BREAK.fullmatch(update.rstrip(".!"))
        if not match:
            return question, detail
        length = re.sub(r"\bmins?\b", "minutes", match["length"].casefold())
        if re.fullmatch(MINUTE_WORDS, length):
            length += " minutes"
        pause = duration_minutes(length)
        if pause is None:
            return question, detail
        start, end = known
    else:
        reply = _reply_time(update, original, missing)
        if not reply:
            return question, detail
        start, end = (reply, known[0]) if missing == "start" else (known[0], reply)
    number, status, info = elapsed.interval_answer(
        {"status": "known", "start": "T1", "end": "T2"}, {"T1": start, "T2": end},
        {"user_messages": [original], "request": ""})
    if status != "calculated":
        detail["question"] = "Which day was each time on?"
        return "I can't establish the interval yet. " + detail["question"], detail
    if limited and limited[1] == "in_progress" and not info["day_offset"]:
        if not start.minute <= limited[0].minute <= end.minute:
            return "Those times exclude the observation. " + question, detail
    net = int(number) - pause
    if net < 0:
        return "The break would exceed the entire interval. " + question, detail
    detail.update(info, status="resolved", value=net)
    if missing == "break":
        detail["break_minutes"] = pause
        return f"{number} − {pause} = {net} {'minute' if net == 1 else 'minutes'} of active time.", detail
    return check._answer(net, info, target), detail


def departure(facts, question, updates):
    """Two departures twelve hours apart share a dial reading, not an arrival."""
    if not re.fullmatch(r"(?:what time|when) (?:will|do) (?:i|we) (?:arrive|get there)[^?]*\?", question, re.I):
        return None
    if (not re.search(r"\b(?:leaves?|departs?|runs?)\b", facts, re.I)
            or re.search(r"\b(?:late|earlier|delay\w*|cancel\w*|approximate\w*|around|about|not|only)\b", facts, re.I)):
        return None
    choices = [clock_minutes(m[0].casefold()) for m in EXPLICIT_CLOCK.finditer(elapsed._normalize(facts))]
    lengths = re.findall(rf"\b(?:takes|lasts) ({MINUTE_WORDS} (?:minutes?|hours?))\b", facts, re.I)
    if (len(choices) != 2 or None in choices or abs(choices[0] - choices[1]) != 720 or len(lengths) != 1):
        return None
    length = duration_minutes(lengths[0].casefold())
    if not length or length >= 720:
        return None
    am, pm = sorted(choices)
    later = "evening" if pm >= 17 * 60 else "afternoon"
    prompt = f"Are you booked on the morning or the {later} departure?"
    details = dict(kind="departure", status="ask", value=None, question=prompt, duration_minutes=length)
    booked = re.search(r"\b(?:booked|taking|on|chose|picked) (?:on )?(?:the )?(morning|evening|afternoon)\b",
                       facts + " " + question, re.I)
    if booked and updates:
        return None
    if not booked and not updates:
        return prompt, details
    reply = booked[1] if booked else updates[-1].casefold()
    if _DECLINE.search(reply) or re.search(r"\b(?:no way|unsure|can't tell|cannot tell)\b", reply, re.I):
        details["status"] = "unavailable"
        return "The arrival time is still unknown without the departure's time of day.", details
    answer = re.fullmatch(r"(?:(?:i booked|i chose|i'm on|it is|it's) )?(?:the )?(morning|evening|afternoon|"
                          r"a\.?m|p\.?m)(?: (?:one|departure|trip))?[.!]?", reply.strip(), re.I)
    if not answer:
        details["status"] = "ambiguous"
        return prompt, details
    start = am if answer[1].casefold().replace(".", "") in ("am", "morning") else pm
    end = start + length
    time = f"{end // 60 % 12 or 12}:{end % 60:02d} {'AM' if end % 1440 < 720 else 'PM'}"
    if end >= 1440:
        time += " the next day"
    details.update(status="resolved", value=time, start_minute=start)
    return "You arrive at " + time + ".", details
