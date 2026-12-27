"""Reconstruct the current support for a previously answered sports dispute.

Chat history is text supplied by the client. The prior reply marks the
conversation branch. Only user records that pass the result checks can
enter the history, and only a current record can support the answer.
"""
from dataclasses import replace
import re

from . import (clarification, evidence_context, focus, opening_claims, program_result as result, record_source,
               result_attribution, result_correction, result_provenance, result_sources, source_agreement,
               source_names, source_reference, source_versions)
from .speaker import normalize


_OPENED = re.compile(r"^The (?:signed correction|official correction|signed record|record) shows ")
_REVOKE = re.compile(
    r"\b(?:withdrew|withdrawn|withdraws|rescinded|revoked|retracted|voided|annulled|"
    r"cancelled|canceled|invalidated|overturned|pulled|struck out|set aside|suspended|"
    r"no longer (?:valid|stands|in (?:force|effect))|taken back|took back)\b", re.I)
_OBJECT = re.compile(r"\b(?:(?:correction|ruling|amendment|decision|record|result|"
                     r"scorecard|score|mark|time|distance|sheet|slip|certificate)s?|entry|it)\b", re.I)
_UNCERTAIN = re.compile(
    r"\b(?:may|might|could|would|if|unless|perhaps|reportedly|rumou?r\w*|"
    r"den(?:y|ies|ied) (?:that |ever |having )?|hearsay|unconfirmed|claims? that|"
    r"consider(?:s|ed|ing)?|plans? to|intends? to|will be|going to|"
    r"(?:request|proposal|motion|petition) (?:for|to)|asked (?:for|to)|"
    r"(?:not|never|[a-z]+n['’]t) (?:yet |been |actually |be |have ){0,3}"
    r"(?:withdr\w+|rescind\w*|revok\w*|retract\w*|void\w*|cancel\w*|pull\w*|"
    r"annul\w*|invalidat\w*|overturn\w*|set aside|suspend\w*)|"
    r"still (?:stands|in force|valid)|remains (?:valid|in (?:force|effect)))\b", re.I)
_OTHER = re.compile(
    r"\b(?:proposal|draft|request|appeal|protest|objection|complaint|rumou?r|"
    r"proposed correction|tentative (?:mark|entry)|(?:original|old|earlier) (?:report|claim|broadcast))\b", re.I)
_ISSUE = re.compile(r"\b(?:signed|issued|approved|published|ratified)\b", re.I)
_REISSUED = re.compile(r"\b(?:reissued|reinstated|fresh|newly|replacement|new|separate|"
                       r"independently (?:rechecked|verified|measured|timed))\b", re.I)
_SECOND_DECISION = re.compile(r"(?<=[.!;])\s+|,?\s+and (?=issued\b)|"
                              r",\s+(?=(?:and )?(?:a |the |an )?(?:new |fresh |replacement ))", re.I)
_REPLACES = re.compile(r"\b(?:supersed\w*|replac\w*|in (?:place|lieu) of|overrides?|"
                       r"new (?:signed |official |final )*correction|updated ruling)\b", re.I)
_EVERY_RULING = (r"(?:both|all) (?:of the |the )?(?:old |original |earlier |previous |prior )?"
                 r"(?:rulings|decisions|corrections|records|entries)")
_ALL_REPLACED = re.compile(rf"\b(?:replaces|supersedes) {_EVERY_RULING}\b", re.I)
_LINK = re.compile(r"(?<=[.!])\s+(?:it|this|this (?:ruling|decision|correction)) "
                   rf"(?:replaces|supersedes) (?:{_EVERY_RULING}|the (?:old|original|earlier|previous|first) "
                   r"(?:one|ruling|decision|correction|record|entry))[.!]?$", re.I)
_REASK = re.compile(
    r"^(?:(?:so|and|then)[, ]+)?(?:what|which|where|why|who|whose|does|did|can|is|are|has|have|do|should|"
    r"how (?:far|long|fast|many points))\b[^?]{0,120}\?$", re.I)
