"""Resolve short references to sources mentioned by the user in this dispute."""
import re
from copy import copy
from dataclasses import dataclass

from . import result_provenance as methods
from . import passive_sources, source_reference, source_versions


_DEFINITE = re.compile(r"(?:the (?:same )?|that |this )", re.I)
_NAME = re.compile(methods._SOURCE.pattern + r"|\bdesk\b", re.I)
_ONE = re.compile(r"(?:(?:i meant|i mean|it was) )?(?:the )?([\w-]+(?: [\w-]+)?) one[.!]?", re.I)
_PERSON = re.compile(r"\b(?:announcer|commentator|broadcaster|reporter|spectator|coach)$")
_IT_ROLE = re.compile(r"(?:^|\bby |\bfrom |\bto )it\b", re.I)
# The first "it" in "It turns out it copied ..." names no actor.
_FINDING = re.compile(
    r"(?:(?:it (?:now )?(?:turns|turned) out|(?:i|we)(?:['’]ve| have)? (?:just |now |since )?"
    r"(?:found out|discovered|learned|learnt|confirmed|verified|can confirm|checked and found))(?: that)?,?"
    r"|as it (?:turns|turned) out,?|i checked(?: my notes)?\.|after checking(?: my notes)?,|actually,)"
    r" +(?=(?:it|the|this|that)\b)", re.I)
_POSSIBILITY = re.compile(
    r"(?:it (?:seems?|appears?)(?: possible| likely)?|it (?:might|could|may) (?:turn out|be)"
    r"|it(?: is| was|['’]s) (?:possible|likely|unclear)|it looks like)\b", re.I)
_MODAL = re.compile(r"\b(?:may|might|could)(?:(?: well)? have|['’]ve) ", re.I)
_METHOD_BREAK = re.compile(
    r"(?<![.!])[.!]\s+(?:(?:but|yet|however,?)\s+)?"
    r"|(?: *(?:,|[—–]) +| +)(?:but|yet|though|although) +| *; +however,? +", re.I)
_HEDGE = re.compile(
    r"^(?:perhaps|maybe|possibly|probably|i(?: (?:think|suspect|guess|believe|assume)"
    r"|(?:['’]m| am) guessing)(?: that)?) "
    r"|(?:(?<=^it )|(?<=\bwas )|(?<=\bwere ))(?:probably|possibly|perhaps|likely) ", re.I)
_READING_FIELDS = {"score": "score", "total": "score", "time": "time", "split": "time", "distance": "distance"}
_COPY_OBJECT = re.compile(
    r"it (?:copied|repeated|quoted|relayed) (?:the|that|its) (score|total|time|split|distance)", re.I)
_OBJECT_ACTIONS = {
    "score": {"calculated", "computed", "totaled", "totalled", "summed", "tallied"},
    "time": {"timed", "clocked", "measured"},
    "distance": {"measured"},
}
_OBJECT_IT = re.compile(
    r"it (?:(?:independently|separately) )?(\w+) it(?: (?:independently|separately))?", re.I)
_GENERIC_READING = re.compile(r"\b(?:result|reading|number|figure|value|measurement)\b", re.I)
_INPUT_FIELDS = {
    "time": re.compile(r"\b(?:timestamps?|timer|clock|timing sensor)\b", re.I),
    "distance": re.compile(r"\b(?:(?<!video )tape|laser measurements?)\b", re.I),
    "score": re.compile(r"\b(?:judges?['’]s? |original |individual )marks\b", re.I),
}
_METHOD_DETAIL = (
    r"(?:(?:how|where) it (?:got|obtained|calculated|measured) (?:its|the|that) "
    r"(?:score|total|time|distance|result|reading)|(?:what|how|whether) it (?:did|used|worked)(?: that)?)")
_MISSING_METHOD = re.compile(
    r"(?:(?:i(?:['’]m| am) (?:still )?(?:not sure|unsure|uncertain|not certain)|nobody knows"
    r"|i (?:still )?(?:(?:don['’]t|do not) (?:know|remember|recall)"
    r"|(?:can['’]t|cannot) (?:tell|say|confirm|remember|recall|verify)))"
    rf"(?: (?:that|for sure|yet|right now|at the moment|{_METHOD_DETAIL}))?"
    r"|i (?:still )?(?:haven['’]t|have not) checked(?: yet)?"
    r"|(?:maybe|perhaps)(?: it did)?|it (?:might|may|could) have"
    rf"|(?:{_METHOD_DETAIL}|(?:its|the) (?:source|method)) (?:is|remains) (?:unknown|unclear))[.!]?", re.I)
