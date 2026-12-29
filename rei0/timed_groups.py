"""Existential knowledge questions about overlapping groups and dated counts.

The time of the observation is independent of the time worked. Membership
can transfer a universal exclusion to a subset, never to its exceptions.
"""
from __future__ import annotations

from dataclasses import asdict
import re

from . import group_knowledge as counts, subgroup_limits as limits
from .compound_roles import _plural
from .local_ai_router import source_clauses
from .quantities import parse_count


_NUM = counts._NUM
_LABEL = r"[a-z]+(?:-[a-z]+)*(?: [a-z]+(?:-[a-z]+)*){0,3}?"
_TIME = (rf"(?:(?=at ){limits._TIME}|at the (?:(?:opening|closing) )?bell|"
         rf"at the (?:start|end) of the {_LABEL}|when the {_LABEL} (?:began|started|ended))")
_TOPIC = r"[\w'’-]+(?: [\w'’-]+){0,23}"
_QUERY = re.compile(
    rf"(?:(?P<front>{_TIME}), )?did (?:any of the |anyone (?:on|in|among) the |"
    rf"at least one member of the |any )(?P<group>{_LABEL}) know"
    rf"(?: (?P<end>{_TIME}))? that (?P<topic>{_TOPIC})\?")
_QUANT = rf"(?:none|all|both|(?:all but|at least|at most|exactly) {_NUM})"
_FIRST = re.compile(
    rf"(?P<time>{_TIME}), (?P<count>{_QUANT}|{_NUM}) of the (?:(?P<size>{_NUM}) )?"
    rf"(?P<group>{_LABEL}) knew that (?P<topic>{_TOPIC})\.")
_NEXT = re.compile(
    rf"(?P<time>{_TIME}), (?P<count>{_QUANT}|{_NUM}) of (?P<ref>those same|the same|the) "
    rf"(?P<group>{_LABEL}) knew (?:it|that (?P<topic>{_TOPIC}))\.")
_STABLE = re.compile(r"the roster (?:stayed the same|did not change|remained unchanged)"
                     r"(?: (?:all|throughout the) (?:morning|afternoon|evening|day|night))?\.")
_INCLUSION = re.compile(
    rf"(?:every member|all members|all but (?P<except>{_NUM}) members?) of the "
    rf"(?P<subset>{_LABEL}) (?:also )?(?:(?:sat|served|were|was) on|belonged to) the (?P<parent>{_LABEL})\.")
_SHIFT = re.compile(
    rf"of (?:those|the) (?P<total>{_NUM}), exactly (?P<size>{_NUM}) (?:had )?worked the "
    r"(?P<shift>[a-z]+) shift\.")
_BYSTANDER = re.compile(
    rf"an? (?P<role>[a-z]+) who (?:had )?worked that shift knew about the {_LABEL}\.")
_PARTITION = re.compile(
    rf"(?:exactly )?(?P<left>{_NUM}) (?P<role>{_LABEL}) worked at the (?P<a>[a-z-]+)"
    rf" and the other (?P<right>{_NUM}) worked at the (?P<b>[a-z-]+)\.")
_PART_COUNT = re.compile(
    rf"(?P<count>{_QUANT}) (?P<group>{_LABEL}) knew (?P<time>{_TIME}) that (?P<topic>{_TOPIC})\.")
_UNSAFE = re.compile(r"\b(?:reported|allegedly|if|unless|might|perhaps|probably|apparently|"
                     r"alleged|supposedly|maybe|wrong|false|claimed|previously|or|later|"
                     r"hundred|thousand|million|dozen|pairs?|percent|never|nearly|formerly)\b")


def _period(text):
    """Align the boundary of the same event, keeping start and end distinct."""
    if text.startswith("when the "):
        event, _, phase = text.rpartition(" ")
        boundary = "end" if phase == "ended" else "start"
        return f"at the {boundary} of {event.removeprefix('when ')}"
    return text


def _clock_key(period):
    """Do not count 'at eight' and 'at 8:00' as two different observations."""
    hour = period.removeprefix("at ").removesuffix(":00")
    number = parse_count(hour)
    return number if number is not None else period


def _snapshots(first, rest, group, time):
    """A stable roster does not imply stable knowledge."""
    later = _NEXT.fullmatch(rest[0])
    if not later or (len(rest) == 2 and not _STABLE.fullmatch(rest[1])):
        return None
    if (first["group"] != group
            or later["topic"] not in (None, first["topic"])
            or (later["group"] != group and (later["ref"] == "the" or not group.endswith(" " + later["group"])))):
        return None
    if _clock_key(first["time"]) == _clock_key(later["time"]):
        return None
    observations, decisions = {}, {}
    for row in (first, later):
        when, quant = _period(row["time"]), row["count"]
        n = (0 if quant == "none" else
             parse_count(quant.removeprefix("exactly ").removeprefix("at least ")))
        if n is None or (not n and quant.startswith("at least")):
            return None
        observations[when] = quant
        decisions[when] = "YES" if n else "NO"
    if len(observations) != 2 or time not in observations:
        return None
    return decisions[time], {
        "observations": observations, "reason": "Only the count at the requested time applies."}


