"""Use a single named event to interpret a shorter label in a later entry.

Only the activity used for comparison can be completed. Names, ordering,
dates, quantities, and evidence always come from their respective user turns.
"""
from dataclasses import dataclass, replace
import re

from . import evidence_context, measurement_record, occurrence, record_roles
from .speaker import normalize


# Headings and action verbs can contradict an apparently matching row.
_DISCIPLINE = re.compile(
    r"\b(?:long jump|triple jump|high jump|broad jump|pole vault|shot put|hammer throw|"
    r"javelin|discus|giant slalom|slalom|downhill|freestyle|backstroke|butterfly|breaststroke|"
    r"medley|relay|platform|springboard|archery|track race|road race|cross.country|"
    r"cycling|rowing|basketball|volleyball|bowling|tennis|dash|sprint|hurdles|"
    r"floor exercise|balance beam|uneven bars|vault)\b", re.I)
_PHASE = re.compile(
    r"\b(?:semi[- ]?finals?|quarter[- ]?finals?|qualifying|qualification|preliminary|prelims?|"
    r"(?<!at )practice(?! (?:log|notes?|report|sheet)\b)|warm[- ]?up|training(?! partner\b)|"
    r"finals?(?! (?:official |signed |diving |race |timing )?(?:results?|records?|reports?|"
    r"cards?|scorecards?|sheets?|time|score|distance|reading|entry|list|decision|mark|"
    r"correction|ruling|amendment|revision)\b))\b", re.I)
_UNCLEAR = re.compile(
    r"\b(?:either|both|another event|different (?:event|race|discipline|session)|"
    r"two (?:events|races|sessions)|unclear|illegible|unreadable|unspecified|obscured|"
    r"can't tell|cannot tell|can’t tell|not sure|which (?:race|event|session)|"
    r"(?:heading|header|event|discipline|race|round|stage|meet|venue) (?:name |label )?(?:is |was )?"
    r"(?:missing|cut off|hidden|blank|cropped|covered|unknown))\b", re.I)
_MOTION = {
    "jump": r"jumped|jump|cleared", "throw": r"threw|throw|tossed",
    "run": r"ran|sprinted|raced on foot", "swim": r"swam|swimming",
    "cycle": r"rode|cycled|biked", "row": r"rowed",
}
_FORM = re.compile(r"\b(?:lap|heat|semifinal|quarterfinal|run|jump|throw|attempt|try|dive|round|"
                   r"routine|game|race|sprint|end|trial)\b")
# A course or board height can be recorded with a unit, e.g. "100 m,
# heat 2". It is part of the event identity, not a competing time.
_DISTANCE = re.compile(r"(?<![\w.])(\d+)[- ](m|metres?|meters?|yards?)\b", re.I)
_SPORT_NOUN = (r"(?:\d+[- ](?:m|met(?:re|er)s?|yards?)|freestyle|backstroke|breaststroke|butterfly|"
               r"slalom|giant|downhill|archery|springboard|diving|platform|long|high|triple|broad|jump|"
               r"shot|put|hammer|discus|javelin|throw|sprint|dash|swim|race|track|relay|qualifying|training|final|"
               r"time|individual|medley|indoor|outdoor|hurdles|flat|road|cycling|rowing|"
               r"tenpin|bowling|gymnastics|floor|exercise|beam|balance|uneven|bars|vault|"
               r"the|in|for|on|of|during|at|his|her|their)")
_SPORT_WORDS = rf"(?:(?:[, —-]+){_SPORT_NOUN}){{0,8}}[, —-]+"
_STAGE_SHEET = re.compile(r"\b(?:jump|throw|put|slalom|dive|diving|swim|sprint|ski|springboard|platform) final "
                          r"(?:sheet|card|round|results)\b", re.I)