_CHECK = r"(?:double[- ]?)?check(?: my notes)?"
_PAUSE = re.compile(
    rf"(?:(?:i (?:still )?(?:need|have) to|i(?:['’]ll| will)(?: have to)?) {_CHECK}"
    rf"|let me (?:think|{_CHECK})"
    rf"|(?:give me |i need |just )?(?:a|one) (?:moment|second|minute)(?: to (?:think|{_CHECK}))?"
    r"|hang on|hold on)[.!]?", re.I)


def _same_field(text, field):
    return field is None or all(_READING_FIELDS.get(word, field) == field
                                for word in text.lower().rstrip(".!").split())


def hesitation(text, field=None):
    """Only a whole reply without a new assertion can leave the source in focus."""
    if _PAUSE.fullmatch(text):
        return True
    if not _MISSING_METHOD.fullmatch(text):
        return False
    # A reply about a different measurement can still be reviewed, but it
    # breaks the link between this correction and a later pronoun.
    return _same_field(text, field)


def correction_context(line):
    """Allow a method follow-up without assuming that a withdrawal succeeded."""
    return bool(methods._CORRECTION.fullmatch(line) or methods._WRONG_CLAIM.fullmatch(line)
                or (methods._MISTAKE.search(line) and methods._SOURCE.search(line)))


def tentative_form(text):
    """Isolate the proposed action for checking the actor only, never for evidence."""
    if ("?" in text or methods._OFFICIAL_CHANGE.search(text)
            or not (methods._COPY.search(text) or methods._ACTION.search(text))):
        return None
    hedge = _HEDGE.search(text)
    form = text[:hedge.start()] + text[hedge.end():] if hedge else text
    modal = _MODAL.search(form)
    if not hedge and not modal:
        return None
    if modal:
        tail = form[modal.end():]
        form = form[:modal.start()] + ("have " if tail.lower().startswith("been ") else "") + tail
    if _IT_ROLE.search(form):
        return form


def _same_actor(form, field, records):
    """A possible method can keep 'it' in focus without creating a method note."""
    if (not _same_field(form, field) or methods._UNCERTAIN.search(form) or methods._BREAK.search(form)
            or methods._SOURCE.search(form)):
        return False
    # "The result" can hide a change of measurement. A mismatched tool
    # can break the reference, but it can never establish a new method.
    if _GENERIC_READING.search(form) and any(pattern.search(form) for kind, pattern in _INPUT_FIELDS.items()
                                             if kind != field):
        return False
    if predicate := methods.passive(form):
        parsed = passive_sources.parse(form, predicate, field, records, allow_it=True)
        return bool(parsed and parsed.actor.re is passive_sources._IT
                    and not parsed.denied and not parsed.finding[2])
    actor = passive_sources._IT.match(form)
    if not actor or not passive_sources.valid_it_subject(form, field):
        return False
    finding = methods._read(form, actor, methods._history(records), field)
    return bool(finding and not finding[2])


def method_pair(text):
    """Locate two complete accounts without assigning certainty to either position."""
    # Keep punctuation inside numbers, and leave multi-step narratives and
    # official revisions to the general reader. Never normalize the text
    # before computing offsets in the user's original message.
    if "?" in text or methods._OFFICIAL_CHANGE.search(text):
        return []
    spans = []
    start = 0
    for _ in range(2):
        # “I checked my notes. It ...” introduces the claim. Skip the
        # introduction for detection but retain it in the evidence span.
        intro = _FINDING.match(text, start)
        body = intro.end() if intro else start
        boundary = _METHOD_BREAK.search(text, body)
        end = boundary.start() if boundary else len(text.rstrip(" .!"))
        clause = text[body:end]
        if not (methods._COPY.search(clause) or methods._ACTION.search(clause)):
            return []
        spans.append((start, end))
        if not boundary:
            return spans if len(spans) == 2 else []
        start = boundary.end()
    return []


def proposed_reading(text, field):
    """A tentative copy can name a measurement without establishing its source."""
    form = tentative_form(text)
    match = _COPY_OBJECT.fullmatch(form) if form else None
    return bool(match and _READING_FIELDS[match[1].lower()] == field)


def _same_reading(text, field):
    """Require compatible separate work in 'it calculated it independently'."""
    match = _OBJECT_IT.fullmatch(text)
    return bool(match and match[1].lower() in _OBJECT_ACTIONS.get(field, ()) and methods._SEPARATE.search(text))


