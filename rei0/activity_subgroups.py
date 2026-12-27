"""Resolve a counted action inside a single, explicitly sized activity.

Keep the location, object and participant role attached to the action. These
descriptions identify a subset within the account, never an entire venue.
"""
from __future__ import annotations

import re

from .event_references import Activity, participant_role
from .group_knowledge import _NUM, _NUMBER
from .quantities import parse_count


_PART = re.compile(rf"exactly ({_NUM}) (?:of them )?([a-z'-]+(?: [a-z'-]+){{0,10}})")
_UNSAFE = re.compile(
    r"\b(?:not|never|nobody|no|only|without|and|or|but|except|another|other|different|"
    r"already|once|formerly|later|first|previously|before|after|during|until|since|yesterday|tomorrow|"
    r"scheduled|planned|wanted|intended|expected|supposed|asked|tried|pretended|failed|"
    r"claimed|assigned|invited|eligible|watched|observed|filmed|recorded|following|"
    r"might|could|would|should|will|may|almost|nearly|about|approximately|at least|at most|"
    r"each|every|some|all|any|more|fewer|most|least|who|that|knew|know|reported|surveyed|sampled)\b")
_PROGRESSIVE = {
    "worked": "working", "sat": "sitting", "stood": "standing", "were seated": "seated",
    "brought": "bringing", "carried": "carrying", "ordered": "ordering", "wore": "wearing",
    "used": "using", "held": "holding", "sang": "singing", "played": "playing", "served": "serving",
    "collected": "collecting", "picked up": "picking up", "packed": "packing", "sorted": "sorting",
    "helped": "helping", "performed": "performing", "read": "reading", "walked": "walking",
    "rode": "riding", "ran": "running", "wrote": "writing", "made": "making", "took": "taking",
    "painted": "painting", "sold": "selling", "bought": "buying", "ate": "eating", "led": "leading",
}
_PLACE = r"(?:at|on|in|by|beside|behind|near|next to) the [a-z-]+(?: [a-z-]+){0,3}"
_POSITION = re.compile(rf"(worked|sat|stood|were seated|were) ({_PLACE})")
_VOICES = {"alto": "altos", "soprano": "sopranos", "tenor": "tenors", "bass": "basses"}


def split(lines):
    """Consume every sentence. An observation can share the second sentence."""
    if len(lines) not in (2, 3) or not lines[0].startswith("exactly "):
        return None
    group, join, part = lines[0].partition(", ")
    if join:
        if len(lines) != 2 or not part.startswith(("with exactly ", "and exactly ")):
            return None
        reduced = part.startswith("with ")
        part = part.split(" ", 1)[1]
        observation = lines[1]
    elif len(lines) == 3:
        part, observation = lines[1:]
        reduced = False
    else:
        part, sep, observation = lines[1].partition(", and ")
        if not sep:
            return None
        reduced = False
    m = _PART.fullmatch(part)
    if not m or _UNSAFE.search(m[2]) or _NUMBER.search(m[2]):
        return None
    action = m[2]
    if reduced:
        for past, progressive in _PROGRESSIVE.items():
            if action.startswith(progressive + " "):
                action = past + action[len(progressive):]
                break
        else:
            return None
    return group, parse_count(m[1]), action, observation


def _locations(place):
    yield place
    if place.startswith(("beside ", "by ", "next to ")):
        for prep in ("beside", "by", "next to"):
            yield prep + " the " + place.partition(" the ")[2]


def _qualifiers(action, event):
    """Paraphrase only the matched predicate, keeping its entire object."""
    yield "who " + action
    for past, progressive in _PROGRESSIVE.items():
        if action.startswith(past + " "):
            yield progressive + action[len(past):]
    if m := _POSITION.fullmatch(action):
        for place in _locations(m[2]):
            yield place
            yield "who " + m[1] + " " + place
            if m[1] in _PROGRESSIVE:
                yield _PROGRESSIVE[m[1]] + " " + place
    if m := re.fullmatch(r"(brought|carried) (?:extra|spare) ([a-z-]+(?: [a-z-]+){0,2})", action):
        for adjective in ("spare", "extra"):
            yield f"who {m[1]} {adjective} {m[2]}"
            yield f"{_PROGRESSIVE[m[1]]} {adjective} {m[2]}"
    if m := re.fullmatch(r"(?:had|played) (speaking|non-speaking|nonspeaking|leading|supporting|minor|main) "
                         r"(?:roles|parts)", action):
        for noun in ("roles", "parts"):
            yield f"with {m[1]} {noun}"
            yield f"who {action.split()[0]} {m[1]} {noun}"
    if re.search(r"\b(?:cleaned up|cleaned|cleanup|clean-up)\b", event):
        if m := re.fullmatch(rf"(?:picked up|collected) (?:litter|trash|rubbish)(?: ({_PLACE}))?", action):
            for place in _locations(m[1] or ""):
                for verb in ("picked up", "collected"):
                    for noun in ("litter", "trash", "rubbish"):
                        yield f"who {verb} {noun} {place}".rstrip()
                        yield f"{_PROGRESSIVE[verb]} {noun} {place}".rstrip()


def identifies(pop, action, size, reference):
    """Require a role derived from this event and the counted subgroup action."""
    if not pop.activity or not 0 < size <= pop.size or _UNSAFE.search(pop.event) or _UNSAFE.search(pop.unit):
        return False
    if m := _NUMBER.match(reference):
        if parse_count(m[0]) != size:
            return False
        reference = reference[m.end():].strip()
    if not action.startswith(tuple(p + " " for p in (*_PROGRESSIVE, "had", "were"))):
        return False
    # The people at the front table are participants in this specific activity.
    # A spectator does not become a player by watching a game.
    event = re.sub(r"\btogether\b ?", "", pop.event).strip()
    activity = Activity.parse(event)
    if not activity:
        return False
    heads = {pop.unit, "people"} | {role + "s" for role in activity.roles}
    if re.fullmatch(r"(?:planted|tended|weeded|grew) (?:flowers|vegetables|herbs|plants|seeds) "
                    r"in (?:the|a) (?:[a-z-]+ )?garden", event):
        heads.add("gardeners")
    if m := re.fullmatch(r"sang (?:the )?(alto|soprano|tenor|bass)(?: part)?", action):
        if reference == _VOICES[m[1]] and (pop.unit == "singers" or
                                           re.search(r"\b(?:choir|chorus|sang|singing)\b", event)):
            return True
    if (role := participant_role(action)) and reference == role and role not in heads:
        return True
    if m := re.fullmatch(r"(?:sat|were seated) in the (front|back|middle|last) row", action):
        if reference in {f"{m[1]}-row {head}" for head in heads}:
            return True
    return any(reference == f"{head} {suffix}" for suffix in _qualifiers(action, event) for head in heads)
