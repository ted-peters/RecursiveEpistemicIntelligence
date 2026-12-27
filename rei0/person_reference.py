"""Link a short event label to a named participant in this exchange.

Only a person already tied to the requested event can license a short
name. A local document heading can also identify a different participant.
Keep the original entry untouched for evidence checks and the audit.
"""
from dataclasses import dataclass, replace
import re

from .speaker import normalize


_PART = r"[A-Z][^\W\d_]*(?:(?!['’]s\b)[-'’][^\W\d_]+)*"
_PREFIX = r"(?!(?:The|This|That|Did|Was|Is|What|When|Which|How|For|At|On|And|But|Both|Only|After|Before|Coach|Judge|Dr|Mr|Ms|Mrs|I) )"
EQUIPMENT = r"(?:rocket|(?:air|aero)?plane|drone|car|boat|glider|robot|kite|vehicle)"
NAME = rf"{_PREFIX}{_PART}(?: {_PART})?"
_FULL = re.compile(rf"\b({_PREFIX}{_PART} {_PART})\b")
_POSSESSIVE = re.compile(rf"^({NAME})['’]s$")
_DOCUMENT = (r"(?:(?:signed|official|corrected|personal|individual|timing|weigh-in|results?|score|race|field|"
             r"measurement|competition|entry|radar|time|tally|GPS) ){0,3}"
             r"(?:cards?|scorecards?|scorebooks?|scoresheets?|sheets?|logs?|records?|entries|entry|reports?|"
             r"slips?|printouts?|certificates?|forms?|files?|pages?|watch|timer|results|race summary)")
# Constrain names to the document holder. A person who found, wrote or
# discussed the document is not necessarily the measured participant.
_HOLDER = re.compile(rf"\b({NAME})['’]s (?i:{_DOCUMENT})\b")
_FOR = re.compile(rf"\b(?i:{_DOCUMENT} (?:for|belonging to|under|in the name of|marked|labelled|labeled|covers|"
                  rf"belongs to|is for|is headed|is labeled|is labelled|names only|lists only) )"
                  rf"({NAME})(?: (?i:alone|only))?(?=[.,:;!]|$| (?i:and|or|says|shows|lists|reads|gives|records)\b)")
_ROLE = (r"(?:participant|competitor|contestant|player|athlete|runner|skier|skater|diver|jumper|"
         r"swimmer|pitcher|thrower|rider|bowler|performer|baker|driver|racer|entrant|archer|lifter|angler|climber)")
_NAMED = re.compile(rf"\b(?i:(?:names|lists|identifies) (?:(?:(?:just |only )?one|the only) {_ROLE}[,:]|"
                    rf"the {_ROLE} as)) ({NAME})(?=[.,:;!]|$| and )")
# Uniqueness must refer to a participant on the record. A sole witness,
# signature or name in the surrounding prose does not identify the performer.
_PAGE = rf"(?:the|this) (?:page of (?:the|this) )?{_DOCUMENT}"
_SOLE = rf"the (?:only|sole) {_ROLE} (?:(?:named|listed|identified) )?(?:on|in) {_PAGE}"
_ROLE_FIRST = re.compile(rf"\b(?i:{_SOLE} is )({NAME})\b")
_NAME_FIRST = re.compile(rf"\b({NAME}) (?i:is {_SOLE})\b")
_HEADING = re.compile(
    rf'\b(?i:{_DOCUMENT} (?:names|lists|identifies|shows|has) (?:only |just )?)[“"]?({NAME})[”"]? '
    r"(?i:(?:at the (?:top|head)(?: of (?:the |this )?(?:page|sheet|record|list))?|"
    r"(?:in|as) the (?:heading|header)|above the (?:entry|result|reading)))\b")
_QUOTED_HEADING = re.compile(
    rf"\b(?i:(?:{_DOCUMENT} (?:is headed|has the (?:heading|header))|"
    rf"(?:heading|header) (?:above the (?:entry|result|reading)(?: (?:in|on) {_PAGE})?|"
    rf"(?:on|of) {_PAGE}) (?:reads|says))[:,]? )"
    rf'[“"]({NAME})\.?[”"]')
_ONLY_NAME = re.compile(
    rf"\b(?i:only )({NAME})['’]s (?i:name (?:appears|is listed|is printed) at the top of "
    rf"(?:the |this )?(?:judges['’] |referee['’]s )?{_DOCUMENT})\b")
