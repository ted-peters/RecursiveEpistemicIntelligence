"""Select a labeled reading from one user-supplied list, before checking its authority."""
from dataclasses import dataclass
import re

from . import evidence_context as evidence, measurement_record as record, occurrence


# Source words belong to the list only if they introduce it. Do not borrow a
# measurement, a signature or a confirmation from a neighboring entry.
_DOCUMENT = (
    r"\b(?:logs?|records?|sheet|scoresheet|scorecard|"
    r"register|printout|export|results|ledger|chart|table|readout|data file|report|slip|"
    r"timing system|timer|scale|recorder|stopwatch|clipboard|certificate|entries|readings)\b")
_HEADER = re.compile(
    r"^(?P<header>[^;!?.\n]{0,110}?" + _DOCUMENT +
    r"(?:, (?:newest|oldest|latest|earliest|most recent) first)?"
    r"(?:\s+(?:has|contains|shows|lists) (?:\d+|[a-z]+) (?:entries|rows|lines|results)[.:]"
    r"|(?:\.\s+(?:it|the (?:judge|official|operator|scale|timer)))?"
    r"\s+(?:lists?|shows?|gives?|says?|reads?|has|record(?:s|ed)|reports?|"
    r"listed|showed|logged|marks?|puts?|notes?|includes?|contains?)\b(?: that| the following)?\s*:?|"
    r"\s*:))\s*", re.I)
_DOCUMENT_NAME = re.compile(_DOCUMENT, re.I)
_LIST = re.compile(r"\b(?:entries|rows|readings|results|lines|measurements|following|as follows)\b", re.I)
_UNAVAILABLE = re.compile(
    r"\b(?:missing|lost|misplaced|unavailable|unreadable|inaccessible|destroyed|deleted|"
    r"fabricated|fake|invented|never|unverified|unconfirmed|uncertain)\b", re.I)
_ACCESS = re.compile(
    r"^(?:(?:i|we)(?:['’]ve| have| just)? (?:found|got|have|checked|consulted|opened|read|"
    r"received|copied|pulled|reviewed|looked at|accessed|obtained|verified)|"
    r"here(?:['’]s| is) what (?:i|we) (?:can )?(?:read|see|found) (?:in|on)) [\w'’ -]+[.]", re.I)
_BREAK = re.compile(r"\s*(?:,(?!\d{3}\b|\s*pending verification\))|[;|\n]|\.(?=\s))\s*(?:and\s+)?|\s+and\s+", re.I)
_ROW_NOUN = r"(?:line|entry|row)"
_ROW = (rf"(?:(?:one|another|a second|a separate|a different|the other|the same) |"
        rf"(?:the )?(?:(?:top|middle|bottom|first|second|third|fourth|last|next|final|previous) )?)"
        rf"{_ROW_NOUN}(?: above| below)?")
_LINE = re.compile(
    rf"^{_ROW} "
    r"(?:shows|gives|lists|records|reads|has|says) (?:a )?(?:(?:confirmed|tentative|estimated|provisional) )?"
    r"(?:(?:weight|reading|time|distance|speed) of )?", re.I)
# Location in the document is not the attempt number. Recognize only
# neutral row references, leaving the full text for status and scope checks.
_POSITION = re.compile(rf"\s+(?:in|on) (?:{_ROW}|another|the (?:other|next|last))$", re.I)
_SHORT_POSITION = re.compile(r"\s+(?:in|on) (?:another|the (?:other|next|last))$", re.I)
_ROW_MODIFIER = re.compile(rf"\b(?:another|different|separate)(?= {_ROW_NOUN}\b)", re.I)


_STATUS = re.compile(
    r"\s*\((?:confirmed|final|official|verified|unconfirmed|provisional|estimated|"
    r"(?:reading marked )?uncertain(?:, pending verification)?|"
    r"tentative|preliminary|void|superseded|withdrawn|invalid|draft)\)$", re.I)
# Recognize the relation between the label and the measurement in either
# order. Free prose or a switch of sources must not inherit this header.
_LINK = re.compile(
    r"(?:at|as|of|in|was|is|went|took|lasted|weighed|measured|timed|clocked|"
    r"recorded|covered|read|reached|peaked|yielded|produced|ran|flew|travelled|traveled|finished|"
    r"came|out|scored|weighing|weighs|registered|marked|"
    r"estimated|provisional|approximately|about|roughly|unconfirmed|tentative|"
    r"invalid|void|voided|withdrawn|superseded|not|never|[=:])", re.I)


