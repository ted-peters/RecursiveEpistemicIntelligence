"""Realize short sentences from the current fields in a local memory audit.

The original answer, assistant history, prewritten explanations and free text
outside the requested fields are deliberately not inputs to the grammar.
"""
from __future__ import annotations

import re

from . import memory_counts as counts
from .conversation_memory import saved_key
from .memory_questions import _EVENT


_EVENT_FIELD = re.compile(rf"((?:the|our|your) ({_EVENT})) (day|date|time|room|location|venue|address|date or time)")
_ROLE = re.compile(r"((?:the|our|your) (?:project|team|office|meeting|event)) (lead|manager|owner)")
_PERSON = re.compile(r"[a-z][a-z'-]{0,23}(?: [a-z][a-z'-]{0,23}){0,2}", re.I | re.ASCII)
_READ = {"recall", "learn", "related", "remember", "correct", "summary", "each"}
_COMPARE = {"greater", "lesser", "most", "fewest", "difference", "more", "fewer"}


def _join(parts):
    return " and ".join(parts) if len(parts) < 3 else ", ".join(parts[:-1]) + " and " + parts[-1]


def _capital(text):
    return text[:1].upper() + text[1:]


def _current(memory):
    """Exclude superseded facts and all the values in an unresolved slot."""
    values, turns, saved = {}, set(), []
    if not isinstance(memory["source_turns"], list):
        raise ValueError
    for fact in memory["facts"]:
        label = fact["label"]
        if not isinstance(label, str) or label in values:
            raise ValueError
        entries = fact["entries"]
        if not isinstance(entries, list):
            raise ValueError
        active = [e for e in entries if e["state"] == "current"]
        if fact["status"] in ("unknown", "withdrawn", "conflict"):
            if active:
                raise ValueError
            values[label] = None
            continue
        if (fact["status"] != "current" or not active or active[-1] != entries[-1]
                or len({e["value"].casefold() for e in active}) > 1
                or any("ended_turn" in e for e in active)
                or any(e["state"] == "conflict" for e in entries)):
            raise ValueError
        value = active[-1]["value"]
        if saved_key(label, value) is None:
            raise ValueError
        values[label] = value
        for entry in active:
            if entry.get("source") == "saved":
                if entry["turn"] is not None:
                    raise ValueError
            elif entry.get("source") is None and entry["turn"] is not None:
                turns.add(entry["turn"])
            else:
                raise ValueError
            turns.update(entry.get("derived_from", ()))
        if any(e.get("source") == "saved" or e.get("uses_saved") for e in active):
            saved.append(label)
    if (not any(values.values()) or any(type(t) is not int or t < 1 for t in turns)
            or not turns.issubset(memory["source_turns"]) or saved != memory["saved_sources"]
            or (memory["status"] == "current") != all(values.values())):
        raise ValueError
    return values, sorted(turns), saved


def _schedule_sources(memory):
    """Group current fields by their actual origins without quoting old values."""
    groups = {}
    for fact in memory["facts"]:
        if fact["status"] != "current":
            continue
        entries = [entry for entry in fact["entries"] if entry["state"] == "current"]
        saved = any(e.get("source") == "saved" or e.get("uses_saved") for e in entries)
        turns = {e["turn"] for e in entries if e["turn"] is not None}
        turns.update(turn for e in entries for turn in e.get("derived_from", ()))
        sources = ["your saved facts"] if saved else []
        if turns:
            sources.append(("message " if len(turns) == 1 else "messages ") + _join(list(map(str, sorted(turns)))))
        field = _EVENT_FIELD.fullmatch(fact["label"])[3]
        groups.setdefault(_join(sources), []).append(field)
    clauses = [f"the {_join(fields)} from {origin}" for origin, fields in groups.items()]
    if len(clauses) == 2:
        return f"I combined {clauses[0]} with {clauses[1]}."
    verb = "combined" if sum(map(len, groups.values())) > 1 else "used"
    return f"I {verb} {_join(clauses)}."


def _schedule(values, subject, explain, memory):
    matches = [_EVENT_FIELD.fullmatch(label) for label in values]
    if not all(matches) or len({m[1] for m in matches}) != 1:
        return None
    event = matches[0][1]
    name = event if not subject else event.split()[0] + " " + subject
    fields = {m[3]: values[m[0]] for m in matches}
    present = {k: v for k, v in fields.items() if v}
    parts = []
    if "day" in present or "date" in present:
        parts.append("on " + ", ".join(present[k] for k in ("day", "date") if k in present))
    if "time" in present:
        parts.append("at " + present["time"])
    if "venue" in present:
        parts.append("at " + present["venue"])
    if "location" in present:
        parts.append("in " + present["location"])
    if "room" in present:
        room = present["room"]
        title = room if re.match(r"room\b", room, re.I) else "Room " + room
        if "location" in present:
            parts[-1] += f", {title}"
        else:
            parts.append("in " + title)
    if "address" in present:
        parts.append("at " + present["address"])
    if not parts:
        return None
    text = f"{_capital(name)} is {' '.join(parts)}."
    if explain:
        text += " " + _schedule_sources(memory)
    missing = [k for k, v in fields.items() if v is None]
    if missing:
        if missing == ["location"]:
            text += f" Where is {name}?"
        elif missing == ["date or time"]:
            text += f" When is {name}?"
        else:
            text += f" Can you confirm the {_join(missing)} for {name}?"
    return "schedule", text


