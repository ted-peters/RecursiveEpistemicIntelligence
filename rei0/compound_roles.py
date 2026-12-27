"""Relate transitive actions to role nouns without a catalogue of objects.

Only the head of the object changes number. A shared verb, final noun, or
agent head alone cannot identify a group. Verbs with idiomatic readings
(e.g. playing, running, or riding) stay with the explicit event grammar.
"""
from __future__ import annotations

import re


# Use explicit transitive readings. Past tense, progressive and agent nouns
# are independent English forms, not a general rule for adding "-er".
_ACTIONS = {
    "assembled": ("assembling", "assemblers"),
    "baked": ("baking", "bakers"),
    "brewed": ("brewing", "brewers"),
    "built": ("building", "builders"),
    "carried": ("carrying", "carriers"),
    "carved": ("carving", "carvers"),
    "cleaned": ("cleaning", "cleaners"),
    "collected": ("collecting", "collectors"),
    "cooked": ("cooking", "cooks"),
    "decorated": ("decorating", "decorators"),
    "designed": ("designing", "designers"),
    "drew": ("drawing", "drawers"),
    "drove": ("driving", "drivers"),
    "edited": ("editing", "editors"),
    "grew": ("growing", "growers"),
    "harvested": ("harvesting", "harvesters"),
    "inspected": ("inspecting", "inspectors"),
    "installed": ("installing", "installers"),
    "knitted": ("knitting", "knitters"),
    "made": ("making", "makers"),
    "operated": ("operating", "operators"),
    "packed": ("packing", "packers"),
    "painted": ("painting", "painters"),
    "picked": ("picking", "pickers"),
    "piloted": ("piloting", "pilots"),
    "planted": ("planting", "planters"),
    "printed": ("printing", "printers"),
    "repaired": ("repairing", "repairers"),
    "roasted": ("roasting", "roasters"),
    "sculpted": ("sculpting", "sculptors"),
    "sewed": ("sewing", "sewers"),
    "sold": ("selling", "vendors", "sellers"),
    "sorted": ("sorting", "sorters"),
    "tested": ("testing", "testers"),
    "trained": ("training", "trainers"),
    "washed": ("washing", "washers"),
    "wove": ("weaving", "weavers"),
    "wrote": ("writing", "writers"),
}
_PAST = {head: past for past, (_, *heads) in _ACTIONS.items() for head in heads}
IRREGULAR = tuple(past for past in _ACTIONS if not past.endswith("ed"))

# The same restrictions apply to both directions. Reject surrounding clauses,
# negations and qualifiers of a person masquerading as object modifiers.
_OBJECT = re.compile(r"[a-z]+(?:-[a-z]+)*(?: [a-z]+(?:-[a-z]+)*){0,2}")
_UNSAFE = re.compile(
    r"\b(?:no|not|none|never|neither|either|only|some|every|all|any|each|many|few|most|several|"
    r"before|after|during|since|later|previously|formerly|previous|former|future|next|past|"
    r"attempted|planned|pretended|potential|prospective|alleged|retired|assistant|trainee|"
    r"near|outside|behind|around|against|along|through|toward|towards|instead|without|with|"
    r"to|by|at|in|on|for|from|up|down|off|of|out|over|as|and|or|but|except|who|which|that|"
    r"this|those|these|his|her|my|our|its|their|them|the|a|an|did|was|were)\b"
)
# "New bus drivers" could refer to the drivers' experience or to new buses.
_AMBIGUOUS_PREFIX = re.compile(
    r"\b(?:new|old|young|senior|junior|novice|skilled|professional|experienced|student|"
    r"volunteer|apprentice|licensed|certified|fake|temporary|part-time|full-time)\b"
)
# Distinguish e.g. berries and cookies. Keep a singular s in glass or bus.
_PLURALS = {
    "bus": "buses", "minibus": "minibuses", "potato": "potatoes", "tomato": "tomatoes",
    "leaf": "leaves", "loaf": "loaves", "knife": "knives", "shelf": "shelves",
    "scarf": "scarves", "mouse": "mice", "ox": "oxen",
    **{w: w + "s" for w in ("pie", "cookie", "brownie", "smoothie", "tie", "movie", "zombie")},
}
_SINGULARS = {plural: singular for singular, plural in _PLURALS.items()}


def _plural(word):
    if word in _PLURALS:
        return _PLURALS[word]
    if re.search(r"[^aeiou]y$", word):
        return word[:-1] + "ies"
    return word + ("es" if word.endswith(("s", "x", "z", "ch", "sh")) else "s")


def _singular(word):
    if word in _SINGULARS:
        return _SINGULARS[word]
    if word in _PLURALS or word.endswith(("ss", "us", "is")) or not word.endswith("s"):
        return word
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith(("ches", "shes", "xes", "zzes", "sses")):
        return word[:-2]
    return word[:-1]


def _object(text):
    if not _OBJECT.fullmatch(text) or _UNSAFE.search(text):
        return None
    prefix, _, word = text.rpartition(" ")
    if _AMBIGUOUS_PREFIX.search(prefix) or word in {"glasses", "goods", "clothes", "customs"}:
        return None
    singular = _singular(word)
    if len(singular) < 2 or word not in {singular, _plural(singular)}:
        return None
    return (prefix + " " if prefix else ""), singular


def roles(predicate):
    """Keep the entire object in 'drove delivery vans' → 'delivery van drivers'."""
    past, _, text = predicate.partition(" ")
    if past not in _ACTIONS:
        return ()
    obj = _object(text)
    if not obj:
        return ()
    prefix, word = obj
    return tuple(f"{prefix}{word} {head}" for head in _ACTIONS[past][1:])


def predicates(role):
    """Reverse a role only when the same predicate gives back that exact role."""
    text, _, head = role.rpartition(" ")
    past = _PAST.get(head)
    if not past or not (obj := _object(text)):
        return ()
    prefix, word = obj
    # Uninflected objects cover mass nouns such as bread or coffee.
    candidates = (f"{past} {prefix}{word}", f"{past} {prefix}{_plural(word)}")
    return tuple(action for action in candidates if role in roles(action))


def progressive(past):
    return _ACTIONS[past][0] if past in _ACTIONS else ""


def activity_for_head(head):
    """Return the activity described by a known agent noun, e.g. painters → painting."""
    return progressive(_PAST.get(head))