_HEADER_NAMES = re.compile(
    rf"\b(?i:(?:{_DOCUMENT}[,.]? (?:the |its )?(?:heading|header)|(?:heading|header) (?:on|of) {_PAGE}) "
    rf"(?:names|lists|identifies|shows) (?:just|only) )({NAME})\b")
_RECORDER = r"(?:timekeeper|scorer|scorekeeper|recorder|referee|judge|coach|clerk)"
_ROW = re.compile(
    rf"\b(?i:(?:row|line|entry) (?:for|under) )({NAME})\b"
    rf"(?: (?i:on|in|from) (?:(?i:the|this|a|the {_RECORDER}['’]s)|{NAME}['’]s) "
    rf"(?i:{_DOCUMENT}(?: signed by the {_RECORDER})?)\b)?")
_PARTICIPANT_CUES = (_NAMED, _ROLE_FIRST, _NAME_FIRST, _HEADING, _QUOTED_HEADING, _ONLY_NAME, _HEADER_NAMES, _ROW)
_BRIDGE = re.compile(
    r"(?i:[.,:;]?\s*(?:(?:right |directly )?(?:below|under) it, )?"
    r"(?:(?:it|the (?:scoring |official )?(?:entry|line|row|note|result|record|sheet|log|judges?|referee|scorer|timekeeper|official)"
    r"(?: (?:(?:below|above|underneath)(?: the (?:list|heading|header))?|under (?:his|her|their|the) name))?) |and )?"
    r"(?:(?:reads?|lists?|shows?|records?|recorded|wrote|writes|puts?|gives?|confirms?|states?|says?)"
    r"(?: (?:below|underneath) it)?(?: that)?[,:]?\s*)?[“\"]?(?:(?:(?:an average of )?[\d.,]+ [a-z]+(?: per [a-z]+)?|"
    r"(?:his|her|their) (?:official )?(?:time|score|weight|count|distance|speed)) (?:for|on|in) )?)")
_COMPETING = re.compile(r"\b(?:both|either|two|several|another|different|other|teammate|opponent|"
                        r"pair|shared|joint|together|each|someone else|one of them|smudged|"
                        r"unreadable|unnamed|illegible|unidentified|unclear)\b", re.I)
_PRONOUN = {"his", "her", "their"}
_UNSAFE = re.compile(r"\b(?:fake|fabricated|unverified|unsigned|unconfirmed|unreadable|"
                     r"missing|lost|not|never|wrong|uncertain|might|maybe)\b", re.I)
_ATTRIBUTION = re.compile(rf"\b(?:by|for|belonging to|credited to|belongs to) ({NAME})\b")


def _connects(text, owner, original):
    """A heading can introduce a named result or a short account of it."""
    if _BRIDGE.fullmatch(text):
        return True
    actor = re.search(r"\b(he|she|they) (?:finished|ran|completed|swam|made|started|"
                      r"(averaged) [\d.,]+ [a-z]+(?: per [a-z]+)? (?:on|in|during)) $", text, re.I)
    if actor and _BRIDGE.fullmatch(text[:actor.start()]):
        if not owner and actor[2]:
            return True
        return {"he": "his", "she": "her", "they": "their"}[actor[1].lower()] == normalize(owner)
    machine = re.search(rf"\b(?:his|her|their) (?:[a-z-]+ )?({EQUIPMENT}) (?:flew|went|trave[l]+ed|covered) "
                        r"[\d.,]+ [a-z]+ (?:on|in|during) $", text, re.I)
    if machine and not owner and _BRIDGE.fullmatch(text[:machine.start()]):
        name = machine[1].lower()
        return bool(re.search(r"\b" + (r"(?:air|aero)?plane" if name == "plane" else name) + r"\b", original, re.I))
    return False


def _name(owner):
    match = _POSSESSIVE.fullmatch(owner)
    return match[1] if match else ""


def _distinct(names):
    return tuple({normalize(n): n for n in names if n}.values())


def _names(text):
    return _distinct(m[1] for m in _FULL.finditer(text))


