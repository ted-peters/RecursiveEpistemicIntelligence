"""Resolve a cited edition within one issuer's recorded history."""

from dataclasses import dataclass
from fractions import Fraction
import operator
import re

from . import evidence_context, result_sources


_WORD = r"previous|earlier|prior|original|initial|first|second|third|later|latest|last|most recent|newest"
OBJECT = re.compile(
    r"['’]s? (?:(?:signed|official|final|published) ){0,3}(" + _WORD + r") "
    r"(?:(?:signed|official|final|published) ){0,3}(?:correction|decision|ruling|record)\b", re.I)


_BACKDATED = re.compile(r"^(?:earlier|before that|previously),\s+|^the [\w -]+? (?:had )?(?:earlier|previously) issued\b", re.I)
_LATER = re.compile(r"^(?:later|after that|subsequently|then),?\s+|^the [\w -]+? (?:later|then|subsequently) issued\b", re.I)
SHORT = re.compile(r"\bthe (" + _WORD + r") (one|(?:signed )?(?:correction|decision|ruling|record))\b", re.I)
_CHOICE = re.compile(
    r"(?:i (?:mean|meant|was referring to) |it was )?the (?:(" + result_sources._ROLE.pattern +
    r")['’]s? )?(?:(" + _WORD + r") )?(signed )?(?:correction|decision|ruling|record)[.!]?", re.I)
_VALUE_INTRO = (
    r"(?:(?P<tentative>i (?:might|may|could) have meant |(?:maybe|perhaps) i meant )|"
    r"i (?:mean|meant|was referring to|referred to) |it was )?the "
    rf"(?:(?P<issuer>{result_sources._ROLE.pattern})['’]s? )?(?P<signed>signed )?")
_DOCUMENT = r"(?:correction|decision|ruling|record)"
_STATED_VALUE = (
    r"(?:(?:(?:that|which) )?(?:showed|gave|listed|reported|recorded|stated|said|read|had|"
    r"shows|gives|lists|reports|records|states|says|reads|has)|"
    r"showing|giving|listing|reporting|recording|stating|reading|with|for|of|at) "
    r"(?:(?:the |a )?(?P<field>score|time|distance) of )?"
    rf"(?P<value>{evidence_context._NUMBER}(?: *[a-z]+)?"
    rf"(?: (?:or|and) {evidence_context._NUMBER}(?: *[a-z]+)?)?)[.!]?")
_BY_VALUE = re.compile(_VALUE_INTRO + _DOCUMENT + " " + _STATED_VALUE, re.I)
_PAIR_BY_VALUE = re.compile(_VALUE_INTRO + rf"(?:{_DOCUMENT}|one) " + _STATED_VALUE, re.I)
# Only a whole answer to a pending document question can use this grammar.
# Do not extend the general quantity reader to event numbers or ranges.
_HYPHEN = r"[-‐‑]"
_ATTRIBUTE = rf"{evidence_context._NUMBER}{_HYPHEN}[a-z]+"
_VALUE_FIRST = re.compile(
    _VALUE_INTRO + rf"(?P<value>{_ATTRIBUTE}(?: (?:or|and) {_ATTRIBUTE})?) "
    rf"(?P<signed_after>signed )?{_DOCUMENT}[.!]?", re.I)
# A direction is part of the document description, never an instruction
# to change the result. Only accept a complete clarification.
_ENDPOINT = rf"{evidence_context._NUMBER}(?: *[a-z]+)?"
_TRANSITION = re.compile(
    _VALUE_INTRO + _DOCUMENT +
    r" (?:(?:(?:that|which) )?(?P<verb>changed|changing|changes|revised|revising|"
    r"corrected|correcting|moved|took|taking|raised|lowered|increased|decreased|reduced|updated)"
    r"(?: (?:it|(?:the |its )?(?P<field>score|time|distance|result)))? )?"
    rf"(?:(?P<forward>from)|to) (?P<first>{_ENDPOINT}) (?(forward)to|from) (?P<second>{_ENDPOINT})[.!]?", re.I)
# Recognize signed or alternative amounts as attempts so the user can
# retry. Only one positive magnitude with its own unit may select a link.
_QUANTITY_CHOICE = rf"[+−-]?{_ENDPOINT}(?: (?:or|and) [+−-]?{_ENDPOINT})?"
_AMOUNT = rf"(?P<amount>{_QUANTITY_CHOICE})"
_BOUND = rf"(?P<role>from|to) (?P<endpoint>{_QUANTITY_CHOICE})"
_FIELD = r"(?P<field>score|time|distance|result)"
_DELTA_INTRO = _VALUE_INTRO + _DOCUMENT + r" (?:(?:that|which) )?"
_DIRECTED = (
    _DELTA_INTRO + r"(?P<direction>raised|increased|lowered|decreased|reduced|cut|"
    r"raising|increasing|lowering|decreasing|reducing)"
    rf"(?: (?:it|(?:the |its ){_FIELD}))? ")
_DELTA_BY = re.compile(_DIRECTED + rf"by {_AMOUNT}(?:,? {_BOUND})?[.!]?", re.I)
_BOUND_FIRST = re.compile(_DIRECTED + rf"{_BOUND},? by {_AMOUNT}[.!]?", re.I)
_DELTA_ACTION = re.compile(
    _DELTA_INTRO + rf"(?P<direction>added|deducted|subtracted|took) {_AMOUNT}"
    rf"(?: (?P<preposition>to|from|off) the {_FIELD})?[.!]?", re.I)
_DELTA_NOUN = re.compile(
    _VALUE_INTRO + rf"(?:{_DOCUMENT} (?:for|with) (?:the |a )?)?"
    rf"(?P<amount>{_ATTRIBUTE}) (?P<direction>increase|decrease|reduction|deduction)"
    rf"(?: (?:to|in) the {_FIELD})?(?: {_BOUND})?[.!]?", re.I)
# These fragments are meaningful only in the reply to a document prompt.
# Keep them out of the general measurement and official record readers.
_ONE_ENDPOINT = (
    r"(?:(?P<start>from|(?:started|starting|began|beginning) (?:at|from))|"
    rf"to|(?:ended|ending|finished|finishing) at) (?P<endpoint>{_QUANTITY_CHOICE})[.!]?")
_DOCUMENT_ENDPOINT = re.compile(
    _VALUE_INTRO + rf"(?:{_DOCUMENT}|one) (?:(?:that|which) )?" + _ONE_ENDPOINT, re.I)
_SHORT_ENDPOINT = re.compile(
    rf"(?P<tentative>maybe |perhaps )?(?:(?:it|the {_FIELD}) )?" + _ONE_ENDPOINT, re.I)
_PAIR_SHORT_ENDPOINT = re.compile(r"i (?:mean|meant) " + _SHORT_ENDPOINT.pattern, re.I)
# Only a reply about a pending pair can supply an implicit reading. Keep
# these forms out of the general measurement and ruling grammars.
_AT_REFERENCE = r"(?:at (?=that |the same )|(?=there))"
_INDIRECT_ENDPOINT = re.compile(
    rf"(?:{_VALUE_INTRO}(?:{_DOCUMENT}|one) (?:(?:that|which) )?|"
    rf"(?:i (?:mean|meant) )?(?:(?:it|the {_FIELD}) )?)"
    rf"(?:(?P<start>(?:started|starting|began|beginning) (?:from |{_AT_REFERENCE})|from )|"
    rf"(?:ended|ending|finished|finishing) {_AT_REFERENCE}|to )"
    r"(?P<reference>there|(?:that(?: same)?|the same) (?:value|reading|number))[.!]?", re.I)
