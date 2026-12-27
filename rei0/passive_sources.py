"""Read the actor and the supplier of a result directly from a passive clause."""
from dataclasses import dataclass
import re

from . import result_provenance as methods, result_sources, source_versions


_BY = re.compile(r"\bby (?:the (?:same )?|this |that |(?=it\b))", re.I)
_IT = re.compile(r"it\b", re.I)
_FROM = re.compile(r"\b(?:straight |directly )?(?:from|off) (?:the )?", re.I)
_MANNER = re.compile(r"(?:(?:independently|separately|directly|verbatim|manually|"
                     r"originally|later|then|also|simply|just|only|first|exactly) ?)*", re.I)
_STAFF = re.compile(r"(?:['’]s)? (?:staff|crew|team|operator|editor|reporter)\b", re.I)
_RESULT = re.compile(
    r"(?:the )?(?:(?:original|final|reported|posted|published|official|corrected|lap|race|signed) ){0,4}"
    r"(?:reading|number|figure|value|time|score|total|distance|result|mark|split|correction|ruling)", re.I)
_INPUT = re.compile(
    r"(?:the |its |their |an? )?(?:(?:own|separate|independent|original|raw|judges?['’]s?|"
    r"individual|backup|finish|video|race|score|dive|timing|laser|time|measuring) ){0,5}"
    r"(?:marks?|scores?|slips?|cards?|sheets?|tape|footage|video|timestamps?|stamps?|"
    r"timer|clock|stopwatch|camera|frames?|readings|measurements|transponder|sensor|photograph)", re.I)
_TOOL = re.compile(r"(?:from|with|using|based on) (.+)", re.I)
_EVENTS = {"time": {"race", "lap", "heat", "split", "run"},
           "distance": {"jump", "throw"}, "score": {"dive"}}
_MARKS = re.compile(r"(?:the )?(?:(?:original|raw|individual|judges?['’]s?|dive) ){0,4}(?:marks|scores)", re.I)
_ARITHMETIC = re.compile(r"(?:re-?)?(?:totaled|totalled|summed|tallied|added(?: up)?)", re.I)
_CONSULTATION = re.compile(
    r" (?:before|without) (?:ever )?(?:reading|seeing|consulting|receiving|looking at) (?:the )?"
    + result_sources._ROLE.pattern + methods._OFFICIAL_READING.pattern + r"$", re.I)


@dataclass(frozen=True)
class Statement:
    actor: re.Match
    supplier: re.Match | None
    finding: tuple
    denied: bool


def _observed(obj, detail, verb, text, field):
    """A fresh measurement needs a suitable object and evidence of separate work."""
    # Inspecting the measuring equipment or counting slips is not a result.
    # The individual marks can be the direct object of a calculation.
    raw = field == "score" and _MARKS.fullmatch(obj) and _ARITHMETIC.fullmatch(verb)
    event = obj.lower().removeprefix("the ") in _EVENTS.get(field, set())
    if not (raw or _RESULT.fullmatch(obj) or event):
        return False
    if re.search(r"\b(?:correction|ruling|posted|published|reported|official)\b", obj, re.I):
        return False
    if detail:
        tool = _TOOL.fullmatch(detail)
        if not tool or not _INPUT.fullmatch(tool[1]) or not methods._PRIMARY.search(tool[1]):
            return False
        raw = True
    if re.fullmatch(r"(?:re-?)?checked", verb, re.I):
        return bool(raw)
    return bool(raw or methods._SEPARATE.search(text))


def valid_it_subject(text, field):
    """Check the object of 'It ...' before attributing an action to the source."""
    return valid_subject(text, field, 2)


def valid_subject(text, field, subject_end):
    """Require an appropriate action and object after an explicit source or pronoun."""
    body = text[subject_end:].strip().rstrip(".!")
    action = methods._ACTION.search(body)
    if action and methods._ACTOR.fullmatch(body[:action.start()]):
        # In "totaled the marks before seeing the judge's correction",
        # only the marks are the object. Keep the full claim for the
        # separate uncertainty, direction and evidence checks.
        inputs = _CONSULTATION.sub("", body[action.end():].strip())
        obj, *detail = re.split(r" (?=(?:from|with|using|based on) )",
                                inputs, maxsplit=1, flags=re.I)
        obj = re.sub(r" (?:independently|separately)$", "", obj, flags=re.I)
        return _observed(obj, detail[0] if detail else "", action[0], text, field)
    # Copy statements still require a directed link to a known official
    # or source. Do not interpret a pronoun in 'from it' as the copier.
    copy = methods._COPY.search(body)
    if not copy:
        return bool(methods._DENIAL.match(body))
    tail = body[copy.end():].strip()
    if source_versions.short_object(tail):
        return True
    if source := methods._SOURCE.search(tail):
        return bool(methods._FROM.fullmatch(tail[:source.start()]))
    # Matching a prefix like "the judge's signed correction" would also
    # accept the correction's date, identifier or a different recipient.
    owner = result_sources._ROLE.search(tail)
    return bool(owner and methods._FROM.fullmatch(tail[:owner.start()])
                and (owner.end() == len(tail) or methods._OFFICIAL_READING.fullmatch(tail, owner.end())))


