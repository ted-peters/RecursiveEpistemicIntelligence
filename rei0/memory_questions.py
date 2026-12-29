"""Bounded paraphrases for reading memory. No writes or model prompts here.

Only a complete question shape can name a field. Similar-looking strings and
values do not establish aliases. A role can be followed once to an exact name.
"""
from __future__ import annotations

from dataclasses import dataclass
import re


_POLITE = re.compile(r"^(?:please )?(?:(?:can|could|would|will) you (?:please )?)?"
                     r"(?:(?:tell|remind) me(?: of| about)?|do you (?:still )?remember)[:,]? ")
_EVENT = r"meeting|appointment|workshop|training|launch|release|event|delivery"
_SUBJECT = rf"(?:the|my|our) (?:{_EVENT})"
_SLOT = r"when|where|what (?:time|day|date|room)|which (?:day|date|room)"
_SLOTS = rf"({_SLOT})(?: and ({_SLOT}))?"
_TAIL = r"(?: (?:on|at|in|scheduled for|being held|taking place))?"
_SCHEDULE = re.compile(rf"{_SLOTS} is ({_SUBJECT}|it){_TAIL}")
_INDIRECT = re.compile(rf"{_SLOTS} ({_SUBJECT}|it) is{_TAIL}")
_REPORTED = re.compile(rf"{_SLOTS} did i (?:say|tell you) ({_SUBJECT}|it) (?:is|was){_TAIL}")
_FUTURE = re.compile(rf"{_SLOTS} will ({_SUBJECT}|it) (?:be(?: held)?|take place|be in)")
_DETAILS = re.compile(rf"(?:what(?:'s| is| are)|remind me of) the (time|day|date|room|location|place)"
                      rf" and (time|day|date|room|location|place) (?:of|for) ({_SUBJECT})")
_ROOM = re.compile(rf"(?:what|which) room (?:have we got|do we have) for ({_SUBJECT})")
_MEET = re.compile(rf"{_SLOTS} (?:are we meeting|do we meet|will we meet|are we supposed to meet)(?: in| at| on)?")
_EVENT_KEY = re.compile(rf"((?:the|your|our) (?:{_EVENT})) "
                        r"(?:date|day|time|room|location|venue|address|name|lead|owner|manager|title|deadline)")
_GROUPS = {"when": ("date", "day", "time"), "where": ("location", "room", "venue", "address")}
_GROUPS["place"] = _GROUPS["where"]
_ROLE = r"(?:the|my|our) (?:(?:project|team|office|meeting|event) )?(?:lead|manager|owner)"
_ACTIVITY = re.compile(r"who (leads|manages|owns|is leading|is managing) "
                       r"((?:the|our|my) (?:team|project|office|event|meeting))")
_TITLES = {"leads": "lead", "is leading": "lead", "manages": "manager", "is managing": "manager", "owns": "owner"}
_PROPERTY = r"(?:office|room|location|city|birthday|(?:favorite|preferred) [a-z-]{1,24})"
_NAME = re.compile(r"[a-z][a-z'-]{0,23}(?: [a-z][a-z'-]{0,23}){0,2}")
# Prefer a single noun before the auxiliary in "what color do I like best".
_PREFERENCE = r"[a-z][a-z-]{0,23}(?: [a-z][a-z-]{0,23})??"


def wording(text):
    """Normalize only the read path. Preserve the original statement for replay."""
    text = re.sub(r"(?:,? please|,? again|,? one more time)$", "", text)
    text = re.sub(r"\bfavourite\b", "favorite", text)
    text = re.sub(r"\bcolour\b", "color", text)
    if intro := _POLITE.match(text):
        body = text[intro.end():]
        if re.match(r"(?:what|when|where|which|who|how)\b", body):
            text = body
        else:
            text = "remind me of " + body
    if match := re.fullmatch(r"what did i (?:tell you|say) (.+) (?:was|is)", text):
        return "what is " + match[1]
    if match := re.fullmatch(r"(what|who|where) ((?:the|my|our) .+) is", text):
        return match[1] + " is " + match[2]
    return re.sub(r"^(where|when|who)'s ", r"\1 is ", text)


