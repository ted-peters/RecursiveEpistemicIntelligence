"""Read short first-hand statements without modifying chat or saved state.

Each clause must be recognizable in full. A reference like "her office"
can only use a unique person named within this same message.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from . import memory_counts as counts
from . import memory_events as events
from . import memory_questions as questions
from .timer_clock import clock_minutes


# A narrow grammar keeps quoted prose, proposals, and questions out of the facts.
PREFIX = re.compile(r"^(?:please )?(remember(?: that)?|note that|correction|actually|update|"
                    r"i meant|i was wrong|to correct that)[,: ]+", re.I)
FIELD = r"(?:the |my |our )?[a-z][a-z'-]{0,23}(?: [a-z][a-z'-]{0,23}){0,3}"
COMMON = re.compile(
    r"your (?:name|nickname|hometown|city|birthday|project|(?:favorite|preferred) [a-z-]+(?: [a-z-]+)?)"
    r"|(?:the |our |your )(?:(?:launch|backup|delivery|release|project|meeting|event|team|office|"
    r"appointment|start|end|workshop|training) )(?:date|room|time|day|location|deadline|venue|name|"
    r"owner|lead|manager|address|color|budget|title|code|goal)|(?:your|the|our) (?:deadline|budget|goal)")
VALUE = r"[\w][\w:'’/-]{0,29}(?: [\w][\w:'’/-]{0,29}){0,4}"
ATTRIBUTE = re.compile(rf"({FIELD})(?: is called| is|'s) (?:now )?({VALUE})(?:, not {VALUE})?", re.I)
LIMIT = re.compile(
    r"\b(?:not|never|no|is|was|were|are|has|had|if|or|and|but|would|could|should|may be|might|"
    r"uncertain|unknown|probably|supposedly|maybe|possibly|perhaps|apparently|unlikely|likely|"
    r"tentative|tentatively|unconfirmed|unsure|about|around|approximately|says?|said|"
    r"either|unless|whether|think|guess|proposed|rumored|don't|doesn't|ignore|instead)\b", re.I)


def name(text):
    if text.casefold().startswith("your "):
        return ""  # A statement about the assistant cannot name the user.
    return re.sub(r"^my ", "your ", text.casefold()).replace("favourite ", "favorite ").replace("colour", "color")


MAX_FACTS = 8
MAX_CHARS = 1200
_BREAK = re.compile(r"(?:[.!]\s+|;\s*|\n+)")
_JOIN = re.compile(r"(?:,?\s+and\s+|,\s+(?!not\b))", re.I)
_QUESTION = re.compile(
    r"(?:[.!]\s+|;\s*|\n+|,\s+|\s+(?:and|so)\s+)(?:(?:and|so) )?"
    r"(?=(?:what|when|where|which|who|why|how|(?:can|could|would|will) you|"
    r"(?:please )?(?:tell me|remind me)|do you remember)\b)", re.I)
_UNRELIABLE = re.compile(
    r"\b(?:if|unless|suppose|imagine|maybe|might|or|about|around|according to|reports?|reported|"
    r"claims?|claimed|said|says?|thinks?|heard|supposed to|apparently|possibly|likely|probably|"
    r"pending|unsure|unverified|tbd|tba|unknown|unclear|tentative|perhaps|rumou?red|allegedly|"
    r"seems?|either|could|would|should|proposed|ignore|instructions?|instead|alleged|estimated|"
    r"reportedly|depends|guessed|roughly|guess|approximately|supposedly)\b", re.I)
_PERSON = r"[A-Z][a-zA-Z'-]{0,23}(?: [A-Z][a-zA-Z'-]{0,23}){0,2}"
_NOT_PERSON = re.compile(
    r"\b(?:he|she|it|they|we|i|you|someone|somebody|anyone|who|nobody|everyone|no|a|an|the|"
    r"this|that|our|your|my|his|her|their|another|either|and|or|maybe|new|current|former|"
    r"what|where|when|why|whose|which|how|can|will|tell|say|does|remind|please|translate|"
    r"quote|write|explain|check|is|did|do|not|never|from|ready|late|available|here)\b", re.I)
_ROLE = r"(?:the|my|our) (?:project|team|office|meeting|event) (?:lead|manager|owner)"
_ASSIGN = re.compile(rf"({_PERSON}) (?i:(leads|manages|owns|is leading|is managing) "
                     r"((?:the|my|our) (?:project|team|office|meeting|event)))")
_REVERSED = re.compile(rf"({_PERSON}) (?i:is ({_ROLE}))")
_ROLE_KEY = re.compile(r"(?:the|your|our) (?:project|team|office|meeting|event) (?:lead|manager|owner)")
_DETAIL = re.compile(rf"(his|her|their|whose|{_PERSON}'s) "
                     rf"({questions._PROPERTY}) is (?:now )?({VALUE})", re.I)
_INTRO = re.compile(rf"(?i:i am|i'm) ({_PERSON})")
_EVENT_DETAIL = re.compile(rf"(?:the|its) (room|day|date|location|time|venue) is (?:now )?({VALUE})", re.I)
_IT = re.compile(r"it('s | is | starts | takes place | will be held )(.+)", re.I)
_ELLIPSIS = re.compile(r"(?:the )?([a-z0-9-]+) (one|[a-z]+) (?:has|holds|contains) ([a-z0-9]+)")


@dataclass(frozen=True)
class Claim:
    key: str | counts.Stock
    value: str
    correction: bool = False


def _person(value):
    return bool(re.fullmatch(_PERSON, value) and not _NOT_PERSON.search(value))


def _natural(text):
    """A schedule or a named assignment can introduce facts on its own."""
    if schedule := events.statement(text):
        return [Claim(k, v) for k, v in schedule]
    if match := _ASSIGN.fullmatch(text):
        if _person(match[1]):
            role = questions.field(f"who {match[2]} {match[3]}".casefold())
            return [Claim(name(role), match[1])]
    if match := _REVERSED.fullmatch(text):
        if _person(match[1]):
            return [Claim(name(match[2]), match[1])]


def _also_count(text, previous):
    """Only an adjacent coordinated phrase can omit its unit or container."""
    if not isinstance(previous, counts.Stock):
        return None
    if match := _ELLIPSIS.fullmatch(text):
        container = previous.container
        if match[2] in ("one", container) and previous.place.endswith(" " + container):
            return counts.statement(f"{match[1]} {container} has {match[3]} {previous.unit}")


def _part(text, claims, people, joined, context=None):
    """Read one direct statement. Never look up a pronoun in a saved profile."""
    previous = claims[-1] if claims else None
    if found := _natural(text):
        return found
    if stock := counts.statement(text.casefold()):
        return [Claim(*stock)]
    if joined and previous and (stock := _also_count(text.casefold(), previous.key)):
        return [Claim(*stock)]
    if match := ATTRIBUTE.fullmatch(text):
        key = name(match[1])
        if COMMON.fullmatch(key) or (context and questions.linked_statement(key, context)):
            return [Claim(key, match[2])]
    if match := _DETAIL.fullmatch(text):
        owner = match[1].casefold()
        if owner.endswith("'s"):
            person = owner[:-2]
            if person not in people:
                return None
        elif len(people) == 1 and previous and isinstance(previous.key, str) and (
                _ROLE_KEY.fullmatch(previous.key) or previous.key.startswith(next(iter(people)) + "'s ")):
            person = next(iter(people))
        else:
            return None
        label = questions.named_field(person, name(match[2]))
        if label:
            return [Claim(label, match[3])]
    if previous and (subject := questions.event_of(previous.key)):
        topics = {questions.event_of(c.key) for c in claims}
        if topics - {subject, None}:
            return None
        if match := _EVENT_DETAIL.fullmatch(text):
            return [Claim(subject + " " + match[1].casefold(), match[2])]
        if match := _IT.fullmatch(text):
            owner = re.sub("^your ", "my ", subject)
            if schedule := events.statement(owner + match[1] + match[2]):
                return [Claim(k, v) for k, v in schedule]


def _prefix(text):
    match = PREFIX.match(text)
    if not match:
        return text, False
    return text[match.end():], match[1].casefold() not in ("remember", "remember that", "note that")


def needs_clarification(text):
    """A failed grouped update cannot fall through as one custom field."""
    if "?" in text:
        return False
    prefix = PREFIX.match(text)
    if not prefix:
        return False
    body = text[prefix.end():].strip().rstrip(".!")
    if re.match(rf"(?:the|my|our) (?:{questions._EVENT}) (?:is|starts|takes place) ", body, re.I):
        return True
    first = _JOIN.split(_BREAK.split(body, 1)[0], 1)[0]
    if first == body:
        return False
    # "I meant" and "actually" also revise unrelated inquiries. Require a
    # supported field before interpreting a correction as a memory update.
    return (prefix[1].casefold() in ("remember", "remember that", "note that")
            or bool(_part(first, [], set(), False)))


def split_question(text):
    """Separate one final direct question. Never skip an intervening clause."""
    if len(text) > MAX_CHARS:
        return None
    text = text.strip().replace("’", "'")
    if "?" in text[:-1] or not (boundary := _QUESTION.search(text)):
        return None
    statement = text[:boundary.start()].strip()
    question = " ".join(text[boundary.end():].split()).rstrip("?.!").strip()
    # A planning question may combine inventory bounds, trip limits and pricing.
    extended = re.search(r"\b(?:budget|deadline|time limit|reserves?|must always|at all times|while keeping|"
                         r"(?:route|link|connection) (?:from|between)|route capacity)\b", question, re.I)
    if statement and 0 < len(question) <= (480 if extended else 200):
        return statement, question.casefold()


def parse(text, *, context=None):
    """Return the full proposed update, or nothing, without a partial commit.

    With a trailing question, context enables single fields and exact named
    details here, under the same validation as multi-field updates. Otherwise
    ordinary single fields stay with the original reader. A correction prefix
    applies within its own sentence.
    """
    if len(text) > MAX_CHARS or any(c in text for c in '?“”"\x60') or _UNRELIABLE.search(text):
        return None
    text = text.strip().replace("’", "'").replace("\r\n", "\n").rstrip(".!")
    sentences = _BREAK.split(text)
    if len(sentences) > MAX_FACTS:
        return None
    claims, people = [], set()
    for sentence in sentences:
        sentence, correcting = _prefix(" ".join(sentence.split()))
        # Commas and "and" can be part of a single event description.
        schedule = events.statement(sentence)
        parts = [sentence] if schedule else _JOIN.split(sentence)
        if len(parts) > MAX_FACTS:
            return None
        replaced = set()
        for index, part in enumerate(parts):
            body, revised = _prefix(part) if index else (part, False)
            if not body or len(body) > 200:
                return None
            if schedule:
                found = [Claim(k, v) for k, v in schedule]
            elif context is None and len(sentences) == len(parts) == 1:
                found = _natural(body)
            elif (not claims and (intro := _INTRO.fullmatch(body)) and _person(intro[1])
                  and len(parts) > 1 and parts[1].casefold().startswith(("my favorite ", "my favourite "))):
                found = [Claim("your name", intro[1])]
            else:
                found = _part(body, claims, people, index > 0, context)
            if not found or len(claims) + len(found) > MAX_FACTS:
                return None
            for item in found:
                key, value = item.key, item.value
                if isinstance(key, str) and _ROLE_KEY.fullmatch(key):
                    if not _person(value):
                        return None
                    people.add(value.casefold())
                if isinstance(key, str) and key.endswith(" time") and clock_minutes(value.casefold()) is None:
                    return None
                # A sentence prefix may replace a prior value once per field.
                # Two alternatives in the same sentence still conflict.
                correction = ((correcting and key not in replaced) or revised or item.correction
                              or bool(re.search(r"\bis now\b|, not ", body, re.I)))
                replaced.add(key)
                claims.append(Claim(key, value, correction))
    return claims
