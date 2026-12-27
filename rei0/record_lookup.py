"""Look up recorded identifiers and compare simple claims in supplied records."""

import re
from dataclasses import dataclass

from .timer_clock import duration_minutes

_FIELD = r"(?:[a-z]+ ){0,2}(?:code|id)"
_IDENTIFIER = r"[a-z0-9]+(?:[._-][a-z0-9]+)*"
_FLAGS = re.I | re.ASCII
_SOURCE = re.compile(
    r"(?:a|an|the) (?:[a-z]+ )?(?:card|form|label|ledger|log|manifest|record|sheet|slip|ticket) "
    r"(?:gives|lists|records|shows) (.+)", _FLAGS,
)
_ENTRY = re.compile(rf"the ({_FIELD}) as ({_IDENTIFIER})", _FLAGS)
_CORRECTION = re.compile(rf"(?:a|the) correction replaces (?:it|the ({_FIELD})) with ({_IDENTIFIER})", _FLAGS)
_BLANK = re.compile(rf"the ({_FIELD}) field is blank", _FLAGS)
_REQUEST = re.compile(rf"(?:give|return|report) the ({_FIELD}) if recorded", _FLAGS)
_FALLBACK = re.compile(r"otherwise,? (?:reply|return|output) (?-i:([A-Z][A-Z_]{1,30}))[.!]?", _FLAGS)


def recorded_identifier(text: str) -> dict | None:
    sentences = " ".join(text.split()).split(". ")
    if len(sentences) < 3:
        return None
    request = _REQUEST.fullmatch(sentences[-2])
    fallback = _FALLBACK.fullmatch(sentences[-1])
    if not request or not fallback:
        return None

    fields = {}
    source_seen = False
    facts = sentences[:-2]
    correction = _CORRECTION.fullmatch(facts[-1])
    for sentence in facts[:-1] if correction else facts:
        blank = _BLANK.fullmatch(sentence)
        if blank:
            name = blank[1].lower()
            if name in fields:
                return None
            fields[name] = None
            continue
        source = _SOURCE.fullmatch(sentence)
        if not source or source_seen:
            return None
        source_seen = True
        for clause in re.split(r" and ", source[1], flags=re.I):
            entry = _ENTRY.fullmatch(clause)
            if not entry or not any(c.isdigit() for c in entry[2]):
                return None
            name = entry[1].lower()
            if name in fields:
                return None
            fields[name] = entry[2]

    name = request[1].lower()
    revision = {}
    if correction:
        field, replacement = correction.groups()
        if (field is None and len(fields) != 1) or not any(c.isdigit() for c in replacement):
            return None
        field = field.lower() if field else next(iter(fields))
        original = fields.get(field)
        if original is None:
            return None
        if name in ("original " + field, "corrected " + field):
            if name in fields:
                return None
            use_original = name.startswith("original ")
            name = field
        else:
            use_original = False
        if not use_original:
            fields[field] = replacement
        revision = {"correction": {"field": field, "original": original, "replacement": replacement}}
    if name not in fields:
        return None
    value = fields[name]
    return {"field": name, "recorded_value": value, "value": value if value is not None else fallback[1], **revision}

_DURATION_BOUND = re.compile(
    r"(?P<predicate>[a-zA-Z][a-zA-Z '-]*?) for "
    r"(?P<bound>exactly|at least|no less than|at most|no more than|less than|more than) "
    r"(?P<duration>[a-zA-Z0-9 -]+)", re.I,
)
_BOUND_KIND = {"no more than": "at most", "no less than": "at least"}


def compare_record_durations(entry: str, wording: str) -> dict | None:
    """Compare bounds on the same positive elapsed time when all other wording is identical."""
    left = _DURATION_BOUND.fullmatch(entry)
    right = _DURATION_BOUND.fullmatch(wording)
    if not left or not right or left["predicate"] != right["predicate"]:
        return None

    def minutes(span: str) -> int | None:
        span = span.lower()
        if span in ("a quarter of an hour", "one quarter of an hour"):
            return 15
        return duration_minutes(span)

    elapsed = minutes(left["duration"])
    if elapsed is None or elapsed <= 0 or elapsed != minutes(right["duration"]):
        return None
    bounds = [m["bound"].lower() for m in (left, right)]
    first, second = [_BOUND_KIND.get(bound, bound) for bound in bounds]
    return {"minutes": elapsed, "record_bound": first, "proposed_bound": second, "equivalent": first == second}

