"""Recognize two possible results in a single question without inventing reports."""
import re
from dataclasses import replace

from . import evidence_context as evidence, occurrence, person_reference

OPENING = "Those are two possible results. "
_REQUEST = re.compile(
    r"^(?:did|was|were|how (?:long|fast|far|high|many points)|what (?:time|score|speed|distance|weight))\b", re.I)
_EXCLUDE = re.compile(
    r"\b(?:according to|based on|about|maybe|guess|should|could|choose|prefer|more|less|between|"
    r"before|after|than|both|each|other|earlier|later|compare|difference|first time|"
    r"say|write|record|report|list|think|predict|estimate|want|need|plan|expect|"
    r"tell|show|notes?|log|sheet|card|claim|heard|announced|confirmed|correction|and|but)\b", re.I)
_ACTOR = re.compile(
    rf"^(?:Did|Was) ({person_reference._PART} {person_reference._PART}) "
    r"(?:run|swim|jump|throw|cover|travel|score|earn|receive|get|lift|finish|take|clock|hit|serve|put the shot|"
    r"complete|awarded|credited with|timed at)\b")


def parse(question):
    """Require a single named performance and adjacent same-unit alternatives."""
    if (not question.endswith("?") or not _REQUEST.match(question) or question.lower().count(" or ") != 1
            or _EXCLUDE.search(question) or evidence._MATH.search(question)
            or re.search(r"(?<!\d)\.|\.(?!\d)|[;!\n]", question)):
        return None
    measures = list(evidence._QUANTITY.finditer(question))
    if len(measures) != 2 or not re.fullmatch(
            r"(?:seconds?|minutes?|hours?|secs?|mins?|points?|strokes?|mph|km/h|miles per hour|words per minute|"
            r"wpm|(?:centi|milli)?met(?:er|re)s?|yards?|feet|ft|cm|m|kg|kilograms?|pounds?|lbs?)", measures[0][2], re.I):
        return None
    a, b = measures
    if (question[a.end():b.start()].casefold() != " or " or a[2].casefold() != b[2].casefold()
            or evidence.number_key(a[1]) == evidence.number_key(b[1])
            or re.search(r"\d", question[:a.start()] + question[b.end():])):
        return None
    rows = list(occurrence.events(question))
    names = person_reference._names(question)
    if len(rows) != 1 or len(names) != 1:
        return None
    event = rows[0]
    if not re.search(rf"\b(?:{occurrence._ACTIVITY})$", event.activity):
        return None
    if not event.owner or event.owner.casefold() in occurrence._PRONOUN:
        actor = _ACTOR.match(question)
        if not actor or actor[1] != names[0]:
            return None
        event = replace(event, owner=actor[1] + "’s")
    if (person_reference._name(event.owner) != names[0] or
            re.search(r"\b(?:for|by|vs|with|from|against) [A-Z]", question.replace(names[0], ""))):
        return None
    return event, (a[0], b[0])
