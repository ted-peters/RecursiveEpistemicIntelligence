"""Ground an ordered activity in the user's words before comparing readings."""
from dataclasses import dataclass, replace
import re

from . import evidence_context as evidence, person_reference as people


# Keep the whole possessive noun phrase. 'Jo's first' alone says neither
# which activity Jo did nor whether the next entry is for the same one.
_ORDER = rf"{'|'.join(evidence._ORDINALS)}|[1-9]\d?(?:st|nd|rd|th)"
_INDEX = rf"{'|'.join(evidence._ROMAN)}|[1-9]\d?|one|two|three|four|five|six|seven|eight|nine|ten"
_ACTIVITY = (
    r"jump|throw|toss|attempt|try|lap|run|race|ride|walk|swim|sprint|dash|dive|"
    r"round|heat|semifinal|quarterfinal|leg|set|match|game|shot|kick|serve|swing|pitch|turn|roll|pass|"
    r"trial|test|session|rehearsal|performance|take|practice|drill|reading|measurement|loaf|pressing|"
    r"weigh[- ]in|check|sample|batch|load|trip|flight|delivery|visit|stop|shift|day|"
    r"solve|climb|descent|crossing|repetition|rep|lift|snatch|row|cast|drive|spin|slide|glide|hop|skip|"
    r"pull|push|launch|drop|bounce|outing|recording|song|dance|routine|search")
_MODIFIER = (r"(?:(?:[a-z]+-[a-z]+|[0-9]+[- ](?:m|metres?|meters?|yards?|km)|long|high|"
             r"triple|standing|broad|relay|qualifying|warm[- ]up|practice|training|timed|"
             r"morning|afternoon|evening|night|solo|team|freestyle|backstroke|breaststroke|"
             r"discus|javelin|shot put|ball|beanbag|frisbee|softball|basketball|free|penalty|sprint) ){0,2}")
# An ordinal before a noun is enough to identify a new kind of item.
# For suffix forms such as "lap 2", limit the noun to known events so plain
# quantities ("weighed 2 kg") cannot turn verbs into numbered subjects.
_NOUN = (r"(?!(?:was|is|were|are|of|on|at|to|by|in|and|or|but|one|for|with|"
         r"took|lasted|went|measured|weighed|weighs|clocked|finished|reached|covered|peaked|"
         r"he|she|we|it|i|they|you|his|her|the|my|our|their|had|did|has|says?|said|"
         r"source|statement|recording|record|log|report|line|row|entry|page|photo|"
         r"sheet|note|person|claim|version|time|place|day|speaker|value|number)\b)[a-z][a-z-]{1,30}")
# A noun can qualify a different noun, as in "bike ride" or "model rocket
# flight". Stop at the activity instead of swallowing the following verb.
_MUSICAL = r"(?:musical|sustained|held|high|low|sung|long) note"
_COMPOUND = rf"(?!(?:{_ACTIVITY})\b)(?:{_NOUN} ){{1,2}}?(?:{_ACTIVITY})"
_EVENT = re.compile(
    rf"\b(?:(?P<owner>(?:(?:my|our) )?[\w-]+(?:['’][\w-]+)*['’]s|my|our|his|her|their) (?:own )?|the )?"
    rf"(?:(?P<ordinal>{_ORDER}) (?P<activity>{_MUSICAL}|(?:{_ACTIVITY}) session|{_MODIFIER}(?:{_COMPOUND}|{_NOUN}))|"
    rf"(?P<name>{_MODIFIER}(?:{_ACTIVITY})) (?:number |no\.? |#)?(?P<index>{_INDEX}))\b", re.I)
_GENERIC = {"attempt", "try"}
_PRONOUN = {"his", "her", "their"}
_CARDINAL = "one two three four five six seven eight nine ten".split()
_ACTOR = re.compile(rf"\b({people.NAME}) (?:swam|ran|jumped|completed|made|finished|"
                    r"threw|performed|did|rode|started) $")
_SUBJECT = re.compile(rf"\b(?:did|does) (?:it take )?({people.NAME}) (?:to )?(?:go|travel|bike|cycle|run|swim|jump|"
                      r"climb|throw|toss|pitch|ride|walk|fly|cover|drive|skate|take(?: to (?:finish|swim|complete|run|skate))?|spend|finish|"
                      r"get(?: credit for)?|score|earn|move|pull|push|row|carry|lift|knock down|find|solve|collect|"
                      r"complete|read|write|type|catch|hit|land|make|stack|pick up) "
                      r"(?:(?:the |a )[a-z-]+ )?(?:on |during |in |for |with |at )?$")
