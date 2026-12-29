"""Synthetic schedule, role, preference and inventory questions for a lesson.

Only the teacher's examples supply the wording. Each scene is independent.
The answer comes from the generated facts, never from expanding or running
a learned rule. Fixed questions test changes in evidence, not new wording.
"""
from __future__ import annotations

import re

from .experiment_cases import Case


_DAYS = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()
_TIMES = ("noon", "4 PM", "9 AM", "5 PM", "11 AM", "8 PM", "3 PM")
_ROOMS = "Cedar Birch Willow Maple Pine Oak Aspen Elm Iris Hazel".split()
_PEOPLE = "Mira Omar Nina Ravi Lena Simon Ava Leon Elena Nora".split()
_COLORS = "green gold black white red blue purple orange pink gray teal brown violet yellow silver grey".split()
_EVENTS = "meeting appointment workshop training launch release event delivery".split()
_UNITS = "bolts nuts screws clips washers apples books pencils tokens items".split()
_PLURALS = dict(box="boxes", bin="bins", bag="bags", jar="jars", basket="baskets")
_TITLES = ("First record", "Different record", "Corrected record", "Missing detail")
_SINGLE = re.compile(r"how many (\w+) are in the (\w+) (\w+)\?")
_TOTAL = re.compile(r"how many (\w+) are in (both|all|the (\w+) and (\w+)) (\w+)\?")
_EVENT = re.compile(r"(when|where|what time|what date|what day|what room|which room) is "
                    r"((?:the|my|our) (\w+))(?: (?:in|on|at))?\?")
_ROLE = re.compile(r"(?:who|where) is ((?:the|my|our) (?:project|team) (?:lead|manager|owner))"
                   r"(?:'s (office|room))?\?")


def _word_questions(term, phrase, start):
    """Choose a supported use for a vocabulary term in each scene."""
    if term in _EVENTS:
        return [f"{slot} is the {term}?" for slot in ("when", "where", "what day", "when")]
    if term in ("time", "day", "date"):
        return [f"what {term} is the meeting?"] * 4
    if term in ("office", "room"):
        person = _PEOPLE[start % len(_PEOPLE)].lower()
        if person == phrase:
            person = _PEOPLE[(start + 1) % len(_PEOPLE)].lower()
        return [f"where is {person}'s {term}?", f"where is the project lead's {term}?",
                f"where is the team manager's {term}?", f"where is the project lead's {term}?"]
    if term in ("lead", "manager", "owner", "project", "project lead", "team lead",
                "project manager", "team manager"):
        role = f"project {term}" if term in ("lead", "manager", "owner") else term
        if term == "project":
            role = "project lead"
        return [f"who is the {role}?", f"where is the {role}'s office?"] * 2
    if term in ("color", "favorite color"):
        return ["what is my favorite color?"] * 4
    if term in _PLURALS.values():
        return [f"how many bolts are in {scope} {term}?" for scope in ("both", "all", "both", "both")]
    if term in _UNITS or term in _PLURALS:
        unit = term if term in _UNITS else "bolts"
        container = term if term in _PLURALS else "box"
        queries = [f"how many {unit} are in the {_COLORS[(start + i) % len(_COLORS)]} {container}?"
                   for i in range(4)]
        if term in _UNITS:
            queries[2] = f"how many {term} are in both boxes?"
        return queries
    return []


def _inputs(rule, start):
    pairs = rule["examples"]
    phrase, meaning = pairs[0]["phrase"], pairs[0]["meaning"]
    if rule["kind"] == "word":
        return [(query.replace(meaning, phrase, 1), query) for query in _word_questions(meaning, phrase, start)]
    if rule["kind"] == "question":
        return [(phrase, meaning)] * 4
    if len(pairs) != 2:
        return []

    # Infer the shared color position directly from the two examples.
    first, second = (_SINGLE.fullmatch(pair["meaning"]) for pair in pairs)
    if not first or not second or first[2] == second[2]:
        return []
    palette = [c for c in _COLORS if c not in (first[2], second[2])]
    slot = re.compile(r"(?<!\S)" + first[2] + r"(?= |\?|$)")
    if (slot.sub(second[2], phrase).rstrip("?") != pairs[1]["phrase"].rstrip("?")
            or slot.sub(second[2], meaning) != pairs[1]["meaning"]):
        return []
    return [(slot.sub(color, phrase), slot.sub(color, meaning))
            for color in (palette[(start + i) % len(palette)] for i in range(4))]