@dataclass(frozen=True)
class Reading:
    entry: str
    event: occurrence.Event
    value: str
    differences: tuple[str, ...]

    def fields(self, index):
        return dict(row=index, entry=self.entry, label=self.event.label, value=self.value,
                    differences=list(self.differences))


@dataclass(frozen=True)
class Selection:
    count: int
    source: str = ""
    matches: tuple[int, ...] = ()
    entry: str = ""
    issue: str = ""
    explanation: str = ""
    evidence: tuple[Reading, ...] = ()

    @property
    def statement(self):
        return f"{self.source} {self.entry}"

    def fields(self):
        data = dict(row_count=self.count, source=self.source or None,
                    matching_rows=list(self.matches), entry=self.entry or None)
        if self.evidence:
            data["rows"] = [r.fields(i) for i, r in enumerate(self.evidence, 1)]
        return data


def source_claim(statement):
    """A different line within a record supplies no independent source."""
    return _ROW_MODIFIER.sub("", _SHORT_POSITION.sub("", statement.rstrip(".!")))


def _source(text, pattern=evidence._QUANTITY):
    """Locate the common source before separating any readings.

    A standalone heading may use different verbs for different records.
    Require an explicit list or access to the document, and a row starting
    immediately after it. Never skip a sentence to find a more useful label.
    """
    title = re.match(r"[^.;!?\n]{1,150}\.(?=\s)", text)
    if title and _DOCUMENT_NAME.search(title[0]) and (_LIST.search(title[0]) or _ACCESS.fullmatch(title[0])):
        body = text[title.end():].lstrip()
        label = next(occurrence.events(body), None)
        if (label and body.startswith(label.label)) or pattern.match(body) or _LINE.match(body):
            return title[0]
    match = _HEADER.match(text)
    return match["header"].rstrip() if match else ""


def _bound(text, row, reading, question):
    """Accept a literal row, with optional dates or clock times, in isolation."""
    # Status markers are removed only from the syntax check. All later
    # decisions see the untouched reading and its original qualifiers.
    parts = _POSITION.sub("", _STATUS.sub("", _LINE.sub("", text)))
    # A volume of milk cannot answer a question about juice.
    if substance := re.search(r"\s+of ([a-z]+)$", parts, re.I):
        if not re.search(r"\b" + re.escape(substance[1]) + r"\b", question, re.I):
            return False
        parts = parts[:substance.start()]
    parts = parts.replace(row.label, "EVENT", 1).replace(reading[0], "VALUE", 1)
    for slot in record._slots(text):
        if len(slot) > 1:
            return False
        for phrase in slot.values():
            parts = re.sub(r"(?:\b(?:on|at) )?" + re.escape(phrase), "", parts, flags=re.I)
    parts = " ".join(parts.split())
    # An action and a quantity can precede the ordinal. Its subject must
    # be the actor parsed for this row or an explicitly linked pronoun.
    if row.owner:
        subject = re.sub(r"['’]s$", "", row.owner)
        subject = {"his": "he", "her": "she", "their": "they"}.get(subject.casefold(), subject)
        if re.fullmatch(re.escape(subject) + r" (?:rowed|ran|swam|jumped|rode|cycled|covered) "
                        r"VALUE (?:on|during|in|for) EVENT", parts, re.I):
            return True
    if re.fullmatch(r"VALUE (?:for|on|during) EVENT", parts, re.I):
        return True
    relation = re.fullmatch(r"EVENT(.*)VALUE", parts)
    return bool(relation and all(_LINK.fullmatch(token) for token in relation[1].split()))


def _activity_matches(ctx, wanted, row):
    if wanted.activity == row.activity:
        return True
    # A material named in the original account can be part of the fuller
    # label on the sheet ("batches of apples" and "apple pressing"). A
    # generic "attempt" or a different material cannot supply this detail.
    prefix, space, activity = row.activity.partition(" ")
    if not space or activity != wanted.activity or not prefix.isalpha():
        return False
    materials = re.findall(r"\b(?:batches?|loads?|samples?|crates?|lots?|boxes) of ([a-z]+)\b", ctx.facts, re.I)
    return bool(materials) and all(m.casefold() in {prefix, prefix + "s"} for m in materials)


