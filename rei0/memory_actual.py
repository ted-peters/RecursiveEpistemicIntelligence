"""Read the reported result of one trip without changing inventory facts."""
from __future__ import annotations

from dataclasses import dataclass, replace
import re

from . import memory_counts as counts
from . import memory_rates as rates
from .memory_capacity import MAX_TRIPS
from .memory_hypothetical import Blocked, _PLACE, normalize
from .quantities import parse_count


@dataclass(frozen=True)
class Result:
    trip: int  # One-based within the current delivery.
    amount: int | None = None
    cost: int | None = None  # Total cents for this trip, independent of the quote.
    time: int | None = None  # Total elapsed seconds for this trip.
    expected: int | None = None  # Previous load in “one instead of two”.
    destination: str | None = None  # Resolve shorthand against this delivery only.
    expected_destination: str | None = None  # “Green instead of blue” must match blue.


@dataclass(frozen=True)
class Clarify(Blocked):
    """The trip and resource are known, but there is no exact total yet."""
    trip: int
    dimension: str

    def followup(self, text):
        value = rates._quantity(text)
        if not value:
            return None
        unit = "cents" if self.dimension == "cost" else "seconds"
        return Result(self.trip, **{self.dimension: value[1]}) if value[0] == unit else self


@dataclass(frozen=True)
class DestinationClarify(Blocked):
    """Keep the rest of the report pending until the destination is named."""
    result: Result

    def followup(self, text):
        place = destination_answer(text)
        return replace(self.result, destination=place) if place else None


_PERSON = r"(?:i|we)(?: have|'ve)?"
_TRIP = r"(?:trip [0-9]{1,2}|that trip|the (?:last|previous|first) trip)"
_ADVANCE = re.compile(rf"{_PERSON} (?:completed|finished) ((?:the )?(?:next|first) trip|trip [0-9]{{1,2}})"
                      r"(?: (with .+|to .+))?")
_CORRECT = re.compile(rf"(?:please )?correct ({_TRIP}) to (.+)")
_CORRECT_PLACE = re.compile(rf"(?:please )?correct (?:the )?destination (?:of|for) ({_TRIP}) (to .+)")
_PAST = re.compile(rf"({_TRIP}) ((?:actually )?(?:delivered|went to|cost|took|lasted)\b.*)")
_DELIVERY = re.compile(rf"{_PERSON} (?:(?:actually|only|accidentally|mistakenly) )?delivered (.+)")
_WHEN = re.compile(rf"(.+) on ({_TRIP})")
_LOAD = re.compile(rf"({counts._AMOUNT}) ({counts._ITEM})"
                   rf"(?: instead of ({counts._AMOUNT})(?: ({counts._ITEM}))?)?")
_ROUTE = re.compile(rf"{_PLACE}(?: instead of (?:to )?{_PLACE})?")
_CARGO = re.compile(rf"(?:(?:the )?{counts._ITEM})?")
_PLACE_REPLY = re.compile(rf"(?:to )?{_PLACE}")
_WRONG = re.compile(rf"(?:the )?wrong (?:{counts._CONTAINER}|place|destination|container|one)")
_NONPLACES = {"cancel", "stop", "reset", "undo", "preview", "yes", "ok", "okay", "help", "nevermind",
              "wrong", "unknown", "unsure", "maybe", "elsewhere", "somewhere", "it", "them", "there", "here"}
_CHARGE = re.compile(r"(?:it )?(?:actually )?(cost|took|lasted) (.+)")
_VAGUE = re.compile(r"(?:(?:a lot|a little|much|far|slightly) )?(more|less|longer|more time|less time)"
                    r"(?: than (?:expected|planned|estimated|quoted|usual|we expected|i expected))?")
_SEPARATOR = re.compile(r"[.,] (?:and )?| and ")
_HELP = ("Give the result of one trip at a time. To correct an earlier trip, include its number. "
         "For a new trip, say “I completed the next trip” and include the result.")
_LOAD_HELP = "Give the actual load as a whole count from 0 to 999999 using the plan’s item."
_PRICE_HELP = "Please resubmit the trip result with one total cost in whole cents, for example $1.50."
_TIME_HELP = "Please resubmit the trip result with one total duration in whole seconds, for example 4 minutes."
_DESTINATION_HELP = "Name one destination from this delivery, for example “Trip 1 went to the green box.”"


def destination_answer(text):
    """A bare place is meaningful only after a request for the actual destination."""
    match = _PLACE_REPLY.fullmatch(normalize(text))
    if match and match[1] not in _NONPLACES and not _WRONG.fullmatch(match[1]):
        return match[1]


def possible_destination_prompt(text):
    """Recognize a historical prompt even if the original inventory is no longer available."""
    if len(text) > 240:
        return False
    parts = _SEPARATOR.split(normalize(text).removeprefix("actually, "))
    first = parts[0]
    if not any(pattern.fullmatch(first) for pattern in (_ADVANCE, _PAST, _DELIVERY, _CORRECT, _CORRECT_PLACE)):
        return False
    if _ADVANCE.fullmatch(first) and len(parts) > 1 and _DELIVERY.fullmatch(parts[1]):
        first = parts[1]
    if when := _WHEN.fullmatch(first):
        first = when[1]
    return bool(_WRONG.fullmatch(first.rpartition(" to ")[2]))