# In "Alex moved the sled 12 feet on the third pull", require a
# performance verb and a literal measurement immediately before the event.
_PERFORMANCE = re.compile(
    rf"\b({people.NAME}) (?:move[d]?|pull(?:ed)?|push(?:ed)?|carry|carried|lift(?:ed)?|"
    r"scored|earned|scoring|earning|took|down for|row(?:ed)?|cycle[d]?|rode|run|ran|swam|jump(?:ed)?|cover(?:ed)?|throw|threw)"
    r"(?: (?:the|a) [a-z-]+)? ([\d.,]+ [a-z]+(?: per hour)?) (?:on|during|in|for) $")
_CROSSING = re.compile(
    rf"\b({people.NAME}) (?:crossed|passed) the (?:finish )?line at "
    r"([\d.,]+ [a-z]+(?: per hour)?) (?:on|during|in) $")
# "The coach timed Jo at 12 seconds on lap 2." Jo is the subject
# of this observation. Keep the observer out of the event's owner.
_RESULT_FOR = re.compile(
    rf"\b(?:clocked|timed|had|lists?|listed|recorded|put|gave|gives?|awards?|awarded|shows?|credits?|credited) ({people.NAME}) "
    r"(?:(?:at|with|for|a time of) )?([\d.,]+ [a-z]+) (?:on|during|in|for) $")
_COUNTED = re.compile(
    rf"\b({people.NAME}) (?:found|solved|completed|collected|hit|caught|landed|read|wrote|"
    r"typed|stacked|knocked down|picked up|got credit for) \d+ [a-z]{2,24}s (?:on|during|in|for) $")
_CREDITED = re.compile(rf"\b(?:credits?|credited) ({people.NAME}) with \d+ [a-z]{{2,24}}s (?:on|during|in|for) $")
_EQUIPMENT = re.compile(
    rf"\b({people.NAME})['’]s (?:[a-z-]+ )?{people.EQUIPMENT} "
    r"(?:(?:reach|go|travel|fly|climb|cover|achieve|hit|record)|"
    r"(?:reached|went|traveled|travelled|flew|climbed|covered) [\d.,]+ [a-z]+)"
    r" (?:on|in|during) (?:its )?$")
_FOR_EVENT = re.compile(
    rf"\b(?:count|tally|time|score|result|distance|speed|weight|[\d.,]+ [a-z]+) for ({people.NAME}) "
    r"(?:on|in|during) $")
_ATTRIBUTE = re.compile(
    rf"\b({people.NAME})['’]s (?:official |average |peak |maximum |lap (?=time ))?"
    r"(?:time|score|power|speed|pace|heart rate|temperature|distance|weight) (?:on|during|in|for) $")
_INTRO = re.compile(
    rf"^({people.NAME}) (?:did|completed|ran|rowed|swam|made|performed|took part in) "
    r"(?:a series of |a set of |several |some |three |four |five )[a-z-]+(?: [a-z-]+){0,7}\.")
_BY = re.compile(r" (?:by|for) ([A-Z][a-z]+(?: [A-Z][a-z]+)?)\b")
_GIVEN = re.compile(r"\b(?!(?:The|That|Is|Was|Did|Has|Can|And|But|For|When|What|How|Which|"
                    r"Coach|Judge|Doctor|Professor|Instructor|Mr|Ms|Mrs|Dr) )([A-Z][^\W\d_]*(?:[-'’][^\W\d_]+)*) $")
_DOCUMENT_LABEL = re.compile(
    r"(?:(?:official|independent|signed|personal|timing|score|speed|tally|results|race|measurement) ){1,4}"
    r"(?:log|sheet|record|report|scorecard|card|entry)\b", re.I)
_ROW_NAME = re.compile(rf'(?:^|[“":\n])\s*({people._PART} {people._PART}),\s*$')
_PERIOD = re.compile(r"\b(morning|afternoon|evening|night)\b", re.I)
_PERIOD_SUFFIX = re.compile(
    r" (?:(?:of|in|during|from) (?:the |that |this )?|this |that )"
    r"(morning|afternoon|evening|night)\b(?: session)?", re.I)


def _identity(owner):
    return owner.replace("’", "'").casefold()


def _index(text):
    text = text.casefold()
    for names in (evidence._ORDINALS, evidence._ROMAN, _CARDINAL):
        if text in names:
            return names.index(text) + 1
    return int(re.match(r"\d+", text)[0])


