"""Resolve a group size, a possible subdivision and a knowledge count across sentences.

Each sentence has to fill a role. If a reference has more than one reading,
leave the account intact for the ordinary reader.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from functools import cached_property
import re

from . import activity_subgroups, compound_roles, event_groups, group_knowledge as g, unequal_groups
from .event_references import Activity, Participation, role_terms
from .local_ai_router import source_clauses
from .quantities import parse_count


_NUM = g._NUM
_LABEL = r"[a-z][a-z'’-]*(?: (?:[a-z][a-z'’-]*|[0-9]{1,3}k)){0,9}?"
_SIZE = rf"(?:exactly )?(?P<size>{_NUM})"
_PEOPLE = rf"{_SIZE} (?P<unit>{_LABEL})"
_PLACE = rf"(?P<place>{_LABEL})"
# Closed sizes only. In particular "included four" need not mean a total of four.
_TOTALS = tuple(re.compile(s) for s in (
    rf"(?:the|a|an|our) {_PLACE} (?:had|consisted of|was made up of|comprised|contained|employed) {_PEOPLE}",
    rf"{_PEOPLE} (?:made up|formed|comprised) the {_PLACE}",
    rf"(?:there (?:were|was) |(?:of|among) (?:the )?){_PEOPLE}",
    rf"{_PEOPLE} (?:were|was) (?P<location>(?:at|in|on|aboard|inside) .+)",
    rf"(?:the|a|an) {_PLACE} of {_PEOPLE}(?: (?:worked|met|gathered) (?:at|in|on) the {_LABEL})?",
    rf"{_PEOPLE} (?:worked|met|gathered) (?P<location>(?:at|in|on) .+)",
))
# Event participants form a local set. They do not supply an organization's
# full roster. Require a repeated denominator for a single event. For two
# separate groups, both references must independently select one event.
_PAST = (r"(?:[a-z]+ed|came|went|met|took|rode|ran|sat|stood|flew|slept|sang|ate|saw|"
         r"wore|left|brought|swam|bid|bought|spoke|put|gave|" + "|".join(compound_roles.IRREGULAR) + ")")
_ACTION = rf"{_PAST}(?: {_LABEL})?"
_EVENT = re.compile(rf"{_PEOPLE} (?P<action>{_ACTION})")
_FRONT_EVENT = re.compile(rf"(?:of|among|out of) (?:the |those |these )?{_PEOPLE} who (?P<action>{_ACTION})")
_RELATIVE_GROUP = re.compile(
    rf"the group (?:that|which|who) (?P<action>{_ACTION}) (?:consisted of|comprised|had) {_PEOPLE}")
_UNSAFE_ACTION = re.compile(
    r"\b(?:nearly|almost|also|already|else|just|still|again|each|separately|either|guessed|"
    r"expected|planned|wanted|needed|supposed|denied|imagined|learned|understood|noticed|"
    r"forgot|remembered|discovered|aware|told|informed|saw|selected|counted|listed|recorded)\b")
_LOC = re.compile(r"(?P<unit>.+?) (?P<location>(?:at|in|on|aboard|inside|of) (?:the )?.+)")
_BAD_LABEL = re.compile(
    r"\b(?:and|or|but|except|including|only|with|without|who|where|which|that|each|"
    r"hundreds?|thousands?|millions?|billions?|trillions?|dozens?|scores?|pairs?|"
    r"sixty|seventy|eighty|ninety|half|quarter|percent|plus|minus|roughly|almost|"
    r"at least|at most|more|fewer|about|approximately|nearly|around|over|under|"
    r"earlier|later|now|then|before|after|during|yesterday|today|tomorrow|by|"
    r"were|was|had|knew|know|of them|from|other|another|different|remaining)\b")
_PERIOD = (r"(?:at|by|before|after|during|on) (?:the )?(?:[0-9]{1,2}(?::[0-9]{2})?(?: ?[ap]m)?|"
           r"one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
           r"noon|midnight|sunrise|sunset|dawn|dusk|daybreak|closing time|opening time|roll call|"
           r"breakfast|lunch|dinner|monday|tuesday|wednesday|thursday|friday|saturday|sunday)")
_OPEN = re.compile(rf"^(?P<period>{_PERIOD}), ")
_END = re.compile(rf" (?P<period>{_PERIOD})$")
_BEFORE_TOPIC = re.compile(rf"^(?P<period>{_PERIOD}) ")
_PART = re.compile(
    rf"(?:(?:of|among) (?:the |these |those )?(?P<front>[^,]+), )?"
    rf"(?:exactly )?(?P<n>{_NUM})(?: (?P<reference>[^,]+?))?? (?:were|was) (?:a |an )?"
    rf"(?P<label>{_LABEL})(?:,? and (?:the )?(?P<rest>rest|remainder|others|(?:other )?{_NUM}) "
    rf"(?:were|was) (?:a |an )?(?P<other>{_LABEL}))?")
_INCLUDING = re.compile(rf"including (?P<exact>exactly )?(?P<n>{_NUM}) (?P<label>{_LABEL})")
_RELATIVE = re.compile(
    rf"(?:exactly )?(?P<n>{_NUM})(?: (?P<ref>of whom|of them|of those present))? "
    rf"(?P<action>{_ACTION})")
_KNOW = re.compile(
    r"(?:(?:of|among|out of|across|in the entire group of) (?P<front>[^,]+), )?"
    rf"(?P<quant>{g._BOUND} {_NUM}|just {_NUM}|{_NUM}|none|all|no one|nobody|everyone|everybody|no)"
    rf"(?: (?P<reference>[\w'’ -]+?))?? (?P<verb>knew|did not know|didn['’]t know|"
    r"(?:was|were) (?:un)?aware of) (?P<topic>.+)")
_UNSAFE = re.compile(
    r"""[;"“”<>]|\b(?:said|claimed|claims|argument|reported|supposedly|rumou?r|allegedly|"""
    r"might|possibly|apparently|according to|if|unless|believed|estimated|about to|"
    r"corrected|retracted|incorrect|not sure|pretended|perhaps|probably)\b")