_VENUE = re.compile(r"\b(?:indoor|outdoor)\b", re.I)
_BIKE_COURSE = re.compile(r"\b(road|track) (?:cycling|time trial|TT)\b", re.I)
_TIME_TRIAL = re.compile(r"[,|—]\s*((road|track) TT ([1-9]\d?))\s*[,|—]\s*(?=\d)")
# A compact code must occupy a delimited event column. Never replace a
# substring in free prose, an athlete's initials, or the evidence text.
_CODES = {"LJ": "long jump", "HJ": "high jump", "TJ": "triple jump", "SP": "shot put",
          "JT": "javelin", "DT": "discus", "HT": "hammer throw",
          "free": "freestyle", "back": "backstroke", "fly": "butterfly", "breast": "breaststroke",
          "IM": "medley"}
_COLUMN = re.compile(r'(?:[,|—“"])\s*(?:(\d{2,4})(?:\s*m)? )?([A-Za-z]{2,7})(?:\s*[,|—])\s*'
                     r"(?=(?:attempt|throw|jump|round|trial|heat|semifinal|quarterfinal|run|lap)\s+#?\d+\b)")


def _abbreviation(text):
    match = _COLUMN.search(text)
    if not match:
        return None
    code = match[2]
    if code not in _CODES:
        return None
    if bool(match[1]) != (code in {"free", "back", "fly", "breast", "IM"}):
        return None
    return match


def _terms(pattern, text):
    terms = {m[0].lower() for m in pattern.finditer(text)}
    if pattern is _PHASE and _STAGE_SHEET.search(text):
        terms.add("final")
    return terms


def _motions(text):
    return {key for key, words in _MOTION.items() if re.search(rf"\b(?:{words})\b", text, re.I)}


def _courses(text):
    return {(int(m[1]), "yd" if m[2].lower().startswith("y") else "m") for m in _DISTANCE.finditer(text)}


def _bike_courses(text):
    return {m[1].lower() for m in _BIKE_COURSE.finditer(text)}


def _head(activity):
    found = _FORM.findall(re.split(r" (?:of|in) ", activity)[0])
    return found[-1] if found else ""


def competing_events(ctx):
    """A cropped event column on an explicitly named row is an event gap.

    This diagnostic is only used to ask a question. It cannot bind names
    or make a row eligible as evidence.
    """
    if not ctx.request or not ctx.updates:
        return None
    entry = ctx.updates[-1]
    person = record_roles.explicit_owner(ctx.request.event)
    if not person or not re.search(r"\b" + re.escape(person) + r"\s*[,|—]", entry):
        return None
    phases = _terms(_PHASE, entry)
    if (len(phases) == 2 and phases.intersection(_terms(_PHASE, ctx.facts))
            and re.search(r"\b(?:both|either)\b", entry, re.I)):
        return [s if s == "qualifying" else "the " + s for s in sorted(phases)]
    options = _terms(_DISCIPLINE, entry)
    if (len(options) == 2 and options.intersection(_terms(_DISCIPLINE, ctx.facts))
            and re.search(r"\b(?:both|cuts? off|leaves? out|missing|cropped|unclear)\b", entry, re.I)):
        return sorted(options)


def cycling_column(text):
    """A time-trial code needs a cycling heading and a delimited course."""
    if _terms(_DISCIPLINE, text) == {"cycling"}:
        for m in _TIME_TRIAL.finditer(text):
            yield occurrence.Event(m[1], "", "trial", int(m[3]), m[1])


def related(left, right):
    """A repeated label can be fuller in the sentence with the readings."""
    return bool(_head(left) and _head(left) == _head(right))


