"""Turn verified, exact calculations into readable sentences and explanations."""
from fractions import Fraction
import operator

from .arithmetic import _display


_OPS = {
    "+": (operator.add, "Adding {left} and {right} gives {value}."),
    "-": (operator.sub, "Subtracting {right} from {left} gives {value}."),
    "*": (operator.mul, "Multiplying {left} by {right} gives {value}."),
    "/": (operator.truediv, "Dividing {left} by {right} gives {value}."),
}


def _conversion(calc, explain):
    value, unit, amount, factor = (calc.get(k) for k in ("value", "unit", "amount", "factor"))
    source = {("minutes", 60): "hour", ("seconds", 3600): "hour",
              ("seconds", 60): "minute"}.get((unit, factor))
    if (not source or type(value) is not int or type(amount) is not int or amount < 0
            or amount * factor != value):
        return None
    span = f"{amount} {source}" + ("" if amount == 1 else "s")
    text = f"{span} {'equals' if amount == 1 else 'equal'} {value} {unit}."
    if explain:
        text = f"Each {source} has {factor} {unit}, so {amount} × {factor} = {value} {unit}."
    return text


def _equation(calc, explain):
    symbol = calc.get("operator")
    if symbol not in _OPS:
        return None
    function, sentence = _OPS[symbol]
    try:
        a, b = Fraction(calc["left"]), Fraction(calc["right"])
    except (ValueError, KeyError, TypeError, ZeroDivisionError):
        return None
    left, right = _display(a), _display(b)
    if not left or not right:
        return None
    if symbol == "/" and not b:
        if calc.get("value") != "Undefined (division by zero).":
            return None
        if not explain:
            return f"Dividing {left} by zero is undefined."
        reason = ("Any number times zero is zero, so there is no unique quotient." if not a
                  else f"No number multiplied by zero equals {left}.")
        return f"Dividing {left} by zero is undefined. {reason}"
    value = _display(function(a, b))
    if not value or calc.get("value") != value:
        return None
    if explain:
        # Parentheses keep a fraction or negative operand unambiguous.
        x, y = (f"({s})" if "/" in s or s.startswith("-") else s for s in (left, right))
        intro = {"+": "I added the two values", "-": f"I subtracted {right} from {left}",
                 "*": "I multiplied the two values", "/": f"I divided {left} by {right}"}[symbol]
        return f"{intro}, so {x} {symbol} {y} = {value}."
    return sentence.format(left=left, right=right, value=value)


def render(audit, explain, sources):
    calc = audit.get("calculation")
    if not isinstance(calc, dict) or audit.get("execution_mode") != "local_arithmetic":
        return None
    if audit.get("stop_reason") == "time_conversion":
        text, kind = _conversion(calc, explain), "conversion"
    else:
        text, kind = _equation(calc, explain), "arithmetic"
    if not text:
        return None
    return dict(kind=kind, text=text, source_turns=sources, saved_sources=[])