_NAMED = re.compile(
    r"Did (?:(?:both (?:(?P<unit>[a-z'’-]+(?: [a-z'’-]+){0,4}) )?"
    r"(?P<pair>[A-Z][a-z]+ and [A-Z][a-z]+))|(?P<single>[A-Z][a-z]+))"
    r"(?: (?:of|from|on|in) the (?P<place>[\w'’ -]+?))? know (?P<topic>[^?]+)\?")
_MIXED_TOPIC = re.compile(r"[,;:]|\b(?:and|but|or|except|else|another|different)\b")
_EXISTENTIAL = re.compile(
    r"^(?:was|were) there (?P<subject>[\w'’-]+(?: [\w'’-]+){0,14}?) who "
    r"(?P<verb>knew|did not know|didn['’]t know) (?P<topic>[^?]+)\?$", re.I)
_HALF = re.compile(r"^did (more|less|fewer) than half of ", re.I)
_NUMBER_QUESTION = re.compile(
    rf"^was the number of (?P<group>{_LABEL}) who (?P<verb>knew|did not know|didn['’]t know) "
    rf"(?P<topic>[^?]+) (?P<quant>{g._BOUND} {_NUM})\?$", re.I)
_TRUTH_QUESTION = re.compile(
    r"was it true that (?P<group>[\w'’ -]+?) (?P<verb>knew|did not know|didn['’]t know) (?P<topic>[^?]+)\?", re.I)
_FRONT_QUESTION = re.compile(r"(?:among|of|out of) (?:the )?([^,?]+), ((?:did|were there|was there) .+\?)", re.I)
_GROUP_INCLUDED = re.compile(
    rf"(?:the|this|that) group of ({_NUM}) (?:included|contained|had) exactly ({_NUM}) ({_LABEL})")
_ACCOUNTED = re.compile(rf"({_LABEL}) accounted for exactly ({_NUM}) (of (?:the|these|those) {_NUM} {_LABEL})")
_INCLUDED = re.compile(
    rf"(?:(?P<place>(?:at|in|on) {_LABEL}), )?the (?P<roster>{_NUM} {_LABEL}) "
    rf"(?:included|contained) exactly (?P<n>{_NUM}) (?P<subgroup>{_LABEL})")
_FULL_GROUP = re.compile(rf"of (?:the |that )(?:full |entire |whole )?group of ({_NUM})")
_CHANGE = re.compile(rf"((?:the|a|an) (?P<subject>{_LABEL}) (?:had |has )?changed), and (?P<count>.+)")
_STATE = re.compile(rf"((?:the|a|an) (?P<subject>{_LABEL}) (?:was|is|had been|has been) {_LABEL}), and (?P<count>.+)")
_QUALIFIED_CHANGE = re.compile(
    r"\b(?:may|could|would|should|will|might|must|can|possibly|almost|nearly|barely|"
    r"supposed|expected|appears|seems|seemed|is|has|have|to|likely|reportedly|[a-z]+ly)\b")


def _forms(label):
    """Small plural alternations for 'one pilot' vs 'the pilots'."""
    forms = {label}
    if label == "people":
        forms.add("person")
    elif label == "person":
        forms.add("people")
    elif label.endswith("ies"):
        forms.add(label[:-3] + "y")
    elif label.endswith("s") and not label.endswith(("ss", "us", "is")):
        forms.add(label[:-1])
    elif not label.endswith(("s", "crew", "staff", "personnel")):
        forms.add(label + "s")
    return forms


def _clean_label(label):
    return (re.fullmatch(_LABEL, label) and not _BAD_LABEL.search(label)
            and not g._NUMBER.search(label) and not g._INDIRECT.search(label))


def _action(text):
    return _clean_label(text) and not _UNSAFE_ACTION.search(text) and not _END.search(text)


def _unpack(text):
    return re.sub(r"^(?:of )?(?:all )?(?:the |these |those )?(?:entire )?", "", text)


