"""Answer questions about what a validated result record said.

The record's content and its standing are separate. A report request reads
the replayed user records without proposing a result or adding evidence.
"""
import re

from . import evidence_context, opening_claims, result_sources, source_agreement, source_versions


_ASK = re.compile(r"(?:(?:and|so|then)[, ]+)?(?:what|which|who|how (?:far|fast|high|long|many points)|"
                  r"(?:can|could|would) you (?:tell me|list|show|give|compare|repeat))\b[^!?]{1,180}\?", re.I)
_LIST = re.compile(r"(?:please )?(?:list|show|give|tell|compare|repeat|name|quote)\b[^.!?]{1,160}[.!]?", re.I)
_SOURCE = re.compile(r"\b(?:records?|sources?|officials?|corrections?|issuers?|rulings?|decisions?|"
                     r"entries|entry|reports?|documents?|accounts?|sheets?|each|both|who)\b", re.I)
_ACTION = re.compile(
    r"\b(?:report(?:s|ed)?|record(?:s|ed)?|listed|lists?|gave|give[ns]?|awarded|award[sd]?|"
    r"show(?:s|ed|n)?|says?|said|state[sd]?|wrote|write|written|reads?|put|"
    r"enter(?:ed|s)?|note[sd]?|logged|register(?:ed|s)?|claim(?:ed|s)?|submit(?:ted|s)?|"
    r"measur(?:e[sd]?|ing)|timed|clock(?:ed|s)?|contain(?:ed|s)?|specified|specify)\b", re.I)
_FIELD = re.compile(r"\b(?:scores?|times?|points?|splits?|marks?|distances?|readings?|figures?|"
                    r"numbers?|results?|values?|measurements?)\b", re.I)
_DECIDE = re.compile(
    r"\b(?:support\w*|actually (?:happened|won|earned|ran|jumped|threw|score[ds]?|earn|run|jump|throw)|true|correct|"
    r"right|real|valid|settled|stands?|standing|in force|verified|confirmed|accept|"
    r"decide|trust|rely|believe|use|should|would we|can (?:we|i)|accurate|counts?|"
    r"establish(?:es|ed)?|prov(?:es?|en)|conclusive|settles?|in effect|definitive|"
    r"withdraw (?:it|the)|has been withdrawn|still (?:counts?|applies)|"
    r"won|winner|rank|average|sum|difference|higher|lower|faster|slower|weather|tomorrow)\b", re.I)
_RESULT = re.compile(r"\b(?:actual|final|official|current|accepted) (?:lap )?"
                     r"(?:score|time|mark|split|distance|result|reading|value)\b", re.I)
_RETROSPECTIVE = re.compile(
    r"\b(?:did|reported|recorded|listed|stated|awarded|written|submitted|according to each)\b", re.I)
_MULTIPLE = re.compile(r"\b(?:each|both|two|all|respectively|who (?:said|reported) what)\b", re.I)
_PLURAL = re.compile(r"\b(?:reported|recorded|listed|stated|submitted) "
                     r"(?:scores|times|points|distances|marks|readings|values|figures|results)\b", re.I)
_FIELDS = {
    "score": re.compile(r"\b(?:scores?|points?)\b", re.I),
    "distance": re.compile(r"\b(?:distances?|how far|how high)\b", re.I),
    "time": re.compile(r"\b(?:times?|splits?|how fast|how long)\b", re.I),
}
_ORIGINAL = re.compile(r"\b(?:originally|at first|initially|original|initial|before (?:it|the) (?:change|revision))\b", re.I)
_LAST = re.compile(r"\b(?:last|latest|revised|most recent|newest)\b", re.I)
_ORDER = re.compile(r"\b(first|second|third) (?:signed |official )*source\b", re.I)
_VERSION = re.compile(
    r"\b(" + source_versions._WORD + r") "
    r"(?:(?:signed|official|final|published) ){0,3}(?:record|correction|ruling|decision|entry)\b", re.I)
_PAST = re.compile(r"\b(withdrawn|revoked|rescinded|retracted|superseded|replaced) "
                   r"(?:signed |official )*(?:record|correction|ruling|decision|entry)\b", re.I)


