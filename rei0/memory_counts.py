"""Named container counts in the supplied conversation. No implied zeroes."""
from __future__ import annotations

from dataclasses import dataclass
import re

from .quantities import parse_count


_PLURALS = {"box": "boxes", "bin": "bins", "bag": "bags", "jar": "jars", "basket": "baskets",
            "drawer": "drawers", "crate": "crates", "shelf": "shelves", "tray": "trays"}
_CONTAINER = "|".join(_PLURALS)
_PLACES = "|".join(_PLURALS.values())
_SINGULAR = {plural: singular for singular, plural in _PLURALS.items()}
# "Each box holds ten mugs" describes a capacity, not a named box.
_NAME = (r"(?!(?:each|every|any|an?|the|one|some|another|either|neither|this|that|my|your|"
         r"our|their|his|her|which|what|other|both|no|all|per|next|same)\b)"
         r"[a-z0-9][a-z0-9-]{0,23}")
_PLACE = rf"(?:{_NAME} (?:{_CONTAINER})|(?:{_CONTAINER}) (?:a|{_NAME}))"
_ITEM = r"[a-z][a-z-]{0,30}"
_AMOUNT = r"(?:[0-9]{1,6}|[a-z]{1,10})"
_COUNT = re.compile(
    rf"(?:the )?({_PLACE}) (now )?(?:has|holds|contains) (now )?(?:exactly )?({_AMOUNT}) ({_ITEM})"
    rf"(?:,? not {_AMOUNT}(?: \5)?)?(?: now)?")
_IN = re.compile(rf"(?:there (?:is|are) )?({_AMOUNT}) ({_ITEM}) (?:are |is )?in (?:the )?({_PLACE})")
_UNCERTAIN = re.compile(rf"(?:the )?({_PLACE}) (?:now )?(?:has|holds|contains) "
                        rf"(some|several|many|a few|(?:about|around|at least|at most) {_AMOUNT}) ({_ITEM})")
_CHANGE = re.compile(
    rf"i (?:added|put) ({_AMOUNT}) (?:more )?({_ITEM}) (?:in|into|to) (?:the )?({_PLACE})"
    rf"|i (?:took|removed) ({_AMOUNT}) ({_ITEM}) (?:from|out of) (?:the )?({_PLACE})")
_LOOKUP = re.compile(rf"how many ({_ITEM}) (?:(?:are (?:there )?)?in (?:the )?({_PLACE})"
                     rf"|does (?:the )?({_PLACE}) (?:have|hold|contain))(?: now)?")
_DIFFERENCE = re.compile(rf"how many (more|fewer) ({_ITEM}) (?:are in|does) (?:the )?({_PLACE})"
                         rf"(?: have)? than (?:in )?(?:the )?({_PLACE})(?: (?:has|does))?")
_COMPARE = re.compile(rf"which ({_CONTAINER}) (?:has|holds|contains) (?:the )?(more|most|fewer|fewest) ({_ITEM})")
_TOTAL = re.compile(
    rf"how many ({_ITEM}) (?:are (?:there )?|do (?:i|we) have )?(?:in total|altogether|in all|"
    rf"(?:in|across) (?:the )?(both|all) (?:the )?({_PLACES})(?: combined| altogether| in total)?)"
    rf"|what(?:'s| is) the (?:new |current )?total(?: (?:number of |of )?({_ITEM}))?")
_DIRECTION = {"more": "greater", "most": "most", "fewer": "lesser", "fewest": "fewest"}
_TOGETHER = r"(?: combined| altogether| together| in total| in all)?"
_NAMED_TOTAL = re.compile(
    rf"(?:how many ({_ITEM}) (?:are (?:there )?|do (?:i|we) have )?(?:in total |altogether )?"
    rf"|what(?:'s| is) the (?:new |current |combined )?total(?: (?:number of |of )?({_ITEM}))? )"
    rf"(?:in|across|between) (.+?){_TOGETHER}")
_NAMED_ACTIVE = re.compile(rf"how many ({_ITEM}) do (.+) (?:have|hold|contain){_TOGETHER}")
_NAMED_COMPARE = re.compile(
    rf"which(?: ({_CONTAINER})| one)? (?:has|holds|contains) (?:the )?(more|most|fewer|fewest) "
    rf"({_ITEM})[,:]? (.+)")


@dataclass(frozen=True)
class Stock:
    place: str
    unit: str

    @property
    def label(self):
        return f"{self.unit} in the {self.place}"

    @property
    def container(self):
        return next(word for word in self.place.split() if word in _PLURALS)


def stock_label(label):
    """Read a canonical container label, even if its count isn't known yet."""
    if match := re.fullmatch(rf"({_ITEM}) in the ({_PLACE})", label):
        return Stock(match[2], match[1])


def saved_stock(label, value):
    """Reconstruct only a valid, named, canonical whole-item count."""
    key = stock_label(label)
    if key and re.fullmatch(r"0|[1-9][0-9]{0,5}", value):
        parsed = statement(f"the {key.place} has {value} {key.unit}")
        if parsed and parsed[0].label == label:
            return parsed[0]