@dataclass(frozen=True)
class Event:
    label: str
    owner: str
    activity: str
    number: int
    phrase: str
    period: str = ""

    @property
    def spoken(self):
        determiner = re.sub(r"^my\b", "your", self.owner, flags=re.I) or "the"
        when = f" in the {self.period}" if self.period and not _PERIOD.search(self.phrase) else ""
        return f"{determiner} {self.phrase}{when}"

    def fields(self):
        return dict(label=self.label, owner=self.owner or None, activity=self.activity,
                    number=self.number, period=self.period or None)


def events(text):
    # In "How long did the sprint take?" the final verb can also be a
    # recording noun. Keep that noun in "How long did the last take last?"
    # and "How long did the second take take?".
    if re.match(r"how (?:long|much time) (?:did|does|will)\b", text, re.I):
        text = re.sub(r" take\s*\?$", "?", text, flags=re.I)
    for m in _EVENT.finditer(text):
        # "A 30 second run" and "I measured the lap 30 seconds later"
        # describe a duration, not an attempt number.
        if m["index"] and (evidence._QUANTITY.match(text, m.start("index"))
                           or re.match(r":\d", text[m.end():])
                           or (m["index"].lower() == "i" and re.match(r" [a-z]", text[m.end():]))):
            continue
        if m["ordinal"] and m["ordinal"].lower() == "second" and re.search(
                rf"(?:\d|\b(?:{'|'.join(_CARDINAL)}))[ -]$", text[:m.start()], re.I):
            continue
        if m["ordinal"] and _DOCUMENT_LABEL.match(text, m.start("activity")):
            continue
        if m["ordinal"] and m["activity"].casefold() in {"family", "group", "spectator", "observer", "reporter", "witness"} and re.match(
                r" (?:showed|sent|shared|gave|checked|provided|reported|said|recorded|wrote|clocked)\b", text[m.end():], re.I):
            continue  # The ordinal describes the reporting group.
        owner = m["owner"] or ""
        phrase = text[m.start("ordinal" if m["ordinal"] else "name"):m.end()]
        label = m[0]
        if _identity(owner) in {"it's", "that's", "here's", "there's", "what's"} or evidence._WHEN.fullmatch(_identity(owner)):
            owner = ""
            label = phrase
        before = text[:m.start()]
        # A quoted row may have three comma-delimited columns. Require a
        # full name, event and literal measurement within that same row.
        if not owner and (person := _ROW_NAME.search(before)) and (tail := re.match(r",\s*", text[m.end():])):
            if evidence._QUANTITY.match(text, m.end() + tail.end()):
                owner = person[1] + "’s"
                label = text[person.start(1):m.end()]
        if (re.fullmatch(r"[A-Z][\w'’-]+['’]s", owner) and (given := _GIVEN.search(before))
                and not evidence._WHEN.fullmatch(given[1] + "'s")):
            label = given[0] + label
            owner = given[0] + owner
        if not owner or _identity(owner) in _PRONOUN:
            actor = (_ACTOR.search(before) or _FOR_EVENT.search(before)
                     or _EQUIPMENT.search(before) or _ATTRIBUTE.search(before) or _SUBJECT.search(before))
            if (not actor and (action := _PERFORMANCE.search(before) or _RESULT_FOR.search(before)
                               or _CROSSING.search(before)) and evidence._QUANTITY.fullmatch(action[2])):
                actor = action
            actor = actor or _COUNTED.search(before) or _CREDITED.search(before)
            if (actor and actor[1].casefold() not in {"he", "she", "they", "it", "we", "i", "you"}
                    and not re.search(r"\b(?:and|or|with) $", before[:actor.start(1)], re.I)):
                owner = actor[1] + "’s"
        if not owner and (after := _BY.match(text[m.end():])) and not evidence._WHEN.fullmatch(after[1] + "'s"):
            owner = after[1] + "’s"
            label += after[0]
        activity = (m["activity"] or m["name"]).casefold()
        # Match "second afternoon throw" with "second throw of the afternoon".
        # A background mention of another session does not qualify this label.
        period = ""
        if part := _PERIOD.match(activity):
            period = part[1]
            activity = activity[part.end():].strip() or activity
        elif part := _PERIOD_SUFFIX.match(text[m.end():]):
            period = part[1].casefold()
            label += part[0]
            phrase += part[0]
        yield Event(label, owner, activity, _index(m["ordinal"] or m["index"]), phrase, period)


def differences(wanted, row):
    differences = []
    if (wanted.owner and row.owner and _identity(wanted.owner) != _identity(row.owner)
            and _identity(wanted.owner) not in _PRONOUN and _identity(row.owner) not in _PRONOUN):
        differences.append("owner")
    if wanted.number != row.number:
        differences.append("number")
    if wanted.period and row.period and wanted.period != row.period:
        differences.append("period")
    a, b = wanted.activity, row.activity
    if (a != b and not {a, b} & _GENERIC and not a.endswith(" " + b) and not b.endswith(" " + a)):
        differences.append("activity")
    return differences