@dataclass(frozen=True)
class Population:
    size: int
    unit: str
    location: str = ""
    organization: str = ""
    event: str = ""

    @cached_property
    def activity(self):
        return Activity.parse(self.event) if self.event else None

    @cached_property
    def participation(self):
        if self.activity and self.unit == "people":
            return Participation.from_action(self.event, self.activity.roles, self.organization)
        return None

    def references(self, label):
        """A count of workers in a room is not a count of everybody in it."""
        forms = _forms(label)
        names = forms.copy()
        if self.activity:
            names.update(self.activity.aliases(self.unit, _forms(self.unit), label, forms))
            # Keep event membership on a known subset, without turning a local
            # count of participants into the entire roster of a venue.
            if member := self.participation:
                names.update(member.references({member.role}, forms, label == self.unit))
        if self.location and not self.event:
            names.update(f"{f} {self.location}" for f in forms)
            if label == "people":
                names.add(self.location)
                names.add("people present")
        # A fronted venue can qualify an action without making its subjects
        # participants, e.g. "At the relay, six people registered."
        if self.organization and not self.event:
            place = self.organization
            names.update(event_groups.references(place, self.unit, _forms(self.unit), forms, label == self.unit))
            for f in forms:
                names.update(f"{f} {prep} the {place}" for prep in ("of", "on", "in"))
                names.add(f"{place} {f}")
                if label == "members" and " " in place:
                    names.add(f"{place.split()[-1]} {f}")
            if label == self.unit and label in ("people", "members"):
                names.update(f"{prep} the {place}" for prep in ("on", "in"))
        if label.startswith("who "):
            names = {f"{f} {label}" for f in _forms(self.unit)}
            if self.activity:
                heads = _forms(self.unit) | {role + "s" for role in self.activity.roles}
                if subgroup := Activity.parse(label[4:]):
                    names.update(f"{head} {suffix}" for head in heads for suffix in subgroup.qualifiers)
            if self.location and not self.event:
                names.add(f"{self.location} {label}")
                names.update(f"{f} {self.location} {label}" for f in _forms(self.unit))
            if label.startswith("who worked the ") and label.endswith(" shift"):
                names.add("on " + label.removeprefix("who worked "))
        return names

    def matches(self, reference, label, size):
        ref = _unpack(reference)
        if m := g._NUMBER.match(ref):
            if parse_count(m[0]) != size:
                return False
            ref = ref[m.end():].strip()
            if not ref:
                return label == self.unit
        ref = re.sub(r"\bthe entire ", "the ", ref)
        return ref in self.references(label)


def _roster(group):
    if (group and group.size and _clean_label(group.name) and _clean_label(group.role)
            and (not group.description or _clean_label(group.description))
            and not _UNSAFE_ACTION.search(group.name) and not _UNSAFE_ACTION.search(group.role)):
        return Population(group.size, group.role, organization=group.name)
    return None


def _population(text):
    text = re.sub(r" (?:in total|altogether|total)$", "", text)
    text = text.removeprefix("a total of ")
    unwrapped = text.removeprefix("a group of ")
    if unwrapped != text and _EVENT.fullmatch(unwrapped):
        text = unwrapped
    # Preserve the verb in "Of the ten people who entered the raffle, ...".
    if front := _FRONT_EVENT.fullmatch(text) or _RELATIVE_GROUP.fullmatch(text):
        text = f"{front['size']} {front['unit']} {front['action']}"
    for pattern in _TOTALS:
        if not (match := pattern.fullmatch(text)):
            continue
        groups = match.groupdict()
        n = parse_count(match["size"])
        unit = match["unit"]
        place = groups.get("place") or ""
        location = groups.get("location") or ""
        if unit == "people" and location and not re.search(r"\b(?:were|was) ", text):
            continue
        if not (location or place) and (located := _LOC.fullmatch(unit)):
            unit, location = located.groups()
        location = re.sub(r"^(\w+) an? ", r"\1 the ", location)
        if (n and _clean_label(unit) and (not place or _clean_label(place))
                and (not location or _clean_label(location))):
            return Population(n, unit, location, place)
    if event := _EVENT.fullmatch(text):
        n = parse_count(event["size"])
        action = event["action"]
        if n and _clean_label(event["unit"]) and _action(action):
            location = re.search(r"\b(?:at|on|in|aboard) the .+$", action)
            return Population(n, event["unit"], location[0] if location else "", event=action)
    return _roster(event_groups.single(text))