def canonical_unit(item, number):
    if number == 1 and not item.endswith("s"):
        item += "es" if item.endswith(("x", "z", "ch", "sh")) else "s"
    return item


def _stock(place, item, number):
    return Stock(place, canonical_unit(item, number))


def noun(number, unit):
    if number != 1 or not unit.endswith("s"):
        return unit
    return unit[:-2] if unit.endswith(("xes", "ches", "shes", "zes")) else unit[:-1]


def statement(text):
    """Return the stock key, quantity, and whether the user marked a revision."""
    if match := _COUNT.fullmatch(text):
        place, now, also_now, amount, item = match.groups()
        revision = bool(now or also_now or " not " in text or text.endswith(" now"))
    elif match := _IN.fullmatch(text):
        amount, item, place = match.groups()
        revision = False
    else:
        return None
    number = 0 if amount == "no" else parse_count(amount)
    if number is not None and item not in {"more", "less", "fewer", "left", "each", "extra", "missing"}:
        return _stock(place, item, number), str(number), revision


def change(text):
    if match := _CHANGE.fullmatch(text):
        increment = match[1] is not None
        amount, item, place = match.groups()[:3] if increment else match.groups()[3:]
        number = parse_count(amount)
        if number is not None:
            return _stock(place, item, number), number if increment else -number


def uncertain_stock(text):
    if match := _UNCERTAIN.fullmatch(text):
        return Stock(match[1], match[3]), match[2]


def clarified_amount(text, key):
    if match := re.fullmatch(rf"({_AMOUNT})(?: ({_ITEM}))?", text):
        amount = parse_count(match[1])
        if amount is not None and (not match[2] or _stock(key.place, match[2], amount) == key):
            return str(amount)


_SHORT_COUNT = re.compile(rf"(?:the )?({_PLACE})(?: (?:has|contains|holds)|,) ({_AMOUNT}(?: {_ITEM})?)"
                          rf"|(?:there (?:are|is) )?({_AMOUNT}(?: {_ITEM})?) in (?:the )?({_PLACE})")
_SHORT_INTRO = re.compile(r"^(?:(?:it|the other one) (?:has|contains|holds) |it's |there are |exactly )")
_COUNT_LIKE = re.compile(r"(?:(?:about|around|maybe|roughly|at least|at most) )?"
                         r"(?:[-+]?\d+(?:\.\d+)?|[a-z]+)(?: [a-z-]+)?")


def contextual_amount(text, key):
    """Short answers can omit the unit. Retain any explicitly named container."""
    if match := _SHORT_COUNT.fullmatch(text):
        key = Stock(match[1] or match[4], key.unit)
        text = match[2] or match[3]
    else:
        text = _SHORT_INTRO.sub("", text)
        if key.place.endswith(" " + key.container):
            name = re.escape(key.place.split()[0])
            text = re.sub(rf"^(?:the )?{name} one (?:has|contains|holds) ", "", text)
    amount = "0" if text == "no " + key.unit else clarified_amount(text, key)
    if amount is not None:
        return key, amount


def looks_like_amount(text):
    """A short numeric answer with the wrong unit or precision can be retried."""
    text = _SHORT_INTRO.sub("", text)
    return bool(_COUNT_LIKE.fullmatch(text) and (re.search(r"\d", text) or
                any(parse_count(word) is not None for word in text.split())))


@dataclass(frozen=True)
class Request:
    operation: str
    keys: tuple[Stock, ...]
    clarification: str = ""
    choice: str = ""
    # An item choice inside a named pair keeps both places, including any
    # place where the selected item count hasn't been supplied yet.
    scope: tuple[str, ...] = ()

    def calculate(self, values):
        """All operands have current, unambiguous values in the same unit."""
        unit = self.keys[0].unit
        if self.operation == "total":
            result = sum(values)
            equation = " + ".join(map(str, values)) + f" = {result}"
            return f"The recorded total is {result} {noun(result, unit)}.", equation
        if self.operation == "difference":
            first, second = self.keys
            a, b = values
            gap = abs(a - b)
            if gap:
                detail = (f"The {first.place} has {a} {noun(a, unit)} "
                          f"and the {second.place} has {b} {noun(b, unit)}.")
            else:
                detail = f"The {first.place} and the {second.place} tie at {a} {noun(a, unit)} each."
            return f"The difference is {gap} {noun(gap, unit)}. {detail}", f"{max(a, b)} − {min(a, b)} = {gap}"
        if self.operation in ("more", "fewer"):
            first, second = self.keys
            a, b = values
            if a == b:
                answer = f"Neither has more. Both have {a} {noun(a, unit)}."
            else:
                relation = "more" if a > b else "fewer"
                answer = f"The {first.place} has {abs(a-b)} {relation} {noun(abs(a-b), unit)} than the {second.place}."
            return answer, f"{max(a, b)} − {min(a, b)} = {abs(a-b)}"
        largest = self.operation in ("most", "greater")
        best = (max if largest else min)(values)
        winners = [k.place for k, n in zip(self.keys, values) if n == best]
        if len(winners) > 1:
            answer = f"Tie at {best} {noun(best, unit)} each for the " + " and the ".join(winners) + "."
        elif self.operation in ("greater", "lesser"):
            answer = f"The {winners[0]} has {'more' if largest else 'fewer'}, with {best} {noun(best, unit)}."
        else:
            answer = f"The {winners[0]} has {'the most' if largest else 'the fewest'} with {best} {noun(best, unit)}."
        return answer, f"{'max' if largest else 'min'}({', '.join(map(str, values))}) = {best}"