def unique(items):
    matches = list(items)
    if not matches:
        return None
    # Prefer "my first jump" from the facts to "my first try" in the question.
    choice = max(matches, key=lambda e: (e.activity not in _GENERIC, len(e.activity),
                                         _identity(e.owner) not in _PRONOUN and bool(e.owner)))
    owners = {_identity(e.owner): e.owner for e in matches if e.owner and _identity(e.owner) not in _PRONOUN}
    periods = {e.period for e in matches if e.period}
    if len(owners) > 1 or len(periods) > 1 or any(differences(choice, item) for item in matches):
        return None
    return replace(choice, owner=next(iter(owners.values()), choice.owner), period=next(iter(periods), ""))


def measured_text(text):
    return " ".join(s for s in re.split(r"(?<=[.!?])\s+|;", text) if evidence._QUANTITY.search(s))


def bind(event, speaker):
    """Resolve the owner without altering the source label or activity."""
    if speaker and speaker.owns(event.owner):
        return replace(event, owner="my")
    return event


def entry_events(text, speaker=None):
    # An introduction like "My first throw is on a different page" cannot
    # claim ownership of the next sentence's result for somebody else.
    local = measured_text(text)
    rows = list(events(local)) or list(events(text))
    # "This morning Rob said..." dates the report. Leave an explicit
    # session on the performance itself available for comparison.
    local = re.sub(rf"^(?i:this (?:morning|afternoon|evening|night)),? {people.NAME} "
                   r"(?:said|says|reported|wrote|told me|claimed)\b", "", local)
    periods = {p.casefold() for p in _PERIOD.findall(local)}
    if len(periods) == 1 and re.search(r"\b(?:(?:in|during|of|from) the|this|that) (?:morning|afternoon|evening|night)\b|"
                                       r"\b(?:morning|afternoon|evening|night) (?:session|practice|round)\b", local, re.I):
        period = periods.pop()
        rows = [e if e.period else replace(e, period=period) for e in rows]
    return [bind(row, speaker) for row in rows] if speaker else rows


def target(ctx):
    if request := getattr(ctx, "request", None):
        return request.event
    if getattr(ctx, "options", None):
        return ctx.options[0]
    entries = entry_events(ctx.facts, ctx.speaker)
    question = unique(bind(row, ctx.speaker) for row in events(ctx.question))
    if (question and _identity(question.owner) in _PRONOUN and not any(e.owner for e in entries)
            and (intro := _INTRO.match(ctx.facts)) and people.single_subject(ctx.original, intro[1])):
        question = replace(question, owner=intro[1] + "’s")
    # Expand a shortened mention only against an explicit owner from this
    # same account. Later messages cannot retroactively change the question.
    full = {r.owner for r in entries + ([question] if question else []) if " " in r.owner}
    if len(full) == 1:
        owner = full.pop()
        def expand(row):
            if row and people.short_for(row.owner, owner, ctx.original):
                return replace(row, owner=owner)
            return row
        entries = [expand(row) for row in entries]
        question = expand(question)
    activity = unique(entries)
    if question and activity and not differences(question, activity):
        return unique((activity, question))
    return question or activity


def compare(ctx, entry, *, rows=None):
    """Report explicit conflicts. Only a separate check can support a value."""
    wanted = target(ctx)
    if not wanted:
        return None
    row = unique(entry_events(entry, ctx.speaker) if rows is None else rows)
    if row and (diff := differences(wanted, row)):
        return wanted, row, diff


def ambiguous(ctx, wanted, rows):
    """Never fill a missing identity using the last rejected row."""
    row = unique(rows)
    if rows and not row:
        return True
    if (row and ctx.speaker and _identity(wanted.owner) == "my"
            and _identity(row.owner) in _PRONOUN):
        return True
    if (wanted.period and len({p.casefold() for p in _PERIOD.findall(ctx.original)}) > 1
            and (not row or not row.period)):
        return True
    if len(ctx.updates) < 2:
        return False
    previous = compare(ctx, ctx.updates[-2])
    if not previous:
        return False
    if not row:
        return True
    if "owner" in previous[2] and (not row.owner or _identity(row.owner) in _PRONOUN):
        return True
    if "period" in previous[2] and not row.period:
        return True
    return "activity" in previous[2] and row.activity != wanted.activity
