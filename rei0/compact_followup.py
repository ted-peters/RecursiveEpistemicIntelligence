"""Read a requested identifier or elapsed-minute value from the user's account."""

import json
import re

from . import elapsed_followup
from .local_ai_router import source_clauses

_IDENTIFIER = re.compile(r"\b(?:code|identifier|id|reference|serial|confirmation number|tracking number|pin)\b", re.I)
_COMPACT = re.compile(
    r"\b(?:(?:only|just|bare) (?:give |return |output |send |write )?(?:me )?(?:the |a |its )?"
    r"(?:[\w-]+ ){0,2}(?:number|digits?|minutes?|characters?|code|id|identifier|reference|value)|"
    r"(?:number|digits?|characters?|code|id|identifier|reference|value|minutes?) (?:alone|only|itself)|"
    r"exact(?:ly)? (?:the |as |what |characters|code|number)|verbatim|nothing else|no (?:other )?(?:text|words|explanation|units|label)|"
    r"as (?:printed|written|shown)|(?:a )?single (?:integer|number)|character for character|by itself|on its own|"
    r"without (?:any )?(?:units|commentary)|(?:do not|don't) explain)\b", re.I)
_EXPLAIN = re.compile(r"\b(?:explain|why|show (?:the|your) work|walk me through|what does .+ mean|"
                      r"(?:give|include) (?:a |the |your )?(?:reason|explanation)|in a sentence)\b", re.I)
_COMPLEX_TIME = re.compile(r"\b(?:excluding|deduct|subtract|time zones?|daylight saving|working minutes)\b", re.I)
_PRINTED_CODE = re.compile(
    r"\b(?:identifier|code|id|reference)\b\s*(?:(?:is|was|reads)\s+|[:=#]\s*)?"
    r"[\"“]?([\w/-]+(?:[.:+][\w/-]+)*)", re.I)
_UNSPECIFIED_ITEM = re.compile(
    r"\b(?:whichever|whatever|(?:the|which) (?:one|order|item|parcel|package|booking) "
    r"(?:(?:that|which) )?(?:\w+ (?:wants?|needs?|chooses?|chose|picked|selected)|"
    r"(?:was|is) (?:wanted|chosen|selected)))\b", re.I)
_SELECTION = re.compile(
    r"\b(?:I|we|she|he|they|[A-Z][a-z]+) (?:want(?:s)?|chose|picked|selected|decided on|"
    r"will collect) (?:the |a |my |her |his |their )?[\w-]+", re.I)


def compact_task(messages):
    if len(messages) < 3:
        return None
    request = messages[-1]["content"]
    text = " ".join(source_clauses(request))
    prose = re.sub(r"\b(?:do not|don't) explain\b", "", text, flags=re.I)
    if not _COMPACT.search(text) or _EXPLAIN.search(prose):
        return None
    account = [m["content"] for m in messages[:-1] if m["role"] == "user"]
    if not account:
        return None
    if _IDENTIFIER.search(text) and not re.search(r"\b(?:how many|length|prefix|(?:last|first) (?:\d+|two|three|four|letter|digit)|generate|invent)\b", text, re.I):
        kind = "identifier"
    elif re.search(r"\bminutes?\b", text, re.I) and any(elapsed_followup.has_clock(a) for a in account):
        time_context = re.sub(r"\b(?:the )?same time zone\b", "", " ".join([*account, request]), flags=re.I)
        if _COMPLEX_TIME.search(time_context):
            return None
        kind = "elapsed_minutes"
    else:
        return None
    return {"kind": kind, "user_messages": account, "request": request}