def _named_pair(scope):
    """Expand shared nouns without guessing a place from a partial match."""
    if match := re.fullmatch(rf"(?:the )?({_PLACE}) (?:and|or) (?:the )?({_PLACE})", scope):
        return match.groups()
    if match := re.fullmatch(rf"(?:the )?({_NAME}) (?:and|or) (?:the )?({_NAME}) ({_PLACES})", scope):
        return tuple(f"{name} {_SINGULAR[match[3]]}" for name in (match[1], match[2]))
    # "Blue or red box" names alternatives. "Blue and red box" can be a single box.
    if match := re.fullmatch(rf"(?:the )?({_NAME}) or (?:the )?({_NAME}) ({_CONTAINER})", scope):
        return tuple(f"{name} {match[3]}" for name in (match[1], match[2]))
    if match := re.fullmatch(rf"(?:the )?({_PLACES}) (a|{_NAME}) (?:and|or) (a|{_NAME})", scope):
        return tuple(f"{_SINGULAR[match[1]]} {name}" for name in (match[2], match[3]))


def _pair_request(operation, unit, places, keys, container=None):
    """Resolve only the two requested counts, including missing operands."""
    if places[0] == places[1]:
        return Request(operation, (), "Which two distinct containers should I use?")
    if not unit:
        units = {key.unit for key in keys if key.place in places}
        if len(units) > 1:
            scoped = tuple(key for key in keys if key.place in places)
            return Request(operation, scoped, "Which item should I total?", "item", places)
        if not units:
            return Request(operation, (), "Which item should I total?")
        unit = next(iter(units))
    chosen = tuple(Stock(place, unit) for place in places)
    if container and any(key.container != container for key in chosen):
        return Request(operation, (), f"Which two {_PLURALS[container]} should I compare?")
    missing = [key.place for key in chosen if key not in keys]
    if missing:
        if len(missing) == 1:
            return Request(operation, chosen, f"How many {unit} are in the {missing[0]}?")
        return Request(operation, chosen, f"Please give the {unit} count for each container separately.")
    return Request(operation, chosen)


def request(text, keys, *, saved_only=(), clarify_named=False):
    if match := _LOOKUP.fullmatch(text):
        return Request("recall", (Stock(match[2] or match[3], match[1]),))
    if match := _DIFFERENCE.fullmatch(text):
        return _pair_request(match[1], match[2], (match[3], match[4]), keys)
    if not keys and not clarify_named:
        return None
    if match := _NAMED_TOTAL.fullmatch(text) or _NAMED_ACTIVE.fullmatch(text):
        *items, scope = match.groups()
        if places := _named_pair(scope):
            if " or " in scope:
                return Request("total", (), "Which containers should I add together?")
            return _pair_request("total", items[0] or items[-1], places, keys)
    if match := _NAMED_COMPARE.fullmatch(text):
        if places := _named_pair(match[4]):
            return _pair_request(_DIRECTION[match[2]], match[3], places, keys, match[1])
    if not keys:
        return None
    if match := _COMPARE.fullmatch(text):
        container, direction, unit = match.groups()
        operation = _DIRECTION[direction]
        both = direction in ("more", "fewer")
    elif match := _TOTAL.fullmatch(text):
        item, scope, plural, other = match.groups()
        operation, unit, both = "total", item or other, scope == "both"
        container = _SINGULAR.get(plural)
        if not unit:
            units = {key.unit for key in keys}
            if len(units) > 1:
                return Request(operation, tuple(keys), "Which item should I total?", "item")
            unit = next(iter(units))
    else:
        return None
    # A different item in a different saved conversation is not a missing
    # operand for this question. Keep all containers mentioned in this chat.
    places = dict.fromkeys(key.place for key in keys if (not container or key.container == container)
                           and (key not in saved_only or key.unit == unit))
    chosen = tuple(Stock(place, unit) for place in places)
    if both and len(chosen) != 2:
        return Request(operation, chosen, "Which two containers should I use?",
                       "pair" if len(chosen) > 2 else "")
    if not chosen or (operation != "total" and len(chosen) < 2):
        return Request(operation, chosen, f"Which containers should I use for the {unit} count?")
    return Request(operation, chosen)
