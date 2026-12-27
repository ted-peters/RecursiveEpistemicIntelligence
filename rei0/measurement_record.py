"""Check a disputed reading against the actual entry supplied by the user.

The semantic reader still checks what the statement means. These checks can
veto a proposed answer, but never infer a reading from the question alone.
"""
import re

from . import evidence_context as evidence, occurrence, record_source, timer_clock


_INSTRUMENT = re.compile(
    r"\b(?:meter|gauge|scale|sensor|thermometer|monitor|odometer|tracker|counter|display|"
    r"readout|speedometer|altimeter|recorder|balance|(?:bike |cycling )?computer|"
    r"stopwatch|pedometer|watch|thermostat|phone|tablet|laptop|fitness tracker)\b", re.I)
_PERSONAL_DEVICE = re.compile(r"\b(?:phone|tablet|laptop|watch|computer|tracker)\b", re.I)
_SOURCE_ONLY = re.compile(
    r"\b(?:according to|say|said|report|claim|note|log|diary|record|sheet|chart|ticket|"
    r"email|book|website|message|list|print|mention|write|tell|think)\b", re.I)
_ENTRY = re.compile(
    r"\b(?:log(?:ged|s)?|register|entries|entry|record(?:ed|s)?|readout|printout|"
    r"timestamped|time-stamped|recording|data file|photograph|photo|export|archive|"
    r"(?:trip|ride|activity|workout|sensor|reading|measurement|journey|run) history|"
    r"snapshot|scan|certificate|receipt|ticket|signed sheet|measurement sheet|radar (?:unit|gun|log)|"
    r"screen time|usage report|activity report|device report|(?:tablet|phone|computer|watch|laptop) report|"
    r"weigh[- ]in (?:slip|sheet)|timing (?:slip|sheet)|results sheet|scale slip|score ?card|scorebook|print[- ]out|"
    r"tally (?:page|sheet)|(?:signed|certified|approved) results|official (?:\w+ )?(?:results|report|tally)|"
    r"(?:pulled up|opened|checked|consulted|read|sent|published) the (?:official |full |individual )?results|"
    r"(?:have|got|found|read|checked) the full report(?: now)?\. It (?:shows|lists|records))\b", re.I)
_ESTIMATE = re.compile(
    r"\b(?:estimat\w*|provisional|tentative|preliminary|predicted|forecast|projected|"
    r"approx\w*|expected|rounded|roughly|(?:about|around)(?=\s+\d)|at least|at most|"
    r"more than|less than|over (?=\d)|under (?=\d)|unconfirmed|draft)\b|[~≈<>≤≥]", re.I)
_OBSOLETE = re.compile(
    r"\b(?:superseded|void(?:ed)?|obsolete|invalid(?:ated)?|retracted|withdrawn|"
    r"discarded|outdated|cancelled|canceled|replaced|erroneous|wrong|incorrect|in error)\b", re.I)
_DENIED = re.compile(r"\b(?:no|not|never|neither|without|[a-z]+n['’]t)\b", re.I)
_CORRECTION = re.compile(r"\b(?:correct(?:ed|ion|s)|revised|updated|amended|replacement|replaces|supersedes)\b", re.I)
_MONTH = r"(?:january|february|march|april|may|june|july|august|september|october|november|december)"
_DATE = re.compile(rf"\b(?:(\d{{1,2}}) ({_MONTH})|({_MONTH}) (\d{{1,2}}))(?:,? (\d{{4}}))?\b", re.I)
_DAY = re.compile(r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|today|yesterday|tomorrow)\b", re.I)
_LOCATION = {"meter", "flat", "apartment", "house", "home", "unit", "property", "address"}


def physical_question(question):
    """An instrument reading or weight can be phrased as 'What did ...?'."""
    if not re.match(r"what (?:did|does|do)\b", question, re.I) or _SOURCE_ONLY.search(question):
        return False
    return bool(re.search(r"\bweigh\b", question, re.I) or
                (_INSTRUMENT.search(question) and re.search(r"\b(?:read|show|display|register|measure)\b", question, re.I)))


