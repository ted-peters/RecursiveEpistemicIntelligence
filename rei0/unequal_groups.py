"""Resolve an observation scoped by relative size to one of two disjoint rosters."""
from __future__ import annotations

from dataclasses import dataclass
import re

from . import membership
from .group_knowledge import _NUM
from .quantities import parse_count


_WORD = r"[a-z][a-z'’-]*"
_NAME = rf"{_WORD}(?: {_WORD}){{0,4}}?"
_KIND = membership.KIND
_ALIASES = {"course": {"class"}, "kitchen": {"staff"}, "race": {"field", "event"}}
_PLACE = rf"(?:(?:at|in|for) (?:the |a |an )?{_NAME}, )?"
_COUNT = rf"(?:exactly )?(?P<size>{_NUM}) (?P<role>{_NAME})"
_PART = rf"exactly (?P<part>{_NUM})"
_ONE = (
    re.compile(rf"(?:of|among) the {_COUNT}, {_PART} were (?P<label>{_NAME})"),
    re.compile(rf"(?P<name>one(?: {_KIND})?|the other(?: {_KIND})?|(?:the|its) {_NAME} {_KIND}) "
               rf"(?:had|drew|comprised|consisted of|contained) {_COUNT}(?:,| and) "
               rf"(?:including |with )?{_PART} (?:(?:of whom|of them) (?:were )?|were )?(?P<label>{_NAME})"),
    re.compile(rf"{_PART} of the {_COUNT} were (?P<label>{_NAME})"),
    re.compile(rf"the {_COUNT} (?:included|contained) {_PART} (?P<label>{_NAME})"),
    re.compile(rf"(?P<name>one {_KIND}|the other(?: {_KIND})?|the {_NAME} {_KIND}) "
               rf"(?:had|drew|comprised|consisted of|contained) {_COUNT}, (?:of whom|of which) "
               rf"{_PART} were (?P<label>{_NAME})"),
)
_SHARED = re.compile(rf"{_PART} of the {_COUNT}")
_INVERTED = re.compile(rf"(?P<label>{_NAME}) accounted for (?P<counts>.+)")
_ELLIPSIS = re.compile(rf"(?P<a>.+?) were (?P<label>{_NAME}), as were (?P<b>.+)")
_TOTALS = re.compile(rf"{_PLACE}(?:the {_KIND}s (?:included|had|contained)|"
                     rf"(?:the|a|an) {_NAME} (?:hired|employed|had)) (?P<counts>.+?)"
                     rf"(?P<total> in total| altogether)?")
_JOINED = re.compile(r"(?P<totals>.+?), (?:with|and|but) (?P<constraint>.+)")
_DUAL = re.compile(rf"{_PLACE}(?:the )?(?P<left>.+?) "
                   rf"and (?:the )?(?P<right>.+?) (?:made up|formed) (?:the )?two (?P<kind>{_KIND})s")
_LOCATED = re.compile(rf"(?:there were |(?:a|an|the) {_NAME} (?:enrolled|assigned|placed|put|hired) )?"
                      rf"(?P<left>.+?) (?:in|on|to) one (?P<kind>{_KIND}) "
                      rf"and (?P<right>.+?) (?:in|on|to) (?:the other|another)(?: (?P=kind))?")
_BARE_TOTALS = re.compile(rf"(?:there were|(?:a|an|the) {_NAME} (?:drew|enrolled|hired|had|featured|employed)) "
                          rf"(?P<counts>.+)")
_ROSTERS = re.compile(rf"(?:a|an|the) {_NAME} (?:kept|had|used|maintained|scheduled|created) "
                      rf"separate (?P<kind>{_KIND})s for (?:its )?(?P<counts>.+)")
_ACTIVITY = re.compile(rf"(?:(?:at|during|in) (?:a|an|the) {_NAME}, )?"
                       rf"(?P<left>{_NUM} {_NAME}) (?P<verb>{membership.ACTIVITY}) (?:in|on|for) one (?P<kind>{_KIND}) "
                       rf"and (?P<right>{_NUM} {_NAME}) (?P=verb) (?:in|on|for) (?:another|the other)(?: (?P=kind))?")
