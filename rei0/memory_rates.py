"""Read explicit transfer and handling rates for a single distribution offer.

All arithmetic uses whole cents or seconds. A rate is never a stock count or
a profile setting. Never guess a missing rate or combine cost and duration.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from . import memory_counts as counts
from .memory_hypothetical import Blocked
from .quantities import parse_count


# Even with five full containers, totals stay exact in the JS audit view.
_MAX = 999_999_999
_NUMBER = r"(?:[0-9]{1,16}(?:\.[0-9]{1,4})?|\.[0-9]{1,4}|[a-z]{1,10})"
_AMOUNT = re.compile(rf"(\$)?({_NUMBER})(?: ?(dollars?|usd|cents?|¢|hours?|hrs?|minutes?|mins?|seconds?|secs?))?")
_PER = re.compile(rf"(.+?) (?:per|for each|a|an) ({counts._ITEM})(?: moved)?")
_EACH = re.compile(rf"(?:each|every|one|a|an) ({counts._ITEM})(?: moved)? (takes|costs|is) (.+)")
_BASIS = (r"(?:\bper {noun}\b|\b(?:each|every|one|a|an) {noun}(?: moved)? "
          r"(?:costs|takes|is(?= (?:[\d.$¢]|[a-z]+ (?:hours?|minutes?|seconds?|dollars?|cents?)\b))) "
          r"|(?:\d|¢|dollars?|cents?|hours?|minutes?|seconds?) (?:for each|a|an) {noun}\b)")
_TRANSFER = re.compile(_BASIS.format(noun=r"(?:trip|transfer|move)"))
_ITEM = re.compile(_BASIS.format(noun=r"(?:item|unit)"))
_DIMENSION = re.compile(r"(?:which (?:plan|option|one) (?:is (?:the )?|would be )?"
                        r"|which is (?:the )?)(faster|fastest|cheaper|cheapest|quicker|quickest|"
                        r"costs less|takes less time)(?: (?:at|with|if|assuming) (.+))?")
_QUERY = re.compile(r"(?:compare|estimate|calculate|show)(?: the| both)? "
                    r"(costs?|times?|durations?)(?: (?:at|with|if|assuming) (.+))?")
_TOTAL = re.compile(r"how (much|long) (?:would|will|does) (?:each|either|this|the) plan "
                    r"(cost|take)(?: (?:at|with|if|assuming) (.+))?")
_CHANGE = re.compile(r"(?:what if|what about|now use|use|try|at|with|if) (.+)")
_PREFIX = re.compile(r"(.+?)[.,:] ((?:how|can|could) .+)")
# A requirement like "red ends up with at least 2" belongs to the goal.
_SUFFIX = re.compile(r"((?:how|can|could) .+?),? ((?:at|(?<!ends up )with|if|assuming) "
                     r"(?!least |most |(?:i|we) can ).+)")
_HELP = ("Please ask for the plan again and include both rates, for example “at $1 per transfer and "
         "$2 per item” or “at 2 minutes per transfer and 30 seconds per item”. "
         "Use nonnegative amounts that convert to whole cents or seconds.")


def _quantity(text, *, maximum=_MAX):
    match = _AMOUNT.fullmatch(text)
    if not match:
        return None
    dollar, number, unit = match.groups()
    if dollar:
        if unit or number.isalpha():
            return None
        unit = "dollar"
    if not unit:
        return None
    unit = unit.rstrip("s")
    whole, _, fraction = number.partition(".")
    value = parse_count(whole or "0")
    if value is None:
        return None
    money = unit in ("dollar", "usd", "cent", "¢")
    factor = {"hour": 3600, "hr": 3600, "minute": 60, "min": 60, "dollar": 100, "usd": 100}.get(unit, 1)
    if money and len(fraction) > (2 if factor == 100 else 0):
        return None
    extra, remainder = divmod(int(fraction or "0") * factor, 10 ** len(fraction))
    amount = value * factor + extra
    if remainder or amount > maximum:
        return None
    return ("cents" if money else "seconds"), amount


def _rate(clause, item):
    verb = None
    if match := _PER.fullmatch(clause):
        value, target = match.groups()
    elif match := _EACH.fullmatch(clause):
        target, verb, value = match.groups()
    else:
        return None
    if target in ("transfer", "trip", "move"):
        key = "per_transfer"
    elif target in ("item", "unit", counts.noun(1, item)):
        key = "per_item"
    else:
        return None
    if not (quantity := _quantity(value)):
        return None
    unit, amount = quantity
    if verb in ("costs", "takes") and (verb == "costs") != (unit == "cents"):
        return None
    return key, unit, amount


@dataclass(frozen=True)
class Request:
    body: str
    dimension: str | None = None
    update: bool = False

    def resolve(self, item, previous=None):
        unit = self.dimension
        values = {}
        if not self.body and previous and previous.unit == unit:
            return previous
        parts = re.split(r",? and |, | plus | \+ ", self.body)
        if len(parts) not in (1, 2):
            return Blocked(_HELP)
        for clause in parts:
            if not (rate := _rate(clause, item)):
                return Blocked(_HELP)
            key, kind, value = rate
            if key in values or (unit and unit != kind):
                return Blocked(_HELP)
            unit, values[key] = kind, value
        if len(values) < 2:
            # Only an explicit change may reuse the other rate. A new
            # question must supply both, even when a prior offer exists.
            if not self.update or not previous or previous.unit != unit:
                return Blocked(_HELP)
            values.setdefault("per_transfer", previous.per_transfer)
            values.setdefault("per_item", previous.per_item)
        return Rates(unit, **values)


def request(text, *, active=False, item=None):
    """Recognize an entire rate question, keeping ordinary comparisons general."""
    if _PREFIX.fullmatch(text):
        return None
    body, dimension = text, None
    if match := _DIMENSION.fullmatch(text) or _QUERY.fullmatch(text):
        qualifier, body = match.groups()
        dimension = "cents" if qualifier.startswith(("cheap", "cost")) else "seconds"
    elif match := _TOTAL.fullmatch(text):
        qualifier, verb, body = match.groups()
        if (verb == "cost") != (qualifier == "much"):
            return None
        dimension = "cents" if verb == "cost" else "seconds"
    if not body:
        return Request("", dimension) if active else None
    change = _CHANGE.fullmatch(text)
    if not (_TRANSFER.search(body) or (active and _ITEM.search(body))):
        # A named item can update a single rate. During replay of an expired
        # plan we may no longer know its name, but still filter the old reply.
        if not active or not change:
            return None
        clause = change[1].removesuffix(" instead")
        if each := _EACH.fullmatch(clause):
            target, _, value = each.groups()
        elif per := _PER.fullmatch(clause):
            value, target = per.groups()
        else:
            return None
        if (item and target != counts.noun(1, item)) or not _quantity(value):
            return None
    if dimension:
        return Request(body, dimension)
    if change:
        return Request(change[1].removesuffix(" instead"), update=text.startswith(
            ("what if ", "what about ", "now use ", "use ")))
    first = text.split(" ", 1)[0]
    if text.startswith(("each ", "every ", "one ", "a ", "an ", "$")) or (
            re.fullmatch(_NUMBER, first) and (not first.isalpha() or parse_count(first) is not None)):
        return Request(text)


def split(text):
    """Allow rates either before or after a complete inventory question."""
    if match := _PREFIX.fullmatch(text):
        if _TRANSFER.search(match[1]):
            return match[2], Request(re.sub(r"^(?:at|with|if|assuming) ", "", match[1]))
    if match := _SUFFIX.fullmatch(text):
        if unconfirmed(match[2]):
            return match[1], Request(match[2].split(" ", 1)[1])
    return text, None


def unconfirmed(text):
    return _ITEM.search(text) or _TRANSFER.search(text)


def display(unit, amount):
    if unit == "cents":
        return f"${amount // 100}.{amount % 100:02d}"
    hours, rest = divmod(amount, 3600)
    minutes, seconds = divmod(rest, 60)
    return " ".join(f"{n} {counts.noun(n, u)}" for n, u in
                    ((hours, "hours"), (minutes, "minutes"), (seconds, "seconds")) if n) or "0 seconds"


def preferences(size):
    """The direct planner always returns two endpoints. A detour may add intermediate options."""
    return ("transfers", *(f"route_{n}" for n in range(2, size)), "items")


@dataclass(frozen=True)
class Rates:
    unit: str
    per_transfer: int
    per_item: int

    def estimate(self, shortest, lightest, middle=()):
        """For a complete graph the endpoints suffice under the five-container bound.

        With a trip capacity, see memory_capacity.allocate for the one-trip
        bound. Otherwise a shortest plan of t transfers touches at most min(2t, 5)
        containers. All other counts already fit their bounds. Rebalancing
        just this set attains minimum movement in at most min(2t, 5)-1
        transfers (at most t+1 for t >= 1). Thus no intermediate step count
        can beat both endpoints for any pair of nonnegative uniform rates.
        """
        totals = [len(route.moves) * self.per_transfer + route.amount * self.per_item
                  for route in (shortest, *middle, lightest)]
        first, second = sorted(totals)[:2]
        winner = preferences(len(totals))[totals.index(first)]
        return dict(unit=self.unit, per_transfer=self.per_transfer, per_item=self.per_item,
                    totals=totals, savings=second - first, best=winner if first != second else "tie")

    def describe(self, estimate, shortest, lightest, item, middle=()):
        def show(amount):
            return display(self.unit, amount)

        def summary(route):
            trips = len(route.moves)
            return (f"({trips} {counts.noun(trips, 'transfers')}, "
                    f"{route.amount} {counts.noun(route.amount, item)})")

        verb = "costs" if self.unit == "cents" else "takes"
        rates = f"At {show(self.per_transfer)} per transfer and {show(self.per_item)} per item"
        if middle:
            values = estimate["totals"]
            winner = values.index(min(values)) + 1
            reason = (f"It saves {show(estimate['savings'])} over the next best option."
                      if estimate["savings"] else "It has the fewest transfers among the tied options.")
            lines = [f"{rates}, I recommend route {winner}. {reason}"]
            for n, route in enumerate((shortest, *middle, lightest), 1):
                lines.append(f"Route {n} {summary(route)} {verb} {show(values[n-1])}.")
            return "\n".join(lines)
        first, second = estimate["totals"]
        if shortest == lightest:
            status = "No move is needed." if not shortest.moves else "Both priorities agree."
            return f"{status} {rates}, the same plan {verb} {show(first)} {summary(shortest)}."
        if first == second:
            conclusion = f"The plans tie at {show(first)}. I chose fewer transfers to break the tie."
        else:
            winner = "Moving fewer items" if first > second else "Making fewer transfers"
            conclusion = f"{winner} saves {show(estimate['savings'])}."
        totals = (f"{rates}, making fewer transfers {verb} {show(first)} {summary(shortest)} "
                  f"and moving fewer items {verb} {show(second)} {summary(lightest)}.")
        # A detour can change the gap. Only quote the one-transfer threshold
        # when it is exact in the same units as the supplied rate.
        threshold = (shortest.amount - lightest.amount) * self.per_item
        boundary = ""
        if threshold and first != second and len(lightest.moves) == len(shortest.moves) + 1:
            boundary = (f"\nAt this item rate, the plans tie at {show(threshold)} per transfer. "
                        "Below that, move fewer items. Above it, make fewer transfers.")
        return f"{conclusion} {totals}{boundary}"