def repetition(ctx, statement):
    """A speaker restating a reading, or citing the same log, adds no check."""
    if _CORRECTION.search(statement) or re.search(
            r"\b(?:independent(?:ly)?|separate|new|different|checked|confirmed|verified|measured|inspected)\b", statement, re.I):
        return False
    if (re.search(r"\b(?:same|that) (?:\w+ )?(?:log|record|sheet|entry)\b", statement, re.I)
            and _ENTRY.search(ctx.facts)):
        return True
    speaker = re.match(r"([\w'-]+) (?:says?|said|claims?|tells?|told|insists?)\b", statement, re.I)
    return bool(speaker and not _ENTRY.search(statement)
                and re.search(r"\b" + re.escape(speaker[1]) + r" (?:says?|said|claims?|tells?|told|insists?)\b",
                              ctx.facts, re.I))


def _slots(text):
    # Compare like with like. Keep the user's phrasing for the follow-up.
    clocks, dates, days = {}, {}, {}
    text = re.sub(r"(?<=\d) *([ap])\.m\.(?=\s|$|[,;])", r" \1m", text, flags=re.I)
    for m in timer_clock.EXPLICIT_CLOCK.finditer(text):
        minutes = timer_clock.clock_minutes(m[0].casefold())
        if minutes is not None:
            clocks[minutes] = m[0]
    for m in _DATE.finditer(text):
        dates[((m[2] or m[3]).casefold(), int(m[1] or m[4]), m[5])] = m[0]
    for m in _DAY.finditer(text):
        days[m[0].casefold()] = m[0]
    return clocks, dates, days


def _event_slots(text):
    # Several days can be mentioned when introducing a series. Prefer the
    # date and time attached to the quantities, preserving other context.
    local = occurrence.measured_text(text)
    return tuple(near or all_times for near, all_times in zip(_slots(local), _slots(text)))


def missing_time(ctx, latest):
    """After an explicitly wrong date or clock, ask which reading the user found."""
    if len(ctx.updates) < 2:
        return False
    slots = zip(_event_slots(ctx.original), _event_slots(ctx.updates[-2]), _event_slots(latest))
    return any(len(wanted) == len(previous) == 1 and wanted.keys().isdisjoint(previous)
               and not current for wanted, previous, current in slots)


def _owner(ctx):
    # A single explicit device with "mine" can contrast with a named
    # person's device, even when no possessive directly precedes its name.
    if re.search(r"\bmine\b", ctx.question, re.I):
        devices = {m[0].casefold() for m in _INSTRUMENT.finditer(ctx.original)}
        if len(devices) == 1:
            return evidence._OWNER.fullmatch("my " + devices.pop())
    # When several devices are introduced, use the one actually named in
    # the clauses reporting the competing values. Never pick the first device.
    measured = " ".join(part for part in re.split(r"(?<=[.!?])\s+|;", ctx.facts)
                        if evidence._QUANTITY.search(part))
    for text in (ctx.question, measured, ctx.facts):
        items = {m[0]: m for m in evidence._OWNER.finditer(text)
                 if m[2].split()[-1].casefold() in _LOCATION or _INSTRUMENT.search(m[2])}
        if len(items) == 1:
            return next(iter(items.values()))
        if items:
            break