_NAMED_TOTAL = re.compile(rf"the (?P<name>{_NAME}) (?P<kind>{_KIND}) "
                          rf"(?:had|drew|comprised|consisted of|contained|attracted|featured) {_COUNT}")
_TWO_PLACES = re.compile(rf"{_PLACE}the (?P<a>{_NAME}) (?P<kind>{_KIND}) had (?P<left>.+?) "
                         rf"and the (?P<b>{_NAME}) (?P=kind) had (?P<right>.+)")
_SETTING = re.compile(rf"(?:at|in|on) (?:the|a|an) (?P<name>{_NAME}), (?P<fact>.+)")
_CHOICE = re.compile(rf"{_WORD} at the {_NAME} had to choose one event, and (?P<constraint>no {_WORD} entered both)")
_CONTEXT = re.compile(rf"two (?P<kind>{_KIND})s (?:at|in) (?:a|an|the) {_NAME} "
                      rf"(?:housed|had|hosted) different (?P<role>{_WORD})")
_RIDERS = re.compile(rf"(?:a|an|the) {_NAME} (?:sent|put) its (?P<left>.+?) on one {_WORD} "
                     rf"and its (?P<right>.+?) on (?:another|the other)")
_SPLIT = re.compile(rf"{_PART} (?:of the )?(?P<role>{_NAME})")
_AMONG = re.compile(rf"{_PART} (?:(?P<label>{_NAME}) )?among the (?P<role>{_NAME})")
_SINGLE = re.compile(rf"(?:of|among) the (?P<role>{_NAME}), {_PART} were (?P<label>{_NAME})")
_DIRECT = re.compile(rf"{_PART} of the (?P<role>{_NAME}) were (?P<label>{_NAME})")
_INVERTED_PART = re.compile(rf"{_PART} of the (?P<role>{_NAME})")
_INCLUDED = re.compile(rf"the (?P<role>{_NAME}) (?:included|contained) {_PART} (?P<label>{_NAME})")
_BY_NAME = re.compile(rf"the (?P<name>{_NAME}) (?P<kind>{_KIND}) had {_PART} (?P<label>{_NAME})")
_CUE = rf"(?:in|on|from|of) the (?P<order>larger|smaller|bigger|longer|shorter) (?P<kind>{_KIND})"
_PREFIX = re.compile(_CUE + r", (?P<claim>.+)")
_BY_HEADCOUNT = re.compile(rf"(?:in|on|from) the (?P<kind>{_KIND}) with (?P<order>more|fewer) "
                           rf"(?P<head>{_WORD}), (?P<claim>.+)")
_SUFFIX = re.compile(rf"(?P<claim>[^,]+?) {_CUE} (?P<predicate>(?:knew|did|didn['’]t|were|was) .+)")
_FRONT = re.compile(rf"(?:of|among) the (?P<n>{_NUM}) (?P<noun>{_NAME}) {_CUE}, "
                    rf"(?P<quant>exactly {_NUM}|all but {_NUM}|none|all) (?P<predicate>.+)")
_DENOMINATOR = re.compile(rf"\bof the (?P<n>{_NUM}) (?P<noun>{_NAME}) "
                          rf"(?=(?:knew|did not know|didn['’]t know|(?:were|was) (?:un)?aware of) )")


@dataclass(frozen=True)
class Roster:
    role: str
    size: int
    label: str
    part: int

    def mentions(self, text, forms):
        # A shared label alone ("teachers") does not identify a panel.
        return any(text in {f"{name} {self.role}", f"{self.role} who were {name}",
                            *(f"{name} {prep} the {self.role}" for prep in ("among", "of", "in", "from"))}
                   for name in forms(self.label))