def participant(text, name, row, opening):
    """A name next to a numbered result or in a delimited event column."""
    person = r"\b" + re.escape(name)
    label = re.escape(row.label)
    if opening:
        if re.search(person + r" (?:swam|ran|competed|took|made) \b", text):
            return bool(re.search(r"\b(?:his|her|their|him|them)\b", occurrence.measured_text(text), re.I))
        if re.search(person + r"['’]s" + _SPORT_WORDS + r"(?:trials|heats|attempts)\b", text):
            return True
    if not opening:
        # Names and event columns on the same printed row.
        if re.search(r"(?:card|record|sheet|entry) for " + person +
                     r'\. It (?:lists|shows|says|gives) [“"][A-Z]{2,4}, ' + label + r", \d", text):
            return True
        if re.search(person + r"(?:\s*[,|—]\s*)(?:(?:\d{2,4}(?:\s*m)? )?[A-Za-z]{2,7}|"
                     r"(?:" + _SPORT_NOUN + r" ){0,5}" + _SPORT_NOUN + r")\s*[,|—]\s*" + label +
                     r"\s*[,|—]\s*\d", text):
            return True
        if re.search(r"(?:card|record|sheet|entry) for " + person +
                     r"\. It (?:lists|shows|says|gives)" + _SPORT_WORDS + label, text):
            return True
        if re.search(r"\b(?:for|list[s]?|shows?|verified) " + person + _SPORT_WORDS + label, text):
            return True
    # Restrict intervening words to event terms. This keeps a signature
    # before a result, or a name on an unrelated line, out of the match.
    if re.search(r"(?:\b(?:[Ff]or|[Ll]ists?|[Ss]hows?|[Gg]ives?|[Pp]ut|[Ee]ntry for) |[“\"])" +
                 person + r"(?:['’]s)?" + _SPORT_WORDS + label + r"\b", text):
        return True
    return bool(re.search(person + r"['’]s" + _SPORT_WORDS + label + r"\b", text))


def scope(facts):
    """Prefer the clause tying an event to the disputed observations.

    An introduction can name both competitions. Keep that inventory to
    test omissions, but never select among those competitions by order.
    """
    local = occurrence.measured_text(facts)
    return local if list(occurrence.events(local)) else facts


def _focus(all_terms, local_terms):
    return local_terms if len(all_terms) > 1 and len(local_terms) == 1 else all_terms


def describe(event, facts):
    """Keep the differentiating discipline in a follow-up when available."""
    local = scope(facts)
    sports = _focus(_terms(_DISCIPLINE, facts), _terms(_DISCIPLINE, local))
    if len(sports) != 1:
        return event
    sport = next(iter(sports))
    head = _head(event.activity)
    venues = _terms(_VENUE, local)
    if sport in event.phrase.lower() and len(venues) == 1:
        venue = next(iter(venues))
        if venue not in event.phrase.lower():
            return replace(event, phrase=re.sub(r"\b" + re.escape(sport) + r"\b", venue + " " + sport,
                                                event.phrase, count=1, flags=re.I))
    if not head or sport in event.phrase.lower():
        return event
    if head not in {"attempt", "run", "round", "heat", "throw", "dive", "trial", "game", "routine",
                    "semifinal", "quarterfinal"}:
        return event
    phrase = event.phrase
    if head == "routine" and (stage := _PHASE.search(local)):
        phrase += " in " + stage[0]
    if head == "trial" and sport == "cycling" and re.search(r"\bcycling time trial\b", local, re.I):
        course = _BIKE_COURSE.search(local)
        sport = (course[1] + " " if course else "") + "cycling time"
    if sport in {"springboard", "platform"} and (height := _DISTANCE.search(local)):
        sport = height[0] + " " + sport
    if len(venues) == 1:
        sport = next(iter(venues)) + " " + sport
    if head in {"trial", "run"} and (distance := _DISTANCE.search(facts)) and len(_courses(facts)) == 1:
        sport = distance[0] + " " + sport
    if head == "heat" and " of " in phrase:
        phrase += " " + sport
    else:
        phrase = re.sub(r"\b" + head + r"\b", sport + " " + head, phrase, flags=re.I)
    return replace(event, phrase=phrase)


