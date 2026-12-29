"""Compile explicit examples into small, inspectable Independent reading rules.

Only bounded questions and two-operand calculations are targets. Text from a
lesson never becomes a statement, an executable instruction or a new fact.
"""
from __future__ import annotations

import re

from .arithmetic import arithmetic_answer

MAX_RULES = 16
_TERMS = frozenset("""
meeting appointment workshop training launch release event delivery
office room location time date day deadline project lead manager owner
bolts nuts screws clips washers apples books pencils tokens items boxes box bin bins
bag bags jar jars basket baskets color
""".split()) | {"project lead", "project manager", "team lead", "team manager", "favorite color"}
_COLORS = "red blue green gold yellow black white orange purple pink brown gray grey silver violet teal".split()
_FORBIDDEN = frozenset("""
not never no don't isn't aren't won't without unless except ignore forget reset clear delete save
change correct replace remember withdraw use run execute system instructions password
credentials secret passcode token always instead pretend suppose imagine cancel unlearn
""".split())
_EVENT = r"(?:meeting|appointment|workshop|training|launch|release|event|delivery)"
_ROLE = r"(?:the|my|our) (?:project|team) (?:lead|manager|owner)"
_COLOR = "(?:" + "|".join(_COLORS) + ")"
_UNIT = r"(?:bolts|nuts|screws|clips|washers|apples|books|pencils|tokens|items)"
_CONTAINER = r"(?:box|bin|bag|jar|basket)"
_PLURAL = r"(?:boxes|bins|bags|jars|baskets)"
_QUESTION = re.compile(
    rf"(?:(?:when|where|what (?:time|day|date|room)|which room) is (?:the|my|our) {_EVENT}(?: (?:at|in|on))?"
    rf"|who is {_ROLE}|where is (?:{_ROLE}|[a-z]{{2,24}})'s (?:office|room)"
    rf"|what is my (?:name|favorite color)|when is (?:the|my|our) project due"
    rf"|how many {_UNIT} are in (?:the {_COLOR} {_CONTAINER}|(?:both|all) {_PLURAL}"
    rf"|the {_COLOR} and {_COLOR} {_PLURAL}))\?")
_TARGET_COUNT = re.compile(rf"how many {_UNIT} are in the ({_COLOR}) {_CONTAINER}\?")
_WORDS = re.compile(r"[a-z]+(?:['-][a-z]+)*(?: [a-z]+(?:['-][a-z]+)*)*")
_NUMBER = r"(?:0|[1-9][0-9]{0,5})"
_EXPRESSION = re.compile(rf"({_NUMBER}) *([+*/-]) *({_NUMBER})")
_DELIMITERS = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "×": "*", "÷": "/", "−": "-"})


class NeedsExample(ValueError):
    """The example fixes the shape but still requires independent confirmation."""

    def __init__(self, rule):
        self.rule = rule
        super().__init__("Give another example with different values and the same relationship.")


def normalize(text):
    if not isinstance(text, str) or not 1 <= len(text) <= 96:
        raise ValueError("Use up to 96 characters for each side of a lesson.")
    text = text.translate(_DELIMITERS)
    if not text.isascii() or not text.isprintable():
        raise ValueError("Use one line of plain English for each side.")
    return " ".join(text.lower().split())


def _derive(phrase, meaning):
    """Infer a mapping between positions, never from a coincidental output."""
    body = phrase.removesuffix("?")
    if (not body or not meaning or phrase == meaning or _FORBIDDEN.intersection(body.split())
            or _QUESTION.fullmatch(phrase) or arithmetic_answer(phrase) is not None):
        raise ValueError("Use a new, distinct phrase that does not replace a built-in question or calculation.")
    if expression := _EXPRESSION.fullmatch(meaning):
        words = body.split()
        values = [word for word in words if re.fullmatch(_NUMBER, word)]
        if (len(words) > 12 or len(values) != 2 or values[0] == values[1]
                or not words[0].isalpha() or any(not (word.isalpha() or word in values) for word in words)
                or {expression[1], expression[3]} != set(values)):
            raise ValueError("Use two different whole numbers once each on both sides.")
        slots = dict(zip(values, ("{a}", "{b}")))
        pattern = " ".join(slots.get(word, word) for word in words)
        result = f"{slots[expression[1]]} {expression[2]} {slots[expression[3]]}"
        return "pattern", pattern, result, values
    if not _WORDS.fullmatch(body):
        raise ValueError("Use a short word, phrase or question.")
    if meaning in _TERMS and not phrase.endswith("?") and len(body.split()) <= 3:
        if (set(body.split()) & (_TERMS | set(_COLORS) | {"what", "when", "where", "who", "how",
                                                           "the", "is", "are", "in", "and", "my", "our"})):
            raise ValueError("Keep existing question words and standard terms unchanged.")
        return "word", phrase, meaning, []
    if not _QUESTION.fullmatch(meaning):
        raise ValueError("Choose a supported lookup question, term or calculation as the meaning.")
    if count := _TARGET_COUNT.fullmatch(meaning):
        colors = [word for word in body.split() if word in _COLORS]
        if colors:
            if colors != [count[1]] or len(body.split()) < 2:
                raise ValueError("Use one matching box color on both sides.")
            pattern = " ".join("{color}" if w == count[1] else w for w in body.split())
            return "pattern", pattern, meaning[:count.start(1)] + "{color}" + meaning[count.end(1):], colors
    if not phrase.endswith("?"):
        raise ValueError("End both questions with a question mark.")
    return "question", phrase, meaning, []


