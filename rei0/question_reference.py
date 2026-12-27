"""Resolve short measurement questions without treating context as a result."""
from dataclasses import dataclass, replace
import re

from . import event_label, evidence_context as evidence, measurement_record, occurrence, person_reference, record_roles
from .speaker import normalize


PERSON_ASK = "Who do you mean, "
RECORD_ASK = "I still need a confirmed result. "
_POSSESSIVE = re.compile(
    r"what (?:was|is) (?:her|his|their) (time|split|score|distance|speed|weight|result)\?", re.I)
_ACTOR = r"(?:she|he|they)"
_ACTIONS = {
    "time": rf"(?:how (?:long|much time) did {_ACTOR} take|what time did {_ACTOR} (?:run|get|record|post))",
    "score": rf"(?:what|how many(?: points)?) did {_ACTOR} (?:score|get|earn)(?: on that (?:dive|run|jump|throw))?",
    "distance": rf"(?:what did {_ACTOR} (?:jump|throw)|how far did {_ACTOR} (?:jump|throw|go|run|swim|travel))",
    "pace": rf"how fast (?:was|were) {_ACTOR}",
    "height": rf"how high did {_ACTOR} jump",
    "speed": rf"how fast did {_ACTOR} go",
}
_LENGTH = re.compile(r"(?:kilo|centi|milli)?met(?:er|re)s?|km|cm|mm|m|miles?|yards?|yds?|feet|ft|inches")
_PAIR = re.compile(rf"\b({record_roles._NAME})(?:['’]s)? (?:and|or) ({record_roles._NAME})\b")
_PARTNER = re.compile(rf"\b({record_roles._NAME})['’]s ((?:training )?partner|teammate)\b")
_OTHER_FIELD = re.compile(r"\b(?:penalt(?:y|ies)|reaction time|warm[- ]up|qualifying time|"
                          r"practice time|deductions?|bonus points)\b", re.I)


# Preserve the discipline as well as the number in e.g. "heat 3 of the
# 200-meter dash". Never treat a rank or a second observer as a second race.
_DISCIPLINE = re.compile(
    r" of (?:the )?((?:\d+[- ](?:m|metres?|meters?|yards?) )?(?:[a-z-]+ ){0,2}"
    r"(?:dash|sprint|freestyle|backstroke|breaststroke|butterfly|relay|slalom|"
    r"meet|tournament|championships?|finals|playoffs|series|race|marathon))\b", re.I)
_ATTEMPT = re.compile(r"\b((?:long|high|triple|broad) jump|discus|javelin|shot put)(?: throw)?(?: on)? $", re.I)
_FIELD = re.compile(r"\b((?:long|high|triple|broad) jump|discus|javelin|shot put|slalom)\b", re.I)
_COURSE = re.compile(r"\b\d+[- ](?:m|meters?|metres?|yards?)\b", re.I)
_COMPETITION = re.compile(r"\b(springboard|platform) (?:diving |results from the )?(final|preliminary|qualifying)\b", re.I)
_STAGE = re.compile(r" (?:in|during|from|of) (?:the )?(finals?|semi-?finals?|qualifying|preliminar(?:y|ies))\b"
                    r"(?! (?:results|sheet|document|report|record|list)\b)", re.I)
_END = re.compile(r"\bend ([1-9]\d?)\b", re.I)
_OTHER_PERSON = re.compile(
    rf"\b(?:for|to|by|with|and|or|belongs to|participant:|runner:|athlete:) {person_reference.NAME}\b|"
    rf"\b{person_reference.NAME}(?:['’]s| (?:jumped|ran|swam|threw|scored|finished|got|earned|took|had)\b)")