def _local_cues(prefix, latest):
    cues = [m for pattern in (_HOLDER, _FOR, *_PARTICIPANT_CUES) for m in pattern.finditer(prefix)]
    rows = [m for m in cues if m.re is _ROW]
    if rows and not re.search(rf"\b{_DOCUMENT}\b", prefix, re.I):
        # A line in a conversation or story is insufficient.
        cues = [m for m in cues if m.re is not _ROW]
    elif rows:
        # In "the row for Ava on Jo's card", Ava owns the result and Jo
        # owns the card. Count "entry for Ava" once across both patterns.
        cues = [m for m in cues if m.re is not _HOLDER
                and not (m.re is _FOR and any(m.span(1) == row.span(1) for row in rows))]
        latest = _HOLDER.sub("", prefix) + latest[len(prefix):]
    return cues, _distinct((*[m[1] for m in cues], *_names(latest)))


def _others(full, text):
    given = full.split()[0]
    by_name = [n for n in _names(text) if normalize(n.split()[0]) == normalize(given)
               and normalize(n) != normalize(full)]
    # "two Alexes" and "another runner named Alex" need no second surname.
    multiple = re.search(r"\b(?:both|two|three|four|five|several|multiple|[2-9]|another|other|different|second)"
                         r" (?:(?:of (?:us|them)|\w+) (?:named |called )?)?" +
                         re.escape(given) + r"(?:es|s)?\b", text, re.I)
    return tuple(by_name), bool(multiple)


def short_for(short_owner, full_owner, text):
    """Only shorten a two-part name already present in the same account."""
    short, full = _name(short_owner), _name(full_owner)
    return bool(short and len(full.split()) == 2 and normalize(short) == normalize(full.split()[0])
                and not any(_others(full, text)))


@dataclass(frozen=True)
class Reference:
    mention: str
    name: str
    basis: str
    turn: int
    candidates: tuple[str, ...] = ()

    def bind(self, event):
        if self.name and normalize(event.owner) == normalize(self.mention):
            return replace(event, owner=self.name + "’s")
        return event

    def fields(self):
        result = dict(mention=self.mention, name=self.name or None, basis=self.basis, user_turn=self.turn)
        if self.candidates:
            result["candidates"] = list(self.candidates)
        return result

    def question(self, wanted, request):
        if len(self.candidates) == 2:
            a, b = self.candidates
            if wanted.owner and normalize(wanted.owner) not in _PRONOUN:
                return f"That entry could be for {a} or {b}. {request}"
            return f"Whose {wanted.phrase} does that entry describe, {a}’s or {b}’s?"
        return f"I need the entry for {wanted.spoken}. Whose {wanted.phrase} is listed there?"

    def clarified(self, text, turn):
        """A bare name can disambiguate a single earlier entry, never supply a value."""
        if self.name or len(self.candidates) != 2:
            return None
        reply = normalize(text.strip().rstrip(".!"))
        for name in self.candidates:
            if reply in {normalize(name), normalize(name) + "'s"}:
                return Reference(self.mention, name, "user_clarification", turn)


def single_subject(text, target):
    # Exclude witnesses making an attributed statement. A second possible
    # performer, including a single given name, defeats the inference.
    if _COMPETING.search(text):
        return False
    text = re.sub(r"\b" + re.escape(target) + r"(?:['’]s)?\b", "", text)
    text = re.sub(rf"\b{NAME} (?=(?:says?|said|reports?|recalls?|remembers?|thinks?|insists?)\b)", "", text)
    return not re.search(r"\b(?!(?:How|What|Which|When|Did|The|It|I|We|But|And|At|In|On|For|His|Her|Their)\b)"
                         + _PART + r"\b", text)


def _continued_actor(rows, latest, names):
    """Carry a sole named performer to the next line of the same activity."""
    if len(rows) != 2 or len(names) != 1 or _COMPETING.search(latest) or _UNSAFE.search(latest):
        return None
    first, second = rows
    name = _name(first.owner)
    subject = {"his": "he", "her": "she", "their": "they"}.get(normalize(second.owner))
    if (not subject or normalize(name) != normalize(names[0])
            or first.activity != second.activity or first.period != second.period):
        return None
    # Only adjacent, independently labeled lines with the same action.
    # Full row parsing still checks the quantities, source and event.
    action = re.search(r"\b" + re.escape(name) + r" (rowed|ran|swam|jumped|rode|cycled|covered) ", latest)
    if action and re.search(re.escape(first.label) + r"[.;]\s+(?:the )?next (?:line|row|entry) "
                            r"(?:says|shows|records) " + subject + " " + action[1] + " ", latest, re.I):
        return name