@dataclass(frozen=True)
class Selection:
    groups: tuple[Roster, Roster]
    observed: Roster
    target: Roster
    claim: str
    cue: str
    index: int


def _roster(match, label=None):
    return Roster(match["role"], parse_count(match["size"]), label or match["label"], parse_count(match["part"]))


def _separate_counts(lines, kind):
    if len(lines) == 1:
        if m := _ELLIPSIS.fullmatch(lines[0]):
            left, right, label = m["a"], m["b"], m["label"]
        else:
            if m := _INVERTED.fullmatch(lines[0]):
                counts, label = m["counts"], m["label"]
            else:
                counts, _, label = lines[0].rpartition(" were ")
            left, _, right = counts.partition(" and ")
        a, b = _SHARED.fullmatch(left), _SHARED.fullmatch(right)
        if a and b and re.fullmatch(_NAME, label):
            return _roster(a, label), _roster(b, label)
        # Both halves must independently describe a complete roster.
        lines = re.split(r",? (?:while|and|whereas) ", lines[0])
    if len(lines) != 2:
        return None
    result = []
    for i, line in enumerate(lines):
        setting = _SETTING.fullmatch(line)
        if setting:
            line = setting["fact"]
        match = next((m for p in _ONE if (m := p.fullmatch(line))), None)
        if not match:
            return None
        if setting:
            location = setting["name"]
            if location != f"{match['role'].rpartition(' ')[0]} {kind}":
                if i or location not in {"clinic", "school", "hospital", "fair", "festival", "event", "meeting"}:
                    return None
        if name := match.groupdict().get("name"):
            ordinal = ("the other", f"the other {kind}") if i else ("one", f"one {kind}")
            expected = f"{match['role'].rpartition(' ')[0]} {kind}"
            if name not in ordinal and name not in (f"the {expected}", f"its {expected}"):
                return None
        result.append(_roster(match))
    return tuple(result)


def _totals(line, kind):
    places = None
    if active := _ACTIVITY.fullmatch(line):
        if kind != active["kind"]:
            return None
        counts = [active["left"], active["right"]]
        if not all(membership.activity_matches(active["verb"], s.split()[-1]) for s in counts):
            return None
    elif pair := _DUAL.fullmatch(line) or _LOCATED.fullmatch(line):
        if pair["kind"] != kind:
            return None
        counts = [pair["left"], pair["right"]]
    elif pair := _RIDERS.fullmatch(line):
        counts = [pair["left"], pair["right"]]
    elif pair := _TWO_PLACES.fullmatch(line):
        if pair["kind"] != kind or pair["a"] == pair["b"]:
            return None
        counts = [pair["left"], pair["right"]]
        places = (pair["a"], pair["b"])
    elif intro := _TOTALS.fullmatch(line):
        if not kind or not (line.startswith(f"the {kind}s ") or _BARE_TOTALS.fullmatch(line)):
            return None
        if " included " in line and not intro["total"]:
            return None
        if re.match(rf"(?:the|a|an) (?:{_NAME} )?{kind} (?:had|hired|employed) ", line):
            # Two occupations in one named crew cannot supply both crew sizes.
            return None
        counts = intro["counts"].split(" and ")
    elif kind and (pair := _ROSTERS.fullmatch(line) or _BARE_TOTALS.fullmatch(line)):
        if pair.groupdict().get("kind", kind) != kind:
            return None
        counts = pair["counts"].split(" and ")
    else:
        return None
    totals = {m["role"]: parse_count(m["size"]) for s in counts if (m := re.fullmatch(_COUNT, s))}
    if len(counts) == len(totals) == 2:
        if places:
            qualifiers = tuple(role.rpartition(" ")[0] for role in totals)
            if set(places) & set(qualifiers) and places != qualifiers:
                return None
        return kind, totals