def _relation(ctx, wanted, row, statement):
    # Cross-row selection needs a positive identification. For a single
    # entry the dialogue can supply more context than an explicit list can.
    differences = occurrence.differences(wanted, row)
    if (differences == ["owner"] and ctx.speaker and wanted.owner.casefold() == "my"
            and ctx.speaker.partial(row.owner)):
        return "incomplete", ()
    if record.mismatch(ctx, statement):
        differences.append("time" if record.when_text(statement, ordered=True) else "context")
    if differences:
        return "other", tuple(differences)
    times = record._slots(statement)
    if (occurrence._identity(wanted.owner) != occurrence._identity(row.owner)
            or occurrence._identity(wanted.owner) in occurrence._PRONOUN
            or not _activity_matches(ctx, wanted, row) or (wanted.period and wanted.period != row.period)
            or any(len(t) > 1 for t in times)
            or any(expected and not actual for expected, actual in zip(record._event_slots(ctx.original), times))):
        return "incomplete", ()
    return "match", ()


def _listed(items):
    if len(items) <= 2:
        return " and ".join(items)
    return ", ".join(items[:-1]) + ", and " + items[-1]


def _missing(wanted, rows):
    """Explain the closest entries, without speculating about unseen rows."""
    if all(r.differences == ("owner",) and r.event.activity == wanted.activity
           and r.event.period == wanted.period and not record.when_text(r.entry, ordered=True)
           for r in rows):
        owners = list(dict.fromkeys(r.event.owner for r in rows))
        if len(owners) > 1 and all(o.casefold().endswith(("'s", "’s")) for o in owners):
            names = [o[:-2] for o in owners]
            return f"The entries for the {wanted.phrase} belong to {_listed(names)}."
    others = [r for r in rows if r.differences == ("owner",) and r.event.activity == wanted.activity
              and r.event.period == wanted.period]
    if (len(others) == 1 and all(r is others[0] or r.event.number != wanted.number for r in rows)
            and others[0].event.owner.casefold().endswith(("'s", "’s"))):
        why = f"The only {wanted.phrase} listed is {others[0].event.owner}."
        attempts = [r.event.spoken for r in rows if r.differences == ("number",)]
        if attempts:
            why += f" The record also lists {_listed(attempts)}."
        return why
    # Include the actual attempts when a list mixes different participants
    # or when the right person appears only under other attempt numbers.
    labels = list(dict.fromkeys(r.event.spoken + record.when_text(r.entry, ordered=True) for r in rows))
    if all(r.differences and "context" not in r.differences for r in rows) and len(labels) <= 4:
        return f"The record lists {_listed(labels)}."
    return f"I can’t find {wanted.spoken} in that list."


def _multiple(wanted, source, rows, matches, unit, question):
    def unresolved(reason, why):
        return Selection(len(rows), source, tuple(matches), issue=reason, explanation=why, evidence=tuple(rows))

    selected = [rows[index - 1] for index in matches]
    sessions = {r.event.period for r in selected}
    times = {record.when_text(r.entry, ordered=True) for r in selected}
    if len(sessions) > 1 or len(times) > 1:
        labels = [r.event.spoken + record.when_text(r.entry, ordered=True) for r in selected]
        return unresolved("ambiguous_session", f"The entries cover {_listed(labels)}.")
    for row in selected:
        claim = f"{source} {row.entry}"
        if record._DENIED.search(claim):
            return unresolved("uncertain", f"The record denies a reading for {wanted.spoken}.")
        if record._OBSOLETE.search(claim):
            return unresolved("superseded", f"The record marks a reading for {wanted.spoken} as invalid.")
        if record._ESTIMATE.search(claim) or re.search(r"\buncertain\b", claim, re.I):
            return unresolved("estimated", f"The record includes a provisional result for {wanted.spoken}.")
    if any(evidence.unit_for(row.value, question) != unit for row in selected):
        return unresolved("different_unit", f"The entries for {wanted.spoken} don’t all use {unit}.")
    distinct = {}
    for row in selected:
        reading = evidence.quantities(question).fullmatch(row.value)
        key = (evidence.number_key(reading[1]), reading[2].casefold())
        distinct.setdefault(key, reading[0])
    readings = list(distinct.values())
    if len(readings) == 1:
        reason = "duplicate_entries"
        why = f"The record repeats {readings[0]} for {wanted.spoken}."
    else:
        reason = "conflicting_entries"
        why = f"The record gives different readings for {wanted.spoken}."
        if len(readings) <= 4:
            why = f"The record gives {_listed(readings)} for {wanted.spoken}."
        # For a third-person question identify the one competing participant
        # explicitly, without adding their reading to the disputed values.
        others = [r for r in rows if r.differences == ("owner",) and r.event.activity == wanted.activity]
        if (len(others) == 1 and wanted.owner.casefold().endswith(("'s", "’s"))
                and others[0].event.owner.casefold().endswith(("'s", "’s"))
                and evidence.unit_for(others[0].value, question) == unit
                and not any(p.search(others[0].entry) for p in
                            (record._DENIED, record._OBSOLETE, record._ESTIMATE))):
            why += f" The {others[0].value} entry is for {others[0].event.spoken}."
    return unresolved(reason, why)