def _inclusion(first, link, group):
    if (first["count"] != "none" or link["subset"] != group
            or first["group"] != link["parent"] + " members" or group == link["parent"]):
        return None
    exceptions = parse_count(link["except"] or "zero")
    return ("UNKNOWN" if exceptions else "NO"), {
        "parent": link["parent"], "outside_parent": exceptions,
        "reason": ("Only members outside the parent group could have known." if exceptions else
                   "Every member belongs to a group where nobody knew.")}


def _partition(first, rest, group, total):
    """Project a total onto one side of a complete, disjoint split."""
    split = _PARTITION.fullmatch(rest[0])
    observed = _PART_COUNT.fullmatch(rest[1])
    if (not split or not observed or split["role"] != first["group"] or split["a"] == split["b"]
            or observed["topic"] != first["topic"]):
        return None
    # After a single named bell, "at the bell" refers to that bell.
    when = re.sub(r"^at the (?:opening|closing) bell$", "at the bell", first["time"])
    if observed["time"] not in (first["time"], when):
        return None
    sizes = {split["a"] + " " + split["role"]: parse_count(split["left"]),
             split["b"] + " " + split["role"]: parse_count(split["right"])}
    if group not in sizes or sum(sizes.values()) != total.size or not min(sizes.values()):
        return None
    other = observed["group"]
    if other not in sizes and other + "s" in sizes:
        other += "s"
    if other not in sizes or (observed["count"] == "both" and sizes[other] != 2):
        return None
    bound = counts._test(observed["count"].replace("both", "all")).bounds(sizes[other])
    known = {"inside_yes": bound.minimum, "inside_no": bound.size - bound.maximum}
    if group != other:
        known = {"outside_yes": bound.minimum, "outside_no": bound.size - bound.maximum}
    return total.subset(sizes[group], **known), {
        "partitions": sizes, "observed_group": other, "observed": asdict(bound)}


def _project(first, rest, group):
    total = counts._test(first["count"]).bounds(parse_count(first["size"]))
    if not total.size:
        return None
    if shift := _SHIFT.fullmatch(rest[0]):
        size = parse_count(shift["size"])
        if (parse_count(shift["total"]) != total.size or not size
                or group.replace("-shift ", " shift ") != shift["shift"] + " shift " + first["group"]):
            return None
        detail = {"shift": shift["shift"], "subgroup_size": size}
        if len(rest) == 2:
            other = _BYSTANDER.fullmatch(rest[1])
            if not other or first["group"] in (other["role"], _plural(other["role"])):
                return None
            # Working the shift does not establish membership in the profession.
            detail["unconfirmed_role"] = other["role"]
        target = total.subset(size)
    elif len(rest) == 2 and (result := _partition(first, rest, group, total)):
        target, detail = result
    else:
        return None
    return target.decide(counts.Test("any")), dict(
        detail, bounds=asdict(total), target=asdict(target),
        reason="The subgroup can contain between %d and %d who knew." % (target.minimum, target.maximum))


def solve(facts, question):
    """Require one fact, a dated question and a reading for every statement."""
    query = _QUERY.fullmatch(" ".join(question.lower().split()))
    if not query or bool(query["front"]) == bool(query["end"]):
        return None
    evidence = source_clauses(facts)
    if len(evidence) not in (2, 3) or _UNSAFE.search(facts.lower()):
        return None
    head, *rest = [" ".join(s.lower().split()) for s in evidence]
    first = _FIRST.fullmatch(head)
    if (not first or first["topic"] != query["topic"] or first["count"] == "both"
            or re.search(r"\b(?:and|but|knew|know|whether)\b", first["topic"])):
        return None
    group = query["group"]
    for label in (group, first["group"]):
        if (counts._SCOPE.search(label) or counts._NUMBER.search(label)
                or limits._RESTRICTED.search(label) or re.search(r"\b(?:and|not|no|who|that|other)\b", label)):
            return None
    time = _period(query["front"] or query["end"])
    if first["size"]:
        if _period(first["time"]) != time or parse_count(first["count"]) is not None:
            return None
        try:
            result = _project(first, rest, group)
        except ValueError:
            return None  # Inconsistent totals, sizes or constraints.
    elif len(rest) == 1 and time == _period(first["time"]) and (link := _INCLUSION.fullmatch(rest[0])):
        result = _inclusion(first, link, group)
    else:
        result = _snapshots(first, rest, group, time)
    if not result:
        return None
    decision, proof = result
    return decision, dict(proof, evidence=evidence, topic=first["topic"], group=group, time=time)