_RETRY = re.compile(r"^(?:actually|no),\s+(?=i (?:meant|mean) the )", re.I)
_PAIR_RANK = {"first": 1, "earlier": 1, "former": 1, "second": 2, "later": 2, "latter": 2, "last": 2}
_PAIR_WORD = re.compile(rf"\b(?:{'|'.join(_PAIR_RANK)}|third|fourth)\b", re.I)
_PAIR_NOUN = rf"(?:{_DOCUMENT}|change|increase|decrease)"
_LINK_VERB = r"started|starting|starts|began|beginning|begins|ended|ending|ends|finished|finishing|finishes"
_LINKED_CHANGE = re.compile(
    _VALUE_INTRO + rf"(?P<noun>one|{_PAIR_NOUN}) (?:(?:that|which) )?"
    rf"(?P<subject>{_LINK_VERB}) (?:(?:right |exactly )?where|"
    r"at the (?:same )?(?:value|reading|number)(?: that| where)?) "
    rf"the other(?: (?P<group>one|{_PAIR_NOUN}))? (?P<other>{_LINK_VERB})(?: at)?[.!]?", re.I)
_COMPARISON_SUBJECT = (_VALUE_INTRO + rf"(?P<noun>one|{_PAIR_NOUN}) (?:(?:that|which) )?"
                       rf"(?P<subject>{_LINK_VERB}) ")
_OTHER_CHANGE = rf"the other(?: (?P<group>one|{_PAIR_NOUN}))?"
_COMPARISON_TARGET = rf"(?: than {_OTHER_CHANGE}(?: (?:did|does|(?P<other>{_LINK_VERB})))?)?"
_LIMITS = {"at least": operator.ge, "more than": operator.gt,
           "at most": operator.le, "less than": operator.lt,
           "no less than": operator.ge, "no more than": operator.le,
           "over": operator.gt, "under": operator.lt}
_UPPER_PREFIXES = tuple(word + " " for word, test in _LIMITS.items() if test in (operator.le, operator.lt))
_SINGLE_GAP = (rf"(?:exactly |(?P<bound>{'|'.join(_LIMITS)}) |"
               r"(?P<approximate>about|around|roughly|nearly|almost|approximately) )?"
               rf"(?P<gap>{_QUANTITY_CHOICE})")
_RANGE_EDGE = rf"[+−-]?{_ENDPOINT}"
_NUMERIC_RANGE = (
    rf"(?P<range>(?:(?P<between>strictly between|between)|from) (?P<low>{_RANGE_EDGE}) "
    rf"(?(between)and|to) (?P<high>{_RANGE_EDGE})(?:,? (?P<inclusion>inclusive|exclusive))?"
    rf"|(?P<limit_a>{'|'.join(_LIMITS)}) (?P<edge_a>{_RANGE_EDGE}) (?:and|but) "
    rf"(?P<limit_b>{'|'.join(_LIMITS)}) (?P<edge_b>{_RANGE_EDGE}))")
_GAP = rf"(?:{_NUMERIC_RANGE}|{_SINGLE_GAP})"
_RANGED_ENDPOINT = re.compile(_COMPARISON_SUBJECT + rf"(?:at )?{_NUMERIC_RANGE}[.!]?", re.I)
_SHORT_RANGED_ENDPOINT = re.compile(
    rf"(?:i (?:mean|meant) )?(?:(?:it|the {_FIELD}) )?(?P<subject>{_LINK_VERB}) "
    rf"(?:at )?{_NUMERIC_RANGE}[.!]?", re.I)
_COMPARATIVE = re.compile(
    _COMPARISON_SUBJECT + rf"(?:{_GAP} )?(?P<comparison>higher|lower){_COMPARISON_TARGET}[.!]?", re.I)
_COMPARATIVE_BY = re.compile(
    _COMPARISON_SUBJECT + rf"(?P<comparison>higher|lower){_COMPARISON_TARGET} by {_GAP}[.!]?", re.I)
_COMPARATIVE_OFFSET = re.compile(
    _COMPARISON_SUBJECT + rf"{_GAP} (?P<comparison>above|below) "
    rf"(?:where {_OTHER_CHANGE} (?P<other>{_LINK_VERB})|the other(?: one)?)[.!]?", re.I)
_COMPARATIVE_VALUE = re.compile(
    _VALUE_INTRO + rf"(?P<noun>one|{_PAIR_NOUN}) with the (?P<comparison>higher|lower) "
    r"(?P<subject>starting|initial|ending|final) (?:value|reading|number|(?P<field>score|time|distance))[.!]?", re.I)
_HEDGE = re.compile(r"^(?:maybe |perhaps |i think |"
                    r"i(?: am|['’]m) (?:not sure|unsure|uncertain) (?:if|whether) )", re.I)
_PAIR_REPLY = re.compile(
    _VALUE_INTRO +
    rf"(?P<rank>{_PAIR_WORD.pattern})"
    rf"(?: (?P<noun>one|{_PAIR_NOUN}))?"
    rf"(?: of (?:those|these|the) (?P<count>two|three|four)(?: (?P<group>{_PAIR_NOUN})s)?)?[.!]?", re.I)
# Keep punctuation belonging to a repair ("Actually, ...") in the second
# clause. Only a cue *between* two complete choices can change the first.
_REPAIR = (r"actually|sorry|i['’]m sorry|(?:or )?rather|make that|scratch that|change that to|"
           r"on second thought|i take that back|let me correct that|wait")
_PAIR_SEPARATOR = re.compile(
    rf"(?:\s*(?:,(?!\d)|[;–—])\s*|[.!]\s+)(?:but\s+)?|\s+but\s+|"
    rf"\s+(?=(?:and|or|no|not|{_REPAIR}|i mean)\b)", re.I)
_ALTERNATIVE = re.compile(r"^(?:and|or(?! rather\b))\s+", re.I)
# "No, the second one" revises a choice. "No second one" does not.
_REPAIR_START = re.compile(
    rf"^(?:{_REPAIR}|correction|no(?=\s*[,.:!–—]|\s+i mean)|(?P<mean>i mean))"
    r"\b(?:\s*[,.:!–—]\s*|\s+)", re.I)
