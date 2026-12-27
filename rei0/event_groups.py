"""Read named event populations without pooling people across events.

A roster records the role actually counted, not everybody at the venue.
Paired rosters must also account for the sentence establishing separation.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from .event_references import EVENT_ROLES, Participation, participant_role, role_terms, separate_activities
from .group_knowledge import _NUM
from .quantities import parse_count


_WORD = r"[a-z][a-z'’-]*"
_NAME = rf"{_WORD}(?: {_WORD}){{0,6}}?"
_ROLE = rf"{_WORD}(?: {_WORD}){{0,3}}?"
_ART = r"(?:(?:the|a|an) )?"
_VERB = r"(?:had|drew|attracted|featured|hosted|carried|brought together|consisted of|welcomed|involved)"
_COUNT = rf"(?:(?:a total|a field|a group) of )?(?:exactly )?(?P<n>{_NUM}) (?P<role>people {_ROLE}|{_ROLE})"
_PREP = r"(?:at|on|in|aboard|during)"
_ONE = re.compile(rf"{_ART}(?P<name>{_NAME}) (?:also )?{_VERB} {_COUNT}")
_ACTIVE = re.compile(rf"{_COUNT} (?P<action>went on|took|joined|attended|entered) the (?P<name>{_NAME})")
_OUTINGS = {"hike": "hikers", "walk": "walkers", "tour": "visitors", "ride": "riders"}
_FRONT = re.compile(rf"{_PREP} {_ART}(?P<name>{_NAME}), (?:there were )?{_COUNT}")
_SECOND_COUNT = re.compile(_COUNT)
_LOCATED = re.compile(rf"(?:there were )?{_COUNT} {_PREP} {_ART}(?P<name>{_NAME})")
_PASSIVE = re.compile(rf"{_ART}(?P<name>{_NAME}) was (?P<verb>{_WORD}) by {_COUNT}")
_PAIR = rf"{_ART}(?P<a>{_NAME}) and {_ART}(?P<b>{_NAME})"
_SHARED = re.compile(rf"{_PAIR} (?:each {_VERB}|{_VERB} (?:separate|distinct|disjoint) groups of|{_VERB}) "
                     rf"{_COUNT}(?P<each> each| apiece)?")
_ELLIPSIS = re.compile(rf"{_ART}(?P<a>{_NAME}) {_VERB} {_COUNT},? as did {_ART}(?P<b>{_NAME})")
_TYPED = re.compile(rf"{_PAIR} were (?:separate )?(?P<types>{_ROLE}) with {_COUNT} (?:each|apiece)")
_EXCURSION = re.compile(rf"{_PAIR} each took {_COUNT} on (?:a |an )?(?:{_WORD} ){{0,2}}(?:ride|trip|tour|cruise)")
_PARALLEL_LOCATIONS = re.compile(
    rf"(?:there were )?{_COUNT} {_PREP} {_ART}(?P<a>{_NAME}) and (?:exactly )?(?P<other>{_NUM}) "
    rf"(?:(?P<repeat>{_ROLE}) )?{_PREP} {_ART}(?P<b>{_NAME})")
_NAMED_LIST = re.compile(
    rf"(?:there were )?{_COUNT} {_PREP} each of (?:the )?(?:two|2) (?P<kind>{_NAME}), {_PAIR}")
_SEPARATE = re.compile(rf"\b(?:(?:different|disjoint|separate|distinct|non-overlapping) groups of|"
                       rf"{_NUM} (?:different|other) {_WORD})\b")
_TRANSPORT = re.compile(r"\b(?:ferry|tram|bus|train|shuttle|coach|taxi|cab|boat|flight)$")


@dataclass(frozen=True)
class Roster:
    name: str
    role: str
    size: int
    description: str = ""

    @property
    def kind(self):
        return self.name.split()[-1]

    def kinds(self):
        kinds = {self.kind, self.name.partition(" ")[2], "event", "group"}
        if self.description:
            kinds.add(self.description)
            kinds.add(self.description.split()[-1])
        if self.kind == "run" and self.role == "runners":
            kinds.add("race")
        if self.kind in {"hike", "tour", "cruise"}:
            kinds.add("trip")
        return kinds - {""}


def _plural(noun):
    if noun.endswith("y") and not noun.endswith(("ay", "ey", "oy")):
        return noun[:-1] + "ies"
    return noun + ("es" if noun.endswith(("s", "ch", "sh", "x")) else "s")


def _members(role):
    if role.startswith("people "):
        return participant_role(role[7:])
    head, _, verb = role.rpartition(" ")
    if head and (verb in {"attended", "participated", "competed", "performed", "worked"}
                 or EVENT_ROLES.get(verb) == head):
        return head
    if role.endswith(("s", "staff", "crew", "children")) or role == "people":
        return role
    return None


def single(text):
    """Read an explicit headcount with a named subject or a fronted place."""
    if active := _ACTIVE.fullmatch(text):
        role = _members(active["role"])
        if role == "people" and active["action"] == "went on":
            role = _OUTINGS.get(active["name"].split()[-1], role)
        if role:
            return Roster(active["name"], role, parse_count(active["n"]))
    if match := _PASSIVE.fullmatch(text):
        if match["verb"] == "attended" and match["role"] != "people":
            if role := _members(match["role"]):
                return Roster(match["name"], role, parse_count(match["n"]))
            return None
        verb = {"sung": "sang", "swum": "swam"}.get(match["verb"], match["verb"])
        if match["role"] != "people" or verb not in EVENT_ROLES:
            return None
        return Roster(match["name"], EVENT_ROLES[verb], parse_count(match["n"]))
    for pattern in (_ONE, _FRONT, _LOCATED):
        if (m := pattern.fullmatch(text)) and (role := _members(m["role"])):
            return Roster(m["name"], role, parse_count(m["n"]))
    return None


def _two(lines):
    if len(lines) == 1:
        text = lines[0]
        coordinated = re.split(r",? (?:and|while) ", text)
        if len(coordinated) == 2 and _ACTIVE.fullmatch(coordinated[0]):
            return _two(coordinated)
        # A combined count for "A and B" does not give either event's size.
        if m := _SHARED.fullmatch(text) or _ELLIPSIS.fullmatch(text):
            if m.re is _SHARED and " each " not in text and not m["each"] and " groups of " not in text:
                return None
        elif m := _TYPED.fullmatch(text):
            if not m["types"].endswith("s") or " and " in m["types"]:
                return None
        elif m := _EXCURSION.fullmatch(text):
            if m["role"] not in {"visitors", "tourists", "passengers", "guests", "people"}:
                return None
        elif m := _PARALLEL_LOCATIONS.fullmatch(text):
            # "Six volunteers worked at A and six worked at B" omits
            # the subject, but must repeat the same verb.
            repeats = {None, m["role"]}
            if m["role"].split()[-1] in {*EVENT_ROLES, "worked"}:
                repeats.add(m["role"].split()[-1])
            if parse_count(m["other"]) != parse_count(m["n"]) or m["repeat"] not in repeats:
                return None
        elif not (m := _NAMED_LIST.fullmatch(text)):
            lines = coordinated
        if m:
            if not (role := _members(m["role"])):
                return None
            description = m["types"][:-1] if m.re is _TYPED else ""
            pair = tuple(Roster(m[k], role, parse_count(m["n"]), description) for k in ("a", "b"))
            if m.re is _NAMED_LIST and m["kind"] not in {"events", "groups"} and any(
                    m["kind"].split()[-1] != _plural(p.kind) for p in pair):
                return None
            return pair
    if len(lines) != 2:
        return None
    other = re.sub(rf"(\b{_NUM}) (?:different|other) ", r"\1 ", lines[1])
    # In a coordinated clause the second subject can omit "people".
    if first := _ACTIVE.fullmatch(lines[0]):
        other = re.sub(rf"^((?:exactly )?{_NUM}) ({first['action']} the )", rf"\1 {first['role']} \2", other)
    a, b = single(lines[0]), single(other)
    if a and b and a.size == b.size and a.role == b.role:
        return a, b
    return None


def _disjoint(text, roster):
    """A denial about spectators does not separate the competitors."""
    if re.fullmatch(r"(?:there was no overlap between the (?:two )?(?:groups|rosters)|"
                    r"the (?:two )?(?:groups|rosters) (?:were disjoint|did not overlap|had no overlap))", text):
        return True
    role = roster.role
    singular = role.removesuffix("s") if role != "people" else "person"
    kind = re.escape(roster.kind)
    if re.fullmatch(rf"(?:each|every) {re.escape(singular)} (?:attended|went on|took part in|was in) "
                    rf"(?:just|exactly|only) one {kind}", text):
        return True
    if re.fullmatch(rf"(?:anyone|everyone) who attended one {kind} "
                    rf"(?:skipped|sat out|did not attend) the other", text):
        return True
    if re.fullmatch(rf"(?:their|the two) {re.escape(singular)} lists had no one in common|"
                    rf"the (?:two )?groups of {re.escape(role)} (?:were (?:entirely )?(?:distinct|disjoint)|"
                    rf"had no one in common|did not overlap)|"
                    rf"no {re.escape(singular)} was in more than one {re.escape(roster.kind)}", text):
        return True
    start = re.fullmatch(rf"(?:no one|nobody|no person|no {re.escape(singular)}) (.+?) both(?: (.+))?", text)
    if not start or (start[2] and start[2] not in {_plural(k) for k in roster.kinds()}):
        return False
    verb = re.sub(r" (?:in|at|on|of|for|to)$", "", start[1])
    if verb in {"took", "joined"} and text.startswith(f"no {singular} "):
        return True
    if verb == "took" and roster.kind in {"tour", "cruise", "trip", "ride"}:
        return role in {"visitors", "tourists", "passengers", "riders", "guests"}
    if verb == "worked":
        return role in {"workers", "volunteers", "staff", "employees"}
    if verb == "entered":
        return role in {"entrants", "contestants", "runners", "cyclists", "competitors"}
    if start[1] in {"was in", "was at", "appeared in", "appeared at", "was a member of", "was part of",
                    "belonged to", "attended", "went on", "went to"}:
        return True
    if verb == "sailed":
        return role in {"passengers", "sailors"} and roster.kind in {"cruise", "voyage", "race", "regatta"}
    if verb == "rode" and role == "cyclists":
        return True
    if verb == "competed":
        return role in {"competitors", "contestants", "athletes", "runners", "cyclists", "swimmers", "skaters", "players"}
    if verb in {"took part", "participated"}:
        return role in set(EVENT_ROLES.values()) | {"athletes", "contestants", "vendors", "trainees"}
    if verb == "performed":
        return role in {"singers", "dancers", "musicians", "actors", "performers", "skaters", "jugglers"}
    return EVENT_ROLES.get(verb) == role


def paired(lines):
    """Account for every clause, including any statement of non-overlap."""
    if not 1 <= len(lines) <= 3:
        return None
    pair = _two(lines[:-1])
    if pair:
        if not all(_disjoint(lines[-1], group) for group in pair):
            return None
    else:
        pair = _two(lines)
        if not pair or not any(_SEPARATE.search(line) for line in lines):
            return None
    a, b = pair
    if a.name == b.name or a.kind != b.kind or not a.size:
        return None
    return pair


def _shared_venue(lines):
    """Two explicit, disjoint rosters at a single venue, with equal totals.

    Separating events and separating activities are different assertions.
    'No one attended both events' cannot separate two roles at one event.
    """
    if len(lines) not in (2, 3):
        return None
    if len(lines) == 3:
        a, b = map(single, lines[:2])
    else:
        first, sep, second = lines[0].partition(" and ")
        if not sep or not (_ONE.fullmatch(first) or _FRONT.fullmatch(first)):
            return None
        a = single(first)
        other = _SECOND_COUNT.fullmatch(second)
        if not a or not other or not (role := _members(other["role"])):
            return None
        b = Roster(a.name, role, parse_count(other["n"]))
    if not (a and b and a.name == b.name and a.role != b.role and a.size == b.size and a.size):
        return None
    if {a.role, b.role} & {"people", "members"}:
        return None
    separate = lines[-1]
    if re.fullmatch(r"(?:there was no overlap between the (?:two )?(?:groups|rosters)|"
                    r"the (?:two )?(?:groups|rosters) (?:were disjoint|did not overlap|had no overlap)|"
                    r"(?:nobody|no one|no person) (?:was in|belonged to|was part of) both groups)", separate):
        return a, b
    denial = re.fullmatch(r"(?:nobody|no one|no person) (.+)", separate)
    if denial and separate_activities(a.role, b.role, denial[1]):
        return a, b
    return None


def split_partition(lines):
    """Separate an exact subgroup attached to an each-count from the roster."""
    total, comma, tail = lines[0].partition(", ")
    if comma and (shared := _SHARED.fullmatch(total)) and (" each " in total or shared["each"]):
        if m := re.fullmatch(rf"(?:including exactly (?P<included>{_NUM}) |"
                             rf"exactly (?P<of>{_NUM}) of them )(?P<label>{_ROLE})", tail):
            n = m["included"] or m["of"]
            return [total, *lines[1:]], f"each group had exactly {n} {m['label']}"
        if m := re.fullmatch(rf"with exactly (?P<n>{_NUM}) (?P<label>{_ROLE}) in each group", tail):
            return [total, *lines[1:]], f"each group had exactly {m['n']} {m['label']}"
    return lines[:-1], lines[-1]


def partition(text, pair):
    """Normalize only a subgroup explicitly counted in *each* population."""
    a, b = pair
    kinds = a.kinds() & b.kinds()
    which = "(?:" + "|".join(map(re.escape, sorted(kinds))) + ")"
    unit = re.escape(a.role)
    plural = "(?:" + "|".join(re.escape(_plural(k)) for k in sorted(kinds)) + ")"
    each = rf"{_PREP} each (?:{which}|of the (?:two )?{plural})"
    count = rf"(?:exactly )?(?P<n>{_NUM})"
    label = rf"(?P<label>{_ROLE})"
    if a.role != b.role:
        # A common noun can qualify a count for each group, but cannot
        # select just one of those groups as the source of a fact.
        common = role_terms(a.role) & role_terms(b.role)
        noun = "(?:" + "|".join(map(re.escape, sorted(common))) + ")"
        for form in (rf"in each group, {count} (?:(?:of the )?{noun} )?(?:were|was) {label}",
                     rf"{count} (?:(?:of the )?{noun} )?in each group (?:were|was) {label}",
                     rf"each group (?:had|included|contained) exactly (?P<n>{_NUM}) {label}"):
            if m := re.fullmatch(form, text):
                return m["label"], parse_count(m["n"])
        return None
    # "Each race had two judges" need not count judges among the runners.
    # With an occupational role, require that role or the group as antecedent.
    collective = which if a.role in {"people", "members"} else "group"
    for form in (
            rf"{each}, {count} (?:of the )?{unit} (?:were|was) {label}",
            rf"{count} (?:of the )?{unit} {each} (?:were|was) {label}",
            rf"in each {collective}, {count} (?:were|was) {label}",
            rf"{count} in each {collective} (?:were|was) {label}",
            rf"each {collective} (?:had|included|contained) exactly (?P<n>{_NUM}) {label}",
            rf"each {which} (?:had|included|contained) exactly (?P<n>{_NUM}) {unit} who were {label}",
            rf"of the (?P<total>{_NUM}) {unit} {each}, {count} (?:were|was) {label}"):
        if m := re.fullmatch(form, text):
            if m.groupdict().get("total") and parse_count(m["total"]) != a.size:
                return None
            return m["label"], parse_count(m["n"])
    return None


def grouped(lines):
    """Bind one exact division and one disjoint pair, consuming all facts.

    The sentence establishing non-overlap may precede or follow the division.
    Never try a reordering that discards evidence or moves the actual count.
    """
    layouts = [split_partition(lines)]
    if len(lines) >= 3:
        layouts.append(([*lines[:-2], lines[-1]], lines[-2]))
    matches = set()
    for introductions, division in layouts:
        pair = _shared_venue(introductions) or paired(introductions)
        if pair and (part := partition(division, pair)):
            matches.add((pair, part))
    return matches.pop() if len(matches) == 1 else None


def references(name, role, unit_forms, label_forms, whole):
    """Keep the complete event name when matching a population or a subset."""
    if role in {"competitors", "contestants"} and re.search(r"\b(?:contest|competition)\b", name):
        unit_forms = unit_forms | {"competitors", "contestants", "competitor", "contestant"}
    if role == "passengers" and _TRANSPORT.search(name):
        vehicle = name.split()[-1]
        unit_forms = unit_forms | {"riders", "rider", f"{vehicle} riders", f"{vehicle} passengers"}
    return Participation(role, name).references(unit_forms, label_forms, whole)