def resolve(ctx, wanted, rows):
    """Look only at user turns. A rejected row cannot introduce an alias."""
    target = _name(wanted.owner)
    original, latest = ctx.original, ctx.updates[-1]
    history = "\n".join((original, *ctx.updates))
    turn = 2 * len(ctx.updates) + 1

    def unclear(mention, names=()):
        return Reference(mention, "", "ambiguous", turn, _distinct(names))

    if not rows:
        if target and re.search(_DOCUMENT, latest, re.I):
            names = _names(latest)
            if len(names) > 1 or (names and normalize(names[0]) != normalize(target)):
                return unclear("", names)
        return None

    if not target:
        if normalize(wanted.owner) in _PRONOUN:
            return unclear(wanted.owner, _names(original))
        if not wanted.owner:
            for row in rows:
                name = _name(row.owner)
                if name and " " not in name:
                    candidates = [n for n in _names(history) if normalize(n.split()[0]) == normalize(name)]
                    if len(candidates) > 1:
                        return unclear(row.owner, candidates)
                if normalize(row.owner) in _PRONOUN and len(_names(latest)) > 1:
                    return unclear(row.owner, _names(latest))
        return None
    given = target.split()[0]
    if " " not in target:
        candidates = [n for n in _names(history) if normalize(n.split()[0]) == normalize(given)]
        if len(candidates) > 1:
            return unclear(wanted.owner, candidates)
    implicit = [r for r in rows if (not r.owner or normalize(r.owner) in _PRONOUN) and r.number == wanted.number
                and (len(rows) > 1 or r.activity == wanted.activity or
                     r.activity in {"try", "attempt"} or wanted.activity in {"try", "attempt"} or
                     wanted.activity.endswith(" " + r.activity) or r.activity.endswith(" " + wanted.activity))]
    shorts = [r for r in rows if normalize(_name(r.owner)) == normalize(given)]
    if implicit:
        # A standalone pronoun cannot safely carry a participant from one
        # row to another. In a single result look for an explicit local cue.
        item = implicit[0]
        prefix, label, suffix = latest.partition(item.label)
        cues, names = _local_cues(prefix, latest)
        if name := _continued_actor(rows, latest, names):
            return Reference(item.owner, name, "previous_line", turn)
        # An index in the event label ("sprint two") counts attempts, not people.
        surrounding = prefix + " " + suffix if item.number == 2 and item.phrase.lower().endswith(" two") else latest
        if (not label or len(rows) != 1 or len(names) > 1 or _COMPETING.search(surrounding)
                or _UNSAFE.search(latest) or _ATTRIBUTION.search(suffix)
                or re.search(r"\b(?:and|or|with)\s+[A-Z]", suffix)
                or re.search(r"\b(?:and|or|with)\s+[A-Z]", prefix)):
            return unclear(item.owner, names)
        if len(cues) == 1 and _connects(prefix[cues[0].end():], item.owner, original):
            name = cues[0][1]
            if re.search(rf"\b(?:{_RECORDER}[,:]? {re.escape(name)}|"
                         rf"{re.escape(name)}(?: (?:is|was|as)|,) (?:the )?{_RECORDER})\b", latest, re.I):
                return unclear(item.owner, names)
            if normalize(name) == normalize(given) and " " in target:
                others, multiple = _others(target, history)
                if others or multiple:
                    return unclear(item.owner, (target, *others))
                name = target
            basis = "named_participant" if cues[0].re in _PARTICIPANT_CUES else "document_holder"
            return Reference(item.owner, name, basis, turn)
        # A bare pronoun may continue a single named event directly.
        # Never carry it over a distracting update or an intervening person.
        if (not names and len(ctx.updates) == 1 and single_subject(original, target)
                and re.fullmatch(r"(?i:(?:the |an? )?" + _DOCUMENT +
                                 r" (?:shows|lists|gives|records|recorded|confirms|confirmed|says)"
                                 r"(?: that)?(?: [\d.,]+ [a-z]+ for)? )", prefix)):
            return Reference(item.owner, target, "single_participant", 1)
        return unclear(item.owner, names)
    if not shorts or len(target.split()) != 2:
        return None
    if len(rows) == 1:
        suffix = latest.partition(shorts[0].label)[2]
        if _ATTRIBUTION.search(suffix) or _UNSAFE.search(latest):
            return unclear(shorts[0].owner)
    others, multiple = _others(target, history)
    if others or multiple:
        return unclear(shorts[0].owner, (target, *others))
    return Reference(shorts[0].owner, target, "given_name", 1)