_REJECT = re.compile(r"^(?:not|i (?:did not|didn['’]t|do not|don['’]t) mean|it (?:was not|wasn['’]t))\s+", re.I)
_ORDER_MESSAGES = {
    "no_pair": "I don’t have exactly two matching changes to choose from.",
    "unordered": "The records don’t establish which matching correction came first.",
    "outside_pair": "Only two changes match. Please choose the first or the second.",
    "different_pair": "That description doesn’t fit the two matching changes.",
    "rejection_only": "I still need to know which correction you meant.",
    "same_choice": "You selected and ruled out the same correction.",
    "full_history": "I can’t tell whether you’re counting all the documents or just the two matching changes.",
    "two_choices": "You mentioned both corrections without making a final choice.",
    "unclear_no": "I can’t tell whether you’re ruling out that change or correcting your choice.",
    "unmatched_from": "Neither matching change started at that reading.",
    "unmatched_to": "Neither matching change ended at that reading.",
    "invalid_endpoint": "I need one exact reading in the same unit as the matching changes.",
    "missing_reading": "Please give one exact reading before referring back to it.",
    "no_relation": "The two changes don’t share a reading in those roles.",
    "tied_comparison": "Those readings are equal, so neither is higher or lower.",
    "comparison_field": "That measurement doesn’t match the result in these corrections.",
    "comparison_units": "I need both readings in the same unit to compare them.",
    "invalid_gap": "I need one positive difference with its unit.",
    "gap_units": "The difference needs the same unit as the two readings.",
    "wrong_gap": "Neither change matches that exact difference and direction.",
    "invalid_threshold": "Please give one nonnegative threshold with its unit.",
    "threshold_unmet": "Neither change meets that threshold in the stated direction.",
    "invalid_range": "Please give two ordered limits with a unit and a nonempty range.",
    "unclear_boundary": "The difference is exactly on a limit. Does your range include that limit?",
    "range_unmet": "Neither change falls in that range in the stated direction.",
    "reading_units": "The range needs the same unit as the recorded readings.",
    "reading_boundary": "A recorded value is exactly on a limit. Does your range include that limit?",
    "multiple_readings": "Both changes have a reading in that range. Which one did you mean?",
    "no_reading_in_range": "Neither change has a reading in that range for the requested start or end.",
    "approximate_gap": "Please give the exact difference between the two readings.",
    "no_comparison": "Neither change fits that comparison.",
    "ambiguous_relation": "That comparison doesn’t distinguish the two changes.",
    "shared_endpoint": "That reading fits both changes. I still need to know which one you meant.",
}
_UP = {"raised", "increased", "raising", "increasing", "added", "increase"}
_IDENTIFIER = rf"(?:event|race|heat|attempt|dive|jump|throw|lap)(?: |{_HYPHEN})\d+"
_NOT_READING = re.compile(
    _VALUE_INTRO +
    rf"(?:(?P<identifier>{_IDENTIFIER} {_DOCUMENT}|{_DOCUMENT} for (?:the )?{_IDENTIFIER})|"
    rf"(?P<change>{_ATTRIBUTE} (?:increase|decrease|deduction|change|adjustment)"
    rf"(?: (?:to|in) the (?:score|time|distance|correction))?|"
    rf"{_DOCUMENT} (?:that changed the (?:score|time|distance) )?by {evidence_context._NUMBER} [a-z]+))[.!]?", re.I)
_UNIT_NAMES = {
    "score": ("points point pts pt", "strokes stroke"),
    "time": ("seconds second secs sec s", "minutes minute mins min", "hours hour hrs hr"),
    "distance": ("meters meter metres metre m", "centimeters centimeter centimetres centimetre cm",
                 "millimeters millimeter millimetres millimetre mm", "kilometers kilometer kilometres kilometre km",
                 "yards yard yds yd", "feet foot ft", "inches inch", "miles mile"),
}
_UNITS = {name: (field, forms.split()[0]) for field, groups in _UNIT_NAMES.items()
          for forms in groups for name in forms.split()}
_MEASURE = re.compile(rf"({evidence_context._NUMBER}) *([a-z]+)", re.I)
_READING_FROM = re.compile(
    r"(?:(?:the |its |their )?(?:score|time|distance|result|total|reading|figure|value) )?"
    r"(?:directly |straight )?(?:from|off) ", re.I)
_REPORTS = re.compile(
    r"\b(?:two|both|a pair of|earlier and later|first and second) "
    r"(?:(?:media|news|press|television|radio|webcast|score|timing) )?(?:reports|broadcasts|articles|feeds)\b"
    r"|\b(?:earlier|later|first|second|previous|latest) (?:\w+ ){0,2}(?:report|broadcast|article|feed)\b", re.I)


def competing_reports(text):
    """An explicitly ordered pair of reports can also be 'the earlier one'."""
    return bool(_REPORTS.search(text) or (
        re.search(r"\bearlier\b", text, re.I) and re.search(r"\blater\b", text, re.I)
        and re.search(r"\b(?:reported|showed|listed|displayed)\b", text, re.I)))


def short_object(tail):
    """Only a whole object or a directed reading from it, never its date or signer."""
    tail = tail.strip().rstrip(".!")
    prefix = _READING_FROM.match(tail)
    return SHORT.fullmatch(tail, prefix.end() if prefix else 0)


def _ordered(rows):
    # The user can report the documents in either order. Without a
    # sequence cue, presentation order alone does not date a ruling.
    if len(rows) != 2:
        return False
    second = rows[1]["support"]
    return bool("replaces_turn" in rows[1] or _BACKDATED.match(second) or _LATER.match(second))


def bind_short(match, records):
    """Freeze the visible pair. Neither score agreement nor current status selects a document."""
    word = match[1].lower()
    rows = records.history
    issuers = {records.sources[r["support_turn"]] for r in rows}
    competing = match[2].lower() == "one" and (records.competing_reports or records.reference)
    if _ordered(rows) and len(issuers) == 1 and not competing and not records.other_documents:
        issuer, = issuers
        if issuer and (selected := select(rows, word)):
            return issuer, dict(word=word, support_turn=selected["support_turn"])
    return None, dict(word=word, support_turn=None, reference=match[0].lower())


def _question(version):
    return f"Which source and document do you mean by “{version['reference']}”?"


def _measurement_choice(text):
    match = (_BY_VALUE.fullmatch(text) or _VALUE_FIRST.fullmatch(text)
             or _TRANSITION.fullmatch(text) or _DELTA_BY.fullmatch(text) or _BOUND_FIRST.fullmatch(text)
             or _DELTA_ACTION.fullmatch(text) or _DELTA_NOUN.fullmatch(text)
             or _NOT_READING.fullmatch(text))
    return match.groupdict() if match else None


def _endpoint_reply(text):
    return _DOCUMENT_ENDPOINT.fullmatch(text) or _SHORT_ENDPOINT.fullmatch(text)


def _pair_reply(text, *, allow_named=False):
    """A named 'first correction' still counts the entire document history."""
    hedge = _HEDGE.match(text)
    if hedge:
        text = text[hedge.end():]
    match = _PAIR_REPLY.fullmatch(text) or _PAIR_REPLY.fullmatch("the " + text)
    if match:
        named = not match["count"] and bool(re.fullmatch(_DOCUMENT, match["noun"] or "", re.I))
        if not named or allow_named:
            return dict(match.groupdict(), uncertain=bool(hedge), full_history=named)