def _qualified(row, text):
    before, _, tail = text.partition(row.label)
    if stage := _STAGE.match(tail):
        return replace(row, phrase=row.phrase + stage[0], activity=row.activity + " in " + stage[1].lower())
    if row.activity == "end" and re.search(r"\barchery\b", text, re.I):
        return replace(row, activity="archery end", phrase=row.phrase + " of archery")
    if row.activity in {"jumps", "throws", "runs"}:
        row = replace(row, activity=row.activity[:-1], phrase=row.phrase[:-1])
    if row.activity in ("jump", "long jump") and re.search(r"\blong jump\b", text, re.I):
        if tail.startswith(" attempt"):
            return replace(row, activity="long jump attempt", phrase=row.phrase + " attempt")
        if row.activity == "jump":
            return replace(row, activity="long jump", phrase=re.sub(r"\bjump\b", "long jump", row.phrase, flags=re.I))
    if row.activity == "sprint" and len(courses := _COURSE.findall(text)) == 1:
        return replace(row, activity=courses[0] + " sprint", phrase=courses[0] + " " + row.phrase)
    if qualifier := _DISCIPLINE.match(tail):
        if row.activity == "run" and qualifier[1].lower() == "slalom":
            return replace(row, phrase=row.phrase + qualifier[0], activity="slalom run")
        return replace(row, phrase=row.phrase + qualifier[0], activity=row.activity + " of " + qualifier[1].lower())
    if row.activity in {"attempt", "throw", "round", "run"} and len(_FIELD.findall(text)) == 1:
        sport = (_ATTEMPT.search(before) or _FIELD.search(text))[1]
        if sport.lower() == "slalom" and row.activity == "run":
            return replace(row, phrase=row.phrase + " of the slalom", activity="slalom run")
        activity = sport.lower() + " " + row.activity
        return replace(row, phrase=re.sub(r"\b" + row.activity + r"\b", activity, row.phrase, flags=re.I),
                       activity=activity)
    if row.activity in {"lap", "heat"} and len(courses := _COURSE.findall(text)) == 1:
        return replace(row, phrase=row.phrase + " of the " + courses[0], activity=row.activity + " of " + courses[0])
    if row.activity == "dive" and (stage := _COMPETITION.search(text)):
        label = stage[1] + " " + stage[2]
        return replace(row, phrase=row.phrase + " in the " + label, activity=label.lower() + " dive")
    return row


def _participant(text, row, opening):
    # Require a direct link to a result or its event, never the only name
    # on its own. A document's signer or recorder may also have a full name.
    text = re.sub(r"^(?:Found|Checked|Saw|Now) ", "", text)
    names = {m[0] for m in record_roles._PERSON.finditer(text)}
    if len(names) != 1:
        return None
    name = names.pop()
    roles = record_roles.extract(text)
    if name in (*roles.staff, *roles.writers, *roles.signers, *roles.verifiers, *roles.senders):
        return None
    person = r"\b" + re.escape(name)
    label = re.escape(row.label)
    rest = re.sub(person + r"\b", "the participant", text)
    rest = re.sub(r"\b(?:Here|There|It)['’]s\b|^(?:Just got|I['’]ve got)\b", "", rest)
    if _OTHER_PERSON.search(rest) or (not opening and re.search(
            r"\b(?:someone else|another (?:athlete|person)|but|instead|whereas|unidentified)\b", rest, re.I)):
        return None
    if event_label.participant(text, name, row, opening):
        return name
    if opening and (re.search(person + r" (?:swam|ran|competed) in " + label, text)
                    or re.search(person + r" (?:clocked|posted|got) \d", text)
                    or re.search(r"\b(?:throw|jump|mark|time|score) of [\d.]+ \w+ for " + person, text)
                    or re.search(person + r"['’]s (?:[\w-]+ )?(?:results|mark|score|time|distance|total(?= for ))\b", text)
                    or re.search(r"\b(?:mark|recap|results|totals?|time|score) for " + person, text)):
        return name
    if not opening and not any(re.search(person, clause) and evidence._QUANTITY.search(clause)
                               for clause in re.split(r"(?<=[.!?])\s+|;", text)):
        # A separate sentence can inherit a person's name only from a
        # narrowly labeled document or a row immediately identifying them.
        if not re.search(r"(?:card|sheet|entry|results) for " + person +
                         r"\. (?:It |(?:Throw|Run|Jump|Lap|Game|Heat) \d+ )|" +
                         person + r" on the (?:signed |official )+[\w -]+ for " + label +
                         r"\. It (?:gives|credits|lists) (?:him|her|them) (?:with )?\d|" +
                         person + r"['’]s official [\w -]+ card\. It |^" + person +
                         r" on the official [\w -]+ list\. (?:His|Her|Their) time ", text):
            return None
    if (re.search(r"\b(?:[Ff]or|[Oo]n|lists?|shows?|credits?) " + person +
                  r" (?:in|on|during|for) " + label + r"\b", text)
            or re.search(person + r"['’]s (?:official )?(?:score|tally|time|mark|result|distance|"
                         r"(?:discus|javelin) throw) (?:in|on|during|for) " + label, text)
            or re.search(r"\b(?:gives?|gave|put|puts|credits?|credited|lists?|listed|shows?|has|with|says) " +
                         person + r",? (?:with |at |got )?\d", text)
            or re.search(person + r", (?:(?:long jump, |slalom |discus |javelin ))?" +
                         label + r", (?:says )?\d", text)
            or re.search(r"\b(?:results|sheet|record|card) for " + person +
                         r"(?: (?:list|lists|show|shows) |\. )(?i:" + label + r")\b", text)
            or re.search(person + r" in the official " + label + r" [\w -]+ with \d", text)
            or re.search(person + r"['’]s official [\w -]+ card\. It (?:reads|shows|lists) \d", text)
            or re.search(r"^" + person + r" on the official [\w -]+ list\. (?:His|Her|Their) time for " + label, text)
            or re.search(person + r" (?:jumped|threw|ran|swam|scored|finished|went|clearing|cleared|"
                         r"is listed at|is down for) \d", text)
            or re.search(person + r" has [\d.]+ points?\b", text)
            or re.search(r"\b(?:lists?|shows?|gives?) " + person +
                         r"['’]s (?:throw|jump|time|score|mark) (?:as|at) \d", text)
            or re.search(r"\b(?:points?|seconds?|met(?:er|re)s?|m) for " + person + r"[.!]?$", text)
            or re.search(person + r" on the (?:signed |official )+[\w -]+ for " + label +
                         r"\. It (?:gives|credits|lists) (?:him|her|them) (?:with )?\d", text)
            or re.search(r"\b(?:sheet|card|scorecard|results) for " + person +
                         r"(?:[.] (?:It|They) | )(?:confirms?|records?|shows?|lists?|gives?) \d", text)):
        return name


