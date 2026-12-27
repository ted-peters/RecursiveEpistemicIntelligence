"""Read explicit separation independently of the headcounts it qualifies.

First bind the two groups named in a sentence. Keep participant and activity
restrictions until the counted roles are known. A distinction between venues,
or between rosters as documents, is not enough to separate the people.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import re

from .compound_roles import _plural, activity_for_head
from .event_references import EVENT_ROLES
from .group_knowledge import _NUMBER


_KINDS = """
group team panel crew division list roster squad shift club committee section cohort
unit pool ensemble band choir cast troupe delegation league squadron department lineup
course workshop kitchen session habitat aisle race class staff flight tour event project
patrol formation orchestra company detachment party batch heat round match game field
bracket contest competition recital concert show performance rehearsal production play
expedition trip outing excursion voyage route circuit run relay program camp school
branch chapter office site station gallery hall stage classroom room table lab clinic
boat ship vessel board jury council association guild chorus corps side platoon
""".split()
KIND = "(?:" + "|".join(_KINDS) + ")"
_PLURALS = {_plural(kind): kind for kind in _KINDS}
_PLURAL = "(?:" + "|".join(_PLURALS) + ")"
_WORD = r"[a-z][a-z'’-]*"
_NAME = rf"{_WORD}(?: {_WORD}){{0,4}}?"
_PLACE = re.compile(rf"^(?:at|in|for|during|on) (?:the |a |an )?{_NAME}, ")
_VENUE = (rf"(?:(?:the|a|an|our) {_NAME} (?:had|used|formed|organized|ran|employed|hired|staffed|"
          rf"hosted|held|kept|maintained|created|assembled|fielded|recruited|scheduled|set up|"
          rf"put together|brought together|sent|operated|managed|offered|sponsored|published|"
          rf"compiled|prepared|printed|arranged|set|entered|listed|put on|opened|featured) )?")
# Only an unqualified claim of actual membership is useful. Keep modifiers
# such as 'almost', 'other' and 'only planned' out of the venue slot as well.
_UNSAFE = re.compile(r"\b(?:other|unrelated|except|almost|different|another|nearly|some|few|"
                     r"never|possibly|reportedly|only if|perhaps|apparently|allegedly|intended|"
                     r"formerly|previous|planned|proposed|hypothetical|supposed|would|should|could|"
                     r"it|they|whether|wished|wishes|hopes?|wants?|imagined|expected|no longer|that|"
                     r"must|will|may|might|instead|without|denied|not(?! overlap$| share | a single ))\b")
_DESCRIPTOR = rf"(?:(?!one |two |both |not |no |or |and ){_WORD} ){{0,2}}?"
_TWO_GROUPS = re.compile(rf"\b2(?= {_DESCRIPTOR}{_PLURAL}\b)")
_ONE_GROUP = re.compile(r"\b1(?= of (?:(?:the|its|their) )?two )")
_DUAL = re.compile(rf"{_VENUE}(?:the )?(?:two |both ){_DESCRIPTOR}(?P<kind>{_PLURAL})(?P<tail>[, ].+)")
_NAMED = re.compile(rf"the (?P<a>{_NAME}) and (?P<b>{_NAME}) {_DESCRIPTOR}(?P<kind>{_PLURAL}) (?P<tail>.+)")
_SIMPLE = re.compile(rf"(?:the |our )?(?P<kind>{_PLURAL}) (?P<tail>.+)")
_DISJOINT = re.compile(rf"{_VENUE}(?:the )?two (?:disjoint|non[- ]overlapping) {_DESCRIPTOR}(?P<kind>{_PLURAL})")
_OVERLAP = re.compile(rf"(?:there was|there is) no overlap(?: (?:of|in) (?P<who>{_NAME}))? "
                      rf"between (?:the )?(?:two )?(?P<kind>{_PLURAL})")
_MUTUAL = re.compile(rf"no (?P<who>{_NAME}) (?:were shared by|were shared between|were common to|"
                     rf"belonged to|appeared on|were listed on) (?:the two|both) (?P<kind>{_PLURAL})")
_BETWEEN = re.compile(
    rf"(?:there (?:were|are|was|is) )?no (?P<relation>(?:shared|overlapping) {_WORD}|"
    rf"{_WORD} in common|overlap(?: in (?:the )?membership)?) (?:between|across|of) (?P<groups>.+)")
_DIVISION = re.compile(
    rf"(?:a|an|the|two) {_NAME} (?:split|organized|divided|sorted|grouped|assigned) "
    rf"(?:its |the |their )?(?P<people>{_WORD}) into two (?:separate )?(?P<kind>{_PLURAL})"
    rf"(?P<tail>,? with .+)")
_FIELDED = re.compile(
    rf"(?:a|an|the|two) {_NAME} (?:fielded|sent|formed|organized|entered|created|maintained|ran|had) "
    rf"(?:two )?separate (?P<kind>{_PLURAL})(?P<tail>,? with .+)")
_SUBJECT = re.compile(
    rf"(?:the |our )?(?:(?:two|both|separate) |(?P<a>{_WORD}) and (?:the )?(?P<b>{_WORD}) )?"
    rf"(?:(?P<trade>[a-z]+ing) )?(?P<kind>{_PLURAL})(?: of (?P<people>{_WORD}))?"
    rf"(?: at (?:the|a|an) {_NAME}(?= (?:had|have|shared|did|with) ))? (?P<tail>.+)")
_OWNER_PAIR = re.compile(
    rf"(?:the|a|an) {_NAME}(?:['’]s| (?:had|ran|formed|kept|held|fielded) separate) "
    rf"(?P<pair>{_WORD} and {_WORD} {_PLURAL} .+)")
_SINGULAR_PAIR = re.compile(
    rf"the (?P<a>{_WORD}) (?P<unit>(?:[a-z]+ing )?(?P<kind>{KIND})(?: of {_WORD})?) "
    rf"(?:(?P<first>had no {_WORD} in common) with the (?P<b>{_WORD}) (?P=unit)|"
    rf"and the (?P<second>{_WORD}) (?P=unit) (?P<tail>.+))")
_NONMEMBER_CONTRAST = re.compile(
    r"(?:shared (?:a |the same )?(?:workshop|building|room|space|equipment|tools|venue)|"
    r"had (?:some|several) (?:clients|suppliers|tools) in common) but (?:had )?(?P<tail>no .+)")
_SHARED = (
    re.compile(rf"(?:with|had|have) no (?P<who>{_NAME}) in common"),
    re.compile(rf"(?:shared|sharing) no (?P<who>{_NAME})(?: in common)?"),
    re.compile(rf"(?:had|with|have) no (?:shared|overlapping) (?P<who>{_NAME})"),
    re.compile(rf"(?:did not share|didn't share|didn’t share) (?:any )?(?P<who>{_NAME})"),
    re.compile(rf"(?:had|with) no overlap in (?P<who>{_NAME})"),
)
_NO_OVERLAP = frozenset({
    "did not overlap", "didn't overlap", "didn’t overlap", "were disjoint", "were non-overlapping",
    "had no overlap", "with no overlap", "had disjoint memberships", "with disjoint memberships",
    "had non-overlapping memberships", "with non-overlapping memberships", "had nobody in common",
    "had no one in common", "with no one in common", "with nobody in common",
    "whose memberships did not overlap", "whose membership did not overlap",
    "whose members did not overlap", "that shared no members",
})
# These predicates describe belonging, assignment or actual participation.
# Activity verbs outside this set must agree with the role in both rosters.
_BELONG = frozenset({
    "was", "served", "worked", "joined", "entered", "attended", "belonged", "appeared",
    "participated", "took part", "competed", "took", "covered", "traded", "exhibited",
    "was assigned", "was posted", "was listed", "was placed", "was rostered", "was part",
    "was a member", "was included", "was named", "was hired", "was enrolled", "was stationed",
    "was on duty", "was allocated", "was sent", "was put",
    "sat", "staffed", "worked a shift",
})
_PASSIVE = {"assigned", "listed", "posted", "rostered", "named", "included", "placed", "hired", "stationed"}
_PROGRESSIVE = {"working": "worked", "playing": "played", "appearing": "appeared", "serving": "served",
                "flying": "flew", "running": "ran", "riding": "rode", "cycling": "cycled", "swimming": "swam",
                "sailing": "sailed", "dancing": "danced", "singing": "sang", "driving": "drove",
                "rowing": "rowed", "skating": "skated", "skiing": "skied", "hiking": "hiked",
                "belonging": "belonged", "participating": "participated", "taking part": "took part",
                "competing": "competed", "attending": "attended", "joining": "joined", "entering": "entered"}
_ACTIVITY = {**EVENT_ROLES, "flew": "pilots", "drove": "drivers", "coached": "coaches",
             "judged": "judges", "taught": "teachers", "guided": "guides", "cooked": "cooks",
             "patrolled": "rangers", "rehearsed": "performers", "sold": "vendors"}
ACTIVITY = "(?:" + "|".join(_ACTIVITY) + ")"
_ACTION = "(?:" + "|".join(sorted(_BELONG | _PASSIVE | _ACTIVITY.keys() | _PROGRESSIVE.keys(),
                                   key=lambda word: (-len(word), word))) + ")"
_LINK = rf"(?P<action>{_ACTION})(?: (?:on|in|with|for|at|to|of|from|as part of))?"
_NO = rf"(?:(?:no one|nobody|no-one)|(?:no|not a single) (?P<who>{_WORD}))"
_NEITHER = re.compile(rf"{_NO} {_LINK} both(?:(?: of the)? (?P<kind>{_PLURAL}))?")
_OPPOSITE = re.compile(rf"{_NO} (?:in|on) the (?P<a>{_NAME}) (?P<kind>{KIND}) "
                       rf"was (?:in|on) the (?P<b>{_NAME}) (?P=kind)")
_SINGLE = re.compile(rf"(?:each|every) (?P<who>{_WORD}) {_LINK} (?:only|just|exactly) one"
                     rf"(?: (?P<kind>{KIND})| of (?:the )?(?:two )?(?P<plural>{_PLURAL}))?")
_EXCLUSIVE = re.compile(rf"(?:each|every) (?P<who>{_WORD}) {_LINK} (?:a single|one and only one|at most one) "
                        rf"(?P<kind>{KIND})")
_AT_MOST = re.compile(rf"{_NO} {_LINK} more than one (?P<kind>{KIND})")
_EXCLUSION = re.compile(rf"(?:anyone|everyone|anybody|everybody|(?:any|each|every) (?P<who>{_WORD})) "
                        rf"(?:who )?(?:was )?(?:listed on|enrolled in|assigned to|in|on|belonging to|"
                        rf"joining|joined|played in|worked on|appeared on|entered) one (?P<kind>{KIND}) "
                        rf"(?:was (?:excluded from|left off|absent from|not on|not in|kept off)|"
                        rf"did not (?:appear on|join|enter|work on|play in)) the other")
_ASSIGNMENT = re.compile(rf"(?:the|an|a) {_NAME} (?:assigned|allocated|sent) (?:each|every) (?P<who>{_WORD}) "
                         rf"to (?:just|only|exactly) one of (?:(?:the|its|their) )?two (?P<kind>{_PLURAL})"
                         rf"(?:, either the (?P<a>{_NAME}) (?P<x>{KIND}) or the (?P<b>{_NAME}) (?P=x))?")
_TWO_WAYS = re.compile(rf"{_VENUE}(?:the )?two (?P<kind>{_PLURAL})(?:,|:) "
                       rf"(?:the )?(?P<a>{_NAME}) (?P<x>{KIND}) and (?:the )?(?P<b>{_NAME}) (?P=x)")
_PEOPLE = frozenset({"person", "people", "member", "members", "participant", "participants",
                     "membership", "memberships"})
_MUSIC = frozenset({"band", "choir", "ensemble", "orchestra", "section", "chorus"})


@dataclass(frozen=True)
class Separation:
    kind: str
    who: str = ""
    action: str = ""
    names: tuple[str, ...] = ()
    population: str = ""
    trade: str = ""

    def applies(self, head):
        if self.population and self.population not in _PEOPLE and self.population != head:
            return False
        if (self.trade and activity_for_head(head) != self.trade
                and not activity_matches(self.trade, head)):
            return False
        if self.who and self.who not in _PEOPLE and self.who != head and _plural(self.who) != head:
            if self.who in ("name", "names"):
                if self.kind not in ("roster", "list", "lineup"):
                    return False
            elif not (self.who in {"musician", "musicians"} and self.kind in _MUSIC
                      and head in {"players", "singers", "musicians", "instrumentalists"}):
                return False
        if self.action in _BELONG or not self.action:
            return True
        if self.action == "performed" and self.kind in _MUSIC | {"cast", "troupe", "production", "show"}:
            return head in {"players", "singers", "musicians", "dancers", "actors", "performers"}
        if self.action == "rode" and head == "cyclists":
            return self.kind in {"team", "squad", "race", "club", "event"}
        return _ACTIVITY.get(self.action) == head


def _constraint(text, kind=""):
    """Bind 'both' or an exclusive 'one' to a local, explicit kind."""
    if m := _NEITHER.fullmatch(text):
        named = _PLURALS.get(m["kind"])
    elif m := _SINGLE.fullmatch(text) or _EXCLUSIVE.fullmatch(text) or _AT_MOST.fullmatch(text):
        named = m["kind"] or _PLURALS.get(m.groupdict().get("plural"))
    else:
        return None
    if (kind and named and named != kind) or not (kind or named):
        return None
    action = _PROGRESSIVE.get(m["action"], m["action"])
    if action in _PASSIVE:
        action = "was " + action
    return Separation(kind or named, m["who"] or "", action)


def _relationship(tail, kind):
    tail = tail.removeprefix(",").strip().removeprefix("and ").removesuffix(" at all")
    if contrast := _NONMEMBER_CONTRAST.fullmatch(tail):
        tail = "had " + contrast["tail"]
    if tail in _NO_OVERLAP:
        return Separation(kind)
    for pattern in _SHARED:
        if m := pattern.fullmatch(tail):
            return Separation(kind, m["who"])
    return _constraint(tail.removeprefix("with "), kind)


def linked(text, kind):
    """Resolve a reference to both groups only with an explicit antecedent."""
    return _constraint(text, kind) if not _UNSAFE.search(text) else None


def activity_matches(verb, head):
    return _ACTIVITY.get(_PROGRESSIVE.get(verb, verb)) == head


def _membership_claim(text):
    """Keep the participant and both names when normalizing a membership assertion."""
    if owner := _OWNER_PAIR.fullmatch(text):
        text = "the " + owner["pair"]
    if m := _DIVISION.fullmatch(text) or _FIELDED.fullmatch(text):
        if claim := _relationship(m["tail"], _PLURALS[m["kind"]]):
            return replace(claim, population=m.groupdict().get("people", ""))
        return None
    if m := _BETWEEN.fullmatch(text):
        relation = m["relation"].replace("in the membership", "in membership")
        text = f'{m["groups"]} had no {relation}'
    if m := _SINGULAR_PAIR.fullmatch(text):
        unit = re.sub(rf"\b{m['kind']}\b", _plural(m["kind"]), m["unit"], count=1)
        text = f'the {m["a"]} and {m["b"] or m["second"]} {unit} {m["first"] or m["tail"]}'
    if m := _SUBJECT.fullmatch(text):
        if not (claim := _relationship(m["tail"], _PLURALS[m["kind"]])):
            return None
        names = (m["a"], m["b"]) if m["a"] else ()
        return replace(claim, names=names, population=m["people"] or "", trade=m["trade"] or "")


def group_numbers(line):
    """Spell out group cardinalities within a prospective membership statement."""
    return _ONE_GROUP.sub("one", _TWO_GROUPS.sub("two", line))


def read(line):
    """Read one entire sentence. No free-text prefix or suffix may be discarded."""
    line = group_numbers(line)
    if m := _EXCLUSION.fullmatch(line):
        return Separation(m["kind"], m["who"] or "")
    line = re.sub(r"^(?:a|the) (?:check|review|comparison) of (?:both|the two) "
                  r"(?:rosters|lists) confirmed that ", "", line)
    if (_UNSAFE.search(line) or _NUMBER.search(re.sub(r"\b(?:two|one)\b", "", line))
            or line.count("two ") > 1):
        return None
    text = _PLACE.sub("", line, count=1)
    if m := _OPPOSITE.fullmatch(text):
        return Separation(m["kind"], m["who"] or "", names=(m["a"], m["b"]))
    if claim := _constraint(text):
        return claim
    if m := _ASSIGNMENT.fullmatch(text):
        kind = _PLURALS[m["kind"]]
        if m["x"] and m["x"] != kind:
            return None
        return Separation(kind, m["who"], names=(m["a"], m["b"]) if m["x"] else ())
    if m := _OVERLAP.fullmatch(text) or _MUTUAL.fullmatch(text):
        return Separation(_PLURALS[m["kind"]], m["who"] or "")
    if m := _DISJOINT.fullmatch(text):
        return Separation(_PLURALS[m["kind"]])
    if claim := _membership_claim(text):
        return claim
    if m := _NAMED.fullmatch(text):
        if claim := _relationship(m["tail"], _PLURALS[m["kind"]]):
            return Separation(claim.kind, claim.who, claim.action, (m["a"], m["b"]))
        return None
    if m := _DUAL.fullmatch(text) or _SIMPLE.fullmatch(text):
        return _relationship(m["tail"], _PLURALS[m["kind"]])


# These descriptions identify the groups but cannot establish that their
# members are distinct. Check them only after a separate membership claim.
_ARTICLE = r"(?:(?:a|an|one|the|another|the other) )?"
_NAMED_PAIR = re.compile(rf"{_VENUE}{_ARTICLE}(?P<a>{_NAME}) (?P<kind>{KIND}) "
                         rf"and {_ARTICLE}(?P<b>{_NAME}) (?P=kind)")
_FOR_ROLES = re.compile(rf"{_VENUE}{_ARTICLE}(?P<kind>{KIND}) (?:of|for) (?:the )?(?P<a>{_NAME}) and "
                        rf"{_ARTICLE}(?:(?P=kind) )?(?:of|for) (?:the )?(?P<b>{_NAME})")
_ROLE_PAIR = re.compile(rf"(?:the )?(?P<a>{_NAME}) and (?:the )?(?P<b>{_NAME}) "
                        rf"(?:{ACTIVITY}|served|worked|competed|participated|met|were|were assigned) "
                        rf"(?:in|on|for|to) (?:separate|different|two) (?P<kind>{_PLURAL})")
_PLACEMENT = re.compile(rf"(?:the )?(?P<a>{_NAME}) (?P<verb>served|worked|met|were|competed|played|"
                        rf"were assigned) (?:in|on|to|for) one (?P<kind>{KIND}) and "
                        rf"(?:the )?(?P<b>{_NAME}) (?P=verb) (?:in|on|to|for) (?:another|the other)(?: (?P=kind))?")
_SPECIALTY = re.compile(rf"one (?P<kind>{KIND}) (?P<verb>performed|played|taught|covered|handled|studied) "
                        rf"(?P<a>{_NAME}) and the other(?: (?P=kind))? (?P=verb) (?P<b>{_NAME})")
_TWO = re.compile(rf"{_VENUE}two {_DESCRIPTOR}(?P<kind>{_PLURAL})(?: (?:to|at) (?:a|the|an) {_NAME})?")
_PAIRED = re.compile(rf"{_VENUE}(?:the )?(?P<a>{_NAME}) and (?:the )?(?P<b>{_NAME}) (?P<kind>{_PLURAL})")


def describes(line, kind, roles):
    """Consume a heading only when its type and both labels match the counts."""
    wording = re.sub(r"\b(?:the other|another)\b", "one", line)
    if _UNSAFE.search(wording) or _NUMBER.search(re.sub(r"\b(?:one|two)\b", "", line)):
        return False
    text = _PLACE.sub("", line, count=1)
    if m := _TWO.fullmatch(text):
        return kind == _PLURALS[m["kind"]]
    for pattern in (_FOR_ROLES, _NAMED_PAIR, _ROLE_PAIR, _PLACEMENT, _SPECIALTY, _TWO_WAYS, _PAIRED):
        if not (m := pattern.fullmatch(text)):
            continue
        named = _PLURALS.get(m["kind"], m["kind"])
        if named != kind or (pattern is _TWO_WAYS and m["x"] != kind):
            continue
        expected = roles
        if pattern in (_NAMED_PAIR, _SPECIALTY, _TWO_WAYS, _PAIRED):
            expected = {role.rpartition(" ")[0] for role in roles}
        if {m["a"], m["b"]} == expected:
            return True
    return False
