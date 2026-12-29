"""Intersect a roster and a set of knowers at one specified observation.

Either set can bound the search. A list of everyone who knew, for example,
can rule out an entire profession even when its size was never stated.
"""
from __future__ import annotations

from dataclasses import asdict
import re

from . import group_knowledge as groups, subgroup_limits as limits
from .compound_roles import _plural
from .local_ai_router import source_clauses
from .quantities import parse_count


_NAME = r"[A-Z][a-z]+"
_PEOPLE = rf"{_NAME}(?:, {_NAME})*(?:,? and {_NAME})?"
_LABEL = r"[a-z][a-z-]*(?: [a-z][a-z-]*){0,3}"
_BAD_LABEL = re.compile(
    r"\b(?:and|or|nor|not|neither|other|only|except|unless|without|if|who|that|"
    r"on|at|after|before|by|during|former|off-duty|ex|possible|potential|future|previous|"
    r"later|temporarily|then|yesterday|now|instead|once|too|again)\b", re.I)
_WHEN = rf"(?:at {limits._CLOCK} that (?:morning|afternoon|evening)|{limits._TIME})"
# With an exhaustive list of knowers, an identical event label can anchor
# both sentences without interpreting the event as an absolute clock time.
_EVENT = rf"at the (?:[a-z-]+ ){{0,2}}(?:check|rehearsal|briefing|meeting|ceremony|inspection|drill|session)"
_TOPIC = r"[a-z][a-z'-]*(?: [a-z][a-z'-]*){1,15}"
_ASK = re.compile(
    rf"(?:did (?:anyone|anybody|at least one (?:member|person)) (?:on|in|of|among) the "
    rf"|did any of the |was there (?:anyone|at least one person) among the )"
    rf"(?P<group>{_LABEL}) (?:know|who knew) (?P<time>{_WHEN}|{_EVENT}) that (?P<topic>{_TOPIC})\?", re.I)
_DUTY = re.compile(
    rf"did (?:anyone|anybody) on duty as an? (?P<group>{_LABEL}) (?P<time>{_WHEN}) "
    rf"know (?:then )?that (?P<topic>{_TOPIC})\?", re.I)
_COUNTED = re.compile(
    rf"the (?P<place>{_LABEL}) had exactly (?P<n>{groups._NUM}) (?P<role>{_LABEL}) "
    rf"on duty (?P<time>{_WHEN})", re.I)
_SOME = re.compile(rf"(?P<count>(?i:{groups._NUM})) of them were (?P<names>{_PEOPLE})")
_ENTIRE = re.compile(rf"({_PEOPLE}) (?:were|made up) the (?:entire|whole|complete) ({_LABEL})")
_ONLY = re.compile(
    rf"(?P<time>(?i:{_WHEN}|{_EVENT})), (?P<names>{_PEOPLE}) (?:were the only (?:ones|people)|was the only person) "
    rf"who knew that (?P<topic>(?i:{_TOPIC}))")
_ROLE = re.compile(rf"({_NAME}) was (not )?an? ({_LABEL})")
_PREFIX = re.compile(rf"(?P<time>{_WHEN}),? ", re.I)
_PAIR = re.compile(rf"[Nn]either ({_NAME}) nor ({_NAME}) knew that ((?i:{_TOPIC}))")
_OBSERVED = re.compile(
    rf"(?P<names>{_PEOPLE}) (?P<verb>knew|had no idea|did not know|didn['’]t know|"
    rf"(?:was|were) (?:un)?aware) (?P<fact>that (?i:{_TOPIC})|of the [a-z]+)")
_OUTSIDER = re.compile(rf", (?:although|though|but) the off-duty (?P<role>{_LABEL}) did$")


def _valid(label):
    return not (_BAD_LABEL.search(label) or limits._RESTRICTED.search(label.lower())
                or groups._SCOPE.search(label))


def _overlap(side, size, names, yes, no, observations):
    """Only explicit exclusions remove a candidate. Unnamed slots remain possible."""
    if not names or len(names) > size or yes & no or not (yes | no) <= names:
        return None
    bounds = groups.Bounds(size, len(yes), size - len(no))
    if yes:
        decision, reason = "YES", "A named person belonged to the group and knew the fact at the requested time."
    elif not bounds.maximum:
        decision, reason = "NO", f"Every person in the complete {side} was explicitly ruled out."
    else:
        decision, reason = "UNKNOWN", f"The {side} leaves a possible witness without a confirmed answer."
    return decision, dict(reason=reason, bounded_set=side, bounds=asdict(bounds), candidates=sorted(names),
                          unnamed=size - len(names), witnesses=sorted(yes), excluded=sorted(no),
                          unresolved=sorted(names - yes - no), observations=observations)