def _partition(text, population):
    """Accept one explicit subset, or a partition that accounts for the rest."""
    prefix = f"the {population.organization} included "
    if population.organization and not population.event and text.startswith(prefix):
        if population.unit not in {"people", "members"}:
            return None
        text = "including " + text[len(prefix):]
    text = text.removeprefix("of whom ")
    # In "two were guides and the rest were not", the omitted predicate
    # repeats the same role. It supplies no second subgroup name.
    text = re.sub(r",? and the (?:rest|others) (?:were not|weren['’]t)$", "", text)
    if relative := _RELATIVE.fullmatch(text):
        if relative["ref"] == "of those present" and not population.location:
            return None
        n = parse_count(relative["n"])
        if 0 < n <= population.size and _action(relative["action"]):
            return {"who " + relative["action"]: n}, False
        return None
    match = _PART.fullmatch(text) or _INCLUDING.fullmatch(text)
    if not match:
        return None
    data = match.groupdict()
    pronouns = ("them", "these", "those", "of these", "of those", "of them", "of whom")
    for ref in (data.get("front"), data.get("reference")):
        if ref in ("these people", "those people", "of these people", "of those people"):
            continue
        if ref and ref not in pronouns and not population.matches(ref, population.unit, population.size):
            return None
    n = parse_count(match["n"])
    if not 0 < n <= population.size:
        return None
    parts = {match["label"]: n}
    if other := data.get("other"):
        rest = data["rest"]
        remaining = population.size - n
        if (not remaining or other in parts or
                (rest not in ("rest", "remainder", "others")
                 and parse_count(rest.removeprefix("other ")) != remaining)):
            return None
        parts[other] = remaining
    seen = population.references(population.unit)
    for label in parts:
        if not _clean_label(label) or seen.intersection(population.references(label)):
            return None
        seen.update(population.references(label))
    return parts, match.re is _INCLUDING and not data["exact"]


def _structure(lines, periods):
    """Bind a complete total and optional subgroup before resolving a count."""
    first, comma, split = lines[0].partition(", ")
    total = None
    if comma and first.startswith(("at ", "in ", "on ", "aboard ", "during ")):
        # The first comma introduces the population, not its partition.
        intro, comma, split = split.partition(", ")
        name = re.sub(r"^(?:the |an? )", "", first.partition(" ")[2])
        if (_clean_label(name) and (people := _population(intro))
                and people.unit == "people" and people.activity):
            # Keep both "people" and the inferred role available as antecedents.
            total = Population(people.size, people.unit, organization=name, event=people.event)
        first += ", " + intro
    if m := _END.search(first):
        periods.add(m["period"])
        first = first[:m.start()]
    if first.startswith(("of ", "among ", "out of ")) and not comma:
        return None
    total = total or _population(first)
    if not total or (comma and len(lines) != 1):
        return None
    if not comma and len(lines) == 1:
        return total, {}, False
    split = split.removeprefix("and ") if comma else lines[1]
    if not (parts := _partition(split, total)):
        return None
    sizes, partial = parts
    return total, sizes, partial


def _knowledge(text, pop, divided, *, parallel=False, complete_tally=False):
    """Read the *whole* group's count. Avoid a dangling 'them' after a subset."""
    if "," in text:
        front, _, rest = text.partition(", ")
        if ((pop.organization and not pop.event and front in Participation(pop.unit, pop.organization).locations())
                or (pop.participation and front in pop.participation.locations())):
            text = rest
    claim = _KNOW.fullmatch(text)
    if not claim:
        return None
    ref = claim["reference"] or ""
    if pop.event and not parallel and not g._NUMBER.match(_unpack(claim["front"] or ref)):
        return None
    if claim["front"]:
        front = claim["front"]
        collective = pop.unit.removesuffix(" members")
        by_members = (collective != pop.unit and front == "the entire " + collective
                      and ref in ("", "people", "members", pop.unit))
        if not by_members and (ref or not pop.matches(front, pop.unit, pop.size)):
            return None
    elif ref in ("", "of them", "of those", "of these"):
        if divided:
            return None
    elif not pop.matches(ref, pop.unit, pop.size):
        return None
    quant = re.sub(r"^just ", "exactly ", claim["quant"])
    if complete_tally and g._NUMBER.fullmatch(quant):
        quant = "exactly " + quant
    bare = bool(g._NUMBER.fullmatch(quant))
    # An unqualified cardinal may only be a lower bound. Do not use it to
    # rule out a larger number, or return UNKNOWN when precision matters.
    test = g.Test("at least", parse_count(quant)) if bare else g._test(quant)
    try:
        bounds = test.bounds(pop.size)
    except ValueError:
        return None
    if g._negative(claim["verb"]):
        bounds = bounds.complement()
    return bounds, claim["topic"], bare


_OTHERS = re.compile(
    rf"(?:(?:another |a (?:different|separate|disjoint) group of )(?P<size>{_NUM})(?: people)?|"
    rf"(?P<n>{_NUM}) (?:others|other people|different people|more people)) (?P<action>{_ACTION})")
_EACH = re.compile(
    rf"(?:in each (?P<which>group|race|event), |each (?P<kind>group|race|event) (?:had|included|contained) )?"
    rf"(?P<exact>exactly )?(?P<n>{_NUM})(?: (?:people )?in each (?P<unit>group|race|event))?"
    rf"(?P<link> were| was)? (?P<label>{_LABEL})")


