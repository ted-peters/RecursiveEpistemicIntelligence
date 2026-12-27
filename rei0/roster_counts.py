"""Bind each population and subset count to a role before comparing any values.

A number's position in a complete clause determines its function. Identical
values can occur on either side of this join, including within a single role.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from .compound_roles import _plural, _singular
from .unequal_groups import Roster


_WORD = r"[a-z][a-z'’-]*"
_NAME = rf"{_WORD}(?: {_WORD}){{0,2}}?"
_SIZE = r"(?:exactly )?(?P<size>\d{1,6})"
_PART = r"(?:exactly )?(?P<part>\d{1,6})"
_OWNER = rf"(?P<owner>(?:(?:the|a|an|one|its) {_NAME}|it|the other|{_WORD} (?:wharf|port|station|airport|depot)))"
_TOTAL = (rf"(?:there were|{_OWNER} (?:also )?(?:had|employed|hired|counted|consisted of|"
          rf"comprised|contained|enrolled|registered|fielded|assigned|listed|drew|numbered)) ")
_SUFFIX = r"(?: in total| in all| altogether)?"
_JOIN = re.compile(r",? (?:and|while|whereas) ")
_DIGIT = re.compile(r"\b\d+\b")
_PAIR_PREFIX = rf"(?:(?:the|a|an) {_NAME} (?:had|formed|created|organized|used|fielded) )?"


def _pair_names(text, kind):
    """Two introduced names can stand for the groups in later count clauses."""
    pair = rf"({_WORD}) and ({_WORD})"
    groups = rf"(?:the |its )?(?:two|2) (?:{_WORD} )?{_plural(kind)}(?: at (?:a|an|the) {_NAME})?"
    if re.search(r"\b(?:other|former|previous|different|unrelated|proposed|hypothetical|possible|future)\b", text):
        return None
    for pattern in (rf"{pair} were {groups}",
                    rf"{_PAIR_PREFIX}{groups}(?: were)? (?:named|called) {pair}",
                    rf"(?:the|a|an) {_NAME} (?:called|named) {groups} {pair}"):
        if m := re.fullmatch(pattern, text):
            return m.groups()


def _expand_names(text, kind, names):
    """Only substitute an entire named subject, never words inside a role or label."""
    for name in names:
        text = re.sub(rf"(^|(?:and|while|whereas) ){re.escape(name)} (?=had |comprised |consisted of |employed )",
                      rf"\1the {name} {kind} ", text)
    return text


@dataclass(frozen=True)
class _Count:
    role: str
    size: int | None
    part: int | None
    place: str = ""


def _references(text, head, kind):
    """Normalize a named crew reference without changing its headcount."""
    name = rf"(?P<name>{_WORD})"
    return re.sub(rf"\b{name} {kind}['’]s (?P<n>(?:exactly )?\d+ )?{head}\b",
                  rf"\g<n>\g<name> {head}", text)


def _piece(text, head, kind, label, *, coordinated=False):
    """Read one full clause. Never promote a free-standing subgroup to a total."""
    # Keep explicit venue names, even when they differ from the job names.
    # E.g. an archive assistant can work in the records department.
    location = rf"(?:the {_WORD}['’]s |the |its )?(?P<place>{_NAME}) {kind}"
    named = rf"(?:the |its )?(?P<name>{_WORD}) {kind}"
    if group := re.fullmatch(rf"{named} (?:included|had|contained) exactly (?P<n>\d+) {label}", text):
        return _Count("", None, int(group["n"]), group["name"])
    if group := re.fullmatch(rf"{_PART} (?:members of|of the members of) {named} were {label}", text):
        return _Count("", None, int(group["part"]), group["name"])
    if group := re.fullmatch(rf"{_PART} members of (?P<name>{_WORD}) were {label}", text):
        return _Count("", None, int(group["part"]), group["name"])

    text = re.sub(rf"^((?:the|its) {_WORD} {kind}) at (?:a|an|the) {_NAME} "
                  r"(?=had |consisted of |employed |included )", r"\1 ", text)
    text = re.sub(rf"^((?:the|a|an|one)(?: {_NAME})? {kind}) featured (?=exactly )", r"\1 had ", text)
    if staffed := re.fullmatch(rf"(?:the|a|an) {_NAME} staffed {location} with (.+)", text):
        text = f"the {staffed['place']} {kind} had {staffed[2]}"
    role = rf"(?P<role>{_NAME} {head})"
    subject = rf"(?:the )?(?:{_SIZE} )?{role}"
    subset = rf"{_PART} (?:of (?:the )?)?"
    linked = (rf"(?:, (?:(?:including|with) (?=exactly ))?|, of (?:whom|which) )"
              rf"{_PART} (?:of (?:them|whom) )?(?:were )?{label}")
    patterns = (
        rf"{_TOTAL}{_SIZE} {role}{_SUFFIX}(?:{linked})?",
        rf"(?:of|among) {subject}, {_PART} were {label}",
        rf"{subset}{subject} were {label}",
        rf"{subject} (?:included|contained|had) (?=exactly ){_PART} {label}",
        rf"(?:there were )?{_PART} {label} (?:among|in|of) {subject}",
        rf"(?:among|of) {subject},? there were {_PART} {label}",
        rf"{subject}, (?:of whom |including (?=exactly )){_PART} (?:were )?{label}",
        rf"{_SIZE} {role} (?:made up|formed|comprised|attended|joined) {location}",
        rf"{_TOTAL}{_SIZE} {role} (?:in|on|to) {location}",
    )
    if coordinated:
        patterns += (rf"{_SIZE} {role}{_SUFFIX}(?:{linked})?", rf"{_SIZE} {role} (?:in|on|to) {location}")
    for pattern in patterns:
        if not (m := re.fullmatch(pattern, text)):
            continue
        fields = m.groupdict()
        place = fields.get("place") or ""
        owner = fields.get("owner") or ""
        if owner.endswith(" " + kind) and owner.startswith(("the ", "a ", "an ", "its ")):
            qualifier = owner.partition(" ")[2].removesuffix(" " + kind)
            if qualifier not in ("first", "second", "other"):
                if place or qualifier == kind:
                    return None
                place = qualifier
        return _Count(fields["role"], int(fields["size"]) if fields.get("size") else None,
                      int(fields["part"]) if fields.get("part") else None, place)

    # When the name belongs to the crew rather than the job, retain it on
    # the job as well. Require the same kind of group as the observation.
    population = rf"{_SIZE} {head} (?:on|in|for|belonged to) {named}"
    for pattern in (
        rf"{named} (?:had|employed|consisted of) {_SIZE} {head}{_SUFFIX}(?:{linked})?",
        rf"(?:there were )?{population}{_SUFFIX}",
        rf"(?:of|among) the {population}, {_PART} were {label}",
        rf"{_PART} of the {head} (?:on|in) {named} were {label}",
        rf"(?:on|in) {named}, {_PART} of the {_SIZE} {head} were {label}",
    ):
        if m := re.fullmatch(pattern, text):
            values = m.groupdict()
            return _Count(m["name"] + " " + head, int(values["size"]) if values.get("size") else None,
                          int(values["part"]) if values.get("part") else None)


def _sentence(text, head, kind, label):
    text = re.sub(rf"^at the {_NAME}, (?=(?:the|a|an|one) (?:{_WORD} )?{kind} )", "", text)
    text = _references(text, head, kind)
    # A shared predicate applies to both subjects, including in reverse order.
    if m := re.fullmatch(rf"(.+?) were {label}, as were (.+)", text):
        text = f"{m[1]} were {label} and {m[2]} were {label}"
    elif text.startswith(label + " accounted for "):
        text = text[len(label + " accounted for "):] + " were " + label
    parts = _JOIN.split(text)
    if len(parts) == 2 and parts[1].endswith(" were " + label):
        if re.fullmatch(rf"(?:exactly )?\d+ (?:of (?:the )?)?"
                        rf"(?:{_NAME} {head}|members of (?:the {_WORD} {kind}|{_WORD}))", parts[0]):
            parts[0] += " were " + label
    if not 1 <= len(parts) <= 2:
        return None
    counts = []
    for i, part in enumerate(parts):
        # The second count may inherit a total verb only from a total clause.
        coordinated = bool(i and counts[0].size and re.match(_TOTAL, parts[0])
                           and not re.match(rf"(?:the|a|an|one|its) (?:{_NAME} )?{kind} ", parts[0]))
        if i and counts[0].size and not counts[0].part:
            # Only an explicitly parallel clause can inherit a missing head.
            if re.fullmatch(rf"the {_WORD} {kind} had {_SIZE}{_SUFFIX}", part):
                part = re.sub(r"(\d+)", rf"\1 {head}", part, count=1)
            elif re.fullmatch(rf"{_SIZE} (?:on|in) the {_WORD} {kind}", part):
                part = re.sub(r"(\d+)", rf"\1 {head}", part, count=1)
        count = _piece(part, head, kind, label, coordinated=coordinated)
        if not count:
            return None
        counts.append(count)
    return counts


def needs_binding(lines, kind):
    """Do not infer an ambiguous count assignment by dropping disputed anchors."""
    if sum(len(re.findall(r"\bexactly \d+\b", line)) for line in lines) > 2:
        return True
    if not kind:
        return False
    single = re.compile(rf"(?:the|a|an|one) (?:{_NAME} )?{kind} (?:had|employed|hired) ")
    return any(single.match(line) and " and " in line and len(_DIGIT.findall(line)) >= 2 for line in lines)


def read(lines, head, kind, label):
    """Require exactly two sizes and two linked subgroup counts, in either order."""
    totals, parts, places, by_place = {}, {}, {}, {}
    if not 4 <= sum(len(_DIGIT.findall(line)) for line in lines) <= 5:
        return None
    heading = re.compile(rf"(?:the|a|an) {_NAME} (?:split|organized|divided) (?:its |the )?"
                         rf"{head} (?:between|into) 2 {_plural(kind)}")
    ordered = re.compile(rf"the ({_WORD}) and ({_WORD}) {_plural(kind)} had (?:exactly )?(\d+) "
                         rf"and (?:exactly )?(\d+) {head}, respectively")
    part_list = re.compile(rf"(?:among those {head}, )?the {re.escape(_singular(label))} counts were "
                           rf"(?:exactly )?(\d+) for the ({_WORD}) {kind} and (?:exactly )?(\d+) for the ({_WORD}) {kind}")
    owners = {m["owner"] for line in lines if (m := re.match(_TOTAL, line)) and m["owner"]}
    previous = None
    joint_totals = False
    names = ()
    for line in lines:
        text = line.removesuffix(".")
        if pair := _pair_names(text, kind):
            if names or totals or parts or pair[0] == pair[1]:
                return None
            names = pair
            continue
        if not _DIGIT.search(text) or heading.fullmatch(text):
            previous = None
            joint_totals = False
            continue
        if names:
            text = _expand_names(text, kind, names)
        # A possessive cannot change the employer partway through a story.
        if len(owners) == 1:
            owner, = owners
            text = re.sub(rf"\bof (?:its|{re.escape(owner)}['’]s) ", "of the ", text)
        # A collective reference can qualify the two roles just enumerated.
        # Require both named subgroups below, even if their sizes are equal.
        reference = re.match(rf"^(?:of these|among (?:them|the (?:participants|{head}))), ", text)
        if reference:
            if not joint_totals:
                return None
            text = text[reference.end():]
        if m := ordered.fullmatch(text):
            counts = [_Count(m[i] + " " + head, int(m[i + 2]), None) for i in (1, 2)]
        elif m := part_list.fullmatch(text):
            counts = [_Count(m[i + 1] + " " + head, None, int(m[i])) for i in (1, 3)]
        elif previous and (m := re.fullmatch(rf"of those {previous.size}, {_PART} were {re.escape(label)}", text)):
            counts = [_Count(previous.role, None, int(m["part"]))]
        else:
            counts = _sentence(text, head, kind, re.escape(label))
        if not counts:
            return None
        if reference and (len(counts) != 2 or any(not c.part or c.size or c.role not in totals for c in counts)):
            return None
        joint_totals = len(counts) == 2 and all(c.size and not c.part for c in counts)
        previous = counts[0] if len(counts) == 1 and counts[0].size and not counts[0].part else None
        for item in counts:
            if not item.role:
                if item.place in by_place or not item.part:
                    return None
                by_place[item.place] = item.part
                continue
            if item.place:
                if item.place in places:
                    return None
                places[item.place] = item.role
            for table, number in ((totals, item.size), (parts, item.part)):
                if number is None:
                    continue
                if item.role in table or number <= 0:
                    return None
                table[item.role] = number
    if names and set(names) != set(places):
        return None
    for name, role in places.items():
        # An independent venue name may be an alias. A crossed name is a conflict.
        if name + " " + head in totals and role != name + " " + head:
            return None
    for place, number in by_place.items():
        role = places.get(place)
        if not role or role in parts or len(places) != 2:
            return None
        parts[role] = number
    if len(totals) != 2 or totals.keys() != parts.keys():
        return None
    if any(parts[name] > size for name, size in totals.items()):
        return None
    return tuple(Roster(name, size, label, parts[name]) for name, size in totals.items())