def _record(query, n):
    """A synthetic fact, its full answer and a label for an absent record."""
    name = _PEOPLE[n % len(_PEOPLE)]
    place = _ROOMS[n % len(_ROOMS)]
    day, time = _DAYS[n % len(_DAYS)], _TIMES[n % len(_TIMES)]
    if event := _EVENT.fullmatch(query):
        slot, subject, kind = event.groups()
        if kind not in _EVENTS:
            return
        label = subject.replace("my ", "your ").capitalize()
        if slot == "when":
            field = "date or time"
            value, answer = f"{day} at {time}", f"{label} day is {day}. {label} time is {time}."
        else:
            field, value, prefix = {
                "where": ("location", place, "in "), "what time": ("time", time, "at "),
                "what day": ("day", day, ""), "what date": ("date", f"June {1 + n % 28}", ""),
                "what room": ("room", place, "in room "), "which room": ("room", place, "in room "),
            }[slot]
            answer = f"{label} {field} is {value}."
            value = (day + " " if slot == "what time" else "") + prefix + value
        return f"{subject.capitalize()} is {value}.", answer, f"{label} {field}"
    if role := _ROLE.fullmatch(query):
        label = role[1].replace("my ", "your ").capitalize()
        detail = f" {name}'s {role[2]} is {place}." if role[2] else ""
        return f"{role[1].capitalize()} is {name}.{detail}", f"{label} is {name}.{detail}", label
    if person := re.fullmatch(r"where is (\w+)'s (office|room)\?", query):
        name = person[1].capitalize()
        if name in _PEOPLE:
            detail = f"{name}'s {person[2]} is {place}."
            return f"{name} leads the project. {detail}", detail, f"{name}'s {person[2]}"
    if query in ("what is my favorite color?", "what is my name?"):
        field = query.removeprefix("what is my ").removesuffix("?")
        value = name if field == "name" else _COLORS[n % len(_COLORS)]
        return f"My {field} is {value}.", f"Your {field} is {value}.", f"your {field}"
    if deadline := re.fullmatch(r"when is ((?:the|my|our) project) due\?", query):
        field = deadline[1] + " deadline"
        label = field.replace("my ", "your ").capitalize()
        return f"{field.capitalize()} is {day}.", f"{label} is {day}.", label


def _lookup(prompt, query, index, n):
    current = _record(query, n)
    if not current:
        return
    fact, answer, label = current
    facts = (fact,)
    if index == 2:
        old = _record(query, n - 1)[0]
        revision = answer if "'s" in label else fact[0].lower() + fact[1:]
        facts = (old, "Actually, " + revision)
    if index == 3:
        facts = ()
        if "'s" in label:
            # Named details need an established person. Supply a conflict.
            return Case("Conflicting detail", (fact, _record(query, n - 1)[1]), prompt, query,
                        f"Clarify {label}", (label, "conflicting"), status="needs_input")
        label = label.lower()
        if (role := _ROLE.fullmatch(query)) and role[2]:
            facts = (fact.split(".")[0] + ".",)
            label = f"{_PEOPLE[n % len(_PEOPLE)]}'s {role[2]}"
        return Case(_TITLES[index], facts, prompt, query, f"Ask for {label}", (label,), status="needs_input")
    return Case(_TITLES[index], facts, prompt, query, answer, exact=True)


def _inventory(prompt, query, index, n, taught):
    single, total = _SINGLE.fullmatch(query), _TOTAL.fullmatch(query)
    if single:
        unit, color, container = single.groups()
        other = next(c for c in _COLORS if c != color and c not in taught)
    elif total:
        unit, scope, color, other, plural = total.groups()
        container = next((key for key, value in _PLURALS.items() if value == plural), None)
        color, other = color or "red", other or "blue"
        if color == other:
            return
    else:
        return
    if unit not in _UNITS or container not in _PLURALS or color not in _COLORS or other not in _COLORS:
        return

    amount = 0 if index == 1 else 7 + n % 89
    distractor = 3 + n % 81
    wanted = f"The {color} {container} has {amount} {unit}."
    second = f"The {other} {container} has {distractor} {unit}."
    facts = (wanted, second)
    if index == 2:
        facts = (f"The {color} {container} has {amount + 6} {unit}.", second, "Actually, " + wanted.lower())
    if index == 3:
        if total and scope == "all":
            return Case("Conflicting counts", (*facts, f"The {color} {container} has 2 {unit}."),
                        prompt, query, "Clarify conflicting counts", ("conflicting", unit), status="needs_input")
        return Case(_TITLES[index], (second,), prompt, query, "Ask for the missing count",
                    (unit, container) if total and scope == "both" else (unit, color, container),
                    status="needs_input")
    answer = wanted if single else f"The recorded total is {amount + distractor} {unit}."
    return Case("Zero count" if index == 1 else _TITLES[index], facts, prompt, query, answer, exact=True)


def cases(rule, round_number):
    """Return four checks for a validated lookup lesson or none outside this scope."""
    start = 4 * (round_number - 1)
    taught = {color for pair in rule["examples"] for color in pair["meaning"].split() if color in _COLORS}
    result = []
    for i, (prompt, query) in enumerate(_inputs(rule, start)):
        if query.startswith("how many "):
            case = _inventory(prompt, query, i, start + i, taught)
        else:
            case = _lookup(prompt, query, i, start + i)
        if not case:
            return []
        result.append(case)
    return result