def _knowers(lines, opening, role, when, topic):
    names = groups._names(opening["names"])
    if not names or opening["topic"].lower() != topic or opening["time"].lower() != when:
        return None
    yes, no, observations = set(), set(), []
    roles = {}
    pair = names
    for line in lines:
        mentioned = set()
        for phrase in re.split(r",? and (?=[A-Z][a-z]+ was )", line):
            if not (match := _ROLE.fullmatch(phrase)) or not _valid(match[3]):
                return None
            subject, negation, label = match.groups()
            if subject == "Neither":
                if negation or len(names) != 2 or pair != names:
                    return None
                people = names
                negation = True
            elif subject in names:
                people = {subject}
            else:
                return None
            for name in people:
                if roles.setdefault((name, label), not negation) != (not negation):
                    return None
            mentioned.update(people)
            observations.append(dict(people=sorted(people), role=label, member=not negation, time=when))
            if role in (label, _plural(label)):
                (no if negation else yes).update(people)
        pair = mentioned
    if yes or no:
        return _overlap("list of knowers", len(names), names, yes, no, observations)


def _knowledge(line, topic, duty, has_antecedent):
    """A different time is an observation, but cannot supply the requested state."""
    if outside := _OUTSIDER.search(line):
        if not duty or not _valid(outside["role"]):
            return None
        line = line[:outside.start()]
    if prefix := _PREFIX.match(line):
        when, line = prefix["time"].lower(), line[prefix.end():]
    elif suffix := re.search(rf" ({_WHEN})$", line, re.I):
        when, line = suffix[1].lower(), line[:suffix.start()]
    else:
        return None
    if pair := _PAIR.fullmatch(line):
        if pair[3].lower() == topic:
            return groups._names(f"{pair[1]} and {pair[2]}"), when, False
        return None
    if not (m := _OBSERVED.fullmatch(line)):
        return None
    if m["fact"].startswith("of the "):
        # Permit a direct event noun referring to the sole earlier fact.
        noun = m["fact"].removeprefix("of the ")
        event = re.fullmatch(rf"the ({_LABEL}) (?:was|were) {noun}ing", topic)
        if not (has_antecedent and m["verb"].endswith("aware") and event and _valid(event[1])):
            return None
    elif m["fact"].lower() != "that " + topic:
        return None
    known = m["verb"] in ("knew", "was aware", "were aware")
    if known and outside:
        return None
    return groups._names(m["names"]), when, known


def _roster(lines, names, size, when, topic, duty):
    yes, no, observations = set(), set(), []
    states = {}
    for line in lines:
        if not (item := _knowledge(line, topic, duty, bool(observations))):
            return None
        people, time, knew = item
        if not people or not people <= names or not time.startswith("at "):
            return None
        for name in people:
            if states.setdefault((name, time), knew) != knew:
                return None
        observations.append(dict(people=sorted(people), time=time, knew=knew))
        if time == when:
            (yes if knew else no).update(people)
    return _overlap("roster", size, names, yes, no, observations)


def solve(facts: str, question: str):
    """Read an explicit roster or exhaustive list, otherwise defer to the caller."""
    duty = _DUTY.fullmatch(question)
    query = duty or _ASK.fullmatch(question)
    if not query:
        return None
    role, when, topic = (part.lower() for part in query.groups())
    if (not _valid(role) or not when.startswith("at ") or groups._UNCERTAIN.search(topic)
            or re.search(r"\b(?:and|or|who|that|because|unless|while|except|but)\b", topic)):
        return None
    sentences = source_clauses(facts)
    if not 2 <= len(sentences) <= 12 or not all(s.endswith(".") for s in sentences):
        return None
    first, *lines = [s[:-1] for s in sentences]
    if duty:
        header = _COUNTED.fullmatch(first)
        subset = _SOME.fullmatch(lines[0])
        if (not header or not subset or len(lines) < 2 or not _valid(header["place"])
                or header["role"].lower() != _plural(role) or header["time"].lower() != when):
            return None
        names = groups._names(subset["names"])
        if parse_count(subset["count"].lower()) != len(names):
            return None
        result = _roster(lines[1:], names, parse_count(header["n"].lower()), when, topic, True)
    elif opening := _ENTIRE.fullmatch(first):
        if opening[2] != role or not re.fullmatch(_WHEN, when):
            return None
        names = groups._names(opening[1])
        result = _roster(lines, names, len(names), when, topic, False)
    elif opening := _ONLY.fullmatch(first):
        result = _knowers(lines, opening, role, when, topic)
    else:
        return None
    if result:
        answer, proof = result
        proof.update(evidence=sentences, group=role, time=when, topic=topic)
        return answer, proof
