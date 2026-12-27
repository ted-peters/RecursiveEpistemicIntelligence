"""Compare the opening account with a particular correction, without a vote."""
import re

from . import opening_claims, result_provenance, result_sources


_QUESTION = re.compile(
    r"(?:(?:and|so|then)[, ]+)?(?:which|what|who|whose|does|do|did|is|are|was|were|"
    r"can|could|would|should|has|have|how|where|if|since)\b[^!?]{1,190}\?", re.I)
_MATCH = re.compile(
    r"\b(?:match(?:es|ed|ing)?(?! (?:referee|official|judge))|agree(?:s|d|ment|ing)?|align(?:s|ed)?|"
    r"correspond(?:s|ed)?|(?:line[sd]?|lining) up|coincide[sd]?|consistent with|"
    r"equal(?:s|led)?|identical|same(?: (?:lap|exact))? (?:number|value|reading|time|"
    r"distance|mark|score|result|figure|points|split)|the same as)\b", re.I)
_OPENING = re.compile(
    r"\b(?:(?:the )?(?:two |both )?(?:original|opening|initial|earlier|first|early) "
    r"(?:two )?(?:media |unverified )?(?:reports?|sources?|claims?|readings?|accounts?|"
    r"numbers?|values?|times?|marks?|scores?|distances?|figures?|channels?|outlets?)|"
    r"(?:originally|initially|at the start|at first|from the start|in the beginning))\b", re.I)
_INDEPENDENT = re.compile(r"\b(?:independence|independent(?:ly)?|separate (?:check|confirmation)|"
                          r"corroborat(?:e[ds]?|ion)|second (?:check|confirmation)|checked separately)\b", re.I)
_REVERSE = re.compile(
    r"\b(?:who|whose|(?:which|what) (?:of )?(?:the )?(?:two |both )?"
    r"(?:(?:signed|final|official|later|subsequent) ){0,3}"
    r"(?:officials?|corrections?|rulings?|decisions?|records?|issuers?))\b", re.I)
_FOLLOWUP = re.compile(
    r"(?:(?:so|then)[, ]+)?(?:does|is|would|can|did) (?:this|that|it) "
    r"(?:(?:count as|prove|mean|give us|establish|show|demonstrate) )?(?:an? )?"
    r"(?:independent (?:confirmation|evidence|check|verification)|corroboration)\?", re.I)
_DECISION = re.compile(
    r"\b(?:trust|pick|use|actually happened|settle[sd]?|right|correct|more likely|"
    r"win|winner|won|lose|rank|total|sum|average|difference|closer|closest|faster|"
    r"higher|lower|weather|tomorrow|cost|price|repair|start time|prove[sd]?|true|"
    r"actual (?:time|score|result|distance)|establish(?:es|ed)?)\b", re.I)
_NEGATED = re.compile(r"\b(?:not|never|didn['’]t|doesn['’]t|failed to|except|disagreed)\b", re.I)
_YES_NO = re.compile(r"^(?:(?:and|so|then)[, ]+)?(?:does|do|did|is|are|was|were|has|have)\b", re.I)
_NOTE = "A matching number alone does not establish independent confirmation."


def intent(question):
    """Recognize equality and questions about what that equality establishes."""
    if not _QUESTION.fullmatch(question):
        return ""
    matching = _MATCH.search(question)
    if not matching and result_provenance.question(question):
        return "independence"
    if (_INDEPENDENT.search(question) and not re.match(r"(?:which|what|who|whose)\b", question, re.I)
            and (matching or (opening_claims.requested(question) and result_sources._ROLE.search(question)))):
        return "independence"
    if not matching or _DECISION.search(question) or _NEGATED.search(question):
        return ""
    if _REVERSE.search(question) and opening_claims._CHANNEL.search(question):
        return "reverse"
    if (_OPENING.search(question) or opening_claims.requested(question)
            or (result_sources._ROLE.search(question)
                and re.search(r"\b(?:sources?|reports?|channels?|claims?)\b", question, re.I))):
        return "comparison"
    return ""


def followup(messages, i):
    """Resolve 'Does that count as independent confirmation?' only after a comparison."""
    return (i >= 4 and _FOLLOWUP.fullmatch(messages[i]["content"])
            and intent(messages[i-2]["content"]) in ("comparison", "reverse"))


def record_selector(question):
    """The 'original' in 'original report' describes the claim, not the ruling."""
    text = _OPENING.sub("channel", question)
    text = re.sub(r"\btwo (?:reports|claims|sources|channels)\b", "channels", text, flags=re.I)
    # A stadium board can be a channel. A review board can issue a ruling.
    return opening_claims._CHANNEL.sub(
        lambda m: m[0] if m[0].lower() == "board" else "channel", text)