def mismatch(ctx, latest):
    owner = _owner(ctx)
    if owner:
        kind = owner[2].split()[-1].casefold()
        aliases = _LOCATION if kind in _LOCATION else {kind}
        if _PERSONAL_DEVICE.fullmatch(kind):
            devices = {m[0].casefold() for m in _PERSONAL_DEVICE.finditer(latest)}
            if len(devices) == 1 and kind not in devices and re.search(
                    r"\b(?:usage|screen time|report|activity)\b", latest, re.I):
                return owner[0], devices.pop()
        for m in evidence._OWNER.finditer(latest):
            if (m[2].split()[-1].casefold() in aliases
                    and m[1].casefold().replace("’", "'") != owner[1].casefold().replace("’", "'")):
                return owner[0], m[0]
    # Check dates before calculating any same-day time offset.
    slots = _event_slots if occurrence.target(ctx) else _slots
    for before, after in zip(reversed(slots(ctx.original)), reversed(slots(latest))):
        if len(before) == 1 and after and before.keys().isdisjoint(after):
            wanted = next(iter(before))
            if isinstance(wanted, tuple) and any(
                    wanted[:2] == seen[:2] and (not wanted[2] or not seen[2]) for seen in after):
                continue  # Only one side specified a year.
            return next(iter(before.values())), " / ".join(after.values())


def clock_difference(target, other):
    """Explain a time mismatch within the same day without inferring a date."""
    if not all(timer_clock.EXPLICIT_CLOCK.fullmatch(t) for t in (target, other)):
        return ""
    start, end = (timer_clock.clock_minutes(t.casefold()) for t in (target, other))
    if start is None or end is None or not 0 < abs(end - start) < 12 * 60:
        return ""
    minutes = abs(end - start)
    direction = "later" if end > start else "earlier"
    return f", {minutes} minute{'s' if minutes != 1 else ''} {direction} than requested"


def when_text(text, *, ordered=False):
    clocks, dates, days = _event_slots(text) if ordered else _slots(text)
    when = ""
    if len(clocks) == 1:
        when += " at " + next(iter(clocks.values()))
    if len(dates) == 1:
        when += " on " + next(iter(dates.values()))
    elif len(days) == 1:
        day = next(iter(days.values()))
        when += (" " if day.lower() in {"today", "yesterday", "tomorrow"} else " on ") + day
    return when


def question(ctx, values):
    """Keep a question about a specific reading tied to the owner and time."""
    if event := occurrence.target(ctx):
        return event_question(ctx, event, values)
    owner = _owner(ctx)
    target = " for " + re.sub(r"^my ", "your ", owner[0], flags=re.I) if owner else ""
    when = when_text(ctx.original)
    if not target and not when:
        return None
    a, b = values
    if not evidence.unit_for(b):
        b += " " + evidence._QUANTITY.fullmatch(a)[2]
    return f"Does the original record{target}{when} show {a} or {b}?"


def measurement_name(values):
    unit = evidence.unit_for(values[0]) or ""
    if unit in {"point", "points", "stroke", "strokes"}:
        return "score"
    if unit in {"grams", "g", "kg", "kilograms", "pounds", "lbs", "ounces", "oz"}:
        return "weight"
    if re.fullmatch(r"hours?|minutes?|seconds?|hrs?|mins?|secs?|s", unit):
        return "time"
    if unit in {"mph", "km/h", "miles per hour", "mile per hour", "words per minute", "wpm"} or re.fullmatch(
            r"kilomet(?:er|re)s? per hour", unit):
        return "speed"
    return "reading"


def requested_measurement(ctx, values):
    """Name the requested field without promoting every length to a distance."""
    if re.search(r"\b(?:how far|distance)\b", ctx.question, re.I):
        return "distance"
    field = measurement_name(values)
    if field == "reading" and getattr(ctx, "options", None):
        unit = evidence.unit_for(values[0], ctx.question)
        if re.fullmatch(r"(?:(?:centi|milli)?met(?:er|re)s?|yards?|feet|ft|cm|m)", unit or ""):
            return "distance"
    return field


