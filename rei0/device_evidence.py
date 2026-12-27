"""Check present-tense on/off claims against a single user-supplied account."""

import re

from .certainty import certainty_request
from .timer_clock import DEVICE, OPENING_TIME, TIME

_STATE = rf"the (?P<device>{DEVICE}) is (?:currently |actually )?(?P<state>on|off)"
_SOURCE = r"the (?P<source>(?:[a-z]+ ){0,2}(?:log|record|note|report|entry))"
_ASK = re.compile(rf"(?:{_SOURCE} (?:says|states|reports) (?:that )?)?{_STATE}", re.I)
_RECORD = re.compile(rf"{_SOURCE} (?:says|states|reads|reports)\s*[:,]?\s+(?:that )?(?P<body>.+)", re.I)
_FACT = re.compile(rf"(?:(?:i (?:can see|see|observe)|it is given)(?: that)? )?{_STATE}", re.I)
_STATE_ONLY = re.compile(_STATE, re.I)
_PLAN = re.compile(
    rf"the (?P<device>{DEVICE}) is (?:scheduled|set) to (?:switch|turn) (?P<state>on|off)"
    rf"(?: at (?:{OPENING_TIME}|{TIME}|(?:[1-9]|1[0-2]) ?[ap]m))?", re.I,
)


def _read_statement(text):
    body = text.removesuffix(".")
    if record := _RECORD.fullmatch(body):
        entry = record["body"]
        if entry.startswith(('"', '“')):
            closing = '"' if entry[0] == '"' else '”'
            if not entry.endswith(closing):
                return None
            entry = entry[1:-1].removesuffix(".")
        match = _STATE_ONLY.fullmatch(entry)
        kind, source = "entry", record["source"].lower()
    elif match := _PLAN.fullmatch(body):
        kind, source = "plan", None
    else:
        match = _FACT.fullmatch(body)
        kind, source = "stated_fact", None
    if match:
        return {"kind": kind, "source": source, "device": match["device"].lower(),
                "state": match["state"].lower(), "text": text}
    return None


def device_certainty(messages):
    """Only conclude from a fully parsed account and an explicit certainty question."""
    request = certainty_request(messages)
    if request is None:
        return None
    parts, question, labels = request
    ask = _ASK.fullmatch(question)
    if not ask:
        return None
    facts = [_read_statement(p) for p in parts]
    if any(f is None for f in facts):
        return None

    device, state = ask["device"].lower(), ask["state"].lower()
    source = ask["source"].lower() if ask["source"] else None
    scope = "record" if source else "device_state"
    kind = "entry" if source else "stated_fact"
    relevant = [f for f in facts if (f["device"], f["kind"], f["source"]) == (device, kind, source)]
    states = {f["state"] for f in relevant}
    if source and state in states:
        # "Says X" asks whether a supplied entry makes that statement. A
        # different entry saying the opposite does not erase the first one.
        status = "supported"
        reason = f"the {source} explicitly says the {device} is {state}"
        if len(states) > 1:
            reason += " and another supplied entry says the opposite"
    elif len(states) > 1:
        status = "conflicting"
        reason = f"the supplied facts give conflicting states for the {device}"
    elif states:
        stated = next(iter(states))
        status = "supported" if stated == state else "contradicted"
        reason = (f"the supplied entry from the {source} says the {device} is {stated}" if source else
                  f"the {device} is {stated} given the stated facts")
    else:
        status = "undetermined"
        kinds = {f["kind"] for f in facts if f["device"] == device}
        if source:
            reason = f"no entry from the {source} about the {device} was supplied"
        elif kinds == {"entry"}:
            reason = f"only a recorded state is supplied, so the actual state of the {device} is unknown"
        elif kinds == {"plan"}:
            reason = f"only a scheduled change is supplied, so the current state of the {device} is unknown"
        else:
            reason = f"the supplied information leaves the current state of the {device} unknown"
    yes = status == "supported"
    answer = labels[0 if yes else 1] if labels else f"{'Yes' if yes else 'No'}, {reason}."
    return answer, {"scope": scope, "source": source, "device": device, "claim_state": state,
                    "claim_status": status, "account": facts}