def _channels(question, claims):
    """A named channel must resolve uniquely before a yes/no comparison."""
    selected = set()
    for token in opening_claims._CHANNEL.finditer(_OPENING.sub("", question)):
        name = token[0].lower()
        if name in ("sheet", "scorecard", "board", "channel"):
            continue
        channel = result_provenance.channel_name(name, claims)
        matches = [i for i, row in enumerate(claims) if row["source"] == channel]
        if len(matches) != 1:
            return None
        selected.add(matches[0])
    return selected


def _reverse(claim, records):
    """Find every named correction with the channel's exact measurement."""
    matched = [row for row in records if result_sources.reading(row["value"]) == result_sources.reading(claim["value"])]
    if not matched:
        return f"No supplied correction matched the {claim['source']} at {claim['value']}.", []
    lines = []
    for row in matched:
        status = row["status"]
        label = status + " " if status in ("withdrawn", "superseded") else ""
        lines.append(f"The {label}correction from the {row['source']} matched the {claim['source']} at {claim['value']}.")
        if status in ("uncertain", "unconfirmed"):
            lines.append("That record’s standing is unclear.")
    return " ".join([*lines, _NOTE]), [row["support_turn"] for row in matched]


def answer(ctx, request, question, revision, kind, records, *, resolved, notes=(), inference=False):
    """Report exact equality while preserving each independent evidence history."""
    revision = dict(revision, request=kind, result_status="resolved" if resolved else "unresolved")
    claims = opening_claims._bindings(ctx, request)
    selected = _channels(question, claims)

    def ask(prompt):
        _, detail = request.ask(ctx, "source", revision=revision)
        return prompt, dict(detail, question=prompt)

    if kind == "independence":
        revision["independent_confirmation"] = None
        if inference and not selected and len(records) == 1:
            selected = {i for i, c in enumerate(claims)
                        if result_sources.reading(c["value"]) == result_sources.reading(records[0]["value"])}
        if selected and len(selected) == 1:
            index, = selected
            claim = claims[index]
            if len(records) > 1 and not result_sources._ROLE.search(record_selector(question)):
                records = [r for r in records if result_sources.reading(r["value"]) ==
                           result_sources.reading(claim["value"])]
            record = records[0] if len(records) == 1 else None
            data, answer = result_provenance.describe(claim, record, notes, revision.get("reference"),
                                                       history=revision.get("history", ()))
            revision["provenance"] = data
            if data.get("version") and resolved:
                current = revision.get("active_supports", [])
                if current:
                    answer += f" The current record shows {current[0]['value']}."
            if data["method"] == "unknown" and any(
                    w["channel"] == claim["source"] for w in revision.get("method_withdrawals", [])):
                answer = "You withdrew the earlier explanation. " + answer
            if data["method"] == "unknown" or _MATCH.search(question) or inference:
                answer += " " + _NOTE
        else:
            answer = _NOTE + " We’d need to know how each source obtained its reading."
        status = "explained"
    else:
        if not claims:
            return ask("Which source gave each reading in the opening account?")
        if selected is None:
            return ask("Which of the original sources do you mean?")
        if not records:
            return ask("Can you supply the official correction to compare with the opening reports?")
        if any(not row["source"] for row in records) or (kind == "comparison" and len(records) != 1):
            return ask("Which official’s correction should I compare with the opening reports?")
    if kind == "reverse":
        if len(selected) != 1:
            return ask("Which opening source should I compare with the corrections?")
        index, = selected
        answer, turns = _reverse(claims[index], records)
        revision["comparison"] = dict(claim=claims[index], records=records, matched_turns=turns,
                                      independent_confirmation=None)
        status = "compared"
    elif kind == "comparison":
        record, = records
        key = result_sources.reading(record["value"])
        match = next((i for i, row in enumerate(claims) if result_sources.reading(row["value"]) == key), None)
        revision["comparison"] = dict(claims=claims, record=record, match=match, independent_confirmation=None)
        subject = "Neither opening report" if match is None else "The " + claims[match]["source"]
        answer = f"{subject} matched the {record['source']} at {record['value']}."
        if len(selected) == 1 and _YES_NO.match(question):
            answer = ("Yes. " if match in selected else "No. ") + answer
        if record["status"] in ("withdrawn", "superseded"):
            answer += f" That correction was later {record['status']}."
        elif record["status"] in ("uncertain", "unconfirmed"):
            answer += " That record’s standing is unclear."
        if match is not None:
            data, explanation = result_provenance.describe(claims[match], record, notes,
                                                            history=revision.get("history", ()))
            if data["evidence"]:
                revision["provenance"] = data
                answer += " " + explanation
            else:
                answer += " " + _NOTE
        status = "compared"
    if not resolved:
        answer += f" The current {request.field} is unresolved."
    if prompt := revision.get("provenance", {}).get("question"):
        _, detail = ask(prompt)
        return answer + " " + prompt, detail
    detail = ctx.detail("conflict", status, method="program_result", revision=revision,
                        program_result=request.fields(), original_question=ctx.question,
                        alternatives=request.values, support=None, support_turn=None)
    return answer, detail