def event_question(ctx, event, values):
    """Ask for an observation of this occurrence, keeping the earlier question intact."""
    label = event.spoken + when_text(ctx.original, ordered=True)
    if request := getattr(ctx, "request", None):
        return f"What {request.field} was confirmed for {label}?"
    unit = evidence.unit_for(values[0], ctx.question)
    if field := re.search(r"\baverage (?:power|speed|pace|heart rate|temperature)\b", ctx.question, re.I):
        return f"What {field[0].lower()} was confirmed for {label}?"
    if getattr(ctx, "options", None):
        field = requested_measurement(ctx, values)
        return f"What {field} was confirmed for {label}?"
    if event.owner and re.search(r"\bofficial(?:ly)?\b", ctx.question, re.I):
        field = requested_measurement(ctx, values)
        if field != "reading" and not re.search(r"\bbefore penalties\b", ctx.question, re.I):
            return f"What {field} was officially confirmed for {label}?"
    # Two reported performances can be attributed to an organization even
    # without a document name. Ask for a check independent of the reports.
    if (event.owner and not record_source.disputed_document(ctx.facts)
            and re.search(r"\b(?:teams?|clubs?|crews?|staff|patrol|committees?)\b", ctx.facts, re.I)):
        field = requested_measurement(ctx, values)
        if field in {"time", "score", "distance", "speed"} and not re.search(
                r"\b(?:before penalties|average|peak|maximum)\b", ctx.question, re.I):
            return f"What {field} was confirmed for {label}?"
    # Several groups can all have written records. Identify the needed
    # measurement and explicitly ask for confirmation in this setting.
    if event.owner and re.search(
            r"\b(?:groups?|families|parents|teammates?|coaches|spectators?|volunteers?|fans?|teachers?|"
            r"club members|athletes?|paddlers?|judges|timekeepers|officials|competitors?|captains?|school paper)\b", ctx.facts, re.I):
        field = requested_measurement(ctx, values)
        if unit and not evidence.unit_for(values[0]):
            return f"How many {unit} were officially confirmed for {label}?"
        if field in {"time", "score", "distance", "speed"} and not record_source.disputed_document(ctx.facts):
            if re.search(r"\bbefore penalties\b", ctx.question, re.I):
                field += " before penalties"
            return f"What {field} was officially confirmed for {label}?"
    if record_source.disputed_document(ctx.facts):
        if unit and not evidence.unit_for(values[0]):
            return f"How many {unit} were officially confirmed for {label}?"
        field = measurement_name(values)
        if re.match(r"how far\b", ctx.question, re.I):
            field = "distance"
        if (form := record_source.personal_form(ctx.facts)) and re.search(
                r"\b(?:meet|race|tournament|league|championship|competition|contest)\b", ctx.original, re.I):
            return f"What {field} does the official {form} show for {label}?"
        return f"What {field} did an independent check or official review confirm for {label}?"
    if unit and not evidence.unit_for(values[0]):
        return f"How many {unit} were recorded for {label}?"
    device = re.search(r"\b(?:monitor|kiln|thermometer|sensor|timer|speedometer|gauge|stopwatch)\b", ctx.original, re.I)
    if peak := re.search(r"\b(?:peak|maximum) (?:height|altitude)\b", ctx.question, re.I):
        return f"What {peak[0].lower()} did the record confirm for {label}?"
    if measurement_name(values) == "weight" and re.search(r"\bweigh\w*\b", ctx.original, re.I):
        if re.search(r"\bscale\b", ctx.original, re.I):
            return f"What weight did the scale record for {label}?"
        return f"What weight was officially recorded for {label}?"
    if measurement_name(values) == "speed":
        if re.search(r"\b(?:sensor|speed display|radar gun)\b", ctx.facts, re.I):
            return f"What speed did the official measurement confirm for {label}?"
        return f"What speed did the {device[0].lower() if device else 'record'} show for {label}?"
    if event.owner and re.search(r"\b(?:contest|tournament|race|competition|championship|meet)\b", ctx.original, re.I):
        if measurement_name(values) == "score":
            return f"What score was officially confirmed for {label}?"
    if measurement_name(values) == "score":
        if re.search(r"\b(?:website|printed results|published results|online results)\b", ctx.facts, re.I):
            if re.search(r"\bleague\b", ctx.facts, re.I):
                return f"What score did the league confirm for {label}?"
            return f"What score was officially confirmed for {label}?"
        if re.search(r"\b(?:notes|drafts?|standings|spectators?)\b", ctx.facts, re.I):
            return f"What score do the official results show for {label}?"
        return f"What score was recorded for {label}?"
    if re.match(r"how far\b", ctx.question, re.I) and re.search(
            r"\b(?:meet|race|tournament|league|championship|competition|challenge|contest|"
            r"different distances|conflicting distances)\b", ctx.original, re.I):
        return f"What distance do the official results show for {label}?"
    if (event.owner and measurement_name(values) == "time"
            and re.search(r"\b(?:i heard|i have|both|two different times)\b", ctx.facts, re.I)):
        return f"What time was confirmed for {label}?"
    if (device and measurement_name(values) == "time"
            and not re.search(r"\b" + re.escape(device[0]) + r"\b", ctx.question, re.I)):
        # An instrument mentioned in one witness's account need not be the
        # official timer. Do not privilege that witness in the question.
        return f"What time was officially recorded for {label}?"
    if device:
        field = "reading"
        if unit in {"°c", "°f", "degrees celsius", "degrees fahrenheit"}:
            field = "peak temperature" if re.search(r"\bpeak\w*\b", ctx.original, re.I) else "temperature"
        return f"What {field} did the {device[0].lower()} record for {label}?"
    return f"What does the record show for {label}?"