def _activity_pair(lines):
    """Resolve a pair introduced through the actions of two sets of people."""
    if len(lines) == 3:
        pair = re.split(r",? (?:and|while|but) ", lines[0])
    elif len(lines) == 4:
        pair = lines[:2]
    else:
        return None
    if len(pair) != 2 or not (others := _OTHERS.fullmatch(pair[1])):
        return None
    first = _population(pair[0])
    second = _population(f"{others['size'] or others['n']} people {others['action']}")
    if (not first or not second or first.unit != "people" or first.size != second.size
            or not first.activity or not second.activity or first.event == second.event):
        return None
    each = _EACH.fullmatch(lines[-2])
    if not each or sum(bool(each[k]) for k in ("which", "unit", "kind")) != 1:
        return None
    if bool(each["kind"]) == bool(each["link"]) or (each["kind"] and not each["exact"]):
        return None
    if "race" in each.groups() and any(not re.search(r"\b(?:race|marathon|\d+k)\b", p.event)
                                       for p in (first, second)):
        return None
    return first, second, each["label"], parse_count(each["n"])


def _unequal(lines, asked):
    selected = unequal_groups.resolve(lines, _unpack(asked), _forms)
    if not selected:
        return None
    observed, target = selected.observed, selected.target
    if any(not _clean_label(name) or _UNSAFE_ACTION.search(name)
           for r in selected.groups for name in (r.label, r.role)):
        return None
    source = Population(observed.size, observed.role)
    pop = Population(target.size, target.role)
    if not (knowledge := _knowledge(selected.claim, source, True, parallel=True)):
        return None
    bounds, topic, bare = knowledge
    scope = dict(observed_population=asdict(source), observed_bounds=asdict(bounds),
                 same_population=observed == target, relative_group=selected.cue,
                 rosters=[asdict(r) for r in selected.groups], question_reference=asked)
    if observed != target:
        bounds = g.Bounds(target.size, 0, target.size)
    return pop, {target.label: target.part}, (bounds, topic, bare), scope, selected.index


def _parallel(lines, asked):
    """Require the observation and question to select one event apiece."""
    if activities := _activity_pair(lines):
        first, second, label, size = activities
    elif grouped := event_groups.grouped(lines[:-1]):
        named, (label, size) = grouped
        first, second = map(_roster, named)
        if not first or not second:
            return None
    else:
        return None
    if not _clean_label(label) or not 0 < size <= first.size:
        return None
    observations, targets = [], []
    for pop in (first, second):
        if pop.references(pop.unit) & pop.references(label):
            return None
        if pop.matches(asked, label, size):
            targets.append(pop)
        if claim := _knowledge(lines[-1], pop, True, parallel=True):
            observations.append((pop, claim))
    if len(targets) != 1 or len(observations) != 1:
        return None
    source, (bounds, topic, bare) = observations[0]
    target = targets[0]
    scope = dict(observed_population=asdict(source), observed_bounds=asdict(bounds),
                 same_event=source == target)
    if source.organization and first.organization == second.organization:
        scope.update(same_event=True, same_population=source == target)
    if source != target:
        bounds = g.Bounds(target.size, 0, target.size)
    return target, {label: size}, (bounds, topic, bare), scope


def _subject(topic):
    match = _BEFORE_TOPIC.match(topic.lower())
    fact = g._topic(topic[match.end():] if match else topic)
    # Keep both the attribute and the person, e.g. "the coach's name".
    fact = re.sub(r"^the ([a-z-]+)['’]s (name|age|address|birthday)$", r"the \2 of the \1", fact)
    return match["period"] if match else "", fact


def _question(text):
    """Normalize alternative polar forms while keeping the whole predicate."""
    if front := _FRONT_QUESTION.fullmatch(text):
        tail = front[2]
        if exists := _EXISTENTIAL.fullmatch(tail):
            verb = "not know" if g._negative(exists["verb"]) else "know"
            tail = f"Did {exists['subject']} {verb} {exists['topic']}?"
        rest = g._QUESTION.fullmatch(tail)
        if not rest:
            return None, False
        if rest["group"]:
            text = f"Did {rest['quant']} {rest['group']} among the {front[1]} {rest['verb']} {rest['topic']}?"
        else:
            text = f"Did {rest['quant']} of the {front[1]} {rest['verb']} {rest['topic']}?"
    if text.lower().startswith("was the number of "):
        text = re.sub(rf" greater than ({_NUM})\?$", r" more than \1?", text, flags=re.I)
    if count := _TRUTH_QUESTION.fullmatch(text):
        verb = "not know" if g._negative(count["verb"]) else "know"
        text = f"Did {count['group']} {verb} {count['topic']}?"
    elif count := _NUMBER_QUESTION.fullmatch(text):
        verb = "not know" if g._negative(count["verb"]) else "know"
        text = f"Did {count['quant']} {count['group']} {verb} {count['topic']}?"
    text = re.sub(r"^did both (?:(?:of )?the )?", "Did all two ", text, flags=re.I)
    text = re.sub(r"^did either of the ", "Did any of the ", text, flags=re.I)
    if exists := _EXISTENTIAL.fullmatch(text):
        subject = re.sub(r"^(?:a|an) ", "any ", exists["subject"], flags=re.I)
        verb = "not know" if g._negative(exists["verb"]) else "know"
        text = f"Did {subject} {verb} {exists['topic']}?"
    if re.match(r"^(?:was|were) ", text, re.I):
        text = re.sub(r"\b((?:un)?aware) that ", r"\1 of that ", text, count=1, flags=re.I)
    half = _HALF.match(text)
    if half:
        text = "Did a majority of " + text[half.end():]
    return g._QUESTION.fullmatch(text), bool(half and half[1].lower() != "more")


