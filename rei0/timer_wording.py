"""Read explicit user definitions and timer shift requests in a small phrase grammar."""

from dataclasses import dataclass
import re

from .timer_clock import DEVICE, SPAN, duration_minutes


_VERB = r"(?:push|bump|move|shift|nudge|slide)"
_PARTICLE = r"(?:back|out)"
_PHRASE = rf"{_VERB} it {_PARTICLE}"
_TEACH = re.compile(
    rf"""(?:by |when i (?:say|said) )["']?(?P<phrase>{_PHRASE})["']?,?["']? """
    r"i (?:mean|meant) (?:to )?(?:(?:(?:move|make) )?(?:the |its )?"
    r"(?P<edge>start|stop|end)(?: time| it)? later|delay (?:the |its )?(?P<delay>start|stop|end)(?: time)?"
    r"|turn it (?P<power>on|off) later)[.!]?"
)
_EDGE = r"(?:start|stop|end|on|off)(?: time| timer)?"
_TARGET = rf"(?:it|that|(?:(?:the|my|our|its) )?(?:{DEVICE}(?:'s {_EDGE})?|{_EDGE}|timer))"
_SHIFT = re.compile(
    rf"(?:please )?(?:(?:can|could|would) you )?(?P<verb>{_VERB}) "
    rf"(?:(?P<target>{_TARGET}) (?P<particle>{_PARTICLE})|(?P<front>{_PARTICLE}) (?P<after>{_TARGET}))"
    rf"(?: (?:by )?(?:another )?(?P<span>{SPAN}))?(?:,? please)?[.!?]?"
)
_ARTICLE = r"(?:the|my|our|its) "
_SWITCH = re.compile(rf"(?:when|the time(?: when)?) (?P<subject>it|(?:the|my|our) {DEVICE}) "
                     r"(?P<transition>(?:turns|switches) (?:on|off)|shuts off|goes off|comes on|starts|stops|ends)")
_NAMED_EDGE = re.compile(rf"(?:(?P<device>{DEVICE})(?:'s)? )?(?P<edge>{_EDGE})")
_SELECTION = rf"(?P<selection>(?:{_ARTICLE})?{_NAMED_EDGE.pattern}|{_SWITCH.pattern})"
_DURATION = rf"(?:by )?(?P<span>{SPAN})(?: later)?"
_EDGE_FIRST = re.compile(rf"{_SELECTION}(?: later)?(?:,? {_DURATION})?")
_DURATION_FIRST = re.compile(rf"{_DURATION}(?:,? (?:for )?{_SELECTION})?")


def validate_wording(profile):
    if profile is None:
        return {}
    if not isinstance(profile, dict) or any(
        not isinstance(phrase, str) or not re.fullmatch(_PHRASE, phrase)
        or edge not in ("start", "stop") for phrase, edge in profile.items()
    ):
        raise ValueError("timer_wording must map supported timer phrases to start or stop")
    return dict(profile)


def lesson(text):
    text = text.replace("“", '"').replace("”", '"').replace("‘", "'")
    match = _TEACH.fullmatch(text)
    if match:
        edge = match["edge"] or match["delay"] or match["power"]
        return match["phrase"], "start" if edge in ("start", "on") else "stop"
    return None


def timer_target(text):
    if match := _SWITCH.fullmatch(text):
        subject = re.sub(rf"^{_ARTICLE}", "", match["subject"])
        transition = match["transition"]
        return subject, "start" if transition == "starts" or transition.endswith(" on") else "stop"
    target = re.sub(rf"^{_ARTICLE}", "", text)
    match = _NAMED_EDGE.fullmatch(target)
    if match:
        first = match["edge"].split()[0]
        return match["device"] or "it", "start" if first in ("start", "on") else "stop"
    return target, None


def timer_clarification(text):
    """Read a selection, a duration, or both from the whole pending reply."""
    text = re.sub(r",? please$", "", text)
    text = re.sub(r"^please,? ", "", text)
    match = _EDGE_FIRST.fullmatch(text) or _DURATION_FIRST.fullmatch(text)
    if not match:
        return None
    minutes = duration_minutes(match["span"]) if match["span"] else None
    if match["span"] and minutes is None:
        return None
    name, edge = timer_target(match["selection"]) if match["selection"] else ("it", None)
    return name, edge, minutes


@dataclass(frozen=True)
class Shift:
    phrase: str
    target: str
    edge: str | None
    minutes: int | None


def wording_shift(text):
    match = _SHIFT.fullmatch(text)
    if not match:
        return None
    minutes = duration_minutes(match["span"]) if match["span"] else None
    if match["span"] and minutes is None:
        return None
    target, edge = timer_target(match["target"] or match["after"])
    phrase = f"{match['verb']} it {match['particle'] or match['front']}"
    return Shift(phrase, target, edge, minutes)