def _partitions(lines, totals, kind):
    """Read exact partitions with explicit role references or a unique group name."""
    if len(lines) == 1:
        halves = re.split(r",? (?:and|while) ", lines[0])
        if len(halves) == 2 and all(_INCLUDED.fullmatch(s) or _SINGLE.fullmatch(s)
                                    or _DIRECT.fullmatch(s) for s in halves):
            lines = halves
    if len(lines) == 2:
        for line in lines:
            if m := _SINGLE.fullmatch(line) or _INCLUDED.fullmatch(line) or _DIRECT.fullmatch(line):
                role = m["role"]
            elif (m := _BY_NAME.fullmatch(line)) and m["kind"] == kind:
                roles = [role for role in totals if role.rpartition(" ")[0] == m["name"]]
                if len(roles) != 1:
                    return
                role, = roles
            else:
                return
            yield role, m["label"], parse_count(m["part"])
    elif len(lines) == 1:
        subjects, copula, label = lines[0].removeprefix("there were ").rpartition(" were ")
        if repeated := _ELLIPSIS.fullmatch(lines[0]):
            subjects, label = repeated["a"] + " and " + repeated["b"], repeated["label"]
            pattern = _SPLIT
        elif inverted := _INVERTED.fullmatch(lines[0]):
            subjects, label = inverted["counts"], inverted["label"]
            pattern = _INVERTED_PART
        elif copula and re.fullmatch(_NAME, label):
            pattern = _SPLIT
        else:
            pattern = _AMONG
            subjects = re.sub(r"^(?:there were |the (?:entrants|participants|groups) included )", "", lines[0])
            label = ""
            if org := re.fullmatch(rf"the ({_WORD}) had (exactly {_NUM} members among .+)", subjects):
                label, subjects = org[1] + " members", org[2]
        items = subjects.split(" and ")
        if len(items) != 2:
            return
        for item in items:
            if not (m := pattern.fullmatch(item)):
                return
            if named := m.groupdict().get("label"):
                if label and named != label and not (label.endswith(" members") and named == "members"):
                    return
                label = label or named
            if not label:
                return
            yield m["role"], label, parse_count(m["part"])


def _paired_counts(lines, kind):
    """Join separately given totals and subgroup counts on the complete role."""
    if len(lines) not in (2, 3, 4):
        return None
    if len(lines) >= 3 and all(_NAMED_TOTAL.fullmatch(s) for s in lines[:2]):
        totals = {}
        for line in lines[:2]:
            m = _NAMED_TOTAL.fullmatch(line)
            if (kind != m["kind"] or m["name"] != m["role"].rpartition(" ")[0]
                    or m["role"] in totals):
                return None
            totals[m["role"]] = parse_count(m["size"])
        rest = lines[2:]
    elif parsed := _totals(lines[0], kind):
        kind, totals = parsed
        rest = lines[1:]
    else:
        return None
    parts = {role: (label, size) for role, label, size in _partitions(rest, totals, kind)}
    if parts.keys() != totals.keys():
        return None
    return kind, tuple(Roster(role, n, *parts[role]) for role, n in totals.items())


def _membership(lines):
    """Resolve 'both' against a stated pair. Keep every remaining count clause."""
    matches = [(i, m) for i, line in enumerate(lines) if (m := membership.read(line))]
    if len(matches) == 1:
        index, intro = matches[0]
        return intro, lines[:index] + lines[index + 1:]
    if matches or len(lines) < 2:
        return None
    if pair := _ROSTERS.fullmatch(lines[0]) or _ACTIVITY.fullmatch(lines[0]) or _LOCATED.fullmatch(lines[0]):
        if intro := membership.linked(lines[1], pair["kind"]):
            return intro, lines[:1] + lines[2:]
    if (len(lines) >= 4 and (choice := _CHOICE.fullmatch(lines[0]))
            and (named := _NAMED_TOTAL.fullmatch(lines[1])) and named["kind"] == "race"):
        if intro := membership.linked(choice["constraint"], named["kind"]):
            return intro, lines[1:]
    if joined := _JOINED.fullmatch(lines[0]):
        claim = joined["constraint"]
        if _BARE_TOTALS.fullmatch(joined["totals"]):
            claim = re.sub(r" for both jobs$", " for both groups", claim)
        if intro := membership.read(claim):
            # The first half still has to pass all count or heading checks.
            return intro, [joined["totals"], *lines[1:]]