def _projection(bounds, minimum_size, maximum_size, test, negative):
    """A list introduced by 'including' may leave more members unnamed.

    The smallest feasible count occurs at the minimum size. The largest
    occurs at the maximum. Universal questions count exceptions instead.
    """
    variable = minimum_size != maximum_size
    if variable and test.kind == "majority":
        return None
    if variable and test.kind in {"all", "all but"}:
        test = g.Test("exactly", test.value)
        negative = not negative
    source = bounds.complement() if negative else bounds
    small = source.subset(minimum_size)
    large = source.subset(maximum_size)
    envelope = g.Bounds(maximum_size, small.minimum, large.maximum)
    decision = envelope.decide(test)
    # Decline an answer that changes if the list was intended as exhaustive.
    if variable and decision != small.decide(test):
        return None
    target = asdict(envelope)
    if variable:
        target.pop("size")
        target.update(minimum_size=minimum_size, maximum_size=maximum_size)
    return decision, dict(test=asdict(test), target=target, counted_uninformed=negative)


def _named_count(clauses, query):
    """Connect a complete named roster, a separately stated total and individual evidence."""
    first = clauses[0]
    if roster := g._roster(first):
        match, members = roster
        if not match["size"] or match["link"].lower() == "included":
            return None
        unit, _, place = match["group"].lower().partition(" of the ")
        if not _clean_label(unit) or (place and not _clean_label(place)):
            return None
        pop = Population(parse_count(match["size"].lower()), unit, organization=place)
    else:
        text, marker, names = first[:-1].partition(" named ")
        if not marker or not (pop := _population(text.lower())):
            return None
        members = g._names(names)
    if not members or pop.size != len(members):
        return None
    if ((query["place"] and query["place"].lower() != pop.organization)
            or (query["unit"] and query["unit"] != pop.unit)):
        return None
    selection = g._names(query["pair"] or query["single"])
    if not selection or not selection <= members:
        return None
    knowledge = _knowledge(clauses[1][:-1].lower(), pop, False)
    if not knowledge:
        return None
    bounds, content, bare = knowledge
    topic = g._topic(content)
    if bare or topic != g._topic(query["topic"]) or _BEFORE_TOPIC.match(topic) or _MIXED_TOPIC.search(topic):
        return None
    detail = dict(source=clauses[1], population=asdict(pop), evidence=[first, *clauses[2:]],
                  bounds=asdict(bounds), topic=topic)
    target = g.project_members(clauses[2:], members, topic, selection, bounds, detail)
    if not target:
        return None
    test = g.Test("all")
    detail.update(test=asdict(test), target=asdict(target), uninformed_question=False)
    return target.decide(test), detail


def _observation(text):
    """Keep a fronted venue or a single explicit antecedent of 'knew it'."""
    place = fact = ""
    if change := _CHANGE.fullmatch(text) or _STATE.fullmatch(text):
        fact, text = change[1], change["count"]
        if (not _clean_label(change["subject"]) or _QUALIFIED_CHANGE.search(change["subject"])
                or _MIXED_TOPIC.search(fact) or g._INDIRECT.search(fact)):
            return None
    elif text.startswith(("at ", "in ", "on ")) and ", " in text:
        place, _, text = text.partition(", ")
    if not (claim := _KNOW.fullmatch(text)):
        return None
    if fact:
        if claim["topic"] not in ("it", "this", "that", "about it"):
            return None
        text = text[:claim.start("topic")] + "that " + fact
    elif claim["topic"] in ("it", "that", "this", "about it", "about the change"):
        return None
    return claim, text, place, fact


def _roster_intro(lines):
    """Split a separate roster from its division, consuming all prose."""
    if len(lines) == 2:
        return event_groups.single(lines[0]), lines[1]
    if included := _INCLUDED.fullmatch(lines[0]):
        place = included["place"]
        roster = event_groups.single(included["roster"] + (" " + place if place else ""))
        if roster:
            return roster, f"exactly {included['n']} of them were {included['subgroup']}"
    first, comma, rest = lines[0].partition(", ")
    if comma and first.startswith(("at ", "in ", "on ")):
        head, comma, rest = rest.partition(", ")
        first += ", " + head
    if comma and not first.startswith(("of ", "among ", "out of ")):
        if roster := event_groups.single(first):
            return roster, rest.removeprefix("and ")
    return None, lines[0]


def _expand_head(text, match, pop):
    """Only an exact repeated population size licenses the short role noun."""
    head = pop.unit.split()[-1]
    for key in ("front", "reference"):
        ref = match[key]
        if ref and (group := _FULL_GROUP.fullmatch(ref)) and parse_count(group[1]) == pop.size:
            return text[:match.start(key)] + f"of the {pop.size} {pop.unit}" + text[match.end(key):]
        if ref and (m := g._NUMBER.match(short := _unpack(ref))):
            if parse_count(m[0]) == pop.size and short[m.end():].strip() == head:
                end = match.end(key)
                return text[:end - len(head)] + pop.unit + text[end:]
    return text