def select(ctx, wanted, values, reference=None):
    """Return None for the ordinary single-entry and explicit correction paths."""
    text = ctx.updates[-1]
    if ctx.speaker:
        text = ctx.speaker.record_text(text)
    pattern = evidence.quantities(ctx.question)
    if len(list(pattern.finditer(text))) < 2 or len(list(occurrence.events(text))) < 2:
        return None
    source = _source(text, pattern)
    if (not source or pattern.search(source) or list(occurrence.events(source))
            or _UNAVAILABLE.search(source)):
        return Selection(0, issue="ambiguous_event")
    body = text[len(source):].lstrip().rstrip(".!")
    # A trailing caution about an estimated value can justify a clarification
    # only. Never remove a qualifier and then accept the shortened statement.
    body, note, tail = body.partition(", with a note ")
    if note and (not record._ESTIMATE.search(body) or pattern.search(tail)
                 or list(occurrence.events(tail))):
        return Selection(0, source, issue="ambiguous_event")
    rows = _BREAK.split(body)
    matches, parsed = [], []
    has_position = False
    for index, entry in enumerate(rows, 1):
        position = _POSITION.search(_STATUS.sub("", entry))
        if position and _SHORT_POSITION.fullmatch(position[0]) and not has_position:
            return Selection(len(rows), source, issue="ambiguous_event")
        has_position = has_position or bool(position or _LINE.match(entry))
        labels = occurrence.entry_events(entry, ctx.speaker)
        readings = list(pattern.finditer(entry))
        if len(labels) != 1 or len(readings) != 1 or not _bound(entry, labels[0], readings[0], ctx.question):
            return Selection(len(rows), source, issue="ambiguous_event")
        row = reference.bind(labels[0]) if reference else labels[0]
        statement = f"{source} {entry}"
        relation, diff = _relation(ctx, wanted, row, statement)
        if relation == "incomplete":
            return Selection(len(rows), source, issue="ambiguous_event")
        if relation == "match":
            matches.append(index)
        parsed.append(Reading(entry, row, readings[0][0], diff))
    if not matches:
        return Selection(len(rows), source, issue="missing_entry", explanation=_missing(wanted, parsed),
                         evidence=tuple(parsed))
    if len(matches) > 1:
        return _multiple(wanted, source, parsed, matches, evidence.unit_for(values[0], ctx.question), ctx.question)
    entry = rows[matches[0] - 1]
    reading = pattern.search(entry)
    if note and (matches[0] != len(rows) or not record._ESTIMATE.search(entry)):
        return Selection(len(rows), source, issue="ambiguous_event")
    if record._ESTIMATE.search(entry) or re.search(r"\buncertain\b", entry, re.I):
        why = f"The record gives {reading[0]} as a provisional result for {wanted.spoken}."
        return Selection(len(rows), source, tuple(matches), entry + note + tail, "estimated", why)
    issue = "different_unit" if reading[2].casefold() != evidence.unit_for(values[0], ctx.question) else ""
    return Selection(len(rows), source, tuple(matches), entry, issue)


def needs_label(ctx, wanted, rows):
    """An unlabeled number after a list could be a correction to any row."""
    if len(ctx.updates) < 2 or len(list(occurrence.events(ctx.updates[-2]))) < 2:
        return False
    row = occurrence.unique(rows)
    return not row or _relation(ctx, wanted, row, ctx.updates[-1])[0] == "incomplete"