def entry_events(text, speaker=None, *, opening=False):
    rows = occurrence.entry_events(text, speaker)
    if not opening and not rows:
        rows = list(event_label.cycling_column(text))
    if not rows and re.search(r"\barchery\b", text, re.I):
        rows = [occurrence.Event(m[0], "", "archery end", int(m[1]), "archery " + m[0])
                for m in _END.finditer(text)]
    if (opening and len(rows) > 1 and occurrence.unique(rows) and not any(r.owner for r in rows)
            and (name := _participant(text, rows[0], True))):
        return [replace(_qualified(row, text), owner=name + "’s") for row in rows]
    if len(rows) != 1:
        return rows
    row = _qualified(rows[0], text)
    if (not row.owner or opening and row.owner.lower() in occurrence._PRONOUN) and (
            name := _participant(text, row, opening)):
        row = replace(row, owner=name + "’s")
    return [row]


def unlinked_person(ctx, event, rows):
    """A fallback for pronoun wording the expander doesn't recognize.

    Never let a new, explicitly different athlete fill an unowned event.
    This only vetoes a proposal. An opening name could itself be a reporter.
    """
    if (ctx.request or event.owner or not re.search(r"\b(?:he|she|they|his|her|their)\b", ctx.question, re.I)):
        return False
    names = {normalize(m[0]) for m in record_roles._PERSON.finditer(ctx.facts)}
    return bool(names and any(normalize(who) not in names for r in rows
                              if (who := record_roles.explicit_owner(r))))


@dataclass(frozen=True)
class Request:
    event: occurrence.Event
    field: str
    when: str
    candidates: tuple = ()
    choice_turn: int | None = None

    @property
    def expanded(self):
        if self.event.owner:
            return f"What was the {self.field} for {self.event.spoken}{self.when}?"

    def fields(self, ctx):
        result = dict(original=ctx.question, expanded=self.expanded, field=self.field,
                      participant=record_roles.explicit_owner(self.event), event=self.event.fields(),
                      user_turns=[1] + ([self.choice_turn] if self.choice_turn else []))
        if self.candidates:
            result["candidates"] = list(self.candidates)
        return result

    def clarification(self, ctx):
        if not self.event.owner:
            ask = f"{PERSON_ASK}{self.candidates[0]} or {self.candidates[1]}?"
            answer, missing = ask, "person"
            if ctx.updates:
                row = occurrence.unique(entry_events(ctx.updates[-1]))
                if row and (name := record_roles.explicit_owner(row)):
                    ask = f"Whose {self.event.phrase} are you asking about?"
                    if name in self.candidates:
                        ask = f"Whose {self.event.phrase} do you mean, {self.candidates[0]} or {self.candidates[1]}?"
                    answer = f"That entry is for {row.spoken}. {ask}"
        else:
            ask = f"What {self.field} was confirmed for {self.event.spoken}{self.when}?"
            answer, missing = RECORD_ASK + ask, "confirmation"
        return answer, ctx.detail("conflict", "ask", ask, alternatives=evidence.measurements(ctx),
                                  original_question=ctx.question, missing_fact=missing,
                                  question_reference=self.fields(ctx), event=self.event.fields())

    def mismatch(self, rows, statement):
        # A missing owner is compatible in a loose comparison, but cannot
        # establish that a pronoun in the question refers to this entry.
        row = occurrence.unique(rows)
        if not row or occurrence._identity(row.owner) != occurrence._identity(self.event.owner):
            return "ambiguous_event"
        if self.event.activity.startswith(row.activity + " of "):
            return "ambiguous_event"
        if row.activity != self.event.activity or row.number != self.event.number:
            return "activity"
        if self.event.period and self.event.period != row.period:
            return "ambiguous_event"
        if ((_OTHER_FIELD.search(statement) or (re.search(r"\bsplits?\b", statement, re.I)
             and not self.event.activity.startswith("lap"))) and not _OTHER_FIELD.search(self.event.phrase)):
            return "different_field"


