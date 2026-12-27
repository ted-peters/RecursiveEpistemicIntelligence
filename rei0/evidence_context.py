"""Local checks on the subjects and units of competing reports."""
import re

from . import reconsider


# Preserve both the numeric value and its unit. Do not combine different
# scales or turn a requested calculation into a choice between operands.
_NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_UNITS = (
    r"seconds?|secs?|(?<=\s)s|minutes?|mins?|hours?|hrs?|days?|weeks?|"
    r"cubic met(?:er|re)s?|m[³3]|kwh|kilo(?:watt[- ]hours?|met(?:er|re)s?(?: per hour)?)|"
    r"°\s?[cf]|degrees? (?:celsius|fahrenheit)|psi|kpa|bar|mph|miles? per hour|km/h|mg|"
    r"[kmg]?hz|[kmgt]i?b|(?:kilo|mega|giga|tera)bytes?|mbps|gbps|mah|wh|watts?|kg|kilograms?|grams?|g|lbs?|pounds?|"
    r"km|cm|mm|m|pixels?|dpi|(?:centi|milli)?met(?:er|re)s?|miles?|yards?|yds?|feet|ft|inches|"
    r"ml|l|(?:milli)?lit(?:er|re)s?|gallons?|oz|ounces?|points?|strokes?|words per minute|wpm|%")


def _pattern(units):
    return re.compile(rf"(?<![\w.:/+-])(?<!\d,)({_NUMBER})\s*({units})(?![\w/])", re.I)


_QUANTITY = _pattern(_UNITS)
_COUNT = re.compile(r"^how many ([a-z]{2,24}s) (?:did|does|were|was|has|had|are)\b", re.I)


def quantities(question=""):
    """A count's noun is local to the question. Keep standard units in
    the pattern so that a competing measurement cannot disappear.
    """
    match = _COUNT.match(question)
    if not match or re.fullmatch(_UNITS, match[1], re.I):
        return _QUANTITY
    return _pattern(_UNITS + r"|(?<=\s)" + re.escape(match[1]))


_MATH = re.compile(
    r"\b(?:sum|combined|in all|together|difference|plus|minus|more|less|longer|shorter|"
    r"each|average|subtract|add|convert|remaining|left over|elapsed|apart|altogether)\b", re.I)


def readings(pattern, text, question):
    """A race distance can identify the event in a question about time."""
    matches = list(pattern.finditer(text))
    if not re.fullmatch(r"(?:what (?:is|was) (?:his|her|their) (?:time|split)|what time did (?:he|she|they) (?:run|get|record|post)|"
                        r"how (?:long did (?:he|she|they) take|"
                        r"fast (?:was|were) (?:he|she|they)))\?", question, re.I):
        return matches
    return [m for m in matches if not (
        re.fullmatch(r"m|met(?:er|re)s?|yards?", m[2], re.I)
        and (re.search(r"\b(?:lap|heat|run|race) #?\d+ of (?:the )?$", text[:m.start()], re.I)
             or re.match(r" (?:freestyle|backstroke|breaststroke|butterfly|hurdles|dash|relay|race|split|"
                         r"trials|sprint|individual medley)\b", text[m.end():], re.I)
             or re.match(r"\s*[,|—-]\s*(?:heat|lap|race|run|sprint|trial) #?\d+\b", text[m.end():], re.I)))]


def measurements(ctx):
    if getattr(ctx, "options", None):
        return list(ctx.options[1])
    # A reported average for one person's performance is itself a measured
    # attribute. "What is the average of these readings?" is arithmetic.
    request = re.sub(r"(?<=['’]s )average (?=(?:power|speed|pace|heart rate|temperature) "
                     r"(?:on|during|in|for) (?:his|her|their|the) )", "", ctx.question, flags=re.I)
    if _MATH.search(request) or re.search(r"\b(?:total|how many more|fewer)\b", request, re.I):
        return None
    pattern = quantities(ctx.question)
    matches = readings(pattern, ctx.facts, ctx.question)
    if pattern is not _QUANTITY:
        noun = _COUNT.match(ctx.question)[1].casefold()
        if len(matches) != 2 or any(m[2].casefold() != noun or "." in m[1] for m in matches):
            return None
    # Only inherit a unit for a second attributed value, never from a
    # timestamp, identifier or count. Resolution still requires a stated unit.
    if len(matches) == 1:
        first = matches[0]
        tail = ctx.facts[first.end():]
        other = re.fullmatch(
            r"(?: (?:at|on) [\w :'-]{1,40}?)?[,.; ]+(?:(?:but|and|while|whereas) )?[\w ’'-]{1,40} "
            r"(?:says?|said|reports?|thinks?|claims?) (?:it |mine |ours |the reading )?"
            rf"(?:took |lasted |was |is |read |showed |weighed )?({_NUMBER})[.!]?",
            tail, re.I)
        if other and number_key(first[1]) != number_key(other[1]):
            return [first[0], other[1]]
    if len(matches) != 2:
        return None
    a, b = matches
    if a[2].casefold() != b[2].casefold() or number_key(a[1]) == number_key(b[1]):
        return None
    return [a[0], b[0]]