def _number(ref, completed):
    if ref.startswith("trip "):
        return int(ref[5:])
    if "first" in ref:
        return 1
    return completed + 1 if "next" in ref else completed


def request(text, *, unit, completed):
    """Only an explicit completion advances after the first report.

    “I delivered …” without a trip reference starts the first trip, then
    refers to the last reported trip. Corrections never create a new trip.
    Omitted dimensions stay unknown here so the caller can preserve prior data.
    """
    first, *details = _SEPARATOR.split(text.removeprefix("actually, "))
    if match := _ADVANCE.fullmatch(first):
        ref, load = match.groups()
        if load is not None:
            if load.startswith("with to "):
                return Blocked(_LOAD_HELP)
            load = load.removeprefix("with ")
        else:
            if details and (delivery := _DELIVERY.fullmatch(details[0])):
                load = delivery[1]
                details.pop(0)
            elif not details or not _CHARGE.fullmatch(details[0]):
                return None  # Ordinary completions belong to the checkpoint reader.
        trip = _number(ref, completed)
        if completed >= MAX_TRIPS:
            return Blocked(f"The plan has already used all {MAX_TRIPS} trips.")
        if trip != completed + 1:
            return Blocked(f"The next trip is trip {completed + 1}. Report trips in order or correct a completed trip.")
    else:
        if match := _CORRECT.fullmatch(first) or _CORRECT_PLACE.fullmatch(first):
            ref, load = match.groups()
        elif match := _PAST.fullmatch(first):
            ref, detail = match.groups()
            detail = detail.removeprefix("actually ")
            if detail.startswith("delivered "):
                load = detail.removeprefix("delivered ")
            elif detail.startswith("went to "):
                load = detail.removeprefix("went ")
            else:
                load = None
                details.insert(0, detail)
        elif match := _DELIVERY.fullmatch(first):
            ref, load = None, match[1]
            if when := _WHEN.fullmatch(load):
                load, ref = when.groups()
            if not ref and not unit:
                item, to, route = (" " + load).partition(" to ")
                item = item.strip()
                size = _LOAD.fullmatch(item)
                if not (size and parse_count(size[1]) is not None) and not (
                        to and _CARGO.fullmatch(item) and (_WRONG.fullmatch(route) or _ROUTE.fullmatch(route))):
                    return None
        elif re.match(r"(?:please )?correct (?:the )?trip\b|trip [0-9-]", first):
            return Blocked(_HELP)
        else:
            return None  # Includes ordinary completions without actual figures.
        trip = _number(ref, completed) if ref else completed or 1
        if ref and not 1 <= trip <= completed:
            return Blocked("Only a completed trip can be corrected. Report the next trip first.")
    if not unit:
        return Blocked("Ask for a delivery plan covering three to five containers first.")

    fields = {}
    missing_destination = False
    allowed = {"item", "items", "unit", "units", unit, counts.noun(1, unit)}
    if load is not None and (load.startswith("to ") or " to " in load):
        # Split before reading either "instead of" guard. The count and
        # destination can each carry their own independent prior value.
        cargo, _, route = (" " + load).partition(" to ")
        cargo = cargo.strip()
        if _WRONG.fullmatch(route):
            missing_destination = True
        elif match := _ROUTE.fullmatch(route):
            if any(name in _NONPLACES or _WRONG.fullmatch(name) for name in match.groups() if name):
                return Blocked(_DESTINATION_HELP)
            fields["destination"] = match[1]
            if match[2]:
                fields["expected_destination"] = match[2]
        else:
            return Blocked(_DESTINATION_HELP)
        # The unnumbered object identifies the selected trip's cargo.
        load = None if cargo in ("", "it", "them") or cargo.removeprefix("the ") in allowed else cargo
    if load is not None:
        if not (match := _LOAD.fullmatch(load)):
            return Blocked(_LOAD_HELP)
        amount, item, old, old_item = match.groups()
        if item not in allowed or (old_item and old_item not in allowed):
            return Blocked(_LOAD_HELP)
        fields["amount"] = parse_count(amount)
        if old:
            fields["expected"] = parse_count(old)
        if None in fields.values():
            return Blocked(_LOAD_HELP)
    for clause in details:
        if not (charge := _CHARGE.fullmatch(clause)):
            return Blocked(_HELP)
        cost = charge[1] == "cost"
        key, kind = ("cost", "cents") if cost else ("time", "seconds")
        value = rates._quantity(charge[2])
        if key in fields or not value or value[0] != kind:
            if (not fields and not missing_destination and len(details) == 1 and trip <= completed
                    and (phrase := _VAGUE.fullmatch(charge[2])) and (not cost or phrase[1] in ("more", "less"))):
                question = (f"What was the total cost of trip {trip}? For example, $1.50." if cost else
                            f"How long did trip {trip} actually take? Give its total duration, for example 4 minutes.")
                return Clarify(question, trip, key)
            return Blocked(_PRICE_HELP if cost else _TIME_HELP)
        fields[key] = value[1]
    result = Result(trip, **fields)
    if missing_destination:
        return DestinationClarify(f"Which container received trip {trip}? Give its name from this plan.", result)
    return result
