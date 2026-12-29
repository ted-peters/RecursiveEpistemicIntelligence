"""Existential questions about named people in one group at one instant.

A fact is an observation, not an interval. Only a complete roster or an
explicit size fully accounted for by named people can close a group.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re

from .quantities import parse_count


# Keep names case sensitive. In particular, don't read "neither" as a name.
_NAME = r"(?-i:[A-Z][a-zA-Z'-]{0,30})"
_PAIR = rf"{_NAME}(?: and {_NAME})?"
_WORD = r"(?!(?:at|and|but)\b)[a-z][a-z'-]{0,26}"
_LABEL = rf"{_WORD}(?: {_WORD}){{0,4}}"
_TIME = rf"(?:\d{{1,2}}(?::\d{{2}})?(?: ?[ap]m)?|{_WORD}(?: (?!that\b){_WORD}){{0,4}})"
_GROUP = rf"(?:the )?(?P<group>{_LABEL})"
_IN = r"(?:on board|aboard|on|in|(?:a |an )?(?:member|members) of)"
_QUESTION = re.compile(
    rf"(?:at (?P<prefix>{_TIME}), )?did (?:anyone|anybody|someone|any|at least one(?: person)?) "
    rf"{_IN} {_GROUP}(?: at (?P<during>{_TIME}))? know(?: then| at (?P<after>{_TIME}))? "
    r"(?:that |(?=the |a |an ))(?P<topic>[\w '’:-]{2,150})\?", re.I)
_PREFIX = re.compile(rf"at ({_TIME})(?:, | (?={_NAME} (?:was|were|knew|did|and) ))(.+)", re.I)
_SUFFIX = re.compile(rf"(.+?) at ({_TIME})", re.I)
_HEAD = re.compile(rf"(only )?(she|he|neither(?: of them)?|both(?: of them)?|they|{_PAIR}) (alone )?(.+)", re.I)
_ROLE = re.compile(
    rf"(?:was|were|is|are) (?P<negative>not )?(?P<both>both )?"
    rf"(?P<complete>the only (?:people |person |(?:two )?members? )(?:who were )?)?"
    rf"(?P<link>{_IN}|of) (?P<joint>both )?{_GROUP}(?: (?:and|but) (?P<exclude>not )?(?:{_IN} )?(?:the )?"
    rf"(?P<second>{_LABEL}))?", re.I)
_MOVE = re.compile(rf"(?P<action>(?:moved|transferred|switched) to|joined|left) {_GROUP}", re.I)
_UNCERTAIN_ROLE = re.compile(rf"(?:may|might) have been {_IN} {_GROUP}", re.I)
_COUNT = re.compile(rf"(exactly )?([a-z]+|\d{{1,3}}) (?:(?:people|members) were|(?:person|member) was) "
                    rf"(?:still )?{_IN} {_GROUP}", re.I)
_KNOW = re.compile(
    rf"(?:(?P<complete>was the (?:only|sole) (?:person|one)|were the only (?:people|ones)) who )?"
    rf"(?P<verb>knew|knows|did not know|didn't know|had no idea) (?:at (?P<time>{_TIME}) )?"
    rf"(?P<fact>(?:that |the |a |an ).+|it)", re.I)
# These tokens indicate an unparsed condition, qualifier or second assertion.
_UNSAFE = re.compile(r"\b(?:or|if|when|unless|before|after|later|earlier|until|since|by|during|"
                     r"maybe|possibly|perhaps|reportedly|allegedly|probably|would|could)\b", re.I)
_EXTRA = re.compile(r"\b(?:and|but|not|both|only|at|in|on|was|were|knew|did|know|then|no|never|"
                    r"except|who|either|former|nor|neither|instead|without|tomorrow|ago|previously)\b", re.I)


class _Unsupported(ValueError):
    """The account cannot safely be represented by this reader."""


def _label(value):
    if not value or _EXTRA.search(value) or _UNSAFE.search(value):
        raise _Unsupported
    return value.casefold()


def _store(table, key, value):
    if table.setdefault(key, value) != value:
        raise _Unsupported


def _time(value):
    label = _label(value)
    # Unqualified hours are comparable to each other, never to a guessed AM or PM.
    n = parse_count(label.removesuffix(":00"))
    if n is not None and 1 <= n <= 12:
        return str(n)
    return label


@dataclass
class _Account:
    topic: str
    roles: dict = field(default_factory=dict)       # (time, role, name) -> yes/no
    knowledge: dict = field(default_factory=dict)   # (time, name) -> yes/no
    knowers: dict = field(default_factory=dict)     # time -> exhaustive set for this fact
    rosters: dict = field(default_factory=dict)     # (time, role) -> complete set
    sizes: dict = field(default_factory=dict)
    minima: dict = field(default_factory=dict)
    possible_roles: set = field(default_factory=set)
    last_names: tuple = ()
    anchor: str = ""
    introduced: bool = False

    def _members(self, names, when, role, positive, complete=False):
        group = _label(role)
        if group.startswith("that "):
            # Only a single matching antecedent can license "that team".
            prior = {g for t, g, p in self.roles if g == group[5:] or g.endswith(" " + group[5:])}
            if len(prior) != 1:
                raise _Unsupported
            group = prior.pop()
        key = (when, group)
        for name in names:
            _store(self.roles, (*key, name), positive)
        if complete:
            if not positive:
                raise _Unsupported
            _store(self.rosters, key, frozenset(names))

    def _role(self, role, names, when, neither, only):
        complete = only or role["complete"]
        negative = neither or role["negative"]
        if neither and role["negative"]:
            raise _Unsupported
        if role["link"].lower() == "of" and not role["complete"]:
            raise _Unsupported
        if role["complete"] and "two " in role["complete"] and len(names) != 2:
            raise _Unsupported
        if role["second"]:
            if complete or negative or (role["joint"] and role["exclude"]):
                raise _Unsupported
            self._members(names, when, role["second"], not role["exclude"])
        elif role["joint"] or (role["both"] and len(names) != 2):
            raise _Unsupported
        self._members(names, when, role["group"], not negative, complete)

    def _assertion(self, body, names, neither, only, prefix):
        # Pull trailing time off a predicate, never off the embedded topic.
        if body.endswith(" then") and not body.casefold().endswith(" " + self.topic):
            if not self.anchor:
                raise _Unsupported
            body = body[:-5]
        if (not body.casefold().endswith(" " + self.topic) and (suffix := _SUFFIX.fullmatch(body))):
            if prefix:
                raise _Unsupported
            body, when = suffix[1], _time(suffix[2])
            # Resolve a short reference to the current event, never across days.
            if self.anchor == "the " + when or re.fullmatch(
                    r"the (?:mon|tues|wednes|thurs|fri|satur|sun)day " + re.escape(when), self.anchor):
                when = self.anchor
        else:
            when = prefix or self.anchor
        knowledge = _KNOW.fullmatch(body)
        if knowledge and knowledge["time"]:
            if prefix or when != self.anchor:
                raise _Unsupported
            when = _time(knowledge["time"])
        if not when:
            raise _Unsupported
        if role := _ROLE.fullmatch(body):
            self._role(role, names, when, neither, only)
        elif not only and not neither and (move := _MOVE.fullmatch(body)):
            self._members(names, when, move["group"], move["action"].lower() != "left")
        elif not only and not neither and (possible := _UNCERTAIN_ROLE.fullmatch(body)):
            for name in names:
                self.possible_roles.add((when, _label(possible["group"]), name))
        elif knowledge:
            verb, obj = knowledge["verb"].lower(), knowledge["fact"].casefold()
            if obj.removeprefix("that ") == self.topic:
                self.introduced = True
            elif obj != "it" or not self.introduced:
                raise _Unsupported
            knows = verb in ("knew", "knows")
            if neither and not knows:
                raise _Unsupported
            if only or knowledge["complete"]:
                if not knows or neither:
                    raise _Unsupported
                _store(self.knowers, when, frozenset(names))
            for name in names:
                _store(self.knowledge, (when, name), knows and not neither)
        else:
            raise _Unsupported
        return when

    def observe(self, sentence):
        prefix = ""
        if match := _PREFIX.fullmatch(sentence):
            prefix, sentence = _time(match[1]), match[2]
        # A later headcount does not identify the people it counts.
        first, sep, rest = sentence.partition(", and ")
        if count := _COUNT.fullmatch(first):
            n = parse_count(count[2].lower())
            if not n or not prefix:
                raise _Unsupported
            key = (prefix, _label(count["group"]))
            if count[1]:
                _store(self.sizes, key, n)
            self.minima[key] = max(n, self.minima.get(key, 0))
            self.anchor, self.last_names = prefix, ()
            if not sep:
                return
            sentence = rest
        head = _HEAD.fullmatch(sentence)
        if not head:
            raise _Unsupported
        subject = head[2].lower()
        neither = subject.startswith("neither")
        if subject in {"he", "she", "they", "neither", "both", "neither of them", "both of them"}:
            if len(self.last_names) != (1 if subject in {"he", "she"} else 2):
                raise _Unsupported
            if subject in {"he", "she"} and len({p for t, g, p in self.roles} |
                                                {p for t, p in self.knowledge}) > 1:
                raise _Unsupported
            names = self.last_names
        else:
            names = tuple(head[2].split(" and "))
            if len(set(names)) != len(names) or any(n.lower() in {"nobody", "everyone", "someone",
                    "anyone", "only", "one", "none", "some", "both", "neither", "it"} for n in names):
                raise _Unsupported
        body = head[4]
        if len(names) == 1:
            body = re.sub(r",? (and|but) (?:he|she) (?=was |knew |did not know )", r" \1 ", body)
        clauses = re.split(r",? (?:and|but) (?=(?:was|were|knew|did not know|didn't know|had no idea|joined|left) )",
                           body, flags=re.I)
        only = bool(head[1] or head[3])
        if len(clauses) > 1 and (neither or only):
            raise _Unsupported
        for clause in clauses:
            self.anchor = self._assertion(clause, names, neither, only, prefix)
        self.last_names = names

    def evaluate(self, when, group):
        for (t, name), knows in self.knowledge.items():
            if t in self.knowers and knows != (name in self.knowers[t]):
                raise _Unsupported
        for key in self.sizes.keys() | self.rosters.keys():
            members = {p for (t, g, p), yes in self.roles.items() if yes and (t, g) == key}
            size = self.sizes.get(key)
            if size and max(len(members), self.minima[key]) > size:
                raise _Unsupported
            if size and len(members) == size:
                _store(self.rosters, key, frozenset(members))
            roster = self.rosters.get(key)
            if roster and (members != roster or self.minima.get(key, 0) > len(roster)
                           or size and size != len(roster)):
                raise _Unsupported
        if not self.introduced or not (any(g == group for t, g, p in self.roles)
                                       or (when, group) in self.minima):
            raise _Unsupported
        roster = self.rosters.get((when, group))
        knowers = self.knowers.get(when)
        people = sorted({p for t, g, p in self.roles} | {p for t, p in self.knowledge} |
                        {p for t, g, p in self.possible_roles})
        checks = {}
        for p in people:
            member = p in roster if roster is not None else self.roles.get((when, group, p))
            knew = p in knowers if knowers is not None else self.knowledge.get((when, p))
            checks[p] = dict(member=member, knew=knew)
        witness = next((p for p, row in checks.items() if row["member"] and row["knew"]), None)
        if witness:
            decision, reason = "YES", f"{witness} belonged to the group and knew the fact at that time."
        elif roster and all(checks[p]["knew"] is False for p in roster):
            decision, reason = "NO", "The roster is complete and every member lacked that knowledge at that time."
        elif knowers and all(checks[p]["member"] is False for p in knowers):
            decision, reason = "NO", "Everyone who knew the fact was explicitly outside the group at that time."
        elif knowers:
            decision, reason = "UNKNOWN", "The facts leave group membership open for someone who knew at that time."
        else:
            decision = "UNKNOWN"
            reason = ("The roster is complete, but at least one member's knowledge is unspecified at that time."
                      if roster else "No member is confirmed to know at that time. The roster may include others.")
        return decision, dict(time=when, group=group, topic=self.topic, reason=reason, checks=checks,
                              roster_complete=roster is not None, knowers_complete=knowers is not None,
                              witness=witness)


def solve(facts, question):
    """Decline unsupported wording or conflicts instead of treating them as absences."""
    query = _QUESTION.fullmatch(question)
    if (not query or not facts.endswith(".") or _UNSAFE.search(facts)
            or re.search(r"\b(?:and|but|or|whether|might|may)\b", query["topic"], re.I)):
        return None
    try:
        times = {_time(t) for t in (query["prefix"], query["during"], query["after"]) if t}
        if len(times) != 1:
            return None
        context = _Account(query["topic"].casefold())
        sentences = re.split(r"\.\s+", facts[:-1])
        for sentence in sentences:
            for clause in re.split(r",? (?:and|but) (?=neither (?:of them )?knew )", sentence):
                context.observe(clause)
        decision, proof = context.evaluate(times.pop(), _label(query["group"]))
        return decision, dict(proof, evidence=[s + "." for s in sentences])
    except _Unsupported:
        return None
