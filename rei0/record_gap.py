"""Ask about the unresolved part of a disputed result.

These descriptions explain existing blockers. They cannot authorize a value.
Source candidates and proposal authors come from the current user turn alone.
"""
import re

from . import evidence_context, measurement_record, occurrence, record_owner, record_roles, record_source


def _possessive(group):
    return group + ("’" if group.casefold().endswith("s") else "’s")


def _document(text):
    kinds = {m["kind"].casefold() for m in record_source._DOC.finditer(text)}
    if kinds == {"scorecard", "card"}:
        return "scorecard"
    if len(kinds) == 1:
        kind = kinds.pop()
        if kind.endswith("results"):
            return "record"
        return kind
    return "record"


def source(ctx, event, values):
    text = ctx.updates[-1]
    choices = record_owner.alternatives(text)
    document = _document(text)
    field = measurement_record.requested_measurement(ctx, values)
    label = event.spoken + measurement_record.when_text(ctx.original, ordered=True)
    fields = dict(missing_fact="source")
    if choices:
        a, b = choices
        fields["source_candidates"] = list(choices)
        if re.search(r"\bsign(?:ed|ature)\b", text, re.I):
            explanation = f"The signature doesn’t tell us whether the {document} belongs to the {a} or the {b}."
        else:
            explanation = f"The {document} could belong to the {a} or the {b}."
        ask = f"Whose {document} gives the {field} for {label}?"
    else:
        explanation = f"The source of that {document} is unclear."
        ask = f"Who issued the {document} showing the {field} for {label}?"
    return explanation, ask, fields


_UNAPPROVED = re.compile(
    r"\b(?:provisional|preliminary|tentative|draft|unconfirmed|unapproved|pending|"
    r"unverified|not (?:yet )?(?:been )?(?:final|verified|confirmed|approved)|"
    r"(?:hasn['’]t|haven['’]t|has not|have not) (?:yet )?(?:been )?(?:approved|confirmed|verified)|"
    r"awaiting|under review|proposed)\b", re.I)


def confirmation(ctx, event, values, reason, explanation, question):
    text = ctx.updates[-1]
    fields = {}
    if reason == "pending_change" or (reason in {"estimated", "duration_estimate", "uncertain", "insufficient",
                                                "personal", "uncorroborated", "repeated"}
                                      and _UNAPPROVED.search(text)):
        author = record_owner.proposer(text)
        if author:
            fields["proposal_author"] = author
            explanation = f"The {_possessive(author)} proposed change still needs approval."
        elif re.search(r"\b(?:proposal|proposed|change|correction|amendment|revision)\b", text, re.I):
            explanation = "That proposed change still needs confirmation."
        elif status := re.search(r"\b(?:provisional|preliminary|tentative|draft)\b", text, re.I):
            explanation = f"The {status[0].casefold()} result still needs confirmation."
        else:
            explanation = "That result hasn’t been confirmed yet."
    elif reason not in {"observer_record", "personal", "copied", "repeated", "uncorroborated"}:
        return explanation, question, fields
    fields["missing_fact"] = "confirmation"
    # Preserve more specific wording about equipment, units and dates.
    if event.owner and re.search(r"['’]s$", event.owner):
        field = measurement_record.requested_measurement(ctx, values)
        unit = evidence_context.unit_for(values[0], ctx.question)
        label = event.spoken + measurement_record.when_text(ctx.original, ordered=True)
        if field != "reading" and "before penalties" not in question and "average" not in question:
            question = f"What {field} was officially confirmed for {label}?"
            if official := re.search(
                    r"\bthe ((?:head |chief )?(?:judge|referee|timekeeper|umpire)) "
                    r"(?:is (?:still )?reviewing|to (?:approve|confirm|verify))\b", text, re.I):
                question = f"What {field} did the {official[1]} confirm for {label}?"
        elif unit and not evidence_context.unit_for(values[0]):
            question = f"How many {unit} were officially confirmed for {label}?"
    return explanation, question, fields


def clarified_source(ctx, event, values):
    """Bind an explicit owner choice to one immediately preceding entry.

    Only handle a pair of separate documents and an explicit third-person
    reference to one of them. Keep the literal reading and support turn.
    Recheck the linked source against earlier documents, never just the
    selected group. Other phrasing requires a complete entry.
    """
    if len(ctx.updates) < 2:
        return None
    previous, reply = ctx.updates[-2:]
    choices = record_owner.alternatives(previous)
    if (not choices or not all(record_owner._GROUP.fullmatch(group) for group in choices)
            or record_source.relation(ctx.facts, previous, ctx.updates[:-2]) != "ambiguous_source"):
        return None
    a, b = map(re.escape, choices)
    pair = re.fullmatch(
        rf"The {a} and (?:the )?{b} (?:kept|had|submitted|brought) separate "
        rf"(?P<mod>(?:[\w-]+ ){{0,2}})(?P<kind>{record_source._KIND})s\. "
        r"(?:One of )?their (?P=mod)?(?P=kind)s? (?P<entry>(?:shows|lists|gives|records) [^!?;]+?)"
        r"(?:, but the (?:heading|header) is (?:missing|cut off|unreadable))?[.!]?", previous, re.I)
    if not pair or not re.fullmatch(r"(?:(?:lane|score|timing|race|results?|field|event|distance) ){0,2}",
                                    pair["mod"], re.I):
        return None
    entry = pair["entry"]
    if re.search(r"(?<!\d)\.|\.(?!\d)", entry) or record_source.descriptions(entry):
        return None
    rows = occurrence.entry_events(entry, ctx.speaker)
    if (len(rows) != 1 or not record_roles.explicit_owner(rows[0])
            or record_roles.explicit_owner(rows[0]) != record_roles.explicit_owner(event)
            or occurrence.differences(event, rows[0])
            or len(list(evidence_context.quantities(ctx.question).finditer(entry))) != 1
            or measurement_record.check(entry, values, ctx.question)[1]):
        return None
    choice = reply.casefold().replace("’", "'").rstrip(".!")
    choice = re.sub(r"^(?:it was |that was )?(?:the )?", "", choice)
    for group in choices:
        possessive = _possessive(group).casefold().replace("’", "'")
        if choice in (group.casefold(), possessive, possessive + " " + pair["kind"].casefold(),
                      possessive + " " + (pair["mod"] + pair["kind"]).casefold()):
            # Reconstruct only the ownership link for provenance checks. The
            # model and audit also receive the two verbatim user statements.
            linked = f"The {_possessive(group)} {pair['mod']}{pair['kind']} {entry}."
            return linked, dict(owner=group, statement=previous, clarification=reply,
                                user_turn=2 * len(ctx.updates) + 1)