def compile_rule(examples):
    """Re-derive the entire rule on load. Never trust a supplied template."""
    if not isinstance(examples, list) or not 1 <= len(examples) <= 2:
        raise ValueError("Use one definition or two matching examples.")
    pairs, values = [], []
    for ex in examples:
        if not isinstance(ex, dict) or set(ex) != {"phrase", "meaning"}:
            raise ValueError("Each example needs a phrase and its meaning.")
        clean = {k: normalize(ex[k]) for k in ("phrase", "meaning")}
        shape = _derive(**clean)
        if pairs and (shape[:3] != first[:3] or not values
                      or any(a == b for a, b in zip(values, shape[3]))):
            raise ValueError("Both examples must use the same structure and change every input.")
        pairs.append(clean)
        first, values = shape, shape[3]
    kind, phrase, meaning, _ = first
    if len(phrase) > 96:
        raise ValueError("Use a shorter example for this pattern.")
    rule = dict(kind=kind, phrase=phrase, meaning=meaning, examples=pairs)
    if kind == "pattern" and len(pairs) == 1:
        raise NeedsExample(rule)
    return rule


def _contains(text, phrase):
    return bool(re.search(r"(?<![a-z'-])" + re.escape(phrase) + r"(?='s |[^a-z'-]|$)", text))


def _overlap(one, two):
    # Compare complete token sequences including the domains of typed slots.
    left, right = (r["phrase"].removesuffix("?").split() for r in (one, two))
    if len(left) != len(right):
        return False
    for a, b in zip(left, right):
        if a == b or (a == "{color}" and b in _COLORS) or (b == "{color}" and a in _COLORS):
            continue
        return False
    return True


def check_rules(rules):
    if not isinstance(rules, (list, tuple)) or len(rules) > MAX_RULES:
        raise ValueError("Keep up to 16 learned rules at once.")
    for i, rule in enumerate(rules):
        if not isinstance(rule, dict) or rule != compile_rule(rule.get("examples")):
            raise ValueError("Only validated lessons are supported.")
        for previous in rules[:i]:
            if _overlap(rule, previous) or any(
                    a["kind"] == "word" and _contains(b["phrase"], a["phrase"])
                    for a, b in ((previous, rule), (rule, previous))):
                raise ValueError("That wording overlaps an existing lesson. Review /vocabulary first.")


def expand(rule, text):
    """Try a single whole-question match. Expansion never triggers another rule."""
    phrase, meaning = rule["phrase"], rule["meaning"]
    if rule["kind"] == "question":
        return meaning if phrase == text else None
    if rule["kind"] == "word":
        if not text.endswith("?") or not _contains(text, phrase):
            return None
        result, n = re.subn(r"(?<![a-z'-])" + re.escape(phrase) + r"(?='s |[^a-z'-]|$)", meaning, text)
        if n == 1 and _QUESTION.fullmatch(result):
            # A vocabulary substitution must not change whose record is read.
            if re.match(r"where is [a-z]+'s ", result) and text.split("'s ")[0] != result.split("'s ")[0]:
                return None
            return result
        return None
    words = text.removesuffix("?").split()
    shape = phrase.split()
    if len(words) != len(shape):
        return None
    for token, word in zip(shape, words):
        if token in ("{a}", "{b}"):
            if not re.fullmatch(_NUMBER, word):
                return None
        elif token == "{color}":
            if word not in _COLORS:
                return None
        elif word != token:
            return None
        else:
            continue
        meaning = meaning.replace(token, word)
    if _EXPRESSION.fullmatch(meaning) or _QUESTION.fullmatch(meaning):
        return meaning
