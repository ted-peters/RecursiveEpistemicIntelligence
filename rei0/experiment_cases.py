"""A local practice problem with a reference result independent of the solver."""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import operator
import re


@dataclass(frozen=True)
class Case:
    title: str
    facts: tuple[str, ...]
    prompt: str
    interpretation: str
    expected: str
    required: tuple[str, ...] = ()
    forbidden: tuple[str, ...] = ()
    status: str = "answered"
    exact: bool = False
    boundary: bool = False


def _value(left, op, right):
    """Exact reference via rational arithmetic and a bounded decimal scale."""
    if op == "/" and not right:
        return "Undefined (division by zero)."
    result = {"+": operator.add, "-": operator.sub, "*": operator.mul,
              "/": operator.truediv}[op](Fraction(left), Fraction(right))
    # For inputs up to six digits all terminating results fit in 20 places.
    scaled, rem = divmod(abs(result.numerator) * 10**20, result.denominator)
    if rem or result.denominator == 1:
        return str(result)
    whole, fraction = divmod(scaled, 10**20)
    return ("-" if result < 0 else "") + f"{whole}.{fraction:020d}".rstrip("0")


def arithmetic(rule, round_number):
    """Infer input order from the teacher's examples, independently of expand()."""
    previous = set()
    structure = None
    for example in rule["examples"]:
        words = example["phrase"].removesuffix("?").split()
        positions = [i for i, word in enumerate(words) if word.isdecimal()]
        left, op, right = re.fullmatch(r"(\d+) *([+*/-]) *(\d+)", example["meaning"]).groups()
        order = (words.index(left), words.index(right))
        shape = (tuple(None if word.isdecimal() else word for word in words), order, op)
        if structure is not None and shape != structure:
            return []
        structure = shape
        previous.update((int(left), int(right)))

    # Each round has a separate range. A swapped consecutive pair whose
    # denominator is divisible by 3 guarantees a nonterminating quotient.
    start = 30 * round_number
    a = next(n for n in range(start, start + 20, 3) if {n, n + 1}.isdisjoint(previous))
    b = a + 1
    large = next(n for n in range(1000000 - 8 * round_number + 7, 900000, -1) if n not in previous)
    pairs = [("New inputs", b, a), ("Swapped inputs", a, b), ("Equal inputs", b, b),
             ("Six-digit input", large, b)]
    if 0 not in previous:
        pairs.extend([("Zero first", 0, a), ("Zero second", b, 0)])
    if op == "/":
        power = next(2**i for i in range(2, 20) if 2**i not in previous)
        odd = a if a % 2 else b
        first, second = (odd, power) if order[0] < order[1] else (power, odd)
        pairs.append(("Terminating decimal", first, second))

    result = []
    for title, first, second in pairs:
        inputs = dict(zip(positions, (first, second)))
        x, y = (inputs[pos] for pos in order)
        prompt = " ".join(str(inputs.get(i, word)) for i, word in enumerate(words))
        result.append(Case(title, (), prompt, f"{x} {op} {y}", _value(x, op, y), exact=True))
    return result