def _schema(fields):
    properties = {field: {"type": "string"} for field in fields}
    properties["status"] = {"type": "string", "enum": ["known", "unclear"]}
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def unresolved_choice(task):
    """A request for an unspecified choice cannot select among distinct printed codes."""
    if task["kind"] != "identifier":
        return False
    # Check the active account, keeping its closing question out of the supplied facts.
    account = task["user_messages"][-1]
    facts = [c for c in re.split(r"(?<=[.!?])\s+|\n+", account) if not c.rstrip().endswith("?")]
    # In "morning ticket code A1 and evening ticket code B2" the second
    # label starts after A1. The word "ticket" belongs to both choices.
    labels = {}
    for c in facts:
        start = 0
        for m in _PRINTED_CODE.finditer(c):
            if any(char.isdigit() for char in m[1]):
                labels.setdefault(m[1], set()).update(re.findall(r"[a-z]{3,}", c[start:m.start()].casefold()))
                start = m.end()
    if len(labels) < 2:
        return False
    generic = _UNSPECIFIED_ITEM.search(task["request"])
    choices_open = any(re.search(r"\b(?:whichever|has(?:n't| not) (?:chosen|picked|decided)|"
                                 r"no (?:choice|selection)|either one)\b", c, re.I) for c in facts)
    if not generic and not choices_open:
        return False
    # A named item in the request or an affirmative choice in the account resolves the reference.
    request_facts = re.findall(r"(?:^|(?<=[.!?])\s+)([^.!?]+)[.!](?:\s|$)", task["request"])
    for c in [*facts, *request_facts]:
        if re.search(r"\b(?:if|whether|whichever|hasn.t|has not|has yet|not yet)\b", c, re.I):
            continue
        if _SELECTION.search(c):
            return False
    words = set(re.findall(r"[a-z]{3,}", task["request"].casefold()))
    words -= {"the", "has", "its", "code", "order", "item", "collection", "pickup",
              "reference", "claim", "for", "and", "with", "her", "his", "she", "they", "their"}
    # A request can narrow several shared labels down to one (e.g. "large red").
    requested = words & set.union(*labels.values())
    return sum(requested <= label for label in labels.values()) != 1


def read_fields(provider, system, prompt, schema):
    kwargs = dict(system=system, user=json.dumps(prompt, ensure_ascii=False), max_output_tokens=160, timeout=150)
    if hasattr(provider, "complete_structured"):
        raw, _ = provider.complete_structured(**kwargs, schema=schema)
    else:
        raw, _ = provider.complete(**kwargs)
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        data = None
    return data


def compact_answer(provider, task):
    identifier = task["kind"] == "identifier"
    if identifier:
        prompt = task
        schema = _schema(("identifier", "clarification"))
        system = ("Use only the relevant user-supplied facts. Copy the entire requested identifier verbatim into "
                  "identifier. Preserve punctuation, case and leading zeros. For a unique answer set status to known. "
                  "For alternatives or missing information set status to unclear, leave unknown fields empty, and put a "
                  "short specific question or the user's requested fallback in clarification. "
                  "Return a JSON object with fields identifier, clarification, status.")
    else:
        prompt, clocks = elapsed_followup.tagged_account(task)
        schema = elapsed_followup.selection_schema(clocks)
        system = elapsed_followup.SYSTEM
    data = read_fields(provider, system, prompt, schema)
    if not identifier:
        return elapsed_followup.interval_answer(data, clocks, task)

    source = "\n".join([*task["user_messages"], task["request"]])
    fallback = "Which identifier does the record assign to the requested item?"
    if isinstance(data, dict) and data.get("status") == "unclear":
        question = data.get("clarification")
        if isinstance(question, str) and question.strip():
            return question.strip(), "unclear", {"model_question": True}
        return fallback, "unclear", {}
    if isinstance(data, dict) and data.get("status") == "known":
        value = data.get("identifier")
        if isinstance(value, str) and re.fullmatch(r"[\w/#-]+(?:[.:+][\w/#-]+)*", value):
            if re.search(r"(?<![\w/#.+:-])" + re.escape(value) + r"(?![\w/#:+-]|\.\w)", source):
                return value, "source_match", {}
    return fallback, "unconfirmed", {}