def query(line):
    """Recognize a report question, including one following a record update."""
    text = re.split(r"(?<=[.!])\s+", line)[-1]
    if evidence_context._QUANTITY.search(text):
        return ""
    if source_agreement.intent(text):
        return text
    listing = _LIST.fullmatch(text)
    if not (_ASK.fullmatch(text) or listing):
        return ""
    if _DECIDE.search(text):
        return ""
    # "Which correction shows the actual score?" asks for a ruling.
    # "What final score did each correction list?" asks for two readings.
    if _RESULT.search(text) and not (listing or _RETROSPECTIVE.search(text)):
        return ""
    opening = opening_claims.requested(text)
    named = result_sources._ROLE.search(text)
    if not (opening or named or _SOURCE.search(text) or _PLURAL.search(text)):
        return ""
    # 'Which record is current?' contains the noun 'record'. A user
    # asking for the reported values must supply an attribution cue.
    action = _ACTION.search(re.sub(r"\b(?:each|the|both|two|signed|official|which) (?:record|report)s?\b",
                                   "document", text, flags=re.I))
    if re.fullmatch(r"what did (?:each|both) (?:report|record)\?", text, re.I):
        return text
    reading = _FIELD.search(text)
    if opening:
        return text if opening_claims.asks_for_reading(
            text, action=_ACTION.search(text), listing=listing, reading=reading) else ""
    if not (action or (reading and (listing or _MULTIPLE.search(text) or _PAST.search(text)
                                    or re.search(r"\b(?:on|in|from|according to|per)\b", text, re.I)))):
        return ""
    if not (named or _MULTIPLE.search(text) or _PAST.search(text) or _ORDER.search(text) or _VERSION.search(text)
            or _PLURAL.search(text)
            or re.search(r"\b(?:records|corrections|sources|officials|issuer|latest|revised)\b", text, re.I)):
        return ""
    return text


def _select(question, history, sources):
    """Select only the requested issuers. Never borrow a surviving source."""
    rows = [dict(h, source=sources[h["support_turn"]]) for h in history]
    names = {r["source"] for r in rows if r["source"]}
    requested = set()
    for role in result_sources._ROLE.finditer(question):
        label = role[0].lower()
        matches = {label} & names or {s for s in names if s.endswith(" " + label)}
        if len(matches) != 1:
            return []
        requested.update(matches)
    if requested:
        rows = [r for r in rows if r["source"] in requested]
    if past := _PAST.search(question):
        status = "superseded" if past[1].lower() in ("superseded", "replaced") else "withdrawn"
        rows = [r for r in rows if r["status"] == status]
    if version := _VERSION.search(question) or _ORDER.search(question):
        # Position is relative to the requested issuer's full history.
        # A withdrawal changes standing, never which document was issued.
        word = version[1].lower()
        if word not in ("earlier", "later") or len(rows) != 1:
            selected = source_versions.select(rows, word)
            rows = [selected] if selected else []
    elif _LAST.search(question) and not _MULTIPLE.search(question):
        rows = rows[-1:]
    elif _ORIGINAL.search(question) or (requested and not _MULTIPLE.search(question)):
        # An issuer can revise its own reading. Preserve the original turn
        # in the audit even when the question asks for the latest version.
        chosen = {}
        original = _ORIGINAL.search(question)
        for row in rows:
            if original:
                chosen.setdefault(row["source"], row)
            else:
                chosen[row["source"]] = row
        rows = sorted(chosen.values(), key=lambda r: r["support_turn"])
    if re.search(r"\b(?:both|two)\b", question, re.I) and len(rows) != 2:
        return []
    return rows


_SUFFIX = {
    "withdrawn": " in a correction that was later withdrawn",
    "superseded": " in a correction that was later superseded",
    "unconfirmed": " without independent confirmation",
    "uncertain": " in a record whose current standing is unclear",
}


def answer(ctx, request, records, revision, question, *, inference=False):
    """Return attributed statements without filling the current-answer fields."""
    mismatch = any(field != request.field and pattern.search(question) for field, pattern in _FIELDS.items())
    if kind := ("independence" if inference else source_agreement.intent(question)):
        rows = []
        if records and not mismatch:
            selector = source_agreement.record_selector(question)
            if kind == "reverse":
                selector = re.sub(r"\b(?:both|two)\b", "", selector, flags=re.I)
            rows = _select(selector, revision.get("history", []), records.sources)
        return source_agreement.answer(ctx, request, question, revision, kind, rows,
                                       resolved=bool(records and records.current),
                                       notes=records.methods if records else (), inference=inference)
    if opening_claims.requested(question):
        return opening_claims.answer(ctx, request, question, revision,
                                     resolved=bool(records and records.current), mismatch=mismatch)
    rows = [] if mismatch else _select(question, revision["history"], records.sources)
    revision = dict(revision, reported_records=rows, request="reported",
                    result_status="resolved" if records.current else "unresolved")
    if not rows or any(not r["source"] for r in rows):
        revision["reported_records"] = []
        prompt = "Which of the supplied corrections do you mean?"
        _, detail = request.ask(ctx, "source", revision=revision)
        return "I can’t match that request to a named correction. " + prompt, dict(detail, question=prompt)
    sentences = [f"The {r['source']} reported {r['value']}{_SUFFIX.get(r['status'], '')}." for r in rows]
    if not records.current:
        sentences.append(f"The current {request.field} is unresolved.")
    elif any(r["status"] == "current" for r in rows) and any(r["status"] != "current" for r in rows):
        standing = [r["source"] for r in rows if r["status"] == "current"]
        if len(standing) == 1:
            sentences.append(f"The record from the {standing[0]} still stands.")
    detail = ctx.detail("conflict", "reported", method="program_result", revision=revision,
                        program_result=request.fields(), original_question=ctx.question,
                        alternatives=request.values, support=None, support_turn=None)
    return " ".join(sentences), detail