def _counts(lines, kind):
    if groups := _separate_counts(lines, kind):
        return groups
    if paired := _paired_counts(lines, kind):
        return paired[1]


def _groups(lines):
    if not (parsed := _membership(lines)):
        return None
    intro, lines = parsed
    kind = intro.kind
    context = _CONTEXT.fullmatch(lines[0]) if len(lines) == 3 else None
    if context:
        if context["kind"] != kind:
            return None
        lines = lines[1:]
    groups = _counts(lines, kind)
    if not groups and not context and len(lines) >= 2:
        groups = _counts(lines[1:], kind)
        if not groups or not membership.describes(lines[0], kind, {r.role for r in groups}):
            return None
    if not groups:
        return None
    if context and not all(r.role.endswith(" " + context["role"]) for r in groups):
        return None
    if not all(intro.applies(r.role.split()[-1]) for r in groups):
        return None
    if intro.names:
        names = set(intro.names)
        roles = {r.role.rpartition(" ")[0] for r in groups}
        if names != roles and names != {_activity_name(r) for r in roles}:
            return None
    return kind, groups


def _activity_name(role):
    """A swim coach can work at the swimming session."""
    return {"swim": "swimming", "run": "running", "dive": "diving", "ski": "skiing",
            "row": "rowing", "dance": "dancing", "cycle": "cycling"}.get(role, role)


def _observation(line):
    if prefix := _PREFIX.fullmatch(line) or _BY_HEADCOUNT.fullmatch(line):
        return prefix, prefix["claim"]
    if suffix := _SUFFIX.fullmatch(line):
        return suffix, f"{suffix['claim']} {suffix['predicate']}"
    if cue := _FRONT.fullmatch(line):
        noun = cue["noun"]
        head, _, verb = noun.rpartition(" ")
        if head and membership.activity_matches(verb, head.split()[-1]):
            noun = head
        return cue, f"{cue['quant']} of the {cue['n']} {noun} {cue['predicate']}"


def resolve(lines, asked, forms) -> Selection | None:
    """Return both groups, the selected rosters, a fully qualified claim and its cue."""
    observations = [(i, obs) for i, line in enumerate(lines) if (obs := _observation(line))]
    if len(observations) != 1:
        return None
    index, (cue, claim) = observations[0]
    denominator = _DENOMINATOR.search(claim)
    if not denominator or not (parsed := _groups(lines[:index] + lines[index + 1:])):
        return None
    kind, groups = parsed
    a, b = groups
    head = a.role.split()[-1]
    if (a.size == b.size or a.role == b.role or a.label != b.label or not head.endswith("s")
            or a.label in (head, a.role, b.role)
            or any(not r.role.endswith(" " + head) or not 0 < r.part <= r.size for r in groups)
            or cue["kind"] not in {kind, "group", *_ALIASES.get(kind, ())}
            or (cue["order"] in ("longer", "shorter") and kind not in ("list", "roster"))):
        return None
    if cue.groupdict().get("head", head) != head:
        return None
    observed = (max if cue["order"] in ("larger", "longer", "bigger", "more") else min)(groups, key=lambda r: r.size)
    if parse_count(denominator["n"]) != observed.size or denominator["noun"] not in (head, observed.role):
        return None
    targets = [r for r in groups if r.mentions(asked, forms)]
    if len(targets) != 1:
        return None
    i, j = denominator.span("noun")
    resolved = claim[:i] + observed.role + claim[j:]
    description = (f"{kind} with {cue['order']} {head}" if "head" in cue.groupdict()
                   else cue["order"] + " " + cue["kind"])
    return Selection(groups, observed, targets[0], resolved, description, index)
