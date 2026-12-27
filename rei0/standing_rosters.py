"""Match standing job descriptions to one past count, keeping scopes explicit.

Only closed staffing statements enter this reader. A time, a second
organization or a qualification on a roster is not an ignorable prefix.
The observation and the question are never rewritten.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from . import linked_knowledge as linked, membership
from .compound_roles import _singular
from .roster_counts import _NAME, _WORD


_KIND = rf"(?:{membership.KIND}|desk)"
_COUNT = r"(?:exactly )?(\d{1,6})"
_OWNER = rf"(?:(?:the|a|an) )?{_NAME}"
_SCOPE = re.compile(
    r"\b(?:today|tonight|yesterday|tomorrow|last|next|now|current\w*|once|later|then|"
    r"still|recent\w*|previous\w*|new|newly|other|another|different|additional|second|"
    r"original\w*|earlier|before|after|since|until|only|just|always|usually|often|"
    r"normally|typically|sometimes|generally|regularly|occasionally|rarely|temporarily|partly|partially|"
    r"old|changed|updated|revised|replaced|replacement\w*|reorgan\w*|restructur\w*|"
    r"transfer\w*|except|prior|during|on|from|of|by|in|for|at|but|not|no|never|"
    r"if|or|and|morning|evening|afternoon|monday|tuesday|wednesday|thursday|friday|"
    r"saturday|sunday|year|week|month|alleged|supposed|separate|partial|draft|proposed)\b")
_UNIT = re.compile(rf"(?:(?:the|its) )?(?P<name>(?!(?:the|a|an|its) ){_NAME}) "
                   r"(?P<kind>team|group|crew|department|desk|division|shift|section|squad|unit|panel|roster|list)")
_VERB = r"(?:employs?|has|have|consists? of|comprises?|numbers?|lists?|keeps?|assigns?|fields?)"
_STAFF = re.compile(rf"(?P<owner>{_OWNER}) (?P<verb>{_VERB}) (?P<body>.+)")
_END = re.compile(r" (?:on (?:staff|(?:its |the )?(?:roster|payroll))|in total|in all|altogether)$")
_SPLIT = re.compile(r",? (?:and|while|whereas) ")
_NOBODY = rf"(?:no one|nobody|no {_WORD})"
_PERSON = rf"(?:{_NOBODY}|(?:each|every) {_WORD})"
_ACTIONS = {"works": "worked", "serves": "served", "belongs": "belonged", "is": "was",
            "appears": "appeared", "holds": "held", "works a shift": "worked a shift"}
_LOCATED = re.compile(rf"^at (?:the|a|an) (?P<place>{_NAME}), (?P<rest>.+)$")
_TIME_OR_CHANGE = re.compile(
    r"\b(?:noon|midnight|sunrise|sunset|dusk|dawn|start|end|close|opening|briefing|"
    r"rehearsal|intermission|meeting|roll call|break|check|handover|change|turnover|"
    r"reorganization|reorganisation|rotation|switch|shift|replacement|merger)\b")
NAMED_TARGET = re.compile(
    rf"(?P<label>{_NAME}) among the (?P<role>(?P<people>{_NAME}) (?:on|in|at) the "
    rf"(?P<name>{_NAME}) (?P<kind>{_KIND}))")


@dataclass(frozen=True)
class Group:
    people: str
    size: int
    name: str = ""
    kind: str = ""


def _separation(line, head):
    """Only conjugate a recognized membership predicate with a complete subject."""
    if re.match(r"(?:at|by|during|for|on|in|before|after) ", line) or "," in line:
        return None
    if m := re.fullmatch(rf"({_PERSON}) (works a shift|{_WORD}) (.+)", line):
        subject, verb, rest = m.groups()
        if verb not in _ACTIONS:
            return None
        if subject.split()[-1] not in {"one", "nobody", "person", "member", _singular(head)}:
            return None
        line = f"{subject} {_ACTIONS[verb]} {rest}"
        if re.fullmatch(rf"{_NOBODY} (?:held|worked in|served in) both (?:roles|jobs|positions|posts)", line):
            return "group"
        if re.fullmatch(rf"(?:each|every) {_WORD} held (?:just |exactly )?one of (?:the|these) (?:jobs|roles)", line):
            return "group"
        if re.fullmatch(rf"{_NOBODY} (?:worked|served|was) (?:at|on) both desks", line):
            return "desk"
        # A specific activity must describe the people being counted.
        if specialized := re.fullmatch(r"(.+ both) ([a-z]+) (teams|crews)", line):
            trade = specialized[2]
            if not (head == trade + "s" or (trade.endswith("ion") and head == trade[:-3] + "ors")):
                return None
            line = f"{specialized[1]} {specialized[3]}"
    elif re.fullmatch(r"the two (?:roles|jobs|positions) are held by different people", line):
        return "group"
    elif m := re.fullmatch(rf"((?:the )?(?:two )?{_WORD}) (share no .+|do not overlap|are disjoint|have no .+)", line):
        predicate = re.sub(r"^share ", "shared ", m[2])
        predicate = {"do not overlap": "did not overlap", "are disjoint": "were disjoint"}.get(predicate, predicate)
        line = m[1] + " " + predicate
    else:
        return None
    claim = membership.read(line)
    if claim and not claim.names and claim.applies(head):
        return claim.kind


def _entry(owner, people, size, kind, *, confirmed_new_name=False):
    """Validate parsed fields without having to find the employer boundary twice."""
    # Only a corroborated initial "New" can be part of a proper name.
    # Check the rest of the name and the entire job title as usual.
    start = len("new ") if confirmed_new_name and owner.startswith("new ") else 0
    if _SCOPE.search(owner, start) or re.search(r"['’]s\b", owner) or not linked._clean_label(owner):
        return None
    if not size or not linked._clean_label(people) or _SCOPE.search(people):
        return None
    if unit := _UNIT.fullmatch(owner):
        if unit["kind"] != kind:
            return None
        return Group(people, size, unit["name"], unit["kind"])
    return Group(people, size)


def _staff(line, head, kind):
    """Read the owner once for a coordinated list, or explicitly on each clause."""
    # A direct role can identify a job even if the other job has a different noun.
    people_pattern = rf"(?:{_NAME} )?{head}" if head else _NAME
    line = _END.sub("", line)
    if m := re.fullmatch(rf"(.+) make up the (?:({_WORD}) )?staff", line):
        if m[2] and _SCOPE.search(m[2]):
            return None
        line = "there are " + m[1]
    groups = []
    owner = None
    for piece in _SPLIT.split(line):
        if piece.startswith("there are "):
            owner, body = "there", piece[10:]
        elif match := _STAFF.fullmatch(piece):
            owner, body = match["owner"], match["body"]
        elif owner and not _UNIT.fullmatch(owner):
            body = piece
        else:
            return None
        if not (count := re.fullmatch(rf"{_COUNT} ({people_pattern})", body)):
            return None
        group = _entry(owner, count[2], int(count[1]), kind)
        if group is None:
            return None
        groups.append((owner, group))
    return groups


def conflicting_context(lines):
    """Check the original owners before the older count grammar drops them."""
    employers = set()
    for line in lines:
        for part in _SPLIT.split(line):
            m = re.match(rf"({_OWNER}) (?:had|hired|employed) (?:exactly )?(?:\d+|two disjoint)\b", part)
            if not m or m[1] in ("it", "the other"):
                continue
            owner = m[1]
            if _SCOPE.search(owner):
                return True
            if not _UNIT.fullmatch(owner):
                employers.add(owner)
    return len(employers) > 1


def resolve(lines, claim, head, label, role, size):
    """Use a shared narrative only when every roster clause agrees on its scope."""
    if not 1 <= len(lines) <= 3 or not any(re.search(rf"\b(?:{_VERB}|are|make up)\b", s) for s in lines):
        return None
    memberships = [(i, kind) for i, line in enumerate(lines) if (kind := _separation(line, head))]
    if len(memberships) > 1:
        return None
    index, kind = memberships[0] if memberships else (-1, None)
    if claim["kind"] not in (None, "group", kind) and kind != "group":
        return None
    unit = claim["kind"] if kind == "group" and claim["kind"] else kind
    entries = []
    for i, line in enumerate(lines):
        if i == index:
            continue
        place = _LOCATED.fullmatch(line)
        if place:
            if (len(lines) != 2 or _SCOPE.search(place["place"]) or _TIME_OR_CHANGE.search(place["place"])
                    or not linked._clean_label(place["place"])):
                return None
            line = place["rest"]
        rows = _staff(line, head, unit)
        if not rows or (place and any(owner != "there" and not group.name for owner, group in rows)):
            return None
        entries.extend(rows)

    if len(entries) != (2 if memberships else 1):
        return None
    owners = {owner for owner, _ in entries}
    groups = [g for _, g in entries]
    if len(groups) == 1 and not claim["role"]:
        return None
    if len(owners) > 1 and not all(g.name for g in groups):
        return None
    if any(g.name for g in groups):
        if not all(g.name for g in groups) or len({g.name for g in groups}) != len(groups):
            return None
        for group in groups:
            if any(group.name + " " + head == other.people != group.people for other in groups):
                return None
    values = [g.size for g in groups]
    if len(set(values)) != len(groups) or label in (role, head):
        return None
    if claim["order"] and (min if claim["order"] == "smaller" else max)(values) != size:
        return None

    named = NAMED_TARGET.fullmatch(f"{label} among the {role}")
    if named:
        if named["kind"] != unit or not all(g.name for g in groups):
            return None
        if named["people"] == head and len({g.people for g in groups}) != 1:
            return None
        matched = [g for g in groups if g.name == named["name"] and named["people"] in (head, g.people)]
        if len(matched) != 1 or matched[0].size != size:
            return None
        return {role if g == matched[0] else f"{g.people} on the {g.name} {unit}": g.size for g in groups}

    totals = {g.people: g.size for g in groups}
    if len(totals) != len(groups) or totals.get(role) != size:
        return None
    if len(totals) == 2:
        a, b = totals
        if a.endswith(" " + b) or b.endswith(" " + a):
            return None
    return totals