def _pair_reference(text, *, allow_named=False, antecedent=None):
    """Read one side of a choice, rejection or revision within a pending pair."""
    if ordinal := _pair_reply(text, allow_named=allow_named):
        return ordinal
    if ranged := _ranged_endpoint(text):
        return ranged
    hedge = _HEDGE.match(text)
    if hedge:
        text = text[hedge.end():]
    if match := _INDIRECT_ENDPOINT.fullmatch(text):
        raw = match.groupdict()
        role = "from" if raw["start"] else "to"
        # Inherit just the literal, never the role or the supporting
        # document. Each side must pass its own measurement checks.
        literal = (antecedent or {}).get("endpoint", {}).get("value")
        if literal and not re.fullmatch(rf"{_ENDPOINT}|{_ATTRIBUTE}", literal, re.I):
            literal = None
        endpoint = dict(role=role, value=literal, reference=raw["reference"])
    elif match := _endpoint_reply(text) or _PAIR_SHORT_ENDPOINT.fullmatch(text):
        raw = match.groupdict()
        role = "from" if raw["start"] else "to"
        endpoint = dict(role=role, value=raw["endpoint"])
    elif match := _PAIR_BY_VALUE.fullmatch(text) or _VALUE_FIRST.fullmatch(text):
        # A reading shown on a correction is the resulting value.
        raw = match.groupdict()
        endpoint = dict(role="to", value=raw["value"])
    else:
        return
    return dict(endpoint=endpoint, field=raw.get("field"),
                issuer=raw.get("issuer"), signed=raw.get("signed") or raw.get("signed_after"),
                tentative=raw.get("tentative"), uncertain=bool(hedge))


@dataclass(frozen=True)
class _PairSelection:
    choice: dict | None
    rejected: tuple[dict, ...] = ()
    initial: dict | None = None
    revised: bool = False
    unclear_no: bool = False


def _range_detail(match):
    """Keep the literal limits. Only explicit wording can settle endpoint inclusion."""
    detail = dict(text=match["range"])
    if match["limit_a"]:
        for suffix in ("a", "b"):
            test = _LIMITS[match["limit_" + suffix].casefold()]
            name = "low" if test in (operator.ge, operator.gt) else "high"
            detail[name] = match["edge_" + suffix]
            detail["include_" + name] = test in (operator.ge, operator.le)
    else:
        inclusion = match["inclusion"]
        strict = bool(re.fullmatch("strictly between", match["between"] or "", re.I))
        include = bool(re.fullmatch("inclusive", inclusion or "", re.I)) if inclusion or strict else None
        detail.update(low=match["low"], high=match["high"], include_low=include, include_high=include)
        if strict and include:
            detail["contradictory"] = True
    return detail


def _reading_role(verb):
    # Follow the same Unicode case rules as the expression that admitted the verb.
    return "from" if re.match(r"start|beg|initial", verb, re.I) else "to"


def _ranged_endpoint(text):
    """Only a whole clause without a comparison describes the reading itself."""
    hedge = _HEDGE.match(text)
    offset = hedge.end() if hedge else 0
    match = _RANGED_ENDPOINT.fullmatch(text, offset) or _SHORT_RANGED_ENDPOINT.fullmatch(text, offset)
    if match:
        raw = match.groupdict()
        choice = {key: raw.get(key) for key in ("issuer", "signed", "tentative", "noun", "field")}
        endpoint = dict(role=_reading_role(match["subject"]), range=_range_detail(match))
        return dict(choice, endpoint=endpoint, uncertain=bool(hedge))


def _linked_change(text):
    """The subject is the requested change. 'The other' only supplies a comparison."""
    hedge = _HEDGE.match(text)
    offset = hedge.end() if hedge else 0
    match = (_LINKED_CHANGE.fullmatch(text, offset) or _COMPARATIVE.fullmatch(text, offset)
             or _COMPARATIVE_BY.fullmatch(text, offset) or _COMPARATIVE_OFFSET.fullmatch(text, offset)
             or _COMPARATIVE_VALUE.fullmatch(text, offset))
    if match:
        choice = match.groupdict()
        subject = choice.pop("subject")
        # "Ended higher than the other" compares two endings. Only an
        # explicit second verb can switch the other reading to its start.
        other = choice.pop("other", None) or subject
        choice["relation"] = dict(role=_reading_role(subject), other_role=_reading_role(other))
        if comparison := choice.pop("comparison", None):
            choice["relation"]["comparison"] = "higher" if comparison.lower() in ("higher", "above") else "lower"
        if choice.get("range"):
            choice["relation"]["range"] = _range_detail(match)
        elif gap := choice.pop("gap", None):
            choice["relation"]["gap"] = gap
            if bound := choice.pop("bound", None):
                choice["relation"]["bound"] = bound.casefold()
            if approximate := choice.pop("approximate", None):
                choice["relation"]["approximate"] = approximate
        return dict(choice, uncertain=bool(hedge))


def _pair_selection(text):
    """Use complete clauses so a unit such as 'second' cannot stand in for an ordinal."""
    denied = _REJECT.match(text)
    offset = denied.end() if denied else 0
    if relation := _linked_change(text[offset:]):
        return _PairSelection(None, (relation,)) if denied else _PairSelection(relation)
    # Keep standalone affirmative readings with the existing measurement
    # readers. A rejection alone must never select the remaining document.
    if denied:
        if excluded := _pair_reference(text[offset:]):
            return _PairSelection(None, (excluded,))
    elif start := _ranged_endpoint(text) or _pair_reply(text):
        return _PairSelection(start)
    elif _INDIRECT_ENDPOINT.fullmatch(text):
        return _PairSelection(_pair_reference(text))
    for boundary in _PAIR_SEPARATOR.finditer(text, offset):
        first = text[offset:boundary.start()]
        if start := _pair_reference(first, allow_named=True):
            if pair := _second_clause(first, start, denied, text[boundary.end():]):
                return pair


def _second_clause(first, start, denied, second):
    alternative = _ALTERNATIVE.match(second)
    if alternative:
        second = second[alternative.end():]
    negative = _REJECT.match(second)
    if denied or negative:
        end = _pair_reference(second[negative.end():] if negative else second, allow_named=True, antecedent=start)
        if not end:
            return
        # "And not" confirms an exclusion. "Or not" leaves it unsettled.
        if alternative and alternative[0].strip().lower() == "or":
            end["uncertain"] = True
        if denied and negative:
            return _PairSelection(None, (start, end))
        return _PairSelection(end, (start,)) if denied else _PairSelection(start, (end,))
    if start.get("full_history"):
        return
    cue = _REPAIR_START.match(second)
    if not cue and second.lower().startswith("no "):
        if end := _pair_reference(second[3:], antecedent=start):
            return _PairSelection(end, initial=start, unclear_no=True)
        return
    replacement = re.sub(r" instead(?=[.!]?$)", "", second[cue.end():], flags=re.I) if cue else second
    end = _pair_reference(replacement, antecedent=start)
    if end:
        # "I mean X. I mean Y." is symmetric. A contrast with "I meant X"
        # or a standalone "X" makes "I mean Y" a repair.
        revised = bool(cue and not alternative and
                       (cue["mean"] is None or not first.lower().startswith("i mean ")))
        return _PairSelection(end, initial=start, revised=revised)


def possible_choice(line, previous_answer):
    """Route abbreviated replies only after a document prompt."""
    if "Which source and document do you mean by “" not in previous_answer:
        return False
    text = line.strip()
    retry = _RETRY.sub("", text)
    return bool(_measurement_choice(retry) or _endpoint_reply(text) or _pair_selection(retry)
                or (text != retry and _CHOICE.fullmatch(retry)))


def _reading(value):
    """Normalize spelling and decimal padding only. Never round or convert units."""
    match = _MEASURE.fullmatch(value)
    if match and (unit := _UNITS.get(match[2].lower())):
        return evidence_context.number_key(match[1]), unit


