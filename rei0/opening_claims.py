"""Read attributed claims from the user's opening account of a sports dispute.

Both a source and its literal measurement must occur in the account.
The order of alternatives in the question and the contents of subsequent
records cannot establish who said what.
"""
import re

from . import evidence_context, result_sources


_CHANNEL_PREFIX = (
    r"\b(?:(?:venue|arena|field|track|stadium|poolside|pool|lane|club|meet|race|event|"
    r"live|online|public|local|team|timing|split|finish|results?|video|tv|radio|press|"
    r"news|course|broadcast|official|electronic|digital|main|backup|sideline|score|"
    r"north|south|east|west|home|away|school|regional|national|arena-side) ){0,2}")
_CHANNEL = re.compile(
    _CHANNEL_PREFIX +
    r"(?:scoreboard|webcast|broadcast|radio|tv|television|announcer|commentator|"
    r"broadcaster|reporter|spectator|coach|display|screen|board|tracker|clock|ticker|"
    r"sheet|printout|feed|stream|livestream|website|site|page|app|recap|bulletin|"
    r"blog|newspaper|newsletter|channel|scorecard|field report|news report)\b", re.I)
_OPENING = re.compile(
    r"\b(?:(?:opening|initial|original|early|first) (?:two )?"
    r"(?:reports?|claims?|accounts?|sources?|readings?|figures?|numbers?|times?|distances?|scores?)"
    r"|(?:in|from) (?:my|the) (?:first|opening|original) (?:message|question)"
    r"|before (?:any |the )?(?:signed )?corrections?)\b", re.I)
_ATTRIBUTION = re.compile(
    r"\s*(?:(?:initially|originally|first|also) )?"
    r"(?:show(?:s|ed)?|say(?:s)?|said|report(?:ed|s)?|gave|gives?|list(?:ed|s)?|"
    r"put|puts|read[s]?|record(?:ed|s)?|display(?:ed|s)?|post(?:ed|s)?|"
    r"announce(?:d|s)?|claim(?:ed|s)?|print(?:ed|s)?|had|has|clocked|logged|"
    r"stated|credited|wrote|measured|:|[-–—])"
    r"(?: (?:a |the )?(?:time|score|distance|mark|reading))?(?: of| as| at)?\s*", re.I)
_VIA = re.compile(r"\s+(?:on|in|from|via|according to|as (?:reported|shown) by) (?:the )?", re.I)
_UNCERTAIN = re.compile(
    r"\b(?:if|might|maybe|possibly|perhaps|never|not|neither|either|or|guess|uncertain|"
    r"assuming|whether|suppose|unclear|rumou?r|incorrectly attributed|denied|didn['’]t)\b", re.I)
_ORDINAL = re.compile(r"\b(first|second) (?:opening |initial |original )?(?:source|claim|report)\b", re.I)
_OTHER_TOPIC = re.compile(
    r"\b(?:cost|price|start(?:ed)?|begin|end(?:ed)?|arrive|break|fail|repair|pay|"
    r"buy|sell|invented|installed|work|color|size|brand|model|sponsor|schedule)\b", re.I)


def requested(text):
    """Leave questions about the officials' own records on the signed-record path."""
    if _OPENING.search(text):
        return True
    for match in _CHANNEL.finditer(text):
        if match[0].lower() in ("sheet", "scorecard", "board") and (
                result_sources._ROLE.search(text) or re.search(r"\b(?:signed|official)\b", text, re.I)):
            continue
        return True
    return False


def asks_for_reading(text, *, action, listing, reading):
    """An incidental channel mention cannot make a question about the reading."""
    if _OTHER_TOPIC.search(text):
        return False
    return bool(action or listing or reading or re.search(
        r"\b(?:appear(?:ed|s)?|display(?:ed|s)?|announce(?:d|s)?|posted|print(?:ed|s)?|"
        r"showing|on the|according to|what were)\b", text, re.I))


def _bindings(ctx, request):
    facts = ctx.facts
    if request.intent == "alternatives" or _UNCERTAIN.search(facts):
        return []
    readings = [m for m in evidence_context._QUANTITY.finditer(facts) if m[0] in request.values]
    channels = list(_CHANNEL.finditer(facts))
    if [m[0] for m in readings] != request.values or len(channels) != 2:
        return []
    rows = []
    for value in readings:
        # Bind by the words connecting the two spans, never by their order.
        linked = [m for m in channels if (
            m.end() < value.start() and _ATTRIBUTION.fullmatch(facts[m.end():value.start()])
            or value.end() < m.start() and _VIA.fullmatch(facts[value.end():m.start()]))]
        if len(linked) != 1:
            return []
        rows.append(dict(source=linked[0][0].lower(), value=value[0], support=ctx.original,
                         support_turn=1, status="unverified"))
    return rows if rows[0]["source"] != rows[1]["source"] else []


def _select(question, rows):
    if not rows:
        return []
    remainder = _CHANNEL.sub("channel", question)
    if (result_sources._ROLE.search(remainder) or re.search(
            r"\b(?:and|or) (?!(?:the )?channel\b|what\b|which\b)\w+|"
            r"\b(?:signed|official) (?:record|correction)s?\b", _OPENING.sub("", remainder), re.I)):
        return []
    names = {row["source"] for row in rows}
    selected = set()
    for match in _CHANNEL.finditer(question):
        label = match[0].lower()
        matches = {name for name in names if name == label or name.endswith(" " + label)}
        if len(matches) != 1:
            return []
        selected.update(matches)
    if selected:
        return [row for row in rows if row["source"] in selected]
    if order := _ORDINAL.search(question):
        return [rows[int(order[1].lower() == "second")]]
    return rows if _OPENING.search(question) else []


def answer(ctx, request, question, revision, *, resolved=False, mismatch=False):
    """Cite turn one separately from all support for the current answer."""
    rows = [] if mismatch else _select(question, _bindings(ctx, request))
    revision = dict(revision, request="opening", reported_claims=rows,
                    result_status="resolved" if resolved else "unresolved")
    if not rows:
        prompt = "Which source and reading went together in the opening account?"
        _, detail = request.ask(ctx, "source", revision=revision)
        return "I can’t match that request to the opening reports. " + prompt, dict(detail, question=prompt)
    sentences = [f"The {row['source']} reported {row['value']}." for row in rows]
    sentences.append("This opening report is unverified." if len(rows) == 1
                     else "These opening reports are unverified.")
    if not resolved:
        sentences.append(f"The current {request.field} is unresolved.")
    detail = ctx.detail("conflict", "reported", method="program_result", revision=revision,
                        program_result=request.fields(), original_question=ctx.question,
                        alternatives=request.values, support=None, support_turn=None)
    return " ".join(sentences), detail