def field(text):
    """Return a label in the user's words. Possession is significant."""
    if match := re.fullmatch(rf"(?:what|which) ({_PREFERENCE}) (?:is my favorite|(?:do )?i like (?:the )?(?:best|most))", text):
        return "my favorite " + match[1]
    if match := re.fullmatch(rf"(?:what|which) ({_PREFERENCE}) (?:do )?i prefer", text):
        return "my preferred " + match[1]
    if match := re.fullmatch(rf"(?:what|which) is my (favorite|preferred) ({_PREFERENCE})", text):
        return f"my {match[1]} {match[2]}"
    if text == "what name did i give you":
        return "my name"
    if match := re.fullmatch(rf"(?:who is|what(?:'s| is) the name of) ({_ROLE})", text):
        return match[1]
    if match := _ACTIVITY.fullmatch(text):
        return match[2] + " " + _TITLES[match[1]]
    if match := _ROOM.fullmatch(text):
        return match[1] + " room"
    if match := re.fullmatch(r"what(?:'s| is) ((?:the|my|our) (?:project|team|event)) called", text):
        return match[1] + " name"
    if match := re.fullmatch(r"when is ((?:the|my|our) (?:project|delivery|release|launch)) due", text):
        return match[1] + " deadline"
    if match := re.fullmatch(r"what(?:'s| is) the (name|title|budget|goal|deadline|date|time|location|room) "
                             r"(?:of|for) ((?:the|my|our) [a-z-]+)", text):
        return match[2] + " " + match[1]


def relation(text):
    """Only supported role/property requests may traverse a name."""
    if match := re.fullmatch(rf"(who .+?) and (?:where|what) is their ({_PROPERTY})", text):
        if role := field(match[1]):
            return role, match[2]
    if match := re.fullmatch(rf"(?:what(?:'s| is)|where is|remind me of) ({_ROLE})'s ({_PROPERTY})", text):
        return match[1], match[2]
    if match := re.fullmatch(rf"(?:what(?:'s| is)|where is) the ({_PROPERTY}) of ({_ROLE})", text):
        return match[2], match[1]
    if match := re.fullmatch(rf"(?:what|which) (office|room) is ({_ROLE}) in", text):
        return match[2], match[1]


def named_field(value, attribute):
    name = value.casefold()
    if _NAME.fullmatch(name) and name.split()[0] not in ("my", "our", "the", "your", "his", "her", "their"):
        return f"{name}'s {attribute}"


def linked_statement(key, facts):
    """Recognize a named detail only for a currently identified role holder."""
    if not (match := re.fullmatch(rf".+'s ({_PROPERTY})", key)):
        return False
    return any(isinstance(role, str) and re.fullmatch(_ROLE, re.sub("^your ", "my ", role))
               and fact.value and named_field(fact.value, match[1]) == key
               for role, fact in facts.items())


def event_of(key):
    if isinstance(key, str) and (match := _EVENT_KEY.fullmatch(key)):
        return match[1]


@dataclass(frozen=True)
class Schedule:
    subject: str
    groups: tuple[tuple[str, ...], ...]


def schedule(text, previous):
    """A follow-up needs an immediately preceding user-selected event."""
    if match := (_SCHEDULE.fullmatch(text) or _INDIRECT.fullmatch(text) or _REPORTED.fullmatch(text)
                 or _FUTURE.fullmatch(text) or _DETAILS.fullmatch(text)):
        first, second, subject = match.groups()
        subject = previous if subject == "it" else re.sub("^my ", "your ", subject)
    elif match := _MEET.fullmatch(text):
        first, second = match.groups()
        subject = "meeting"
    elif previous and (match := re.fullmatch(rf"(?:and )?{_SLOTS}", text)):
        first, second = match.groups()
        subject = previous
    elif previous and (match := re.fullmatch(r"(?:and |what about )(?:the )?(room|time|day|date|location|venue)", text)):
        first, second, subject = match[1], None, previous
    else:
        return None
    if subject:
        groups = tuple(_GROUPS.get(slot, (slot.split()[-1],)) for slot in (first, second) if slot)
        return Schedule(subject, groups)