def _correction(statement, first, second, *, issued_correction=False):
    """Find the current value in a single, unambiguous replacement."""
    head = statement[:first.start()]
    link = statement[first.end():second.start()].strip(" ,")
    tail = statement[second.end():]
    if _OBSOLETE.search(head) or _OBSOLETE.search(tail) or _ESTIMATE.search(tail):
        return None
    if re.fullmatch(r"(?:was |is )?(?:corrected to|superseded by|replaced (?:by|with)|revised to)", link, re.I):
        return second
    if (re.fullmatch(r"(?:supersedes|replaces|corrects)(?: the (?:old|earlier|estimated) (?:entry|reading) of)?",
                    link, re.I) and not _ESTIMATE.search(head)):
        return first
    if re.search(r"\b(?:corrected|revised|updated|amended) from $", head, re.I) and link.lower() == "to":
        return second
    if issued_correction and not _ESTIMATE.search(statement):
        # A signed decision can explicitly replace a mark in either
        # direction. A pair of readings or a range alone is insufficient.
        if re.fullmatch(r"(?:is |was )?(?:changed|adjusted|amended|updated) to", link, re.I):
            return second
        if re.fullmatch(r"(?:in place of|instead of|replaces|supersedes)"
                        r"(?: the (?:prior|old|original|previous|earlier|published|posted) "
                        r"(?:result|time|mark|score|distance|reading|entry) of)?", link, re.I):
            return first
        change = re.search(r"\b(?:chang(?:es?|ed|ing)|correct(?:s|ed|ing|ion)|amend(?:s|ed|ing|ment)|"
                           r"revis(?:es|ed|ing|ion)|adjust(?:s|ed|ing)|updat(?:es|ed|ing))\b"
                           r"[^.!?;]{0,110}\b(from|to) $", head, re.I)
        if change and not re.search(r"\b(?:range|ranged|ranging|between|interval|margin|spread)\b", head, re.I):
            if change[1].lower() == "from" and link.lower() == "to":
                return second
            if change[1].lower() == "to" and link.lower() == "from":
                return first
    if (re.search(r"\bcorrection\b", link, re.I)
            and re.search(r"\b(?:correct|revised|remeasured) [\w -]{1,40} (?:is|was)$", link, re.I)
            and not (_ESTIMATE.search(link) or _OBSOLETE.search(link))):
        return second
    return None