_LOAN_STATEMENT = re.compile(
    r"(?P<actor>[A-Z][a-z]+) (?P<verb>lent|borrowed|rented) (?:the|a|an) "
    r"(?P<item>[a-z]+(?:[ -][a-z]+){0,2}) (?P<direction>to|from) (?P<other>[A-Z][a-z]+)"
)


def compare_record_loans(entry: str, wording: str) -> dict | None:
    """Resolve the roles of two named people in a single unqualified loan or rental."""
    def roles(text):
        match = _LOAN_STATEMENT.fullmatch(text)
        if not match:
            return None
        verb, direction = match["verb"], match["direction"]
        if (verb == "lent" and direction != "to") or (verb == "borrowed" and direction != "from"):
            return None
        giver, receiver = match["actor"], match["other"]
        if direction == "from":
            giver, receiver = receiver, giver
        return ("rented" if verb == "rented" else "borrowed", match["item"], giver, receiver)

    source, proposed = roles(entry), roles(wording)
    if not source or not proposed or source[:2] != proposed[:2]:
        return None
    action, item, giver, receiver = source
    if giver == receiver or set(source[2:]) != set(proposed[2:]):
        return None
    same = source == proposed
    fact = f"{receiver} {action} the {item} from {giver}"
    explanation = (f"Yes, both descriptions say {fact}." if same else
                   f"No, the record says {fact}, while the proposed wording swaps {giver} and {receiver}.")
    return {"giver": giver, "receiver": receiver, "item": item, "equivalent": same, "explanation": explanation}


_ACTOR = r"(?P<actor>[A-Z][a-z]+)"
_ITEM = r"(?P<item>[a-z]+(?: [a-z]+)?)"
_OBJECT = rf"(?P<article>[Tt]he|[Aa]n?) {_ITEM}"
_PAST = r"(?P<verb>[a-z]+ed)"
# In passive wording, "by May" can also give a deadline.
_TIME_NAMES = frozenset(
    "Monday Tuesday Wednesday Thursday Friday Saturday Sunday January February March April May June July "
    "August September October November December Dawn Noon Dusk Midnight Spring Summer Autumn Fall Winter".split()
)


_TIME_PHRASE = (r"(?i:on (?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)|"
                r"(?:at|before|after) (?:noon|midnight|dawn|dusk))")
_LEADING_TIME = re.compile(rf"^({_TIME_PHRASE}),? ")
_TRAILING_TIME = re.compile(rf" ({_TIME_PHRASE})$")
_ACTIVE_OBJECT = re.compile(rf"{_ACTOR} {_PAST} {_OBJECT}")
_PASSIVE_OBJECT = re.compile(rf"{_OBJECT} was {_PAST}(?: (?P<middle>{_TIME_PHRASE}))? by {_ACTOR}")
_ATTRIBUTES = frozenset(
    "black white blue red green yellow orange purple grey gray brown pink silver gold brass steel wooden glass "
    "plastic metal paper leather wool cotton large small new old empty full".split()
)
_QUANTIFIED_ACTORS = frozenset(
    "Everyone Everybody Someone Somebody Anyone Anybody Nobody Whoever Each All Either Neither One "
    "Both Some Everything Something Anything Nothing".split()
)


@dataclass(frozen=True)
class RecordAction:
    actor: str
    verb: str
    article: str
    item: str
    when: str
    passive: bool

    def description(self) -> str:
        return f"{self.actor} {self.verb} {self.article} {self.item} {self.when}".rstrip()