def _role(values, explain):
    roles = [key for key in values if _ROLE.fullmatch(key)]
    if len(roles) != 1 or len(values) > 2:
        return None
    role = roles[0]
    name = values[role]
    if not name or not _PERSON.fullmatch(name):
        return None
    group, title = _ROLE.fullmatch(role).groups()
    verb = {"lead": "leads", "manager": "manages", "owner": "owns"}[title]
    base = f"{name} {verb} {group}"
    if len(values) == 1:
        return "role", base + "." + (f" The current record names {name} as {role}." if explain else "")
    label = next(k for k in values if k != role)
    holder, _, field = label.rpartition("'s ")
    if holder not in (name.casefold(), role) or field not in ("office", "room", "location"):
        return None
    if not values[label]:
        return "role", f"{base}. Where is {name}’s {field}?"
    text = f"{base}, and their {field} is {values[label]}."
    if explain:
        if holder == role:
            text += f" The {field} is listed for {role}, the role held by {name}."
        else:
            text += f" I matched {role}’s name to {name}’s {field} record."
    return "role", text


def _stock(memory, fields, explain):
    op = memory["operation"]
    keys = tuple(counts.saved_stock(k, v) for k, v in fields.items())
    if not all(keys) or len({k.unit for k in keys}) != 1:
        return None
    unit = keys[0].unit
    numbers = [int(v) for v in fields.values()]
    places = ["the " + k.place for k in keys]
    terms = [f"{n} in {place}" for n, place in zip(numbers, places)]
    if op in _READ:
        facts = [f"{place} has {n} {counts.noun(n, unit)}" for n, place in zip(numbers, places)]
        text = _capital(_join(facts)) + "."
        if explain:
            field = "count" if len(places) == 1 else "counts"
            text += f" I used the current {field} for {_join(places)}."
        return "inventory", text
    if len(keys) < 2 or (len(keys) != 2 and op in ("more", "fewer", "difference", "greater", "lesser")):
        return None
    # Validate the structure against the operands. Never interpolate an
    # unchecked equation supplied by a caller.
    _, equation = counts.Request(op, keys).calculate(numbers)
    if equation != memory.get("calculation"):
        return None
    if op == "total":
        n = sum(numbers)
        text = f"{_capital(_join(places))} hold {n} {counts.noun(n, unit)} in total."
        if explain:
            text += f" I added {_join(terms)} ({equation})."
        return "total", text
    if op in ("difference", "more", "fewer"):
        a, b = numbers
        gap = abs(a - b)
        if gap == 0:
            text = f"{_capital(_join(places))} have {a} {counts.noun(a, unit)} each."
        else:
            direction = "more" if a > b else "fewer"
            text = f"{_capital(places[0])} has {gap} {direction} {counts.noun(gap, unit)} than {places[1]}."
        if explain:
            text += f" I took the difference between {_join(terms)} ({equation})."
    else:
        higher = op in ("greater", "most")
        best = (max if higher else min)(numbers)
        places = [p for p, n in zip(places, numbers) if n == best]
        if len(places) > 1:
            text = f"{_capital(_join(places))} tie at {best} {counts.noun(best, unit)} each."
        else:
            rank = {"greater": "more", "most": "the most", "lesser": "fewer", "fewest": "the fewest"}[op]
            text = f"{_capital(places[0])} has {rank}, with {best} {counts.noun(best, unit)}."
        if explain:
            text += f" I compared {_join(terms)} to find the {'highest' if higher else 'lowest'} count."
    return "comparison", text


def _compose(memory, fields, subject, explain):
    if memory["operation"] in _READ:
        if result := _schedule(fields, subject, explain, memory) or _role(fields, explain):
            return result
        if len(fields) == 1:
            label, value = next(iter(fields.items()))
            if re.fullmatch(r"your (?:name|nickname|hometown|city|birthday|(?:favorite|preferred) [a-z-]+)", label):
                return "preference", f"{_capital(label)} is {value}." + (
                    " I used the current value in your record." if explain else "")
            if match := re.fullmatch(r"([a-z'-]+)'s (office|room)", label):
                return "role", f"{_capital(match[1])}’s {match[2]} is {value}." + (
                    f" I used the {match[2]} recorded for {_capital(match[1])}." if explain else "")
    if all(fields.values()):
        return _stock(memory, fields, explain)


def render(memory, *, explain=False, subject=None):
    """Return None whenever a supported, grounded realization is unavailable."""
    if (not isinstance(memory, dict) or not isinstance(memory.get("operation"), str)
            or memory["operation"] not in _READ | _COMPARE | {"total"}
            or "goal" in memory or "hypothetical" in memory
            or memory.get("status") not in ("current", "unknown", "withdrawn", "conflict")
            or not isinstance(memory.get("facts"), list) or not 1 <= len(memory["facts"]) <= 8
            or subject is not None and (not isinstance(subject, str) or not _PERSON.fullmatch(subject))):
        return None
    try:
        fields, turns, saved = _current(memory)
        output = _compose(memory, fields, subject, explain)
        if output:
            kind, text = output
            return dict(kind=kind, text=text, source_turns=turns, saved_sources=saved)
    except (ValueError, TypeError, KeyError, AttributeError):
        return None