def _display_reading(value, shared_unit=None):
    """Render a standalone measurement without changing the literal citation."""
    if re.search(_HYPHEN, value):
        number, unit = re.split(_HYPHEN, value)
        name = _UNITS[unit.lower()][1]
    elif shared_unit and re.fullmatch(evidence_context._NUMBER, value):
        number, name = value, shared_unit
    else:
        return value
    if evidence_context.number_key(number) == ("1", ""):
        name = {"feet": "foot", "inches": "inch"}.get(name, name.removesuffix("s"))
    return f"{number} {name}"


def _eligible(choice, records, row):
    issuer = (choice["issuer"] or "").lower()
    source = records.sources.get(row["support_turn"], row.get("source"))
    signed = choice["signed"] or choice.get("signed_after")
    return ((not issuer or issuer == source)
            and (not signed or re.search(r"\bsigned\b", row["support"], re.I)))


def _attempt(note, reply, candidates, *, reading=None, **details):
    prior = note["evidence"].get("document_attempts", [])
    attempt = dict(reply, reading=reading, candidates=candidates, **details)
    note["evidence"] = dict(note["evidence"], document_attempts=[*prior, attempt])


def _choose_by_value(choice, note, records, reply):
    """Only the user's explicit selection may search history by measurement."""
    value = choice.get("value")
    # Retain the original phrase for audit. Only the lookup key loses
    # its hyphen, and only after matching the complete document phrase.
    reading = _reading(re.sub(_HYPHEN, " ", value)) if value and not choice["tentative"] else None
    if reading and choice.get("field") and choice["field"].lower() != reading[1][0]:
        reading = None
    candidates = []
    if reading:
        for row in (*records.history, *records.other_documents):
            if _eligible(choice, records, row) and _reading(row["value"]) == reading:
                candidates.append(row["support_turn"])
    # An extra report can block a unique selection. Only a document in
    # the verified history may supply the cited reading.
    candidates.sort()
    if len(candidates) == 1 and records.sources.get(candidates[0]):
        key, = candidates
        note.update(origin=records.sources[key], version=dict(word=None, reading=value, support_turn=key))
        note["evidence"] = dict(note["evidence"], document_clarification=reply)
    else:
        # An unsuccessful choice still belongs to the document question.
        # Keep it out of the official revision and withdrawal readers.
        details = {}
        if choice.get("change") or choice.get("identifier"):
            details["reason"] = "change" if choice.get("change") else "identifier"
        _attempt(note, reply, candidates, reading=value if reading else None, **details)


def _paired_readings(choice, values, records):
    """Share one stated unit. Bare numbers require a named field with just one known scale."""
    if choice["tentative"]:
        return
    field = (choice["field"] or "").lower()
    units = set()
    numbers = []
    for value in values:
        if re.fullmatch(evidence_context._NUMBER, value):
            numbers.append(value)
        elif reading := _reading(value):
            units.add(reading[1])
            numbers.append(_MEASURE.fullmatch(value)[1])
        else:
            return
    if not units:
        if field in ("", "result"):
            return
        for row in (*records.history, *records.other_documents):
            if not (reading := _reading(row["value"])):
                return
            units.add(reading[1])
    if len(units) != 1:
        return
    unit, = units
    if field not in ("", "result", unit[0]):
        return
    return tuple((evidence_context.number_key(n), unit) for n in numbers)


def _endpoints(choice, change, records):
    readings = _paired_readings(choice, (change["from"], change["to"]), records)
    if not readings:
        return
    old, new = (_exact(value) for value, _ in readings)
    verb = (choice["verb"] or "").lower()
    if (old == new or (verb in ("raised", "increased") and old > new)
            or (verb in ("lowered", "reduced", "decreased") and old < new)):
        return
    return readings


def _replacements(choice, records):
    """Citations can name historical replacements. Chronology alone supplies no link."""
    history = {row["support_turn"]: row for row in records.history}
    for key, new in history.items():
        old = history.get(new.get("replaces_turn"))
        if not old or old["status"] != "superseded" or old.get("ended_turn") != key:
            continue
        issuer = records.sources.get(key)
        if issuer and issuer == records.sources.get(old["support_turn"]) and _eligible(choice, records, new):
            yield old, new


def _exact(number):
    """Represent a normalized decimal exactly, independently of decimal context precision."""
    whole, fraction = number
    return Fraction(int(whole + fraction), 10**len(fraction))


def _difference_matches(before, after, amount, up):
    if not before or not after or not before[1] == after[1] == amount[1]:
        return False
    size = _exact(amount[0])
    return size > 0 and _exact(after[0]) - _exact(before[0]) == (size if up else -size)


def _amount_matches(choice, old, new):
    verb = choice["direction"].lower()
    if "preposition" in choice:
        expected = {"added": "to", "deducted": "from", "subtracted": "from", "took": "off"}[verb]
        prep = (choice["preposition"] or "").lower()
        if (prep or verb == "took") and prep != expected:
            return False
    value = choice["amount"]
    if re.fullmatch(_ATTRIBUTE, value, re.I):
        value = re.sub(_HYPHEN, " ", value)
    amount = _reading(value)
    if not amount or (choice["field"] or "").lower() not in ("", "result", amount[1][0]):
        return False
    before, after = _reading(old["value"]), _reading(new["value"])
    return _difference_matches(before, after, amount, verb in _UP)


def _joint_matches(choice, description, records, links):
    """Both clues must hold on one link. Each clue can have several candidates."""
    role = choice["role"].lower()
    description[role] = choice["endpoint"]
    by_amount, by_value = [], []
    description.update(amount_candidates=by_amount, endpoint_candidates=by_value)
    value = choice["amount"]
    if re.fullmatch(_ATTRIBUTE, value, re.I):
        value = re.sub(_HYPHEN, " ", value)
    readings = _paired_readings(choice, (value, choice["endpoint"]), records)
    if not readings:
        return []
    amount, endpoint = readings
    matches = []
    for old, new in links:
        before, after = _reading(old["value"]), _reading(new["value"])
        amount_ok = _difference_matches(before, after, amount, description["direction"] == "increase")
        endpoint_ok = (before if role == "from" else after) == endpoint
        # Both lists identify the replacing document, including for a
        # 'from' clue that is checked against its predecessor.
        if amount_ok:
            by_amount.append(new["support_turn"])
        if endpoint_ok:
            by_value.append(new["support_turn"])
        if amount_ok and endpoint_ok:
            matches.append(new)
    return matches