def _read_object_action(text: str) -> RecordAction | None:
    when = ""
    if prefix := _LEADING_TIME.match(text):
        when, text = prefix[1], text[prefix.end():]
    elif suffix := _TRAILING_TIME.search(text):
        when, text = suffix[1], text[:suffix.start()]
    match = _ACTIVE_OBJECT.fullmatch(text) or _PASSIVE_OBJECT.fullmatch(text)
    if not match or match["actor"] in _TIME_NAMES:
        return None
    if middle := match.groupdict().get("middle"):
        if when:
            return None
        when = middle
    when = when.lower()
    if when.startswith("on "):
        when = "on " + when[3:].capitalize()
    article = match["article"].lower()
    if article != "the" and match["actor"] in _QUANTIFIED_ACTORS:
        return None
    return RecordAction(match["actor"], match["verb"], article, match["item"], when, match.re is _PASSIVE_OBJECT)


def compare_record_weekdays(entry: str, wording: str) -> dict | None:
    """Align a simple past-tense action across voices when only its weekday can differ."""
    source, proposed = _read_object_action(entry), _read_object_action(wording)
    if (not source or not proposed or source.article != "the" or proposed.article != "the"
            or source.passive == proposed.passive
            or not source.when.startswith("on ") or not proposed.when.startswith("on ")
            or (source.actor, source.verb, source.item) != (proposed.actor, proposed.verb, proposed.item)):
        return None
    first, second = source.when[3:], proposed.when[3:]
    explanation = (f"Yes, both say that {source.description()}." if first == second else
                   f"No, the record says {first} while the proposed wording says {second}.")
    return {"record_day": first, "proposed_day": second, "equivalent": first == second, "explanation": explanation}


def aligned_record_objects(entry: str, wording: str) -> tuple[RecordAction, RecordAction] | None:
    """Isolate the affected objects only when both complete actions agree in every other slot."""
    source, proposed = _read_object_action(entry), _read_object_action(wording)
    # A second word could be a complement or an adverb, as in "painted the door shut".
    if (source and proposed and source.actor == proposed.actor and source.verb == proposed.verb
            and source.when == proposed.when and (source.article == "the") == (proposed.article == "the")
            and all(" " not in item or item.split()[0] in _ATTRIBUTES for item in (source.item, proposed.item))):
        return source, proposed
    return None


def defined_subtype(definitions: str, left: str, right: str) -> str | None:
    """Read a direct category from a gloss, ignoring examples and incidental mentions."""
    matches = []
    categories = {left: right, right: left}
    seen = set()
    for line in definitions.lower().splitlines():
        word, sep, gloss = line.partition(":")
        word = word.strip()
        if not sep or word not in categories:
            continue
        if word in seen:
            return None
        seen.add(word)
        head = re.split(r"[,.;(]|\s+(?:that|which|used|played|made|built|bred|grown|kept|with|for|often|typically|designed)\b",
                        gloss.strip(), maxsplit=1)[0]
        if re.fullmatch(r"(?:an? )?(?:(?:kind|type|breed|form) of )?"
                        r"(?:(?:small|large|light|lightweight|heavy|portable|musical|string|stringed|motor|road|domestic) ){0,3}"
                        + re.escape(categories[word]), head):
            matches.append(word)
    return matches[0] if len(matches) == 1 else None


_REPORTED = re.compile(rf"{_ACTOR} (?:claimed|reported|said) (?:that )?[Tt]he {_ITEM} had (?P<event>[a-z]+)")
_VERIFIED = re.compile(rf"[Tt]he {_ITEM} was (?:independently )?(?:verified|confirmed) to have (?P<event>[a-z]+)")


def claim_verification_difference(entry: str, wording: str) -> str | None:
    """Identify a change of evidence status for the same embedded event."""
    for report, verification in ((entry, wording), (wording, entry)):
        claim = _REPORTED.fullmatch(report)
        checked = _VERIFIED.fullmatch(verification)
        if claim and checked and claim["item"] == checked["item"] and claim["event"] == checked["event"]:
            if report == entry:
                return f"No, the record says {report}, while the proposed wording adds verification."
            return (f"No, the record gives verification without naming a speaker, "
                    f"while the proposed wording attributes a claim to {claim['actor']}.")
    return None