def followup(text):
    """Identify a possible update. Only the evidence reader can bind its actor."""
    if "?" in text or methods._OFFICIAL_CHANGE.search(text):
        return False
    if ((_FINDING.match(text) or _POSSIBILITY.match(text))
            and (methods._COPY.search(text) or methods._ACTION.search(text))):
        return True
    if hesitation(text) or tentative_form(text) or method_pair(text):
        return True
    return bool(_IT_ROLE.search(text) and (
        methods._PRIMARY.search(text) or methods._ABOUT.search(text) or methods._DENIAL.search(text)
        or source_versions.SHORT.search(text)
        or re.search(r"\b(?:marks|total|lap|heat|ruling|correction|split|figure)\b", text, re.I)))

# Compare only the last noun. Never rewrite an evidence span or use this
# equivalence to merge two separately named sources in the evidence graph.
_EQUIVALENTS = {"paper": "newspaper", "web site": "website", "site": "website",
                "application": "app", "tv": "television"}


def _key(name):
    return methods._ALTERNATE_NOUN.sub(lambda m: _EQUIVALENTS.get(m[0], m[0]), name)


def _fits(label, source):
    return (" " + _key(source)).endswith(" " + _key(label))


@dataclass
class Choice:
    """Only the question is public. Proposed interpretations aren't evidence."""
    audit: dict
    proposals: dict
    withdrawals: dict | None = None


@dataclass(frozen=True)
class Focus:
    """A source phrase in a correction and its still possible interpretations."""
    choices: list
    turn: int
    start: int
    end: int
    clarification: dict | None = None

    def mention(self, source):
        return dict(source=source, turn=self.turn, start=self.start, end=self.end)


def _mentions(claims, records):
    """Index literal names inside the live evidence, never the assistant's text."""
    names = {}

    def add(source, statement, turn, start=0, end=None):
        if not source or source in names:
            return
        for match in methods._SOURCE.finditer(statement, start, end if end is not None else len(statement)):
            if match[0].lower() == source:
                names[source] = dict(source=source, turn=turn, start=match.start(), end=match.end())
                return

    for claim in claims:
        add(claim["source"], claim["support"], claim["support_turn"])
    for note in records.methods:
        if note["denied"]:
            continue
        item = note["evidence"]
        for source in (note["channel"], note["origin"] if note["via"] else None):
            add(source, item["statement"], item["turn"], item.get("start", 0), item.get("end"))
    return names


def _matches(label, claims, records):
    return [item for name, item in _mentions(claims, records).items()
            if _fits(label, name)]


def _needs_link(label, item):
    # Ordinary suffixes of opening claims already have a direct reader.
    source = item["source"]
    return source != label and (item["turn"] != 1 or not source.endswith(" " + label))


def _span(match, citation):
    offset = citation.get("start", 0)
    return dict(text=match[0].lower(), start=offset+match.start(), end=offset+match.end())


def _correct(match, citation, claims, records, field):
    """An admission about one source's method leaves other reports untouched."""
    reading = match["field"].lower()
    if _READING_FIELDS.get(reading, field) != field:
        return
    label = match["source"].lower()
    choices = _matches(label, claims, records)
    if not choices:
        return
    offset = citation.get("start", 0)
    short = dict(text=label, start=offset+match.start("source"), end=offset+match.end("source"))
    withdrawals = {}
    for item in choices:
        evidence = dict(citation)
        if len(choices) > 1 or _needs_link(label, item):
            evidence["short_name"] = dict(short, antecedent=item)
        withdrawals[item["source"]] = evidence
    if len(choices) == 1:
        name = choices[0]["source"]
        methods.retire(records, withdrawals[name], name)
    else:
        audit = dict(turn=citation["turn"], statement=citation["statement"], **short,
                     candidates=choices, selected=None, clarification=None)
        records.source_choice = Choice(audit, {}, withdrawals)
    if not any(_PERSON.search(c["source"]) for c in choices):
        return Focus(choices, citation["turn"], short["start"], short["end"])


def _correct_claim(match, citation, claims, records, field):
    """Read the old assertion in isolation so it can never become new evidence."""
    account = match["account"]
    if methods._UNCERTAIN.search(account) or not _DEFINITE.match(account):
        return
    trial = copy(records)
    trial.methods = records.methods.copy()
    trial.source_choice = None
    start = citation.get("start", 0) + match.start("account")
    observe(account, dict(citation, start=start), claims, trial, field)
    if len(trial.methods) != len(records.methods) + 1:
        return
    claim = trial.methods[-1]
    if "version" in claim and not claim["origin"]:
        return
    evidence = dict(citation)
    for key in ("short_name", "second_short_name"):
        if key in claim["evidence"]:
            evidence[key] = claim["evidence"][key]
    methods.retire(records, evidence, claim["channel"], {claim["method"]}, claim["origin"],
                   claim.get("version"))