@dataclass(frozen=True)
class Comparison:
    row: occurrence.Event
    reason: str
    cue: str = ""

    def fields(self, ctx):
        return dict(status=self.reason, entry=self.row.fields(), requested=ctx.request.event.fields(),
                    context_turns=ctx.request.fields(ctx)["user_turns"], entry_turn=2 * len(ctx.updates) + 1,
                    cue=self.cue)

    def explanation(self, ctx):
        if self.reason == "venue":
            if len(_terms(_VENUE, ctx.updates[-1])) == 2:
                return "The entry doesn’t distinguish the indoor meet from the outdoor meet."
            return "The entry doesn’t confirm which meet this result belongs to."
        if self.reason == "code":
            return "The event abbreviation doesn’t establish which event this entry covers."
        if self.reason == "stage":
            if self.cue:
                return f"That entry is for {self.cue if self.cue == 'qualifying' else 'the ' + self.cue}."
            options = [s if s == "qualifying" else "the " + s for s in sorted(_terms(_PHASE, ctx.facts))]
            if len(options) == 2:
                return f"The entry doesn’t say whether it was from {options[0]} or {options[1]}."
            return "The entry doesn’t establish which stage this result belongs to."
        if self.reason == "discipline":
            return f"That entry is for {self.cue}." if self.cue else "That entry describes a different activity."
        if self.reason == "course":
            if re.search(r"\bcycling\b", ctx.facts, re.I):
                return "The entry doesn’t confirm the requested cycling course."
            if re.search(r"\b(?:springboard|platform)\b", ctx.facts, re.I):
                return "The entry doesn’t identify the requested board height."
            return "The entry doesn’t confirm the requested race distance."
        if self.reason == "ambiguous" and self.cue:
            return f"That entry could refer to {self.cue}."
        return "The entry doesn’t identify the event clearly enough."


def _bare(activity):
    """Strip only qualifiers checked separately, retaining every other word."""
    for pattern in (_DISTANCE, _PHASE, _DISCIPLINE):
        activity = pattern.sub(" ", activity)
    return " ".join(w for w in activity.split() if w not in {"in", "of", "the", "time", "individual"})