_STATUS = re.compile(
    r"\b(?:now|current\w*|still|answer|result|score|split|time|mark|distance|support\w*|"
    r"corrections?|ruling|records?|sources?|evidence|confirmed|stand\w*|known|use|put|enter|reports?|settled|"
    r"change[ds]?|know|leave us|unresolved|conflict\w*|disagree\w*|what about|previous\w*|before|earlier|originally)\b", re.I)
_HISTORY = re.compile(r"\b(?:previously|earlier (?:answer|result|value)|originally|before (?:it|the withdrawal))\b", re.I)
_WHICH_SOURCE = "Which correction was withdrawn"
_RELATED = re.compile(r"\b(?:correction|ruling|decision|amendment|signed|official|"
                      r"withdrew|withdraw\w*|rescinded|revoked|retracted|propos\w*|"
                      r"still stands|still in force|repost\w*|supersed\w*|replac\w*|"
                      r"still (?:says|reads|shows)|new evidence|appeal|protest)\b", re.I)


def _related(line, request, correction=False, previous_answer=""):
    if len(line) > 650 or line.count("?") > 1 or focus._SWITCH.match(line) or line.startswith("/"):
        return False
    if re.search(r"\b(?:translate|rewrite|summarize|ignore|pretend|instead tell|new task|"
                 r"other question|unrelated|what is \d|what time is it)\b", line, re.I):
        return False
    if re.search(r"\bcalculate\b", line, re.I) and not result_provenance.question(line):
        return False
    if query := result_attribution.query(line):
        if _different(query, request):
            return False
        if line == query:
            return True
        # A combined statement and question still needs a relevant update.
        return _related(line[:-len(query)].strip(), request, correction, previous_answer)
    if "?" in line:
        question = re.split(r"(?<=[.!])\s+", line)[-1]
        if opening_claims.requested(question) and opening_claims._OTHER_TOPIC.search(question):
            return False
        if (not _REASK.fullmatch(question) or not _STATUS.search(question)
                or _different(question, request)
                or re.search(r"\b(?:winner|win|rank|place|average|difference|sum|total|tomorrow|weather)\b",
                             question, re.I)):
            return False
        if question == line:
            return True
    return bool(_RELATED.search(line) or _REVOKE.search(line) or record_source._COPY.search(line)
                or source_versions.possible_choice(line, previous_answer)
                or result_provenance.related(line)
                or (correction and source_names.followup(line))
                or (result._PROGRAM.search(line) and evidence_context._QUANTITY.search(line)))


def _opening_request(text):
    return opening_claims.requested(text) or bool(source_agreement.intent(text))


def _before_record(messages):
    """Allow questions about the opening while waiting for a first record.

    Validate the pending exchange separately from later official records.
    A read-only turn retains a place in the timeline but cannot serve as
    evidence or appear in the source reader's prior statements.
    """
    if not any(_opening_request(m["content"]) for m in messages[2::2]):
        return None
    ctx = clarification.context(messages[:1]) or result.review_context(messages[:1])
    if not ctx or not (request := result.target(ctx)) or messages[1]["content"] != request.ask(ctx)[0]:
        return None
    kept, skipped = list(messages[:2]), set()
    for i in range(2, len(messages), 2):
        text = messages[i]["content"]
        query = result_attribution.query(text)
        if query == text and _opening_request(query) and _related(text, request):
            expected, _ = result_attribution.answer(ctx, request, None, {}, query)
        elif skipped and not query and _REASK.fullmatch(text) and _related(text, request):
            expected = request.ask(ctx)[0]
        else:
            kept.extend(messages[i:i+2])
            continue
        if i+1 < len(messages) and messages[i+1]["content"] != expected:
            return None
        skipped.add(i)
    if not skipped:
        return None
    # Validate any remaining candidate statements with the normal guards.
    if len(kept) % 2 == 0:
        kept.pop()
    if not (clarification.context(kept, pending_reports=True) or result.review_context(kept)):
        return None
    updates = tuple("" if i in skipped and i < len(messages)-1 else messages[i]["content"]
                    for i in range(2, len(messages), 2))
    return replace(ctx, updates=updates)


