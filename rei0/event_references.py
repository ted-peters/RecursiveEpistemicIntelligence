"""Alternate descriptions licensed by one observed activity.

Forms are local to one account. Keep the object of an action (including its
modifiers) when a reference names it. Merely sharing a venue or a count is
insufficient to equate two roles.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from . import compound_roles


# English agent nouns are not predictable just by adding -er. The second
# column gives a reduced relative clause, e.g. "dancers watching the parade".
_ACTIONS = {
    "applied": ("applicant", "applying"),
    "attended": ("attendee", "attending"),
    "auditioned": ("auditioner", "auditioning"),
    "baked": ("baker", "baking"),
    "bid": ("bidder", "bidding"),
    "bought": ("buyer purchaser", "buying"),
    "carried": ("", "carrying"),
    "competed": ("competitor contestant", "competing"),
    "cycled": ("cyclist rider", "cycling"),
    "danced": ("dancer", "dancing"),
    "debated": ("debater", "debating"),
    "donated": ("donor", "donating"),
    "dived": ("diver", "diving"),
    "drove": ("driver", "driving"),
    "entered": ("entrant", "entering"),
    "exhibited": ("exhibitor", "exhibiting"),
    "finished": ("finisher", "finishing"),
    "hiked": ("hiker", "hiking"),
    "juggled": ("juggler", "juggling"),
    "listened": ("listener", "listening"),
    "marched": ("marcher", "marching"),
    "participated": ("participant", "participating"),
    "painted": ("painter", "painting"),
    "performed": ("performer", "performing"),
    "played": ("player", "playing"),
    "presented": ("presenter", "presenting"),
    "purchased": ("purchaser buyer", "purchasing"),
    "raced": ("racer", "racing"),
    "ran": ("runner", "running"),
    "registered": ("registrant", "registering"),
    "rode": ("rider", "riding"),
    "rowed": ("rower", "rowing"),
    "sailed": ("sailor", "sailing"),
    "sang": ("singer", "singing"),
    "skated": ("skater", "skating"),
    "skied": ("skier", "skiing"),
    "sold": ("", "selling"),
    "spoke": ("speaker", "speaking"),
    "submitted": ("submitter", "submitting"),
    "swam": ("swimmer", "swimming"),
    "traveled": ("traveler", "traveling"),
    "travelled": ("traveller", "travelling"),
    "visited": ("visitor", "visiting"),
    "volunteered": ("volunteer", "volunteering"),
    "voted": ("voter", "voting"),
    "walked": ("walker", "walking"),
    "watched": ("spectator viewer watcher", "watching"),
    "worked": ("worker", "working"),
    "wrote": ("writer", "writing"),
}
# Only verbs that establish a participant role can supply an event membership.
# Registration, travel to a venue and watching are deliberately absent.
EVENT_ROLES = {
    verb: _ACTIONS[verb][0].split()[0] + "s"
    for verb in ("ran", "swam", "cycled", "hiked", "danced", "sang", "skated", "walked",
                 "rode", "spoke", "competed", "played", "performed", "voted", "participated",
                 "attended", "marched", "volunteered", "presented", "debated", "rowed", "baked",
                 "dived", "sailed", "skied", "raced", "exhibited", "juggled")
}
# Restrict "play" to known games and instruments. An unrestricted noun
# phrase can just as well name a recording, a part in a play or a trick.
_GAMES = frozenset((
    "chess", "checkers", "draughts", "go", "bridge", "poker", "backgammon", "scrabble",
    "tennis", "table tennis", "squash", "badminton", "pickleball", "golf", "hockey",
    "basketball", "baseball", "softball", "volleyball", "football", "soccer", "cricket",
    "rugby", "lacrosse", "handball", "darts", "billiards", "pool", "snooker",
))
_INSTRUMENTS = {
    "violin": "violinists", "viola": "violists", "cello": "cellists", "piano": "pianists",
    "guitar": "guitarists", "flute": "flutists", "clarinet": "clarinetists", "harp": "harpists",
    "saxophone": "saxophonists", "trumpet": "trumpeters", "drums": "drummers", "oboe": "oboists",
    "trombone": "trombonists", "organ": "organists", "banjo": "banjo players",
}
# Keep the complete predicate. Giving a speech and giving out programs at
# the same meeting are not interchangeable evidence of speaking there.
_ROLE_PHRASES = {
    "placed bids": "bidders", "placed a bid": "bidders", "made bids": "bidders",
    "gave speeches": "speakers", "gave a speech": "speakers",
    "gave presentations": "presenters", "gave a presentation": "presenters",
    "exhibited their work": "exhibitors", "showed their work": "exhibitors",
    "took part": "participants", "cast ballots": "voters", "cast votes": "voters",
    "took photographs": "photographers", "took photos": "photographers",
    "rode horses": "horseback riders", "rode a horse": "horseback riders",
    **{f"played {game}": f"{game} players" for game in _GAMES},
    **{f"played {article}{obj}": role for obj, role in _INSTRUMENTS.items() for article in ("", "the ")},
    **{f"{verb} as {role}": role for verb in ("served", "acted")
       for role in ("judges", "guides", "volunteers", "referees", "mentors", "coaches", "hosts", "jurors")},
}
# Evidence can license a less specific description in one direction only.
# A cyclist need not have raced. A rider need not have ridden a bicycle.
_IMPLIES = {f"{verb} {obj}": "cyclists" for verb in ("raced", "rode")
            for obj in ("bicycles", "bikes", "a bike", "a bicycle")}
_PREDICATES = {}
for _phrase, _role in {**EVENT_ROLES, **_ROLE_PHRASES}.items():
    _PREDICATES.setdefault(_role, []).append(_phrase)


def _modifiers(predicate):
    yield "who " + predicate
    verb, _, obj = predicate.partition(" ")
    if verb in _ACTIONS:
        yield (_ACTIONS[verb][1] + " " + obj).strip()
    elif verb == "took":
        yield "taking " + obj
    elif progressive := compound_roles.progressive(verb):
        yield progressive + " " + obj


def _compounds(predicate):
    if role := _ROLE_PHRASES.get(predicate) or _IMPLIES.get(predicate):
        return (role,)
    return compound_roles.roles(predicate)


def _predicates(role):
    if role in _PREDICATES:
        return _PREDICATES[role]
    return tuple(p for p in compound_roles.predicates(role) if role in _compounds(p))


def participant_role(predicate):
    """Resolve the entire event predicate, including any required object."""
    compounds = _compounds(predicate)
    return compounds[0] if compounds else EVENT_ROLES.get(predicate)


_RACING = {"runners", "cyclists", "swimmers", "rowers", "skaters", "skiers", "race car drivers"}


def role_terms(role):
    """General nouns usable in 'N ... in each group', never as group identities."""
    terms = {"people"}
    if _predicates(role):
        terms.update(("participants", role.split()[-1]))
    if role in _INSTRUMENTS.values():
        terms.add("musicians")
    if role in _RACING:
        terms.add("athletes")
    return terms


def separate_activities(first, second, predicate):
    """Check the exact scope of a negative assertion about two activities."""
    if first in _RACING and second in _RACING and predicate == "competed in both races":
        return True
    if first in _INSTRUMENTS.values() and second in _INSTRUMENTS.values():
        if predicate in {"played both", "played both instruments"}:
            return True
    if all(role.endswith(" players") and role.removesuffix(" players") in _GAMES for role in (first, second)):
        if predicate in {"played both", "played both games"}:
            return True
    # "No one baked both pies and bread" separates these two named
    # objects only. Do not infer separation from an unrelated verb.
    for a in _predicates(first):
        verb, _, x = a.partition(" ")
        for b in _predicates(second):
            other, _, y = b.partition(" ")
            if verb == other and x and y and predicate in {
                    f"{verb} both {x} and {y}", f"{verb} both {y} and {x}"}:
                return True
    return False


_AT_EVENT = re.compile(r"(.+?) (in|at|on) (.+)")
_VEHICLE = re.compile(r"(?:[\w'-]+ ){0,3}(cab|taxi|car|van|plane|flight|ferry|boat|ship|train|bus|coach|tram)")
_CONTEST = re.compile(r"(?:[\w'-]+ ){0,4}(?:contest|competition|race|tournament|raffle|lottery|draw|drawing|"
                      r"challenge|marathon|quiz|sweepstakes|giveaway|championship|meet|election)")
_FOOTRACE = re.compile(r"(?:[\w'-]+ ){0,4}(?:race|marathon|relay|sprint|dash|mile|lap|laps|\d+k)")
_COMPETITION = re.compile(r"(?:[\w'-]+ ){0,4}(?:tournament|championship|competition|race|relay|marathon|contest|\d+k)")
_GATHERING = re.compile(r"(?:[\w'-]+ ){0,4}(?:lecture|meeting|conference|seminar|workshop|concert|ceremony|session)")
_ARTICLE = re.compile(r"^(?:a|an|the) ")
_EXCLUDE = re.compile(r"\b(?:against|instead|except|without|never|only|no|none|zero|not|neither|either|or|"
                      r"later|formerly|next|other|previous|yesterday|tomorrow|separate|different)\b")


def _definite(text):
    return re.sub(r"\b(?:a|an) ", "the ", text)


@dataclass(frozen=True)
class Participation:
    """The role and full event name shared by activity and roster descriptions."""
    role: str
    name: str
    prepositions: tuple[str, ...] = ("at", "in", "on", "aboard")
    observed: str = ""

    def locations(self):
        for prep in self.prepositions:
            yield f"{prep} the {self.name}"
            yield f"{prep} {self.name}"

    def modifiers(self):
        predicates = set(_predicates(self.role))
        if self.observed:
            predicates.add(self.observed)
        if "attended" in predicates:
            predicates.remove("attended")
            yield f"who attended the {self.name}"
        for predicate in predicates:
            yield from _modifiers(predicate)
        for location in self.locations():
            yield location
            if not location.startswith("aboard "):
                for predicate in predicates:
                    for modifier in _modifiers(predicate):
                        yield f"{modifier} {location}"

    def references(self, unit_forms, label_forms, whole):
        """Use the same subgroup grammar whichever side introduced the event."""
        full = {f"{self.name} {head}" for head in unit_forms}
        full.update(f"{head} {loc}" for head in unit_forms for loc in self.locations())
        if whole:
            full.update(f"people {mod}" for mod in self.modifiers()
                        if not mod.startswith(("at ", "in ", "on ", "aboard ")))
            return full | unit_forms
        modifiers = set(self.modifiers())
        modifiers.update(f"{prep} the {ref}" for ref in full | unit_forms for prep in ("among", "of"))
        return {f"{label} {modifier}" for label in label_forms for modifier in modifiers}

    @classmethod
    def from_action(cls, action, roles, fronted=""):
        action = action.removesuffix(" together")
        where = _AT_EVENT.fullmatch(action)
        predicate = where[1] if where else action
        verb, _, rest = action.partition(" ")
        role = participant_role(predicate)
        if not role and not where:
            role = EVENT_ROLES.get(verb)
        if not role or role.removesuffix("s") not in roles:
            return None
        if fronted and not where and participant_role(predicate):
            return cls(role, fronted, observed=predicate)
        if where:
            prep, obj = where[2], where[3]
        elif verb == "attended":
            prep, obj = "at", rest
        elif verb in {"ran", "swam", "cycled", "raced"} and _COMPETITION.fullmatch(_ARTICLE.sub("", rest)):
            prep, obj = "in", rest
        else:
            return None
        name = _ARTICLE.sub("", obj)
        if not name or re.search(r"\b(?:to|toward|towards|outside|near|instead|past)\b", name):
            return None
        return cls(role, name, (prep,), predicate if where else "")


@dataclass(frozen=True)
class Activity:
    roles: frozenset[str]
    qualifiers: frozenset[str]
    description: str

    @classmethod
    def parse(cls, action):
        if _EXCLUDE.search(action):
            return None
        verb, _, rest = action.partition(" ")
        noun, progressive = _ACTIONS.get(verb, ("", ""))
        roles = set(noun.split())
        where = _AT_EVENT.fullmatch(action.removesuffix(" together"))
        predicate = where[1] if where else action.removesuffix(" together")
        compounds = _compounds(predicate)
        # "Drove prices down" supplies no evidence of drivers. When an
        # object is present, require its complete role instead of a bare head.
        if verb == "drove" and predicate != verb:
            roles.clear()
        if verb in {"played", "juggled"} and predicate != verb and not compounds:
            roles.clear()
        roles.update(role.removesuffix("s") for role in compounds)
        if compounds and not progressive:
            progressive = compound_roles.progressive(verb)
        qualifiers = {"who " + _definite(action)}
        if progressive:
            qualifiers.add((progressive + " " + _definite(rest)).strip())
        obj = _ARTICLE.sub("", rest.removesuffix(" together"))
        event = _ARTICLE.sub("", re.sub(r"^(?:in|at|to|on) ", "", obj))
        # Entering a building does not constitute entering a competition.
        if verb == "entered":
            if _CONTEST.fullmatch(obj):
                if obj.endswith(("contest", "competition")):
                    roles.add("contestant")
                qualifiers.add("who entered")
                qualifiers.add("in the " + obj)
            else:
                roles.clear()
        if verb == "watched" and re.search(r"\b(?:recording|video|replay|broadcast|online|television|tv)\b", rest):
            roles.discard("spectator")
        if verb == "ran" and obj and not (_FOOTRACE.fullmatch(event) or re.match(r"(?:to|along|around) ", rest)):
            roles.clear()
        if (roles and verb in {"played", "ran", "raced", "swam", "cycled", "competed"}
                and not rest.startswith(("to ", "at ", "on ")) and _COMPETITION.fullmatch(event)):
            roles.update({"competitor", "participant"})
        if verb == "stayed" and rest.startswith(("in ", "at ")) and re.search(r"\b(?:inn|hotel|lodge|hostel)$", event):
            roles.add("guest")
        if verb in {"went", "came"} and rest.startswith("to ") and _GATHERING.fullmatch(event):
            roles.add("attendee")
            qualifiers.add("at the " + event)
        if verb == "took" and re.fullmatch(r"(?:[\w'-]+ ){0,3}(?:class|course|lesson)", obj):
            roles.add("student")
        if verb == "went" and rest.startswith("on ") and re.search(r"\bhike$", event):
            roles.add("hiker")
        if verb == "ate" and re.match(r"(?:breakfast|lunch|dinner|supper|meal)\b", obj):
            roles.add("diner")
        if verb == "listened" and rest == "in silence":
            roles.add("silent listener")
        if verb == "attended" and obj:
            qualifiers.add("at the " + obj)
            if re.search(r"\bconcert$", obj):
                roles.add("concertgoer")
        if verb == "participated" or action.startswith("took part in "):
            roles.add("participant")
            qualifiers.add("who participated")
            if re.search(r"\bdebate as (?:speakers|debaters)$", rest):
                roles.update({"debater", "speaker"})
        if verb == "signed" and rest.startswith("up for "):
            roles.add("registrant")
        if verb in {"attended", "competed", "registered", "watched", "voted", "walked", "hiked", "performed"}:
            qualifiers.add("who " + verb)
        if action.startswith("took part in "):
            qualifiers.add("who took part")
            qualifiers.add("taking part in " + _definite(action.removeprefix("took part in ")))
        if verb in {"took", "sat"} and re.fullmatch(r"(?:[\w'-]+ ){0,3}(?:test|exam|quiz)", obj):
            roles.update({"test taker", "test-taker", "examinee"})
        # "Flew the plane" describes operating it, not taking a flight.
        onboard = re.match(r"^(?:on|in|aboard) ", rest)
        if verb in {"flew", "traveled", "travelled", "rode"}:
            obj = re.sub(r"^(?:on|in|aboard) (?:the |an? )?", "", obj)
        if verb in {"took", "rode", "boarded"}:
            obj = obj.partition(" to ")[0]
        if (verb in {"took", "boarded", "shared", "rode", "flew", "traveled", "travelled"}
                and (verb != "flew" or onboard) and (vehicle := _VEHICLE.fullmatch(obj))):
            small = vehicle[1] in {"cab", "taxi", "car", "van"}
            location = ("in the " if small else "on the ") + obj
            qualifiers.update({location, "who were " + location})
            if not small:
                qualifiers.add("aboard the " + obj)
            if verb != "shared" or small:
                roles.add("passenger")
            if verb == "boarded":
                qualifiers.add("who boarded")
            if verb in {"rode", "took"}:
                roles.add("rider")
        return cls(frozenset(roles), frozenset(qualifiers), action)

    def role_names(self, suffix="s"):
        """Preserve the event object in both 'relay runners' and 'runners in the relay'."""
        verb, _, rest = self.description.partition(" ")
        obj = _ARTICLE.sub("", re.sub(r"^(?:in|at|on|for|to|aboard) ", "", rest))
        for role in self.roles:
            head = role + suffix
            yield head
            if obj and verb in {"attended", "entered", "competed", "registered", "visited", "watched",
                                "ran", "rode", "boarded", "sang", "voted", "danced", "swam", "played",
                                "performed", "walked", "marched", "spoke", "raced", "cycled"}:
                yield f"{obj} {head}"
            if rest.startswith(("in ", "at ", "on ", "for ", "aboard ")):
                yield f"{head} {_definite(rest)}"
            if verb == "attended" and obj:
                yield f"{head} at the {obj}"

    def aliases(self, unit, unit_forms, label, label_forms):
        """Bind descriptions of the whole group or an already known subset."""
        # A count of students watching a race need not cover all spectators.
        # Nor does watching, registering or applying imply participation.
        roles = self.roles if unit in {"people", "person"} else set()
        people = {role + suffix for role in roles for suffix in ("", "s")}
        # The activity itself supplies the identity, not a bare venue name.
        suffixes = self.qualifiers | {"in that group", "in this group", "among them"}
        if label == unit:
            names = set()
            if roles:
                names.update(self.role_names())
                names.update(self.role_names(""))
            heads = people | unit_forms
            if roles and self.description.startswith(("ran in ", "swam in ", "danced in ", "sang at ")):
                names.add("people " + _definite(self.description.partition(" ")[2]))
        else:
            names = set()
            heads = label_forms
            if roles:
                suffixes |= {f"{prep} the {role}" for role in self.role_names() for prep in ("among", "of")}
            # 'Student volunteers' are precisely the students among the volunteers.
            if not label.startswith("who "):
                for head in people | unit_forms:
                    if head in {"people", "person"}:
                        continue
                    names.add(f"{head} who were {label}")
                    for adjective in label_forms:
                        if not adjective.endswith("s"):
                            names.add(f"{adjective} {head}")
        names.update(f"{head} {suffix}" for head in heads for suffix in suffixes)
        return names