def _coordinated_counts(lines):
    """A division and observation may share one explicit roster and sentence."""
    if len(lines) != 2 or not event_groups.single(lines[0]):
        return None
    pair = re.split(r",? and (?=exactly )", lines[1])
    if len(pair) != 2:
        return None
    first, second = pair
    if _PART.fullmatch(first) and _KNOW.fullmatch(second):
        return [lines[0], first, second]
    # Only a fronted total licenses the second count here. Otherwise it
    # could be referring to a subset of the people who knew.
    if (claim := _KNOW.fullmatch(first)) and claim["front"] and _PART.fullmatch(second):
        if re.fullmatch(rf"(?:those|these|the) {_NUM}", claim["front"]):
            return [lines[0], second, first]
    return None


def _roster_context(lines, asked):
    """Resolve a single role shared by a division and a knowledge statement.

    The first explicit roster can occur inside either statement. A later
    division must point back to the whole group, not just 'them' after a
    count of knowers. Avoid trying permutations of unconsumed sentences.
    """
    if len(lines) not in (2, 3) or any("a group of " in line for line in lines):
        return None
    combined = _coordinated_counts(lines)
    lines = combined or lines
    claims = [(i, observation) for i, line in enumerate(lines) if (observation := _observation(line))]
    if len(claims) != 1:
        return None
    index, (claim, text, place, fact) = claims[0]
    remaining = lines[:index] + lines[index + 1:]
    roster, division = _roster_intro(remaining)
    if account := _ACCOUNTED.fullmatch(division):
        division = f"exactly {account[2]} {account[3]} were {account[1]}"
    part = _PART.fullmatch(division)
    included = _GROUP_INCLUDED.fullmatch(division)
    if not (part or included) or (part and part["other"]):
        return None
    if (len(remaining) == 2 and not roster) or (roster and index == 0):
        return None
    if not roster:
        # Never infer the roster from a later sentence or the question.
        first = part if index else claim
        if not first or (first["front"] and first["reference"]):
            return None
        ref = _unpack(first["front"] or first["reference"] or "")
        if not g._NUMBER.match(ref):
            return None
        roster = event_groups.single(ref + (" " + place if not index and place else ""))
    if not (pop := _roster(roster)) or "participants" not in role_terms(pop.unit):
        return None
    if place and place not in Participation(pop.unit, pop.organization).locations():
        return None
    if included:
        if parse_count(included[1]) != pop.size:
            return None
        division = f"exactly {included[2]} of the {pop.size} {pop.unit} were {included[3]}"
    else:
        if index != len(lines) - 1:
            ref = _unpack(part["front"] or part["reference"] or "")
            if not g._NUMBER.match(ref):
                return None
        division = _expand_head(division, part, pop)
    if not (parts := _partition(division, pop)):
        return None
    sizes, partial = parts
    label = next(iter(sizes))
    if partial or label.startswith("who ") or label.split()[-1] == pop.unit.split()[-1]:
        return None
    expanded = _expand_head(text, claim, pop)
    # An immediately preceding roster with no intervening subgroup is
    # the only valid antecedent for "of them" in the observation.
    undivided = len(lines) == 3 and index == 1 and claim["reference"] == "of them"
    if not (knowledge := _knowledge(expanded, pop, not undivided)):
        return None
    if asked.endswith(" there"):
        if re.search(r"\b(?:at|in|on|near|inside|outside|from|to|for|venue|fair|gala|festival|expo)\b",
                     knowledge[1]):
            return None
        asked = asked.removesuffix(" there") + " at the " + pop.organization
    return pop, sizes, knowledge, 1 if combined else index, asked, fact


def _direct_count(lines, periods, asked):
    """Use the ordinary reading first when it already binds the subject."""
    if len(lines) > 3 or asked.endswith(" there"):
        return None
    structure = _structure(lines[:-1], periods)
    if not structure:
        return None
    pop, parts, partial = structure
    knowledge = _knowledge(lines[-1], pop, bool(parts))
    if not knowledge or _MIXED_TOPIC.search(knowledge[1]):
        return None
    if pop.location and not pop.event:
        # A located headcount can be the event roster for a relative clause.
        if not any(pop.matches(asked.removesuffix(" not"), label, size)
                   for label, size in [(pop.unit, pop.size), *parts.items()]):
            return None
    return pop, parts, partial, knowledge