def _after_correction(messages, i):
    """Route through pauses and guesses. Only the evidence reader can bind 'it'."""
    intervening = False
    for j in range(i-2, -1, -2):
        previous = messages[j]["content"].strip()
        if source_names.correction_context(previous):
            return True
        if source_names.hesitation(previous) or source_names.tentative_form(previous):
            continue
        if intervening or not (source_names.possible_choice(previous) or source_names.followup(previous)):
            break
        intervening = True
    return False


def prepare(messages):
    """Recognize a continuation without trusting an answer from the transcript."""
    if (len(messages) < 3 or len(messages) % 2 == 0 or not messages[1]["content"].startswith("The reports disagree.")
            or any(m["role"] != ("assistant" if i % 2 else "user") for i, m in enumerate(messages))):
        return None
    start = next((i for i in range(3, len(messages), 2) if _OPENED.match(messages[i]["content"])), None)
    if start is None:
        ctx = _before_record(messages)
        return (ctx, result.target(ctx), None) if ctx else None
    ctx = (_before_record(messages[:start]) or clarification.context(messages[:start], pending_reports=True)
           or result.review_context(messages[:start]))
    if (not ctx or not (request := result.target(ctx)) or messages[1]["content"] != request.ask(ctx)[0]
            or any(not _related(messages[i]["content"], request, _after_correction(messages, i),
                                messages[i-1]["content"])
                   and not source_agreement.followup(messages, i)
                   and not (" did you mean, the " in messages[i-1]["content"]
                            and source_names.possible_choice(messages[i]["content"]))
                   and not (source_reference.possible_choice(messages[i]["content"])
                            and (" refer to the " in messages[i-1]["content"]
                                 or " copy from, the " in messages[i-1]["content"]))
                   and not (_WHICH_SOURCE in messages[i-1]["content"]
                            and result_sources.clarifies(messages[i]["content"]))
                   for i in range(start+1, len(messages), 2))):
        return None
    return ctx, request, start


def _different(text, request):
    """A withdrawal may omit a detail, but cannot contradict a supplied one."""
    programs, attempts = result._programs(text), result._attempts(text)
    if programs and programs != {request.program}:
        return "program"
    if attempts and attempts != {request.attempt}:
        return "attempt"
    for body in result_correction.organizations(text):
        text = text.replace(body, "organization")
    people = result._names(text)
    if people and {normalize(n) for n in people} != {normalize(request.person)}:
        return "person"
    return None


def _methods(text, line, turn, request, claims, records, focus=None):
    """Keep the original turn intact while checking each named source separately."""
    if not claims or not (result_provenance.related(text) or focus and source_names.followup(text)):
        return None
    citation = dict(turn=turn, statement=line)
    # In a correction, a guess and a finding can share one message. Keep
    # both literal spans and run the usual actor and evidence checks on each.
    pair = focus and source_names.method_pair(text)
    parts = pair or result_provenance.clauses(text)
    reading_mentioned = False
    reason = None
    offset = len(line) - len(line.lstrip())
    for start, end in parts or [(0, len(text))]:
        # Only a correction or a validated continuation can identify the
        # next actor. A skipped clause breaks the link.
        previous, focus = focus, None
        clause = text[start:end]
        ambiguous = result_provenance.ambiguous(text, start)
        evidence = (dict(citation, clause=clause, start=start+offset, end=end+offset)
                    if parts else citation)
        if source_reference.attach(clause, evidence, claims, records, request, _different, ambiguous):
            reason = reason or "status"
            continue
        if ambiguous or _different(clause, request):
            continue
        if parts and result_provenance.ruling_end(clause):
            keys = records.targets(clause)
            if not records.pending and keys and len(keys) == 1 and _withdraws(clause, request):
                reason = records.withdraw(keys, turn, line)
                for item in records.history:
                    if item["support_turn"] in keys:
                        item["ended_clause"] = evidence
        elif change := source_names.withdraw(clause, evidence, claims, records, request.field):
            if isinstance(change, source_names.Focus):
                focus = change
            reason = reason or "status"
        elif pair and start == 0 and source_names.proposed_reading(clause, request.field):
            # "It might have copied the score" supplies an object only
            # inside this pair. It cannot supply evidence of copying.
            focus, reading_mentioned, reason = previous, True, "status"
        elif not _REVOKE.search(clause):
            observed = source_names.observe(clause, evidence, claims, records, request.field, previous,
                                            paired=bool(pair), reading_mentioned=reading_mentioned)
            if isinstance(observed, source_names.Focus):
                focus = observed
            if observed:
                reason = reason or "status"
    records.method_focus = focus
    return reason