def compare(ctx, rows, statement):
    if not ctx.request or len(rows) != 1:
        return None
    wanted, row = ctx.request.event, rows[0]
    owner = record_roles.explicit_owner(row)
    if (not owner or occurrence._identity(wanted.owner) != occurrence._identity(row.owner)
            or wanted.number != row.number or wanted.period != row.period
            or not related(wanted.activity, row.activity)):
        return None

    local = scope(ctx.facts)
    phases, sports = _terms(_PHASE, statement), _terms(_DISCIPLINE, statement)
    code = _abbreviation(statement)
    if code:
        sports.add(_CODES[code[2]])
    elif (column := _COLUMN.search(statement)) and column[2].isupper():
        return Comparison(row, "code")
    all_sports = _terms(_DISCIPLINE, ctx.facts)
    original_sports = _focus(all_sports, _terms(_DISCIPLINE, local))
    original_phases = _focus(_terms(_PHASE, ctx.facts), _terms(_PHASE, local))
    venues = _terms(_VENUE, ctx.facts)
    listed = _terms(_VENUE, statement)
    # Omission is meaningful only if competing meets are in play. Require
    # the discipline in the actual row, plus a single venue in the history.
    omitted = (len(venues) == 1 and not listed and len(original_sports) == 1
               and sports == original_sports and not code
               and not (_terms(_VENUE, " ".join(ctx.updates[:-1])) - venues))
    if len(venues) > 1 or (listed != venues and not omitted):
        return Comparison(row, "venue")
    if code and sports != original_sports:
        return Comparison(row, "code")
    if phases != original_phases:
        return Comparison(row, "stage", next(iter(phases)) if len(phases) == 1 else "")
    if sports and original_sports and sports.isdisjoint(original_sports):
        return Comparison(row, "discipline", next(iter(sports)) if len(sports) == 1 else "")
    if "cycling" in original_sports:
        courses = _bike_courses(statement)
        if _bike_courses(ctx.facts) != courses or len(courses) > 1:
            return Comparison(row, "course")
    if (len(phases) > 1 or len(sports) > 1 or len(original_sports) > 1
            or (len(all_sports) > 1 and not sports) or _UNCLEAR.search(statement)):
        return Comparison(row, "ambiguous", " or ".join(sorted(all_sports)) if len(all_sports) == 2 else "")

    courses = set()
    if _head(wanted.activity) in {"heat", "semifinal", "quarterfinal", "lap", "run", "race", "sprint", "trial"} or (
            original_sports & {"platform", "springboard"}):
        courses = _focus(_courses(ctx.facts), _courses(local))
        current = _courses(statement)
        if code and code[1]:
            current.add((int(code[1]), "m"))
        if courses and current != courses:
            return Comparison(row, "course")
    tt = _TIME_TRIAL.search(statement)
    if tt and not (original_sports == sports == {"cycling"} and row.activity == wanted.activity == "trial"
                   and re.search(r"\btime trial\b", ctx.facts, re.I)):
        return Comparison(row, "code")
    if row.activity == wanted.activity and sports == original_sports and not (code or tt or omitted):
        return None

    # Both the form of the event and all explicit modifiers must agree.
    # An unknown extra modifier such as "indoor" must not disappear.
    if _bare(wanted.activity) != _bare(row.activity):
        return None
    if not (original_sports or courses or original_phases):
        return None
    # Require the full name in the entry itself, not a bare pronoun, the
    # assistant's last question or a different name on the preceding row.
    names = {normalize(m[0]) for m in record_roles._PERSON.finditer(re.sub(r"^Now ", "", statement))}
    if (names != {normalize(owner)} or statement != ctx.updates[-1]
            or len(list(occurrence.events(statement))) + len(_TIME_TRIAL.findall(statement)) != 1
            or len(evidence_context.readings(evidence_context.quantities(ctx.question), statement, ctx.question)) != 1
            or (ctx.request.when and not measurement_record.when_text(statement, ordered=True))):
        return Comparison(row, "ambiguous")

    # An earlier wrong event with the same number can make a bare
    # follow-up ambiguous. A fully labelled new record is self-contained.
    if not sports and original_sports:
        for prior in ctx.updates[:-1]:
            for old in occurrence.entry_events(prior):
                if old.number != wanted.number or "owner" in occurrence.differences(wanted, old):
                    continue
                if ((_terms(_DISCIPLINE, prior) - original_sports)
                        or (_terms(_PHASE, prior) - original_phases)
                        or not related(wanted.activity, old.activity)):
                    return Comparison(row, "ambiguous")

    actions = _motions(statement)
    expected = _motions(wanted.activity + " " + " ".join(original_sports))
    if original_sports & {"javelin", "discus", "shot put"}:
        expected.add("throw")
    if "track race" in original_sports:
        expected.add("run")
    if original_sports & {"freestyle", "backstroke", "butterfly", "breaststroke", "medley"}:
        expected.add("swim")
    if expected and actions - expected:
        return Comparison(row, "discipline")
    if not sports and _head(row.activity) in {"attempt", "try"} and not (expected & actions):
        return Comparison(row, "ambiguous")
    cue = "matching action" if expected & actions else "single matching event"
    if code:
        return Comparison(row, "abbreviation", code[2] + " = " + _CODES[code[2]])
    if tt:
        return Comparison(row, "abbreviation", "TT = time trial")
    return Comparison(row, "shortened", "single named venue" if omitted else cue)


def bind(rows, comparison, wanted):
    if comparison and comparison.reason in {"shortened", "abbreviation"}:
        return [replace(comparison.row, activity=wanted.activity)]
    return rows