def _choice(updates, candidates):
    """A result naming one athlete cannot choose the intended athlete."""
    for i, text in enumerate(updates, 1):
        if len(candidates) == 1 and (role := re.fullmatch(
                rf"(?i:(?:(?:his|her|their|the) )?(?:training partner|partner|teammate)(?: is|,)) "
                rf"({record_roles._NAME})[.!]?", text.strip())):
            return role[1], 2 * i + 1
        for name in candidates:
            if re.fullmatch(r"(?:(?:i mean|i meant|i['’]m asking about|i am asking about|"
                            r"i want|it['’]s|for|the (?:player|athlete|person|runner) i['’]m asking about is|"
                            r"that (?:throw|jump|run|time|score|result) was) )?" + re.escape(name) +
                            r"(?:['’]s(?: (?:time|score|result|distance))?)?(?:,? please)?[.!]?", text.strip(), re.I):
                return name, 2 * i + 1
    return "", None


def resolve(ctx):
    if ctx.options:
        return None
    match = _POSSESSIVE.fullmatch(ctx.question)
    wanted = match[1].lower() if match else next(
        (k for k, pattern in _ACTIONS.items() if re.fullmatch(pattern + r"\?", ctx.question, re.I)), None)
    if not wanted or not (values := evidence.measurements(ctx)) or not evidence.unit_for(values[1]):
        return None
    field = measurement_record.measurement_name(values)
    if _LENGTH.fullmatch(evidence.unit_for(values[0])):
        field = "distance"
    if wanted == "pace" and field in ("time", "speed"):
        wanted = field
    if wanted == "height" and field == "distance":
        field = "height"
    if wanted == "split" and field == "time" and re.search(r"\blap\b", ctx.facts, re.I):
        field = "split"
    if field == "reading" or wanted not in ("result", field):
        return None
    if any(len(slot) > 1 for slot in measurement_record._event_slots(ctx.facts)):
        return None
    when = measurement_record.when_text(ctx.facts, ordered=True)
    # Read only the opening account. An assistant question, a later speaker
    # introduction or the owner of a new document cannot supply the target.
    rows = [_qualified(r, ctx.facts) for r in occurrence.events(ctx.facts)]
    event = occurrence.unique(entry_events(ctx.facts, opening=True))
    if not event and _PAIR.search(ctx.facts):
        event = occurrence.unique(replace(row, owner="") for row in rows)
    if not event or any(r.number != event.number or (
            r.activity != event.activity and not (not r.owner and event_label.related(r.activity, event.activity)))
            for r in rows):
        return None
    event = event_label.describe(event, ctx.facts)
    pairs = list(_PAIR.finditer(ctx.facts))
    if len(pairs) == 1 and (not record_roles.explicit_owner(event)
                            or record_roles.explicit_owner(event) in pairs[0].groups()):
        pair = pairs[0]
        names = pair.groups()
        if (normalize(names[0]) == normalize(names[1]) or
                set(m[0] for m in record_roles._PERSON.finditer(ctx.facts)) != set(names) or
                re.match(r" (?:say|report|wrote|timed|recorded|clocked|disagree)\b", ctx.facts[pair.end():], re.I)):
            return None
        name, turn = _choice(ctx.updates, names)
        return Request(replace(event, owner=name + "’s" if name else ""), field, when, names, turn)
    if not pairs and not event.owner and (partner := _PARTNER.search(ctx.facts)):
        # A name inside "X's teammate" doesn't identify the performer.
        # Accept only a literal name, never a document or a role as a choice.
        name, turn = _choice(ctx.updates, (partner[1],))
        return Request(replace(event, owner=name + "’s" if name else ""), field, when,
                       (partner[1], "their " + partner[2]), turn)
    if not pairs and record_roles.explicit_owner(event) and (not rows or occurrence.unique(rows)
            or all(not r.owner or r.owner.lower() in occurrence._PRONOUN for r in rows)):
        return Request(event, field, when)