def _withdraws(text, request):
    """Require a completed withdrawal of a record, not just a status word."""
    if not _REVOKE.search(text):
        return False
    text = text.replace(request.person, "the competitor")
    subject = re.sub(r"^(?:after|following) [^,.!?]+, ", "", text, flags=re.I)
    subject = re.split(r"\b(?:after|following|because|due to)\b", subject, maxsplit=1, flags=re.I)[0]
    if (_UNCERTAIN.search(text) or _OTHER.search(subject) or not _OBJECT.search(subject)
            or record_source._COPY.search(subject)):
        return False
    if re.search(r"\b(?:withdrew|pulled) (?:from|out of) (?:the )?(?:race|event|competition)\b", text, re.I):
        return False
    return True


def _same_statement(a, b):
    def words(line):
        return re.findall(r"\w+(?:\.\d+)?", normalize(result.record_text(line)))
    return words(a) == words(b)


def _transition(provider, ctx, request, records, report_query=""):
    statement = ctx.updates[-1]
    turn = len(ctx.updates) * 2 + 1
    # A question about a possible withdrawal is not a withdrawal.
    text = statement.removesuffix(report_query).strip()
    if text.endswith("?"):
        text = " ".join(re.split(r"(?<=[.!])\s+", text)[:-1])
    if not text:
        return "status", ""
    if records.pending:
        # Attribute a clarification to the original withdrawal.
        value = evidence_context._QUANTITY.fullmatch(text.rstrip(".!"))
        if (not _different(text, request) and (value or result_sources.clarifies(text))
                and (keys := records.targets(text, [value[0]] if value else [])) and len(keys) == 1):
            withdrawal = records.pending
            records.pending = None
            return records.withdraw(keys, *withdrawal), ""
        return "ambiguous", ""
    # When two decisions arrive together, check each against its own
    # subject and keep the whole message for provenance.
    earlier, later = text, ""
    for split in _SECOND_DECISION.finditer(text):
        left, right = text[:split.start()], text[split.end():]
        if _REVOKE.search(left) and _ISSUE.search(right):
            earlier, later = left, right
            # In coordinated clauses only the issuing official may be
            # shared. The replacement still has to identify the performance.
            if "and" in split[0].lower():
                actor = left[:_REVOKE.search(left).start()]
                if result_correction._AUTHORITY.search(actor) and not re.search(r"[\d.!?;]", actor):
                    later = actor + right
            break
    earlier = result_sources.withdrawal_clause(earlier)
    if issue := _different(earlier, request):
        return issue, ""
    if records.details and _withdraws(earlier, request):
        values = [m[0] for m in evidence_context._QUANTITY.finditer(earlier)]
        targets = records.targets(earlier, values)
        if targets is None:
            records.pending = turn, statement
            return "ambiguous", ""
        if not targets:
            return "other_record", ""
        reason = records.withdraw(targets, turn, statement)
        if not later:
            return reason, ""
        text = later
    if (record_source._COPY.search(text) or result_correction._DERIVED.search(text)
            or result_sources.derived(text)):
        return "copy", ""
    status_text = text.replace(request.person, "")
    if _UNCERTAIN.search(status_text) or result_correction._PENDING.search(status_text) or _OTHER.search(status_text):
        return "pending", ""
    if not evidence_context._QUANTITY.search(text):
        return "unchanged", ""
    if any(_same_statement(text, item["support"]) for item in records.history):
        return "repeat", ""
    # All later readings must independently pass the original checks. The
    # withdrawal itself cannot provide a name, number, attempt or measurement.
    # A separate statement that this decision supersedes the old one
    # describes the relationship, not the status of the preceding number.
    body, target = result_sources.single_replacement(text)
    _, candidate = result.resolve(provider, ctx, request, replacement=_LINK.sub("", body))
    if candidate["status"] != "resolved":
        return candidate.get("missing_fact", "confirmation"), candidate.get("relevance", "")
    if target is not None:
        return records.revise(target, result_sources.issuer(body), candidate), ""
    reason = _consider(records, candidate, text, turn, statement)
    if reason in ("unproven", "still_disputed", "repeat") and _ISSUE.search(text):
        # These validated statements did not change the active result.
        # Keep them available to detect a non-unique document reference.
        records.other_documents.append(dict(source=result_sources.issuer(text), support_turn=turn,
                                            value=candidate["value"], support=statement))
    return reason, ""