def _choose_transition(choice, note, records, reply, *, prior=None):
    """Match a pair of readings or a directed amount against each explicit link once."""
    links = list(_replacements(choice, records)) if not choice["tentative"] else []
    if "amount" in choice:
        kind = "delta"
        direction = "increase" if choice["direction"].lower() in _UP else "decrease"
        description = dict(direction=direction, amount=choice["amount"])
        if prior:
            # The earlier issuer, signature and amount constraints are
            # already reflected in this exact set of replacement turns.
            links = [(old, new) for old, new in links if new["support_turn"] in prior["candidates"]]
            description["amount_turn"] = prior["turn"]
        if choice.get("role"):
            matches = _joint_matches(choice, description, records, links)
        else:
            matches = [new for old, new in links if _amount_matches(choice, old, new)]
    else:
        kind = "transition"
        start, end = choice["first"], choice["second"]
        if not choice["forward"]:
            start, end = end, start
        description = {"from": start, "to": end}
        readings = _endpoints(choice, description, records)
        matches = [new for old, new in links if readings == (_reading(old["value"]), _reading(new["value"]))]
    if len(matches) == 1:
        row, = matches
        key = row["support_turn"]
        description["from_turn"] = row["replaces_turn"]
        note.update(origin=records.sources[key], version={"word": None, "support_turn": key, kind: description})
        note["evidence"] = dict(note["evidence"], document_clarification=reply)
    else:
        reason = "tentative_transition" if choice["tentative"] else "transition"
        if kind == "delta" and not links and not choice["tentative"]:
            reason = "change"
        _attempt(note, reply, [row["support_turn"] for row in matches], reason=reason, **{kind: description})


def _narrow_change(match, note, records, reply):
    """Use only the immediately preceding, still ambiguous directed amount."""
    choice = match.groupdict()
    role = "from" if choice.pop("start") else "to"
    attempts = note["evidence"].get("document_attempts")
    prior = attempts[-1] if attempts else {}
    delta = prior.get("delta", {})
    if (prior.get("reason") != "transition" or len(prior["candidates"]) < 2
            or set(delta) != {"amount", "direction"}):
        _attempt(note, reply, [], reason="endpoint", **{role: choice["endpoint"]})
        return
    combined = dict(issuer=None, signed=None, field=None, role=role, **delta)
    combined.update(choice)
    _choose_transition(combined, note, records, reply, prior=prior)


def _ordered_changes(records, candidates):
    """Prove the order by following replacements, even across unrelated changes."""
    links = {row["support_turn"]: row for _, row in _replacements(dict(issuer=None, signed=None), records)}
    if len(set(candidates)) != 2 or not all(key in links for key in candidates):
        return
    # A transcript can interleave judges or contain two disconnected histories.
    # Mention order and the numerical values supply no ordering evidence.
    for later, earlier in (candidates, candidates[::-1]):
        cursor = later
        seen = set()
        while cursor in links:
            if cursor in seen:
                return
            seen.add(cursor)
            cursor = links[cursor]["replaces_turn"]
        if earlier in seen:
            return links[earlier], links[later]


def _fits_pair(choice, records, ordered, change):
    if not all(_eligible(choice, records, row) for row in ordered):
        return False
    for key in ("noun", "group"):
        noun = choice.get(key) or ""
        for direction in ("increase", "decrease"):
            if re.fullmatch(direction, noun, re.I) and direction != change.get("direction"):
                return False
    return True


def _display_gap(distance, first, second, unit):
    """Keep the finer reading's decimal places, even beyond float precision."""
    places = max(len(_MEASURE.fullmatch(s)[1].partition(".")[2]) for s in (first, second))
    scale = 10**places
    whole, part = divmod(int(distance * scale), scale)
    value = f"{whole}.{part:0{places}d}" if places else str(whole)
    return _display_reading(value, unit)


def _range_values(interval, unit_error="gap_units"):
    """Use the final unit for an unlabelled first number, without converting units."""
    if interval.get("contradictory") or not {"low", "high"} <= interval.keys():
        return None, "invalid_range"
    values = {}
    unit = None
    first = "high" if interval["text"].casefold().startswith(_UPPER_PREFIXES) else "low"
    for edge in ("low", "high"):
        value = interval[edge]
        if reading := _reading(value):
            if unit and unit != reading[1]:
                return None, unit_error
            unit = reading[1]
            values[edge] = _exact(reading[0])
        elif edge == first and re.fullmatch(evidence_context._NUMBER, value):
            values[edge] = _exact(evidence_context.number_key(value))
        else:
            return None, "invalid_range"
    lo, hi = values["low"], values["high"]
    if lo > hi or (lo == hi and False in (interval["include_low"], interval["include_high"])):
        return None, "invalid_range"
    return (lo, hi, unit), None


def _in_range(value, interval, lo, hi):
    """None means endpoint inclusion matters and the speaker did not specify it."""
    if value == lo:
        return interval["include_low"]
    if value == hi:
        return interval["include_high"]
    return lo < value < hi


def _relation_position(relation, records, ordered, field=None):
    """Check both assignments without assuming which direction the values connect."""
    values = {row["support_turn"]: row["value"] for row in records.history}

    def endpoint(row, role):
        turn = row["replaces_turn"] if role == "from" else row["support_turn"]
        return dict(role=role, reading_turn=turn, value=values[turn])

    comparison = relation.get("comparison")
    # This quantity describes the distance between the selected readings.
    # The amount that originally narrowed the history is a different fact.
    gap = None
    bound = relation.get("bound")
    interval = relation.get("range")
    if interval:
        limits, reason = _range_values(interval)
        if reason:
            return None, reason
        lo, hi, unit = limits
    if "gap" in relation:
        if relation.get("approximate"):
            return None, "approximate_gap"
        gap = _reading(relation["gap"])
        if bound and not gap:
            return None, "invalid_threshold"
        if not gap or (not bound and _exact(gap[0]) <= 0):
            return None, "invalid_gap"
    matches = []
    uncertain = False
    for index, row in enumerate(ordered):
        other = ordered[1-index]
        a = endpoint(row, relation["role"])
        b = endpoint(other, relation["other_role"])
        left, right = _reading(a["value"]), _reading(b["value"])
        if not left or not right or left[1] != right[1]:
            return None, "comparison_units" if comparison else "invalid_endpoint"
        if field and field.lower() != left[1][0]:
            return None, "comparison_field"
        if interval or gap:
            if (unit if interval else gap[1]) != left[1]:
                return None, "gap_units"
            if interval or bound:
                # An upper limit alone would also admit ties and the reverse direction.
                distance = _exact(left[0]) - _exact(right[0])
                if comparison == "lower":
                    distance = -distance
                if distance <= 0:
                    continue
                if interval:
                    fits = _in_range(distance, interval, lo, hi)
                    if fits is None:
                        uncertain = True
                else:
                    fits = _LIMITS[bound](distance, _exact(gap[0]))
            else:
                fits = _difference_matches(right, left, gap, comparison == "higher")
        elif comparison:
            # Compare exact quantities, including significant fractional
            # digits. The units, document order and change size are separate.
            x, y = _exact(left[0]), _exact(right[0])
            fits = x > y if comparison == "higher" else x < y
        else:
            fits = left == right
        if fits:
            detail = dict(a, other=dict(b, support_turn=other["support_turn"]))
            if comparison:
                detail["comparison"] = comparison
            if gap:
                detail["gap"] = relation["gap"]
                if bound:
                    detail["bound"] = bound
            if interval:
                detail["range"] = interval
            if interval or bound:
                detail["actual_gap"] = _display_gap(distance, a["value"], b["value"], left[1][1])
            matches.append(dict(word=None, position=index+1, relation=detail))
    # A possible second match on an unspecified endpoint prevents a unique choice.
    if uncertain:
        return None, "unclear_boundary"
    if not matches:
        if interval:
            return None, "range_unmet"
        if gap:
            return None, "threshold_unmet" if bound else "wrong_gap"
        if comparison:
            return None, "tied_comparison" if relation["role"] == relation["other_role"] else "no_comparison"
        return None, "no_relation"
    if len(matches) != 1:
        return None, "ambiguous_relation"
    return matches[0], None