def _owner(text, start, end, records):
    """Only an explicit source or a source's reading may be the object of copying."""
    if issuer := result_sources._ROLE.match(text, start, end):
        name = methods._unique(issuer[0].lower(), set(records.sources.values()))
        if name and (issuer.end() == end or methods._OFFICIAL_READING.fullmatch(text, issuer.end(), end)):
            return name, None
    if source := methods._SOURCE.match(text, start, end):
        if methods._POSSESSIVE.fullmatch(text, source.end(), end):
            return source[0].lower(), source
    return None, None


def parse(text, predicate, field, records, *, allow_it=False):
    """Return only a complete directed account. Keep literal match offsets for both roles."""
    end = len(text.rstrip(".! "))
    agent = _BY.search(text, predicate.end())
    if not agent:
        return
    actor = methods._SOURCE.match(text, agent.end())
    if not actor and allow_it:
        actor = _IT.match(text, agent.end())
    if not actor:
        return
    if methods._other_use(text, actor) or any(p.search(text) for k, p in methods._FIELDS.items() if k != field):
        return
    verb = predicate["verb"]
    negative = re.match(r"(?:not |never )", predicate["adverbs"], re.I)
    # Negation may precede "been", be attached to the auxiliary, or
    # immediately precede the participle. Accept exactly one negative.
    denials = [predicate.start(key) for key in ("perfect_negative", "contracted") if predicate[key]]
    if negative:
        denials.append(predicate.start("adverbs"))
    modifiers = predicate["adverbs"][negative.end() if negative else 0:]
    if len(denials) > 1 or not _MANNER.fullmatch(modifiers):
        return
    # Check the auxiliary as well as its arguments. "May have been" and
    # "wasn't necessarily" establish neither a method nor a denial.
    if any(m.start() not in denials for m in methods._UNCERTAIN.finditer(text)):
        return
    denied = bool(denials)
    after = actor.end()
    if actor.re is not _IT and (staff := _STAFF.match(text, after)):
        after = staff.end()
    obj = text[:predicate.start()].strip()
    mid = text[predicate.end():agent.start()].strip()
    tail = text[after:end].strip()
    if methods._ACTION.fullmatch(verb):
        # A trailing adverb describes the work in "summed by it
        # independently". Keep the full text for the separation check.
        if tail.lower() in ("independently", "separately"):
            tail = ""
        if mid and not _MANNER.fullmatch(mid):
            if tail:
                return
            tail = mid
        if _observed(obj, tail, verb, text, field):
            return Statement(actor, None, ("independent", None, False), denied)
        return
    if verb.lower() in {"read", "used"}:
        return
    # The supplier may precede the verb, intervene between verb and actor,
    # or follow the actor. Never guess it from the current signed ruling.
    links = list(_FROM.finditer(text, 0, end))
    if len(links) > 1:
        return
    if links:
        link, = links
        start = link.end()
        if link.start() < predicate.start():
            obj = text[:link.start()].strip()
            stop = predicate.start()
        elif predicate.end() <= link.start() < agent.start():
            mid = text[predicate.end():link.start()].strip()
            stop = agent.start()
        elif link.start() >= after:
            tail = text[after:link.start()].strip()
            stop = end
        else:
            return
        if not _RESULT.fullmatch(obj):
            return
    else:
        start = 4 if text.lower().startswith("the ") else 0
        stop = predicate.start()
        if methods._NEEDS_ORIGIN.fullmatch(verb) or not (re.search(r"['’]s? ", obj) or source_versions.SHORT.fullmatch(obj)):
            return
    if tail or not _MANNER.fullmatch(mid):
        return
    stop = len(text[:stop].rstrip())
    # Both paths above can consume the article. Match it in the original
    # clause so that the actor's citation stays at its literal offset.
    if start >= 4 and source_versions.SHORT.fullmatch(text, start-4, stop):
        return Statement(actor, None, ("copied", None, False), denied)
    origin, source = _owner(text, start, stop, records)
    if origin:
        return Statement(actor, source, ("copied", origin, source is not None), denied)