def _consider(records, candidate, text, turn, statement):
    """Compare a validated record to the live set, including any dispute."""
    current = records.current
    source = result_sources.issuer(text)
    independent = records.independent(text, source)
    reading = result_sources.reading(candidate["value"])
    if any("ended_turn" in item and result_sources.reading(item["value"]) == reading for item in records.history):
        if not _REISSUED.search(text) and not independent:
            return "repeat"
    had_records = bool(records.details)
    if had_records:
        # Every live source counts. Neither arrival order nor a majority
        # decides between independent records with different readings.
        replaces = result_sources.supersedes(text)
        if independent and not replaces:
            records.add(candidate, source)
            return "conflict" if records.disputed else "corroborated"
        if records.disputed:
            if not replaces:
                return "still_disputed"
            scope = _ALL_REPLACED.search(text)
            if not scope or (scope[0].lower().split()[1] == "both" and len(records.details) != 2):
                return "replacement_scope"
        if current and result_sources.reading(current["value"]) == reading and not replaces:
            return "unproven"
        if not _REPLACES.search(text):
            records.add(candidate, source, independent=False)
            return "conflict"
        records.end_all("superseded", turn, statement)
    records.add(candidate, source)
    return "replaced" if had_records else "restored"


_MESSAGES = {
    "withdrawn": "The supporting record was withdrawn. The result is unresolved again.",
    "partial": "One supporting record was withdrawn.",
    "conflict_resolved": "One of the conflicting records was withdrawn.",
    "replacement_scope": "I can’t confirm which records the new ruling replaces.",
    "reconciled": "The revised ruling agrees with the other record.",
    "needs_check": "The remaining account needs independent confirmation.",
    "other_record": "That withdrawal does not match a current record.",
    "unproven": "The reports agree, but I can’t establish a separate check.",
    "copy": "A copy of an earlier report adds no independent evidence.",
    "repeat": "Repeating the earlier entry does not establish a new decision.",
    "person": "That update concerns a different competitor.",
    "attempt": "That update concerns a different attempt.",
    "program": "That update concerns a different event or race.",
    "pending": "That update does not establish a new official decision.",
    "conflict": "The records conflict and neither is clearly identified as the replacement.",
    "replaced": "The new ruling supersedes the earlier one.",
    "restored": "A new record now supports an answer.",
}