def number_key(number):
    # Avoid floats and preserve any precision in the user's original text.
    whole, _, fraction = number.replace(",", "").partition(".")
    return (whole.lstrip("0") or "0", fraction.rstrip("0"))


def unit_for(value, question=""):
    found = quantities(question).fullmatch(value)
    return found[2].casefold() if found else None


# A number inside a group or device label is part of the subject. Distinguish
# it from the competing answers, which may themselves be times or IDs.
_LABEL = re.compile(
    r"\b(?:(?P<head>group|team|class|room|session|section|route|flight|order|train|bus|"
    r"coach|platform|unit|slot|shift|booking|model|lot|batch|grade|lane|table|court|"
    r"track|gate|division|heat|zone|device|ticket|pass|reservation|line|building|field)"
    r"\s+#?(?P<code>[a-z]{1,4}[- ]?\d{1,6}[a-z]?|\d{1,6}[a-z]?|[a-z])|"
    r"(?P<prefix>under|over|[a-z]{1,5})-?(?P<number>\d{1,6}[a-z]?))\b(?!:\d)", re.I)
_OWNER = re.compile(
    r"\b((?:(?:my|our) )?[\w-]+['’]s|my|our) (?:own )?"
    r"((?:(?:private|personal|new|old|water|work|home|bike|cycling|fitness) )?[a-z][\w-]*)\b", re.I)


# Compare ordinal labels only next to the units they identify.
_ORDINALS = "first second third fourth fifth sixth seventh eighth ninth tenth".split()
_ROMAN = "i ii iii iv v vi vii viii ix x".split()
_KIND = r"act|chapter|part|round|session|phase|stage|leg|period|episode|heat|half|segment|set|day|match|game"
_IN_ORDER = re.compile(
    rf"\b(?:(?P<word>{'|'.join(_ORDINALS)}|[1-9]\d?(?:st|nd|rd|th)) (?P<kind>{_KIND})|"
    rf"(?P<name>{_KIND}) (?P<index>{'|'.join(_ROMAN)}|[1-9]\d?))\b(?!:\d)", re.I)


def _ordinals(text):
    for m in _IN_ORDER.finditer(text):
        label = (m["word"] or m["index"]).casefold()
        if label in _ORDINALS:
            number = _ORDINALS.index(label) + 1
        elif label in _ROMAN:
            number = _ROMAN.index(label) + 1
        else:
            number = int(re.match(r"\d+", label)[0])
        yield (m["kind"] or m["name"]).casefold(), number, m[0]


_WHEN = re.compile(
    r"(?:morning|evening|afternoon|night|today|yesterday|tomorrow|tonight|week|month|year|"
    r"monday|tuesday|wednesday|thursday|friday|saturday|sunday)'s", re.I)


def _anchors(text, values):
    by_kind = {}
    for pattern in (_LABEL, _OWNER):
        for m in pattern.finditer(text):
            if any(reconsider._contains(v, m[0]) or reconsider._contains(m[0], v) for v in values):
                continue
            if pattern is _LABEL:
                # "flight went 12 meters" has a measured distance, not a
                # flight code. Keep genuine codes like AA123 and flight 12.
                number = re.search(r"\b\d+$", m[0])
                if number and _QUANTITY.match(text, m.start() + number.start()):
                    continue
                if m["code"] in ("a", "i") or _IN_ORDER.fullmatch(m[0]):
                    continue
                kind, identity = m["head"] or m["prefix"], m["code"] or m["number"]
            else:
                kind, identity = m[2].split()[-1], m[1].replace("’", "'")
                # Two people may hold different copies of evidence about one subject.
                if (_WHEN.fullmatch(identity) or kind.casefold() in _ORDINALS
                        or kind.casefold() in {"email", "record", "report", "calendar", "note", "schedule",
                                       "letter", "message", "copy", "listing", "text", "confirmation"}
                        or identity.casefold() in {"it's", "that's", "what's", "here's", "there's"}):
                    continue
            by_kind.setdefault((pattern, kind.casefold()), {})[identity.casefold()] = m[0]
    for kind, order, label in _ordinals(text):
        if not any(reconsider._contains(v, label) or reconsider._contains(label, v) for v in values):
            by_kind.setdefault((_IN_ORDER, kind), {})[order] = label
    return by_kind


def mismatch(ctx, values, statement):
    """Require one identifiable subject on each side of the same label type."""
    original = _anchors(ctx.original, values)
    other = _anchors(statement, values)
    for key, before in original.items():
        after = other.get(key, {})
        if len(before) == len(after) == 1 and before.keys() != after.keys():
            return next(iter(before.values())), next(iter(after.values()))
    return None


def time_conversion(text):
    """A complete request for a smaller time unit has no missing premises."""
    if not text.casefold().startswith(("how many seconds ", "how many minutes ")):
        return None
    m = re.fullmatch(r"how many (seconds|minutes) (?:are (?:there )?)?in (\d{1,6}) (hours?|minutes?)\??",
                     reconsider._numeric_text(text).casefold())
    if not m or m[3].startswith(m[1][:-1]):
        return None
    factor = 3600 if m[1] == "seconds" and m[3].startswith("hour") else 60
    return dict(value=int(m[2]) * factor, unit=m[1], amount=int(m[2]), factor=factor)