_TAG = r"[a-z]+ (?:[A-Z]+(?:-?[0-9]+)?|[0-9]+[A-Z]?)"
_NICK = r"[A-Z][a-z]+(?: [A-Z][a-z]+)?"
_BIND = re.compile(rf"""(?:the )?(?P<tag>{_TAG}) (?P<as>as )?(?:the )?(?P<open>["“‘']?)(?P<nick>{_NICK})(?P<close>["”’']?)""")
_CLOSING_QUOTE = {"": "", '"': '"', "'": "'", "“": "”", "‘": "’"}
# Only physical actions support substituting the object for its name. Spelling a name, for example, does not.
_NAMED_ACTION = re.compile(
    rf"{_ACTOR} (?P<verb>cleaned|closed|cooled|counted|delivered|emptied|filled|folded|inspected|lifted|"
    rf"loaded|locked|measured|moved|opened|packed|painted|photographed|polished|repaired|scanned|sealed|"
    rf"stored|tested|unloaded|unlocked|weighed|wrapped) (?:the )?(?P<object>{_TAG}|{_NICK})(?: (?P<when>{_TIME_PHRASE}))?")
_UNNAMED_ACTORS = _QUANTIFIED_ACTORS | {"He", "She", "They", "It", "We", "You"}


def resolve_record_alias(clauses: list[tuple[str, str]], question: str) -> dict | None:
    """Follow explicit, unambiguous names within the same supplied record."""
    query = _NAMED_ACTION.fullmatch(question)
    if not query or query["actor"] in _UNNAMED_ACTORS:
        return None
    by_name, by_tag = {}, {}
    actions = []
    for verb, body in clauses:
        if verb in {"call", "calls", "name", "names", "refer to", "refers to"}:
            binding = _BIND.fullmatch(body)
            if (not binding or _CLOSING_QUOTE[binding["open"]] != binding["close"]
                    or bool(binding["as"]) != verb.endswith(" to")):
                return None
            tag, name = binding["tag"], binding["nick"]
            if by_name.get(name, tag) != tag or by_tag.get(tag, name) != name:
                return None
            by_name[name], by_tag[tag] = tag, name
        else:
            action = _NAMED_ACTION.fullmatch(body.removeprefix("that "))
            if not action or action["actor"] in _UNNAMED_ACTORS:
                return None
            actions.append(action)
    target = by_name.get(query["object"], query["object"])
    if not by_tag or not actions or (target not in by_tag and not re.fullmatch(_TAG, target)):
        return None
    relevant = []
    for action in actions:
        tag = by_name.get(action["object"], action["object"])
        if tag not in by_tag and not re.fullmatch(_TAG, tag):
            return None
        if action["actor"] == query["actor"] and action["verb"] == query["verb"]:
            relevant.append((action, tag))
    for action, tag in relevant:
        if tag == target and tag in by_tag and (not query["when"] or (action["when"] or "").lower() == query["when"].lower()):
            fact = f'{action["actor"]} {action["verb"]} {tag}'
            if action["when"]:
                fact += " " + action["when"]
            return {"verdict": "YES", "name": by_tag[tag], "identifier": tag,
                    "explanation": f"Yes, {by_tag[tag]} is {tag}, and the record says {fact}."}
    if len(relevant) == 1:
        action, tag = relevant[0]
        if tag != target and target in by_tag:
            reason = f'{by_tag[target]} is {target}, while the record says {action["actor"]} {action["verb"]} {tag}'
        elif tag != target and tag in by_tag:
            reason = f'the record names {by_tag[tag]} ({tag}) for that action, while the question names {target}'
        elif target not in by_tag:
            return None
        elif action["when"]:
            reason = f'{by_tag[tag]} is {tag}, but the record places the action {action["when"]} and the question places it {query["when"]}'
        else:
            reason = f'{by_tag[tag]} is {tag}, but the record gives no time for the action'
        linked_tag = target if target in by_tag else tag
        return {"verdict": "NO", "name": by_tag[linked_tag], "identifier": linked_tag, "explanation": f"No, {reason}."}
    return None