def _reply(ctx, request, records, reason, relevance):
    turn = len(ctx.updates) * 2 + 1
    current, history = records.current, records.history
    live = records.live
    revision = dict(reason=reason, user_turn=turn, statement=ctx.updates[-1], history=history,
                    active_supports=live if current else [])
    if records.method_withdrawals:
        revision["method_withdrawals"] = records.method_withdrawals
    if records.pending:
        revision.update(reason="ambiguous", effect="clarify_source",
                        pending_turn=records.pending[0], pending_statement=records.pending[1])
        revision["history"] = [dict(h, status="uncertain") if "ended_turn" not in h else h for h in history]
        issuers = [r["source"] for r in live]
        question = (_WHICH_SOURCE + ", the one from the " + " or the ".join(issuers) + "?"
                    if all(issuers) and len(set(issuers)) == len(issuers)
                    else _WHICH_SOURCE + ", and what was its exact reading?")
        _, detail = request.ask(ctx, "source", revision=revision)
        return question, dict(detail, question=question)
    prefix = _MESSAGES.get(reason, "")
    names = ["the " + r["source"] for r in live if r["source"]]
    if records.disputed:
        revision.update(effect="disputed", competing_records=live)
        parties = ((", ".join(names[:-1]) + " and " + names[-1]).capitalize()
                   if len(set(names)) == len(live) else "The records")
        message = f"{parties} disagree."
        if prefix and reason != "conflict":
            message = prefix + " " + message
        question = f"Which ruling is in force for {request.person} in {request.subject}?"
        _, detail = request.ask(ctx, "conflict", revision=revision, relevance=relevance or reason)
        return message + " " + question, dict(detail, question=question)
    if records.resolution:
        revision["resolution"] = records.resolution
    if reason == "status":
        previous = max((h for h in history if "ended_turn" in h),
                       key=lambda h: h["ended_turn"], default=None)
        if previous and _HISTORY.search(ctx.updates[-1]):
            prefix = (f"The earlier record showed {previous['value']}. "
                      f"It was {previous['status']} on turn {previous['ended_turn']}.")
        elif previous and current is None:
            prefix = _MESSAGES["needs_check" if any(r["status"] == "unconfirmed" for r in history)
                               else "withdrawn"]
        elif records.resolution and "withdrawn" in records.resolution and re.search(r"\bwhy\b", ctx.updates[-1], re.I):
            sources = [records.sources[k] for k in records.resolution["withdrawn"]]
            prefix = (f"The correction from the {sources[0]} was withdrawn."
                      if len(sources) == 1 and sources[0] else _MESSAGES["conflict_resolved"])
        elif previous and current["support_turn"] >= previous["ended_turn"]:
            prefix = ("The earlier record was withdrawn and a new result was supplied."
                      if previous["status"] == "withdrawn" else _MESSAGES["replaced"])
    if current is None:
        revision["effect"] = "reopened" if any(h.get("ended_turn") == turn for h in history) else "still_open"
        if revision["effect"] == "reopened" and reason not in ("withdrawn", "conflict", "needs_check"):
            prefix = _MESSAGES["withdrawn"] + (" " + prefix if prefix else "")
        if not prefix:
            prefix = "The result is still unresolved."
        return request.ask(ctx, "confirmation" if reason in ("status", "withdrawn") else reason,
                           prefix, revision=revision, relevance=relevance or reason)
    revision["effect"] = (reason if reason in ("replaced", "restored", "corroborated", "conflict_resolved",
                                              "reconciled") else "retained")
    if len(names) > 1:
        parties = ", ".join(names[:-1]) + " and " + names[-1]
        subject = ("The records from " + parties + " agree on" if any("replaces_turn" in h for h in history)
                   else parties.capitalize() + " independently confirm")
    elif names:
        subject = "The record from " + names[0] + " shows"
    else:
        subject = "The current record shows"
    answer = f"{subject} {current['value']} for {request.person} in {request.subject}."
    return (prefix + " " + answer).strip(), dict(current, revision=revision, user_turns=list(range(1, turn+1, 2)))


