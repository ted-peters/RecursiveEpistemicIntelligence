"""Evaluate exact arithmetic expressions and references to earlier chat results."""

from dataclasses import dataclass, field
from fractions import Fraction
import operator
import re

from .quantities import parse_count


_UNSIGNED = r"(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)"
_DECIMAL = rf"[+-]?{_UNSIGNED}"
_SYMBOLS = re.compile(rf"({_DECIMAL})\s*([+*/x-])\s*({_DECIMAL})")
_WORDS = re.compile(r"(.+?) (plus|minus|times|multiplied by|divided by|[+*/x-]) (.+)")
_OPERATORS = {"plus": "+", "minus": "-", "times": "*", "multiplied by": "*", "x": "*", "divided by": "/"}
_CALCULATE = {"+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv}
_IMPERATIVES = {"add": (" and ", "+"), "subtract": (" from ", "-"),
                "multiply": (" by ", "*"), "divide": (" by ", "/")}
_UNDEFINED = "Undefined (division by zero)."
_ORDINALS = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh")
_IMPLICIT_REFERENCE = {"it", "that", "the result", "the answer", "that result", "that answer"}
_POSITION = re.compile(r"(?:the )?(" + "|".join((*_ORDINALS, "last", "latest")) + r")(?: one| result| answer)?")
_PAIR_REQUEST = re.compile(r"(add|subtract|multiply|divide) (them|both(?: answers| results)?|"
                           r"(?:these|those|the) two(?: answers| results)?)(?: together)?")
_PAIR_QUESTIONS = {
    "+": "Which two results should I add? Choose two of the earlier results by position.",
    "*": "Which two results should I multiply? Choose two of the earlier results by position.",
    "-": "Which result should I start with, and which should I subtract? Give them in that order.",
    "/": "Which result should I divide by which? Give the numerator first and the denominator second.",
}
_MAX_REPLY_CHARS = 3000
_INTEGER_LIMIT = 10 ** _MAX_REPLY_CHARS


def _under_hundred(text):
    if not re.fullmatch(r"[a-z]+(?:[ -][a-z]+)?", text):
        return None
    words = text.replace("-", " ").split()
    first = parse_count(words[0])
    if len(words) == 1:
        return first
    ones = parse_count(words[1])
    if first is not None and first >= 20 and first % 10 == 0 and ones is not None and 1 <= ones <= 9:
        return first + ones
    return None


def _number(text):
    if re.fullmatch(_DECIMAL, text):
        return Fraction(text)
    sign = -1 if text.startswith(("negative ", "minus ")) else 1
    if sign < 0:
        text = text.split(" ", 1)[1]
        if re.fullmatch(_UNSIGNED, text):
            return -Fraction(text)
    value = _under_hundred(text)
    return None if value is None else Fraction(sign * value)


def _parts(text):
    verb, _, rest = text.partition(" ")
    if verb in ("double", "halve"):
        return rest, "*" if verb == "double" else "/", "2"
    if verb in _IMPERATIVES:
        separator, symbol = _IMPERATIVES[verb]
        left, found, right = rest.partition(separator)
        if verb == "add" and not found:
            left, found, right = rest.partition(" to ")
        if found:
            return (right, symbol, left) if verb == "subtract" else (left, symbol, right)
    elif match := _SYMBOLS.fullmatch(text) or _WORDS.fullmatch(text):
        return match.groups()
    return None


def _display(number):
    # Reusing large results can produce more digits than a chat turn can hold.
    if abs(number.numerator) >= _INTEGER_LIMIT or number.denominator >= _INTEGER_LIMIT:
        return None
    if number.denominator == 1:
        return str(number.numerator)
    # A reduced fraction has a finite decimal exactly when its denominator
    # divides a power of ten. Keep the fraction when the decimal repeats.
    remaining = number.denominator
    places = 0
    for prime in (2, 5):
        count = 0
        while remaining % prime == 0:
            remaining //= prime
            count += 1
        places = max(places, count)
    if remaining != 1:
        return str(number)
    if places + len(str(abs(number.numerator) // number.denominator)) + 2 > _MAX_REPLY_CHARS:
        # Keep long chained results exact and within the chat turn limit when possible.
        return str(number)
    scale = 10 ** places
    whole, decimal = divmod(abs(number.numerator) * scale // number.denominator, scale)
    sign = "-" if number < 0 else ""
    return f"{sign}{whole}.{decimal:0{places}d}"


def _expression_text(text):
    if len(text) > 300:
        return None
    text = " ".join(text.casefold().split()).translate(str.maketrans({"×": "*", "÷": "/", "−": "-", "’": "'"}))
    text = re.sub(r"^(?:now|then) ", "", text)
    text = re.sub(r"^(?:what is|what's|how much is|calculate|compute|evaluate) ", "", text)
    return text.removesuffix("?").removesuffix(".")


def _calculate(a, symbol, b, **provenance):
    if a is None or b is None or (symbol == "/" and b == 0):
        value = _UNDEFINED
    else:
        value = _display(_CALCULATE[symbol](a, b))
        if value is None or len(value) > _MAX_REPLY_CHARS:
            return None
    return {"value": value, "left": "undefined" if a is None else str(a),
            "operator": symbol, "right": "undefined" if b is None else str(b), **provenance}


def arithmetic_answer(text):
    """Return an audited result only when both operands are explicit."""
    return ArithmeticContext().answer(text, 1)


@dataclass(frozen=True)
class _Result:
    answer_turn: int
    value: str

    def number(self):
        return None if self.value == _UNDEFINED else Fraction(self.value)


@dataclass(frozen=True)
class _Followup:
    symbol: str
    other: Fraction
    reference_on_left: bool
    request_turn: int

    def apply(self, source):
        value = source.number()
        left, right = (value, self.other) if self.reference_on_left else (self.other, value)
        return _calculate(left, self.symbol, right, source_answer_turn=source.answer_turn, request_turn=self.request_turn)


@dataclass(frozen=True)
class _Pair:
    symbol: str
    request_turn: int

    def apply(self, left, right):
        return _calculate(left.number(), self.symbol, right.number(),
                          source_answer_turns=[left.answer_turn, right.answer_turn], request_turn=self.request_turn)


@dataclass
class ArithmeticContext:
    results: list[_Result] = field(default_factory=list)
    pending: _Followup | _Pair | None = None

    def confirm(self, calculation, reply, turn):
        """Bind a prior result only when the transcript contains the recomputed answer."""
        if reply.removesuffix(".") != calculation["value"].casefold().removesuffix("."):
            return False
        if self.pending is None:
            self.results.append(_Result(turn, calculation["value"]))
        return True

    def _selection(self, label, *, allow_value=False):
        if match := _POSITION.fullmatch(label):
            position = match[1]
            if position in ("last", "latest"):
                return self.results[-1]
            index = _ORDINALS.index(position)
            return self.results[index] if index < len(self.results) else None
        if allow_value:
            matches = [entry for entry in self.results if label.removeprefix("the ") == entry.value]
            if len(matches) == 1:
                return matches[0]
        return None

    def _reference(self, text):
        if text in _IMPLICIT_REFERENCE or text in ("the previous result", "the previous answer"):
            return self.results[-1]
        return self._selection(text)

    def _resolve_choice(self, operation, choice):
        if isinstance(operation, _Pair):
            if operation.symbol == "-" and " from " in choice:
                labels = choice.split(" from ")[::-1]
            elif operation.symbol == "/" and " by " in choice:
                labels = re.split(r" (?:divided )?by ", choice)
            else:
                labels = re.split(r" (?:and|then) |,\s*", choice)
            if len(labels) == 2:
                left, right = (self._selection(label, allow_value=True) for label in labels)
                if left and right and left.answer_turn != right.answer_turn:
                    return operation.apply(left, right)
        elif source := self._selection(choice, allow_value=True):
            return operation.apply(source)
        return None

    def _clarify_pair(self, operation):
        self.pending = operation
        return {"value": _PAIR_QUESTIONS[operation.symbol], "request_turn": operation.request_turn,
                "operator": operation.symbol, "candidate_answer_turns": [entry.answer_turn for entry in self.results]}

    def _collective(self, match, turn):
        if len(self.results) < 2 or (len(self.results) > 2 and match[2] == "them"):
            return None
        symbol = _IMPERATIVES[match[1]][1]
        operation = _Pair(symbol, turn)
        if symbol in ("+", "*") and len(self.results) == 2:
            return operation.apply(*self.results)
        return self._clarify_pair(operation)

    def answer(self, text, turn):
        if self.pending is not None:
            operation, self.pending = self.pending, None
            choice = text.strip().casefold().removesuffix(".").removeprefix("use ")
            if result := self._resolve_choice(operation, choice):
                return {**result, "selection_turn": turn}

        expression = _expression_text(text)
        if not expression:
            return None
        if match := _PAIR_REQUEST.fullmatch(expression):
            return self._collective(match, turn)
        parts = _parts(expression)
        if parts is None:
            return None
        left, symbol, right = parts
        symbol = _OPERATORS.get(symbol, symbol)
        a, b = _number(left), _number(right)
        if a is not None and b is not None:
            return _calculate(a, symbol, b)
        if not self.results:
            return None
        if a is None and b is None:
            operation = _Pair(symbol, turn)
            if len(self.results) > 1 and left in _IMPLICIT_REFERENCE and right in _IMPLICIT_REFERENCE:
                return self._clarify_pair(operation)
            left_source = self._reference(left)
            right_source = left_source if right == "itself" else self._reference(right)
            if left_source and right_source:
                return operation.apply(left_source, right_source)
            return None
        reference = left if a is None else right
        operation = _Followup(symbol, b if a is None else a, a is None, turn)
        if source := self._reference(reference):
            return operation.apply(source)
        if reference in ("one of those results", "one of the results", "one of them"):
            if len(self.results) == 1:
                return operation.apply(self.results[0])
            self.pending = operation
            labels = [f"the {ordinal}" for ordinal in _ORDINALS[:len(self.results)]]
            options = [f"{label} ({entry.value})" for label, entry in zip(labels, self.results)]
            if sum(map(len, options)) + 50 > _MAX_REPLY_CHARS:
                options = labels
            question = "Which result do you mean, " + ", ".join(options[:-1]) + " or " + options[-1] + "?"
            return {"value": question, "request_turn": turn, "operator": symbol,
                    "candidate_answer_turns": [entry.answer_turn for entry in self.results]}
        return None
