"""A second reading for requests the strict arithmetic checker could not parse.

The network and strict reader stay frozen. Accept only when a complete
request independently identifies the same operation and operand roles.
A clarification is a question, never an automatic calculation.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from . import intent, neural


@dataclass(frozen=True)
class Reading:
    expression: str
    reason: str
    explanation: str
    choices: tuple[str, ...] = ()


# Use full clauses throughout. In particular, a leading "what do you get"
# may wrap a calculation, but "tell me if" may introduce a truth question.
_POLITE = re.compile(r"^(?:(?:now|then) )?(?:please )?(?:(?:could|would|can|will) you )?(?:please )?")
_END = re.compile(r"(?: for me| please| now)$")
_QUESTION = re.compile(
    r"^(?:what (?:answer |result )?(?:do|will|would) (?:i|you|we) get "
    r"(?:for |(?:if|when) (?:i|you|we) )|"
    r"what (?:is|would be) (?:the )?(?:answer|result|value|total) (?:of|for|when (?:i|you|we)) |"
    r"how much (?:is|will be) (?:left |remaining )?(?:if|when) (?:i|you|we) |"
    r"what (?:remains|is left) (?:if|when) (?:i|you|we) |"
    r"what (?:do|will) (?:i|you|we) get by |"
    r"(?:find|calculate|compute|evaluate|tell me|give me|show me|work out) "
    r"(?:(?:the )?(?:result|answer|value) (?:of|for) )?)"
)
# Restrict alternatives to places where both expressions have a single
# interpretation, even if the network strongly prefers one answer.
_PAIR = re.compile(r"(?:(?:what is|find|calculate|compute) )?(?:the )?(subtract|divide|difference between|quotient of) X and Y")
_ALTERNATIVE = re.compile(r"(?:(?:should|do) (?:i|we) )?(add|multiply) or (add|multiply) X and Y")
_SYMBOLS = {"add": "+", "multiply": "*", "subtract": "-", "divide": "/"}
_MORE = {
    "subtract": (
        r"(?:take|start with|begin with) X (?:and |then )?(?:remove|subtract|deduct|take away) Y from it",
        r"from (?:a (?:total|balance) of )?X (?:take|remove|deduct|subtract) Y(?: away)?",
        r"(?:what is |how much is )?X (?:after |with )?(?:subtracting|taking away|removing) Y",
        r"(?:take|start with|begin with) X (?:and then|then|and) (?:take away|subtract|deduct|remove) Y",
        r"X (?:less|with a deduction of|with a decrease of|decreased by) Y",
        r"(?:if )?(?:i |you |we )?start with X (?:and |then )?(?:spend|lose|subtract|remove|take away) Y"
        r" (?:how much is left|what remains|what is left|how many remain)",
        r"(?:what remains|what is left) of (?:a )?(?:balance|total) of X after (?:a )?"
        r"(?:withdrawal|decrease|deduction) of Y",
    ),
    "reverse_subtract": (
        r"(?:after|with) (?:a )?(?:decrease|deduction|withdrawal) of X from Y"
        r" (?:how much is left|what remains|what is left|how many remain)",
        r"(?:after |if (?:i|you|we) )?(?:taking|removing|deducting|subtracting|take|remove|subtract) X "
        r"(?:out of|away from|from) Y (?:how much is left|what remains|what is left|how many remain)",
        r"(?:the )?(?:number|value) that is X (?:less than|below|fewer than) Y",
        r"(?:what is )?X (?:taken|removed|deducted|subtracted) from Y",
        r"(?:how much is left|what is left|what remains) after (?:i|you|we) (?:take|remove|deduct|subtract) "
        r"X (?:out of|away from|from) Y",
        r"(?:subtract|take|remove|deduct) X (?:away from|from|out of) (?:a |the )?(?:total|amount|sum|balance) of Y",
    ),
    "add": (
        r"what (?:number|value) is X more than Y",
        r"(?:the )?(?:number|value) that is X more than Y",
        r"(?:if )?(?:i |we |you )?(?:put|add|combine) X and Y(?: together)? "
        r"(?:what is the (?:sum|total)|how many in all|how much in all)",
        r"(?:the )?(?:sum|total) (?:if|when) (?:i|we|you) (?:add|combine) X (?:and|with|to) Y",
        r"(?:the )?(?:sum|total) (?:of )?X and Y together",
    ),
    "multiply": (
        r"how many (?:items |seats )?(?:are there |are )?(?:in all |altogether )?in X (?:groups|rows|boxes)"
        r" (?:of|with) Y(?: items| seats)?(?: each| in each)?",
        r"(?:the )?product (?:if|when) (?:i|we|you) multiply X (?:by|and) Y",
        r"(?:the )?product of X (?:and|with) Y",
        r"(?:how many|how much) (?:items |seats )?(?:in all |altogether )?if "
        r"X (?:groups|boxes|rows) (?:hold|contain|have) Y(?: items| seats)? each",
        r"X (?:rows|groups|sets|boxes) (?:of|with) Y (?:items|seats|units) each",
    ),
    "divide": (
        r"how (?:many|much) does each (?:person )?get (?:if|when) X (?:is |items are )?"
        r"(?:shared|split|divided) (?:equally |evenly )?(?:among|between) Y people(?: equally| evenly)?",
        r"how many (?:groups|sets|boxes) can (?:i|you|we) make (?:from|with) X(?: items| units)? "
        r"with Y (?:in each|per (?:group|set|box))(?: group| set| box)?",
        r"(?:if )?(?:the )?dividend is X and (?:the )?divisor is Y what is the quotient",
        r"use X as (?:the )?dividend and Y as (?:the )?divisor",
        r"how (?:much|many) (?:is |are )?(?:in |per )?each (?:if|when) X(?: items)? (?:is |are )?"
        r"(?:divided|split|shared) (?:equally |evenly )?(?:among|into|between) Y (?:equal )?(?:groups|people|shares|parts)",
        r"X (?:shared|split|divided) (?:equally |evenly )?(?:among|between|into) Y (?:people|equal groups|equal parts)",
    ),
    "reverse_divide": (
        r"(?:how many|count) (?:groups|sets|lots|boxes) of (?:size )?X "
        r"(?:are there in|are in|fit into|fit in|can be made from|can you make from|can i make from) Y"
        r"(?: items| units| in all| altogether)?",
        r"use X as (?:the )?divisor and Y as (?:the )?dividend",
        r"(?:if )?(?:the )?divisor is X and (?:the )?dividend is Y what is the quotient",
        r"if X people (?:split|share) Y (?:equally|evenly) how much does each(?: person)? (?:get|receive)",
        r"how many times (?:is|can) X (?:be )?contained in Y",
        r"how (?:often|many times) (?:does|can|will) X (?:go|fit|divide) (?:in|into) Y",
    ),
}
_EXTRA = {label: re.compile("|".join(patterns)) for label, patterns in _MORE.items()}


def _options(text, a, b):
    pair = _PAIR.fullmatch(text)
    if pair and a != b:
        is_division = pair[1] in ("divide", "quotient of")
        if is_division and "0" in (a, b):
            return Reading("", "zero_divisor", "Please specify a dividend and a nonzero divisor.")
        op = "/" if is_division else "-"
        question = ("Which number should I divide by the other?" if is_division
                    else "Which number should I start with before subtracting?")
        return Reading("", "clarify", question, (f"{a} {op} {b}", f"{b} {op} {a}"))
    either = _ALTERNATIVE.fullmatch(text)
    if either and either[1] != either[2]:
        choices = tuple(f"{a} {_SYMBOLS[verb]} {b}" for verb in either.groups())
        return Reading("", "clarify", "Do you want the sum or the product?", choices)
    return None


def _labels(text):
    # Strip one known question frame, never a free-form prefix or suffix.
    # Reuse the strict reader only on that inner clause. The same structure
    # must be valid independently of numeric values and the network score.
    labels = set()
    inner = _QUESTION.sub("", text)
    for clause in {text, inner}:
        for label, pattern in _EXTRA.items():
            if pattern.fullmatch(clause):
                labels.add(label)
    if inner != text:
        for label, pattern in intent._READERS.items():
            if pattern.fullmatch(inner):
                labels.add(label)
    return labels


def check(model, prompt):
    strict = intent.verify(model, prompt)
    fallback = Reading(strict.expression, strict.reason, strict.explanation)
    if strict.reason not in ("unclear", "order"):
        return fallback
    terms, (a, b) = neural.parse(prompt)
    text = " ".join(terms).replace("#1", "X").replace("#2", "Y")
    text = _END.sub("", _POLITE.sub("", text))
    options = _options(text, a, b)
    if options:
        return options
    if "or" in terms or "whether" in terms:
        return fallback
    labels = _labels(text)
    if len(labels) != 1:
        return fallback
    return confirm(model, prompt, labels.pop(), a, b)


def confirm(model, prompt, label, a, b):
    """Only release the network's own expression after checking both roles."""
    op = _SYMBOLS[label.removeprefix("reverse_")]
    left, right = (b, a) if label.startswith("reverse_") else (a, b)
    if op == "/" and right == "0":
        return Reading("", "zero_divisor", "Division by zero is undefined. Please use a nonzero divisor.")
    proposal = model.predict(prompt)
    if not proposal.expression:
        return Reading("", proposal.reason, intent._EXPLANATIONS[proposal.reason])
    if proposal.label != label or proposal.expression != f"{left} {op} {right}":
        return Reading("", "disagreement", intent._EXPLANATIONS["disagreement"])
    if op == "-":
        explanation = f"The wording starts with {left} and takes away {right}."
    elif op == "/":
        explanation = f"The wording divides {left} by {right}."
    elif op == "+":
        explanation = "The request asks for a sum."
    else:
        explanation = "The request asks for a product."
    return Reading(proposal.expression, "recovered", explanation + " The network agrees.")