def withdraw(text, citation, claims, records, field):
    """Retain the abbreviated subject as well as the withdrawn evidence."""
    formal = methods._TAKE_BACK.fullmatch(text)
    # A formal withdrawal can introduce a later actor only if its source
    # was identified. Keep ambiguous standalone retractions non-blocking.
    if match := methods._CORRECTION.fullmatch(text):
        if not formal or "clause" in citation or len(_matches(match["source"].lower(), claims, records)) == 1:
            return _correct(match, citation, claims, records, field) or True
    if match := methods._WRONG_CLAIM.fullmatch(text):
        _correct_claim(match, citation, claims, records, field)
        return True
    if not formal:
        return False
    resolved = {}
    for match in methods._SOURCE.finditer(text):
        label = match[0].lower()
        choices = _matches(label, claims, records)
        if len(choices) > 1:
            return True
        if choices and _needs_link(label, choices[0]):
            key = "second_short_name" if resolved else "short_name"
            citation = {**citation, key: dict(_span(match, citation), antecedent=choices[0])}
            resolved[match.start()] = choices[0]["source"]
    return methods.withdraw(text, citation, claims, records, resolved=resolved)


def _references(text, citation, claims, records, passive, focus):
    """Distinguish the subject of a statement from the source it copied."""
    names = [passive.actor, passive.supplier] if passive else list(_NAME.finditer(text))
    if focus and not passive and (actor := passive_sources._IT.match(text)):
        names.insert(0, actor)
    for i, match in enumerate(names[:2]):
        if not match:
            continue
        if focus and i == 0 and match.re is passive_sources._IT:
            yield i, match, _span(match, citation), focus.choices
            continue
        before = text[:match.start()]
        if not passive and i == 0 and not _DEFINITE.fullmatch(before):
            continue
        if not passive and i == 1 and (not re.search(r"\bthe $", before, re.I)
                       or not (methods._COPY.search(before) or methods._DENIAL.search(before))):
            continue
        label = match[0].lower()
        choices = _matches(label, claims, records)
        repeated = focus and i == 0 and choices == focus.choices
        if choices and (repeated or len(choices) > 1 or _needs_link(label, choices[0])):
            yield i, match, _span(match, citation), choices


