"""Contrastive arithmetic lessons and a separate, veto-only intent check.

Only the model can propose a calculation. The check must find exactly the same
operation and argument roles in a complete request. It never fills a blank,
repairs an expression, inspects a score to infer intent or uses a test set.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from . import neural, neural_examples

# Each command is paired with a near-identical refusal. Direction pairs use
# the same two values, so their magnitudes cannot identify the operator.
_COMMANDS = (
    ("add", "add X and Y"),
    ("add", "add X to Y"),
    ("add", "combine X with Y"),
    ("add", "increase X by Y"),
    ("add", "find the sum of X and Y"),
    ("add", "calculate X plus Y"),
    ("subtract", "from X subtract Y"),
    ("reverse_subtract", "subtract X from Y"),
    ("subtract", "from X take away Y"),
    ("reverse_subtract", "take X away from Y"),
    ("subtract", "start with X and remove Y"),
    ("reverse_subtract", "remove X from Y"),
    ("subtract", "start with X and take out Y"),
    ("reverse_subtract", "take X out of Y"),
    ("subtract", "decrease X by Y"),
    ("reverse_subtract", "deduct X from Y"),
    ("subtract", "calculate X minus Y"),
    ("reverse_subtract", "find X less than Y"),
    ("multiply", "multiply X by Y"),
    ("multiply", "multiply X and Y"),
    ("multiply", "calculate X times Y"),
    ("multiply", "find the product of X and Y"),
    ("multiply", "total X groups of Y"),
    ("multiply", "work out X multiplied by Y"),
    ("divide", "divide X by Y"),
    ("reverse_divide", "divide X into Y"),
    ("divide", "divide X into Y equal groups"),
    ("reverse_divide", "count groups of X in Y"),
    ("divide", "share X equally between Y people"),
    ("reverse_divide", "use X as the divisor of Y"),
    ("divide", "split X into Y equal parts"),
    ("reverse_divide", "find the quotient with divisor X and dividend Y"),
    ("divide", "calculate X divided by Y"),
    ("reverse_divide", "find how many times X goes into Y"),
)
_EXTRAS = {
    "add": (
        "then add X to Y please", "what do you get by increasing X by Y units",
        "if i have X and get Y more what is the total", "how much is X more than Y",
        "could you add X and Y", "could you increase X by Y",
        "can you give me X + Y", "what is the total of X and Y",
    ),
    "subtract": (
        "by how much does X exceed Y please", "what remains after decreasing X by Y",
        "could you reduce X by Y", "could you take X and subtract Y",
        "what is left of X if you remove Y", "take X and take away Y",
        "can you give me X - Y", "what is X minus Y please",
    ),
    "reverse_subtract": (
        "could you take X out of Y", "could you subtract X from Y",
        "please take X out of Y", "what remains when you take X out of Y",
        "subtract X from a balance of Y", "how much more is needed to go from X to Y",
        "what is X less than Y please", "what happens when X is removed from Y",
        "what is left when you take X away from Y",
    ),
    "multiply": (
        "could you multiply X by Y", "could you multiply X and Y",
        "how many seats are there in X rows of Y seats each", "what is the total in X equal groups of Y",
        "what do you get if you multiply X by Y", "how much is X times Y please",
        "can you give me X * Y", "what is X times as much as Y please",
    ),
    "divide": (
        "could you divide X by Y", "could you split X into Y equal groups",
        "if X items fill Y groups equally how many are in each",
        "how many sets can i make from X items with Y per set",
        "what do you get when you divide X by Y please", "what is the quotient of X and Y please",
        "can you give me X / Y", "how much is X divided by Y please",
    ),
    "reverse_divide": (
        "could you divide X into Y", "could you count groups of X in Y",
        "if X people split Y evenly how much does each get",
        "how many times will X go into Y please", "how much do X people get each if they share Y equally",
        "how many boxes of X each are needed for Y items in all",
        "if X equal shares total Y how much is each", "how many times does X fit into Y please",
        "how many groups of X go into Y", "how many groups of X are in Y",
    ),
    "other": (
        "do not subtract X from Y", "never take X out of Y",
        "never subtract X from Y please", "never divide X by Y", "never multiply X by Y", "never add X and Y",
        "avoid multiplying X by Y", "please avoid adding X to Y", "show X and Y without multiplying them",
        "is X less than Y please", "is X more than Y", "does X equal Y",
        "is X times Y correct", "is X divisible by Y please", "is X the same as Y",
        "compare X with Y", "what is bigger X or Y", "compare X and Y please",
        "which is smaller X or Y", "is X a factor of Y", "does X go into Y evenly",
        "should i add or subtract X and Y", "subtract X and Y", "divide X and Y",
        "what is the difference between X and Y", "find the ratio between X and Y",
        "show X minus Y without calculating it", "repeat the phrase divide X by Y",
        "tell me whether to multiply or divide X and Y",
    ),
}


def lessons():
    """Additional hand-labelled contrasts. No training labels come from predictions."""
    pairs = []
    for i, (label, phrase) in enumerate(_COMMANDS):
        suffix = " now" if i % 2 else " for me"
        pairs.append(("please " + phrase + suffix, label))
        pairs.append(("please do not " + phrase + suffix, "other"))
        pairs.append(("now please " + phrase, label))
    for op, label in (("plus", "add"), ("minus", "subtract"), ("times", "multiply"), ("divided by", "divide")):
        pairs.append((f"compute X {op} Y for me", label))
    pairs.extend((p, label) for label, prompts in _EXTRAS.items() for p in prompts)
    return tuple((p.replace("X", "13").replace("Y", "8"), label) for p, label in pairs)


def samples(previous):
    earlier = tuple((e["prompt"], e["label"]) for r in previous.rounds for e in r["examples"])
    return neural_examples.examples() + earlier + lessons()


def train(previous):
    return neural.fit(samples(previous), initial=previous.model, epochs=18)


# The grammar is intentionally narrower than English. It checks complete
# clauses, not keywords. X and Y always refer to first and second mentions.
_PREFIX = re.compile(
    r"^(?:(?:now|then) )?(?:please )?(?:(?:can|could|would|will) you )?(?:please )?"
    r"(?:(?:calculate|compute|evaluate|give me|tell me|find|work out|what is|how much is) )?"
    r"(?:(?:the )?(?:answer|result) (?:of|for|when you) )?"
)
_SUFFIX = re.compile(r" (?:please|now|for me)$")
_CLAUSES = {
    "add": (
        r"X (?:plus|\+|more than|increased by) Y",
        r"(?:add|combine|sum|total) X (?:to|with|and) Y(?: together| into a total)?",
        r"(?:the )?(?:combined total|sum|total) of X (?:and|with|plus) Y",
        r"(?:increase|increasing) X by Y(?: units)?",
        r"how much do X and Y total",
        r"what do you get (?:by increasing X by Y|when you add X to Y)",
        r"if i have X and get Y more how many do i have",
    ),
    "subtract": (
        r"X (?:minus|-|take away|reduced by|decreased by) Y",
        r"(?:starting )?from X (?:subtract|take away|remove|deduct) Y",
        r"(?:start(?:ing)? with|take) X (?:and |then )?(?:subtract|remove|take away|take out|deduct) Y",
        r"(?:reduce|decrease|decreasing) X by Y(?: units)?",
        r"(?:what remains|(?:how much |what is )?left) of X after (?:you subtract|subtracting|removing) Y",
        r"(?:how much is |what is )?left if (?:you |i )?start with X (?:and |then )?(?:remove|take away|subtract) Y",
        r"by how much does X exceed Y",
        r"(?:the )?difference between X and Y in that order",
    ),
    "reverse_subtract": (
        r"(?:subtract|remove|take|deduct|take away|subtracting|removing|taking) X (?:away )?from "
        r"(?:(?:a |the )?(?:total of |original |(?:starting )?balance of ))?Y",
        r"(?:take|taking) X out of Y",
        r"X (?:less than|fewer than|below|subtracted from) Y",
        r"what number is X below Y",
        r"if X is (?:removed|subtracted|taken) from Y how many (?:remain|are left)",
        r"(?:what remains|what is left|left) (?:after |when you |if you )"
        r"(?:take|taking|removing|subtracting) X (?:out of|away from|from) Y",
        r"how many more are needed to go from X to Y",
    ),
    "multiply": (
        r"X (?:times|\*|multiplied by) (?:as much as |the value of )?Y",
        r"(?:multiply|multiplying) X (?:by|and) Y(?: together)?",
        r"(?:the )?product of X (?:and|with) Y(?: together)?",
        r"what do you get (?:when|if) you multiply X by Y",
        r"(?:the total in |total )?X (?:equal )?(?:groups|sets|rows) of Y(?: each)?",
        r"how many (?:items |seats )?(?:in all )?(?:are |are there )?in X (?:groups|rows) of Y"
        r"(?: items| seats)?(?: each)?",
        r"how many items do X boxes of Y items each hold",
    ),
    "divide": (
        r"X (?:divided by|/|over) Y",
        r"(?:divide|dividing|split) X by Y",
        r"(?:divide|split) X into Y (?:equal )?(?:groups|parts|shares)",
        r"(?:share|split) X (?:equally |evenly )?(?:among|between) Y (?:people|groups)(?: equally| evenly)?",
        r"(?:the )?quotient of X and Y(?: in order)?",
        r"what (?:result )?do you get (?:when you divide|by dividing) X by Y",
        r"how many (?:groups|sets) (?:can X make|can i make from X items) with Y in each(?: set)?",
        r"if X items fill Y equal groups how many items are in each",
    ),
    "reverse_divide": (
        r"divide X into Y",
        r"(?:use X as the divisor of Y|(?:the )?quotient with divisor X and dividend Y)",
        r"(?:how many|count) (?:groups|sets|lots) of X (?:fit into|go into|can you get from|are there in|are in|in) Y",
        r"how many times (?:does|can|will) X (?:go|fit|divide) (?:in|into) Y",
        r"how many in each of X equal groups made from Y items",
        r"if X people (?:split|share) Y equally (?:what does each get|how much each)",
        r"(?:how much )?does each of X people get if they share Y equally",
        r"if X equal shares total Y how much is each(?: share)?",
        r"how many boxes of X each are needed for Y items",
    ),
}
_READERS = {label: re.compile("|".join(patterns)) for label, patterns in _CLAUSES.items()}
_NEGATIVE = frozenset("not no never avoid stop without skip neither dont refrain cancel".split())
_COMPARE = re.compile(r"^(?:is|are|compare|which|does|would X|can X|tell me whether) ")
_OPERATIONS = {"add": "+", "subtract": "-", "multiply": "*", "divide": "/"}
_EXPLANATIONS = {
    "format": "Use one short English request with two whole numbers, each up to six digits.",
    "negation": "The wording asks me to avoid a calculation. I left it uncomputed.",
    "comparison": "This looks like a comparison or a yes or no question. I did not choose an operation.",
    "unclear": "I could not confirm one calculation. Try one explicit operation with two numbers.",
    "order": "I could not confirm the order. Try “subtract 3 from 8” or “divide 8 by 3”.",
    "disagreement": "The network and the wording check disagree. Please restate the operation and order.",
    "other": "The network did not recognize a calculation. Try a shorter request.",
    "unknown_word": "The network did not recognize every word. Try simpler wording.",
    "low_score": "The network was below its confidence threshold. Please restate the calculation.",
    "zero_divisor": "Division by zero is undefined. Please use a nonzero divisor.",
}


@dataclass(frozen=True)
class Check:
    expression: str
    reason: str
    explanation: str


def _decline(reason):
    return Check("", reason, _EXPLANATIONS[reason])


def verify(model, prompt):
    """Require agreement on intent, the operator, and both operand positions."""
    # A contraction is outside the classifier grammar. Decline it explicitly.
    if isinstance(prompt, str) and len(prompt) <= 96 and re.search(
            r"\b(?:don['’]t|shouldn['’]t|mustn['’]t|won['’]t|never|not|avoid|without)\b", prompt, re.I):
        return _decline("negation")
    parsed = neural.parse(prompt)
    if not parsed:
        return _decline("format")
    terms, (a, b) = parsed
    if _NEGATIVE.intersection(terms):
        return _decline("negation")
    text = " ".join(terms).replace("#1", "X").replace("#2", "Y")
    if _COMPARE.match(text):
        return _decline("comparison")
    if re.fullmatch(r"X (?:less than|more than|fewer than|below) Y", text):
        return _decline("unclear")
    if "or" in terms or "whether" in terms:
        return _decline("unclear")
    clause = _SUFFIX.sub("", _PREFIX.sub("", text))
    matches = [label for label, reader in _READERS.items() if reader.fullmatch(clause)]
    if len(matches) != 1:
        if {"remainder", "percentage", "percent", "modulo"}.intersection(terms):
            return _decline("other")
        if {"subtract", "divide", "difference", "quotient", "subtracting", "dividing"}.intersection(terms):
            return _decline("order")
        return _decline("unclear")
    label = matches[0]
    op = _OPERATIONS[label.removeprefix("reverse_")]
    reverse = label.startswith("reverse_")
    left, right = (b, a) if reverse else (a, b)
    if op == "/" and right == "0":
        return _decline("zero_divisor")
    guess = model.predict(prompt)
    if not guess.expression:
        return _decline(guess.reason or "other")
    if guess.label != label or guess.expression != f"{left} {op} {right}":
        return _decline("disagreement")
    if op in ("/", "-"):
        position = "second" if reverse else "first"
        role = "starting number" if op == "-" else "dividend"
        explanation = f"Both checks use the {position} number, {left}, as the {role}."
    else:
        operation = "addition" if op == "+" else "multiplication"
        explanation = f"The network and the request wording agree on {operation}."
    return Check(guess.expression, "confirmed", explanation)