def _ranged_position(endpoint, values, field):
    """Evaluate both recorded endpoints, including zero, without taking a difference."""
    interval = endpoint["range"]
    limits, reason = _range_values(interval, "reading_units")
    if reason:
        return None, reason
    lo, hi, unit = limits
    if field and field.lower() not in ("result", unit[0]):
        return None, "reading_units"
    matches = []
    for value in values:
        reading = _reading(value)
        if not reading or reading[1] != unit:
            return None, "reading_units"
        matches.append(_in_range(_exact(reading[0]), interval, lo, hi))
    if None in matches:
        return None, "reading_boundary"
    if all(matches):
        return None, "multiple_readings"
    if not any(matches):
        return None, "no_reading_in_range"
    return matches.index(True), None


def _pair_position(choice, records, ordered):
    """Locate one reference without committing a choice or searching outside the pair."""
    if relation := choice.get("relation"):
        return _relation_position(relation, records, ordered, choice.get("field"))
    if "rank" in choice:
        word = choice["rank"].lower()
        return dict(word=word, position=_PAIR_RANK[word]), None
    endpoint = choice["endpoint"]
    # A starting reading belongs to the predecessor. The citation still
    # selects the replacing document, even for nonconsecutive matches.
    role = endpoint["role"]
    field = "replaces_turn" if role == "from" else "support_turn"
    history = {row["support_turn"]: row["value"] for row in records.history}
    values = [history[row[field]] for row in ordered]
    if "range" in endpoint:
        index, reason = _ranged_position(endpoint, values, choice.get("field"))
        if reason:
            return None, reason
        evidence = dict(endpoint, value=values[index], reading_turn=ordered[index][field])
        return dict(word=None, position=index+1, endpoint=evidence), None
    value = endpoint["value"]
    if re.fullmatch(_ATTRIBUTE, value, re.I):
        value = re.sub(_HYPHEN, " ", value)
    readings = _paired_readings(choice, [*values, value], records)
    if not readings:
        return None, "invalid_endpoint"
    if readings[-1] not in readings[:-1]:
        return None, "unmatched_" + role
    if readings[0] == readings[1]:
        return None, "shared_endpoint"
    index = readings.index(readings[-1])
    evidence = dict(endpoint, reading_turn=ordered[index][field])
    return dict(word=None, position=index+1, endpoint=evidence), None


def _bind_pair(selection, note, records, reply, prior, kind, ordered):
    """Resolve both references before allowing either to bind the citation."""
    final, reason = _pair_position(selection.choice, records, ordered)
    if reason:
        return reason
    order = dict(final, choice_turn=prior["turn"], candidates=[r["support_turn"] for r in ordered])
    if selection.initial or selection.rejected:
        original = selection.initial or selection.rejected[0]
        other, reason = _pair_position(original, records, ordered)
        if reason:
            return reason
        same = other["position"] == final["position"]
        if selection.rejected and same:
            return "same_choice"
        if selection.unclear_no:
            return "unclear_no"
        if selection.initial and not selection.revised and not same:
            return "two_choices"
        other["support_turn"] = order["candidates"][other["position"]-1]
        order["initial" if selection.initial else "rejected"] = other
    row = ordered[final["position"]-1]
    key = row["support_turn"]
    version = dict(word=None, support_turn=key, order=order)
    version[kind] = dict(prior[kind], from_turn=row["replaces_turn"])
    note.update(origin=records.sources[key], version=version)
    note["evidence"] = dict(note["evidence"], document_clarification=reply)


def _choose_in_pair(selection, note, records, reply):
    """Check both sides against the same two ordered changes before binding either."""
    choice, rejected = selection.choice, selection.rejected
    choices = [item for item in (selection.initial, choice, *rejected) if item]
    prior = note["evidence"]["document_attempts"][-1]
    candidates = prior["candidates"]
    kind = "delta" if "delta" in prior else "transition"
    change = prior.get(kind)
    if any(item["tentative"] or item["uncertain"] for item in choices):
        reason = "tentative_transition"
    elif prior.get("reason") != "transition" or len(candidates) != 2 or not change:
        reason = "no_pair"
    elif not choice:
        reason = "rejection_only"
    elif any("endpoint" in item and "range" not in item["endpoint"] and item["endpoint"]["value"] is None
             for item in choices):
        reason = "missing_reading"
    elif any(item.get("full_history") for item in choices):
        reason = "full_history"
    elif any(item["rank"].lower() not in _PAIR_RANK or (item["count"] or "two").lower() != "two"
             for item in choices if "rank" in item):
        reason = "outside_pair"
    elif not (ordered := _ordered_changes(records, candidates)):
        reason = "unordered"
    elif not all(_fits_pair(item, records, ordered, change) for item in choices):
        reason = "different_pair"
    else:
        reason = _bind_pair(selection, note, records, reply, prior, kind, ordered)
        if not reason:
            return
    details = dict(ordinal=choice["rank"].lower() if choice and "rank" in choice else None)
    if choice and "endpoint" in choice:
        details["endpoint"] = choice["endpoint"]
    if choice and "relation" in choice:
        details["relation"] = choice["relation"]
    if initial := selection.initial:
        details["initial"] = _reference_detail(initial)
    if rejected:
        details["rejected"] = [_reference_detail(item) for item in rejected]
    _attempt(note, reply, [], reason=reason, **details)


def _reference_detail(item):
    """Keep the requested roles even if an attempted reference cannot be resolved."""
    if "rank" in item:
        return item["rank"].lower()
    return item.get("relation") or item["endpoint"]


def _last_turn(note):
    attempts = note["evidence"].get("document_attempts")
    return (attempts[-1] if attempts else note["evidence"])["turn"]


def clarify(text, statement, turn, previous_answer, records):
    """Return the original user statement when handling a reply to a pending question."""
    pending = [n for n in records.methods if not n["denied"] and "reference" in n.get("version", {})
               and _last_turn(n) == turn-2]
    if len(pending) != 1 or not previous_answer.endswith(_question(pending[0]["version"])):
        return False
    note, = pending
    prefix = f"the {note['channel']} copied "
    reply = dict(turn=turn, statement=statement)
    body = text[len(prefix):] if text.lower().startswith(prefix) else text
    if endpoint := _endpoint_reply(body):
        _narrow_change(endpoint, note, records, reply)
        return note["evidence"]["statement"]
    body = _RETRY.sub("", body)
    if note["evidence"].get("document_attempts") and (pair := _pair_selection(body)):
        _choose_in_pair(pair, note, records, reply)
        return note["evidence"]["statement"]
    if by_value := _measurement_choice(body):
        if "forward" in by_value or "amount" in by_value:
            _choose_transition(by_value, note, records, reply)
        else:
            _choose_by_value(by_value, note, records, reply)
        return note["evidence"]["statement"]
    choice = _CHOICE.fullmatch(body.lower())
    if not choice:
        return False
    issuer, word, signed = choice.groups()
    if any(not issuer or r["source"] == issuer for r in records.other_documents):
        return False
    rows = [r for r in records.history if not issuer or records.sources[r["support_turn"]] == issuer]
    # A named document can disambiguate a pair of reports. An issuer
    # alone cannot choose among several corrections from the same judge.
    if not issuer and len({records.sources[r["support_turn"]] for r in rows}) != 1:
        return False
    if word:
        if word in ("earlier", "later") and not _ordered(rows):
            return False
        selected = select(rows, word)
    else:
        selected = rows[0] if issuer and len(rows) == 1 else None
    if not selected or ((signed or not word) and not re.search(r"\bsigned\b", selected["support"], re.I)):
        return False
    key = selected["support_turn"]
    if not records.sources[key]:
        return False
    note.update(origin=records.sources[key], version=dict(word=word or "signed", support_turn=key))
    note["evidence"] = dict(note["evidence"], document_clarification=reply)
    return note["evidence"]["statement"]