def observe(text, citation, claims, records, field, focus=None, *, paired=False, reading_mentioned=False):
    # Parse the embedded claim using the usual actor, direction and
    # uncertainty checks. Only the span calculation needs a new origin.
    span_context = citation
    if lead := _FINDING.match(text):
        line = citation["statement"]
        start = citation.get("start", len(line) - len(line.lstrip()))
        span_context = dict(citation, start=start + lead.end())
        text = text[lead.end():]
    if _POSSIBILITY.match(text):
        return True
    if form := tentative_form(text):
        # Retain the user’s original citation only for a complete account
        # with the same actor and no new supplier. Never store the guess.
        return focus if focus and _same_actor(form, field, records) else True
    passive = None
    if predicate := methods.passive(text):
        passive = passive_sources.parse(text, predicate, field, records, allow_it=bool(focus))
        if not passive:
            # Never reinterpret an omitted or rejected agent as an active source.
            return True
    elif passive_sources._IT.match(text):
        if not focus or not (passive_sources.valid_it_subject(text, field)
                             or reading_mentioned and _same_reading(text, field)):
            return True
    elif lead or focus or paired:
        # A new supplier in a guess can end pronoun focus. An explicit
        # name in the next clause still needs a relevant object.
        # Copying the date on the correction says nothing about the score.
        actor = _NAME.search(text)
        if (actor and _DEFINITE.fullmatch(text[:actor.start()])
                and not passive_sources.valid_subject(text, field, actor.end())):
            return True

    def read(evidence, subject=None, supplier=None):
        if passive:
            label = subject[1] if subject else passive.actor[0].lower()
            name = methods.channel_name(label, claims) or label
            return methods.validate_note(text, evidence, claims, records, name, passive.finding,
                                         supplier, passive.denied)
        return methods.read_note(text, evidence, claims, records, field, subject=subject, supplier=supplier)

    refs = list(_references(text, span_context, claims, records, passive, focus))
    if not refs:
        if passive:
            if note := read(citation):
                records.methods.append(note)
            return True
        return methods.observe(text, citation, claims, records, field)
    # When both ends are abbreviated, resolve any unique name before
    # asking for the other. Never build a path by pairing ambiguous names.
    refs.sort(key=lambda ref: len(ref[3]), reverse=True)
    if len(refs) == 2 and len(refs[1][3]) > 1:
        return True
    _, _, short, choices = refs[0]
    proposals = {}
    for candidate in choices:
        evidence = dict(citation)
        subject = supplier = None
        for index, (position, match, span, items) in enumerate(refs):
            selected = candidate if index == 0 else items[0]
            # Preserve the actual words. The pronoun points to the noun in
            # the correction, even if that noun is itself an abbreviation.
            prior = focus.mention(selected["source"]) if match.re is passive_sources._IT else selected
            if match.re is passive_sources._IT and focus.clarification:
                evidence["clarification"] = focus.clarification
            if len(items) > 1 or _needs_link(span["text"], selected):
                evidence["short_name" if index == 0 else "second_short_name"] = dict(span, antecedent=prior)
            if position == 0:
                subject = match, selected["source"]
            else:
                supplier = span["text"], selected["source"]
        note = read(evidence, subject, supplier)
        if note:
            proposals[candidate["source"]] = note
    if len(choices) == 1:
        records.methods.extend(proposals.values())
    elif proposals:
        pending = records.source_choice
        if (pending and pending.withdrawals
                and (pending.audit["turn"] == citation["turn"] or focus and pending.audit["turn"] == focus.turn)
                and pending.audit["candidates"] == choices and refs[0][0] == 0):
            # A correction and its replacement may both say "the paper".
            # One choice applies to both, and neither takes effect yet.
            for name, note in proposals.items():
                pending.proposals.setdefault(name, []).append(note)
        else:
            audit = dict(citation, **short, candidates=choices, selected=None, clarification=None)
            records.source_choice = Choice(audit, {name: [note] for name, note in proposals.items()})
    # Two corrections can disagree even when both say "it". Continue only
    # after a complete account by the same actor. A newly named supplier
    # would introduce another possible antecedent.
    if (focus and refs[0][0] == 0 and choices == focus.choices and len(proposals) == len(choices)
            and all(not note["denied"] and not note["via"] for note in proposals.values())):
        if short["text"] == "it":
            return focus
        return Focus(choices, citation["turn"], short["start"], short["end"])
    # A rejected or negated description is not itself evidence of a copy.
    return True


def possible_choice(text):
    return source_reference.possible_choice(text) or bool(_ONE.fullmatch(text))


def clarify(text, statement, turn, records):
    """Apply at most one validated interpretation, only after an explicit choice."""
    pending = records.source_choice
    if not pending or pending.audit["selected"] or not possible_choice(text):
        return False
    names = [c["source"] for c in pending.audit["candidates"]]
    if answer := _ONE.fullmatch(text):
        label = answer[1].lower() + " " + pending.audit["text"]
    elif answer := source_reference._CHOOSE.fullmatch(text):
        label = answer["name"].lower()
    else:
        if pending.withdrawals and not pending.proposals:
            # "I'm not sure" neither selects an option nor cancels the
            # correction. Any following pronoun still needs a choice.
            ref = pending.audit
            records.method_focus = Focus(ref["candidates"], ref["turn"], ref["start"], ref["end"])
        return True
    matches = [n for n in names if _fits(label, n)]
    if len(matches) == 1:
        name = matches[0]
        clarification = dict(turn=turn, statement=statement)
        pending.audit.update(selected=name, clarification=clarification)
        if pending.withdrawals:
            evidence = dict(pending.withdrawals[name], clarification=clarification)
            methods.retire(records, evidence, name)
            # A user can identify the source before describing what it did.
            # Keep both citations, including replies such as "the local one".
            if not pending.proposals and not _PERSON.search(name):
                candidate, = [c for c in pending.audit["candidates"] if c["source"] == name]
                records.method_focus = Focus([candidate], pending.audit["turn"], pending.audit["start"],
                                             pending.audit["end"], clarification)
        for note in pending.proposals.get(name, []):
            note["evidence"]["clarification"] = clarification
            records.methods.append(note)
    return True


def prompt(ctx, request, revision):
    ref = revision["source_choice"]
    names = ["the " + c["source"] for c in ref["candidates"]]
    options = ", ".join(names[:-1]) + " or " + names[-1]
    question = f"Which {ref['text']} did you mean, {options}?"
    status = "" if revision["active_supports"] else f"The current {request.field} is unresolved. "
    _, detail = request.ask(ctx, "source", revision=revision)
    return status + question, dict(detail, question=question)