def review(provider, messages, prepared):
    """Replay the bounded user records. No value comes from an assistant turn."""
    ctx, request, start = prepared
    if not result.requested(provider, ctx, request):
        return request.ask(ctx, "confirmation", "I can’t confirm the earlier request.")
    if start is None:
        text = ctx.updates[-1]
        if result_attribution.query(text) == text and _opening_request(text):
            revision = dict(user_turn=len(messages), statement=text, history=[], active_supports=[])
            return result_attribution.answer(ctx, request, None, revision, text)
        if _REASK.fullmatch(text):
            return request.ask(ctx)
        return result.resolve(provider, ctx, request)
    answer, current = result.resolve(provider, ctx, request)
    if current["status"] != "resolved" or answer != messages[start]["content"]:
        return request.ask(ctx, "confirmation", "I can’t confirm the earlier result.")
    records = result_sources.Records(current)
    claims = opening_claims._bindings(ctx, request)
    records.competing_reports = source_versions.competing_reports(ctx.original)
    for i in range(start+1, len(messages), 2):
        line = messages[i]["content"]
        infer = source_agreement.followup(messages, i)
        query = line if infer else result_attribution.query(line)
        ctx = replace(ctx, updates=ctx.updates + (line,))
        text = line.removesuffix(query).strip()
        if source_versions.competing_reports(text):
            records.competing_reports = True
        # A reference to a signed correction in a description of copying
        # does not issue that correction again.
        # Replay user turns in order. Losing the link never restores a
        # withdrawn claim or promotes an assistant suggestion.
        carried = records.method_focus if source_names.followup(text) else None
        records.method_focus = None
        document = source_versions.clarify(text, line, i+1, messages[i-1]["content"], records)
        if document and not query:
            query = result_attribution.query(document)
        named = document or source_names.clarify(text, line, i+1, records)
        continuing = (carried and records.source_choice and records.source_choice.withdrawals
                      and records.source_choice.audit["turn"] == carried.turn)
        if records.source_choice and not named and not continuing and text and not text.endswith("?"):
            records.source_choice = None
        choice = not named and source_reference.clarify(text, line, i+1, claims, records, request, _different)
        method = "status" if choice or named else _methods(text, line, i+1, request, claims, records, carried)
        if carried and source_names.hesitation(line.strip(), request.field) and not (choice or named):
            # Preserve the original citation and any explicit selection.
            # A pause supplies neither an actor nor a replacement account.
            records.method_focus = carried
            if not records.pending and not method:
                # "I will check" does not announce a pending official decision.
                method = "unchanged"
        # A later explanation or withdrawal supersedes an unanswered
        # clarification. A follow-up question leaves it open.
        if (records.reference and not choice and text and not text.endswith("?")
                and records.reference["link"]["turn"] < i+1
                and (not records.reference["selected"] or records.reference.get("kind") == "joint")):
            records.reference = None
        if records.reference and not source_reference.still_active(records):
            records.reference = None
        reason, relevance = (method, "") if method else _transition(provider, ctx, request, records, query)
        if query and i < len(messages)-1:
            # Keep turn numbering intact, but never use a question as
            # evidence for or against a subsequent update.
            ctx = replace(ctx, updates=ctx.updates[:-1] + (line.removesuffix(query).strip(),))
    reply, detail = _reply(ctx, request, records, reason, relevance)
    if records.source_choice and not records.pending:
        source = records.source_choice.audit
        revision = detail["revision"]
        revision["source_choice"] = source
        if not source["selected"] and (named or continuing or source["turn"] == len(messages)
                                       or result_provenance.question(query)):
            return source_names.prompt(ctx, request, revision)
        if named and source["selected"]:
            reply = f"You meant the {source['selected']}. " + reply
    ref = records.reference
    if ref and not records.pending:
        revision = detail["revision"]
        revision["reference"] = ref
        if not ref["selected"] and (ref["link"]["turn"] == len(messages) and not query
                                    or choice or source_reference.asks_about(query, ref, claims)):
            return source_reference.prompt(ctx, request, revision)
        if choice and ref["selected"]:
            reply = f"You meant the {ref['selected']}. " + reply
    if query:
        if infer:
            previous = result_attribution.query(messages[i-2]["content"])
            report, audit = result_attribution.answer(ctx, request, records, detail["revision"],
                                                       previous, inference=True)
        else:
            report, audit = result_attribution.answer(ctx, request, records, detail["revision"], query)
        if records.pending and audit["status"] in ("reported", "compared", "explained"):
            return report + " " + reply, dict(audit, question=reply)
        return report, audit
    return reply, detail