def select(rows, word):
    """Use the supplied history, respecting explicit reversals in a pair."""
    if len(rows) > 1 and any(_BACKDATED.match(r.get("support", "")) for r in rows[1:]):
        # An earlier document may be mentioned second. With more documents
        # that marker alone does not locate it among the other versions.
        if len(rows) != 2 or "replaces_turn" in rows[1]:
            return None
        rows = rows[::-1]
    if word in ("earlier", "later") and len(rows) != 2:
        return None
    index = {"original": 0, "initial": 0, "first": 0, "earlier": 0, "second": 1, "third": 2,
             "previous": -2, "prior": -2, "later": -1, "latest": -1, "last": -1,
             "most recent": -1, "newest": -1}.get(word)
    if index is not None and -len(rows) <= index < len(rows):
        return rows[index]


def bind(text, issuer, records):
    """Freeze the reference at the time of the claim, not the time of the question."""
    for role in result_sources._ROLE.finditer(text):
        match = OBJECT.match(text, role.end())
        if match and (issuer == role[0].lower() or issuer.endswith(" "+role[0].lower())):
            word = match[1].lower()
            rows = [row for row in records.history if records.sources[row["support_turn"]] == issuer]
            selected = select(rows, word)
            return dict(word=word, support_turn=selected["support_turn"] if selected else None)


def applies(version, note):
    """A qualified denial or retraction applies only to that cited document."""
    if not version:
        return True
    target = note.get("version")
    if not target:
        return False
    if version["support_turn"] is None:
        return version == target
    return version["support_turn"] == target["support_turn"]


def describe(note, claim, history, data):
    """Report a user's citation and any discrepancy without changing the current ruling."""
    version = note["version"]
    issuer, source = note["origin"], note["channel"]
    key = version["support_turn"]
    row = next((r for r in history if r["support_turn"] == key), None)
    data.update(issuer=issuer, record=None, version=dict(version, matches_claim=None))
    if not issuer:
        data["question"] = _question(version)
        if attempts := note["evidence"].get("document_attempts"):
            attempt = attempts[-1]
            value = attempt["reading"]
            if message := _ORDER_MESSAGES.get(attempt.get("reason")):
                return message
            if attempt.get("reason") == "identifier":
                return "The event or attempt number alone doesn’t identify the correction."
            if attempt.get("reason") == "endpoint":
                return "I can’t match that value to a previous change. Please give the amount and direction too."
            if attempt.get("reason") == "change":
                if "delta" in attempt:
                    return "I can’t match that change to a documented replacement."
                return "The size of a change doesn’t tell me the resulting value."
            if attempt.get("reason") == "tentative_transition":
                return "I need a definite choice before I can identify the correction."
            if attempt.get("reason") == "transition":
                if len(attempt["candidates"]) > 1:
                    return "More than one correction made that change."
                delta = attempt.get("delta", {})
                if delta.get("amount_candidates") and delta.get("endpoint_candidates"):
                    return "The amount and the stated value point to different corrections."
                return "I can’t match that change to a documented replacement."
            if not value:
                return "I need one definite reading with its unit to identify the correction."
            value = _display_reading(value)
            if not attempt["candidates"]:
                return f"I couldn’t find a matching correction for {value}."
            if len(attempt["candidates"]) > 1:
                return f"More than one correction shows {value}."
        return f"I can’t tell which document the {source} copied."
    qualifier = f"{version['word']} " if version["word"] else ""
    label = f"the {issuer}’s {qualifier}correction"
    if order := version.get("order"):
        ordinal = "first" if order["position"] == 1 else "second"
        label = f"the {ordinal} of the two matching corrections from the {issuer}"
    if not row:
        return f"I can’t identify {label} from the supplied records."
    data["record"] = dict(row, source=issuer)
    match = result_sources.reading(row["value"]) == result_sources.reading(claim["value"])
    data["version"]["matches_claim"] = match
    if change := version.get("transition") or version.get("delta"):
        old = next(r for r in history if r["support_turn"] == change["from_turn"])
        text = f"The {source} copied {label}, which changed the result from {old['value']} to {row['value']}"
        if "delta" in version:
            noun = "an increase" if change["direction"] == "increase" else "a decrease"
            amount = _display_reading(change["amount"], _reading(row["value"])[1][1])
            text += f", {noun} of {amount}"
        text += "."
    else:
        text = f"The {source} copied {label}, which showed {row['value']}."
    if order and (endpoint := order.get("endpoint")) and "range" in endpoint:
        label = "starting" if endpoint["role"] == "from" else "ending"
        text += f" Its {label} value of {endpoint['value']} fits the range you gave, “{endpoint['range']['text']}”."
    if order and (relation := order.get("relation")):
        other = "second" if order["position"] == 1 else "first"
        counterpart = relation["other"]
        if comparison := relation.get("comparison"):
            labels = {"from": "starting", "to": "ending"}
            amount = relation.get("actual_gap", relation.get("gap"))
            gap = f"{amount} " if amount else ""
            text += (f" Its {labels[relation['role']]} value of {relation['value']} was {gap}{comparison} "
                     f"than the {other} change’s {labels[counterpart['role']]} value of {counterpart['value']}.")
            if bound := relation.get("bound"):
                text += f" That meets the “{bound} {relation['gap']}” requirement."
            if interval := relation.get("range"):
                text += f" That difference fits the range you gave, “{interval['text']}”."
        else:
            verbs = {"from": "started", "to": "ended"}
            text += (f" It {verbs[relation['role']]} at {relation['value']}, "
                     f"where the {other} change {verbs[counterpart['role']]}.")
    if order and (excluded := order.get("rejected")):
        other = "first" if excluded["position"] == 1 else "second"
        if endpoint := excluded.get("endpoint"):
            # A start belongs to the preceding ruling. Use its recorded
            # unit even when the user abbreviated or omitted the unit.
            reading = next(r["value"] for r in history if r["support_turn"] == endpoint["reading_turn"])
            verb = "started" if endpoint["role"] == "from" else "ended"
            text += f" You ruled out the {other} change, which {verb} at {reading}."
        else:
            text += f" You ruled out the {other} change as the source."
    if order and (initial := order.get("initial")) and initial["position"] != order["position"]:
        earlier = "first" if initial["position"] == 1 else "second"
        text += f" You changed your choice from the {earlier} to the {ordinal}."
    if not match:
        text += (f" The {claim['source']} showed {claim['value']}. "
                 "The reported copy does not explain the difference.")
    return text