def _current_statement(statement):
    # A verified replacement in a separate introductory sentence can
    # describe the discarded entry. Never hide status words on the reading.
    intro, sep, body = statement.partition(". ")
    if (sep and re.fullmatch(r"(?:i|we) had the wrong (?:participant|athlete|player|runner|"
                             r"swimmer|archer|jumper|skater|competitor)", intro, re.I)
            and re.match(r"(?i:(?:the )?(?:signed|official|certified) (?:results|scorecard|sheet|card) for )"
                         r"[A-Z][\w’'-]+ [A-Z][\w’'-]+ (?:confirms|lists|shows|gives) \d", body)):
        return body
    # A user can correct which page they consulted. Require a separately
    # attributed observation, never a bare value from that same wrong page.
    if (sep and re.fullmatch(r"(?:i|we) (?:had|was looking at|were looking at) the wrong page", intro, re.I)
            and re.match(r"(?:the )?[\w'-]+ (?:recorded|measured|confirmed|verified)\b", body, re.I)
            and not re.match(r"(?:it|this|that|the page)\b", body, re.I)):
        return body
    if (sep and not evidence._QUANTITY.search(intro)
            and re.search(r"\b(?:verified|confirmed|remeasured)\b", intro, re.I)):
        intro = re.sub(r"\breplaced the (?:uncertain|old|provisional|incorrect|invalid) "
                       r"(?:entry|reading|measurement)\b", "", intro, flags=re.I)
        return intro + sep + body
    return statement


def check(statement, values, question="", *, issued_correction=False):
    """Return one literal measurement or a reason why this entry cannot decide."""
    pattern = evidence.quantities(question)
    unit = evidence.unit_for(values[0], question)
    statement = _current_statement(statement)
    readings = evidence.readings(pattern, statement, question)
    if pattern is not evidence._QUANTITY and any("." in r[1] for r in readings):
        return None, "insufficient"
    if re.search(r"\b(?:uncertain|pending verification)\b", statement, re.I):
        return None, "uncertain"
    if len(readings) < 2 and (_ESTIMATE.search(statement) or "±" in statement):
        return None, "estimated"
    for match in readings:
        # "36 or 39 seconds" contains two candidates even though only one
        # has a unit. Do not mistake the sole explicit unit for a decision.
        if (re.search(r"\d\s*(?:or|and|/)\s*$", statement[:match.start()], re.I)
                or re.match(r"\s*(?:or|and|/)\s*\d", statement[match.end():], re.I)):
            return None, "ambiguous"
        prefix = statement[:match.start()]
        # Two em dashes can delimit the columns in a quoted results row.
        # An isolated dash or a range is still a reason to abstain.
        if re.search(r'["“][^"”\n]{2,65} — [\w, -]{1,45}\b(?:round|heat|attempt|lap|run) \d+ — $', prefix):
            prefix = prefix[:-2]
        if (re.search(r"(?:[+−–—-]|\d\s+to)\s*$", prefix, re.I)
                or re.match(r"\s*(?:/|per\b|[–—-]\s*\d)", statement[match.end():], re.I)):
            return None, "insufficient"
    if len(readings) == 2:
        # A correction must actually link these values. Do not select the
        # last value merely because one line calls itself final.
        current = _correction(statement, *readings, issued_correction=issued_correction)
        if not current or any(m[2].casefold() != unit for m in readings):
            return None, "ambiguous"
        readings = [current]
    elif len(readings) > 2:
        return None, "ambiguous"
    elif _OBSOLETE.search(statement) or (readings and re.search(
            r"\b(?:corrected|revised|amended|updated|supersedes|replaces)\b", statement[readings[0].end():], re.I)):
        return None, "superseded"
    if _DENIED.search(statement):
        return None, "uncertain"
    if len(readings) != 1 or readings[0][2].casefold() != unit:
        return None, "insufficient"
    candidate = readings[0]
    numbers = {evidence.number_key(m[1] if (m := pattern.fullmatch(v)) else v) for v in values}
    if evidence.number_key(candidate[1]) not in numbers and not (issued_correction or _CORRECTION.search(statement)):
        return None, "insufficient"
    return candidate[0], None