def _activity_count(lines, asked):
    """A complete tally repeats the full, exact population after an exact subset."""
    parsed = activity_subgroups.split(lines)
    if not parsed:
        return None
    opening, size, action, observation = parsed
    pop = _population(opening)
    claim = _KNOW.fullmatch(observation)
    if not pop or not claim or not pop.event or (claim["front"] and claim["reference"]):
        return None
    ref = claim["front"] or claim["reference"] or ""
    if not re.fullmatch(rf"(?:of )?the {_NUM}(?: {re.escape(pop.unit)})?", ref):
        return None
    if not activity_subgroups.identifies(pop, action, size, _unpack(asked)):
        return None
    # Within this closed tally, "Of the eight, six knew" reports six.
    # Leave explicit limits intact. The general reader retains its lower
    # bound interpretation for unqualified counts in other contexts.
    knowledge = _knowledge(observation, pop, True, complete_tally=True)
    if not knowledge:
        return None
    label = "who " + action
    detail = dict(activity=pop.event, population=ref, question=asked, resolved=label,
                  count=claim["quant"], implicit_exact=bool(g._NUMBER.fullmatch(claim["quant"])))
    return pop, {label: size}, knowledge, detail


def solve(facts, question):
    """Return a proof only for an unambiguous, fully consumed short account."""
    if not g._NUMBER.search(facts) or not g._KNEW.search(question):
        return None
    if _UNSAFE.search((facts + " " + question).lower()):
        return None
    clauses = source_clauses(facts)
    if not 2 <= len(clauses) <= 8 or any("<quote>" in c or not c.endswith(".") for c in clauses):
        return None
    if named := _NAMED.fullmatch(question):
        return _named_count(clauses, named)
    query, opposite = _question(question)
    if not query or not query["group"] or len(clauses) > 5:
        return None
    periods, lines = set(), []
    for clause in clauses:
        line = clause[:-1].lower()
        if m := _OPEN.match(line):
            periods.add(m["period"])
            line = line[m.end():]
        lines.append(line)
    asked = query["group"].lower()
    scope = {}
    source = len(clauses) - 1
    antecedent = ""
    activity = None if periods else _activity_count(lines, asked.removesuffix(" not"))
    if activity:
        pop, parts, knowledge, scope["references"] = activity
        partial = False
    elif len(lines) >= 3 and (selected := _unequal(lines, asked.removesuffix(" not"))):
        pop, parts, knowledge, scope, source = selected
        asked = next(iter(parts)) + (" not" if asked.endswith(" not") else "")
        partial = False
    elif len(lines) >= 3 and (parallel := _parallel(lines, asked.removesuffix(" not"))):
        pop, parts, knowledge, scope = parallel
        partial = False
    elif direct := _direct_count(lines, periods, asked):
        pop, parts, partial, knowledge = direct
    elif context := _roster_context(lines, asked):
        pop, parts, knowledge, source, asked, antecedent = context
        partial = False
        scope["roster_context"] = dict(source_index=source, role=pop.unit, event=pop.organization,
                                       resolved_question=asked, antecedent=antecedent)
    else:
        return None
    bounds, content, bare = knowledge
    stated_time, topic = _subject(content)
    asked_time, question_topic = _subject(query["topic"])
    if antecedent and (question_topic in ("it", "about it") or
                       (re.search(r" (?:has|had) changed$", antecedent)
                        and question_topic in ("about the change", "of the change"))):
        question_topic = antecedent
    test = g._test(query["quant"])
    negative = g._negative(query["verb"]) != opposite
    if asked.endswith(" not"):
        if query["verb"].lower() != "know" or test.kind not in {
                "at least", "at most", "exactly", "fewer than", "more than", "any"}:
            return None
        asked = asked.removesuffix(" not")
        negative = True
    if activity:
        targets = list(parts.items())  # Already bound to the complete subgroup action.
    else:
        targets = [(label, n) for label, n in [(pop.unit, pop.size), *parts.items()]
                   if pop.matches(asked, label, n)]
    if len(targets) != 1 or topic != question_topic or _MIXED_TOPIC.search(topic):
        return None
    if stated_time:
        periods.add(stated_time)
    requested = {asked_time, g._head_time(query)} - {""}
    if len(periods) > 1 or periods != requested:
        return None
    label, size = targets[0]
    # "A group of six people attended" can leave other attendees uncounted.
    if lines[0].startswith(("a group of ", "the group that ", "the group who ", "the group which ")) and pop.event:
        ref = _unpack(asked)
        if not g._NUMBER.match(ref) and not asked.endswith(("in that group", "in this group")):
            if label == pop.unit or ref not in _forms(label):
                return None
    maximum = pop.size if partial and label in parts else size
    if question.lower().startswith(("did both ", "did either of the ")) and (size != 2 or maximum != 2):
        return None
    projection = _projection(bounds, size, maximum, test, negative)
    if not projection:
        return None
    decision, comparison = projection
    if bare and decision == "UNKNOWN":
        return None
    if not activity and pop.activity and (claim := _KNOW.fullmatch(lines[-1])):
        comparison["references"] = dict(activity=pop.event, population=claim["front"] or claim["reference"],
                                        question=asked, resolved=label)
    return decision, dict(source=clauses[source], population=asdict(pop),
                          evidence=clauses[:source] + clauses[source + 1:],
                          partitions=parts, bounds=asdict(bounds), topic=topic, periods=sorted(periods),
                          lower_bound_only=bare, partial_subgroup=partial, selected=label,
                          uninformed_question=negative, **scope, **comparison)
