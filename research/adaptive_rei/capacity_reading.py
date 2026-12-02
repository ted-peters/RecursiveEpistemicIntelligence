"""Read a single explicit capacity or contents observation about a named vessel."""
import re
from decimal import Decimal

from quantity_comparison import COMPARISONS, NUMBER, SUBJECT, normalized_value

N = rf"(?P<number>(?:[0-9]{{1,3}}(?:,[0-9]{{3}})+(?:\.[0-9]+)?|{NUMBER}))"
VOLUME = N + r"\s*(?P<unit>millilit(?:er|re)s?|lit(?:er|re)s?|ml|l)\b"
S = rf"(?P<subject>{SUBJECT})"
BOUND = r"(?P<bound>at least|at most|less than|more than|exactly)"
AMOUNT = rf"(?:exactly )?{VOLUME}(?: of water)?"
FULL = r"(?:when (?:completely full|full|filled to the brim)|when filled completely)"
CLAIMS = [
    rf"{S} holds {BOUND} {VOLUME}(?: of water)? {FULL}",
    rf"{S} holds {BOUND} {VOLUME}(?: of water)?",
    rf"{S} can hold {BOUND} {VOLUME}(?: of water)?",
    rf"the (?:total )?capacity of {S} is {BOUND} {VOLUME}",
    rf"{S} has a (?:total )?capacity of {BOUND} {VOLUME}",
]
EXACT = [
    rf"{S} (?:holds|contains) {AMOUNT} {FULL}",
    rf"when filled to the brim, {S} (?:holds|contains) {AMOUNT}",
    rf"filling (?P<subject>the empty [a-z]+(?: [a-z]+){{0,4}}) to the brim takes {AMOUNT}",
    rf"it takes {AMOUNT} to fill (?P<subject>the empty [a-z]+(?: [a-z]+){{0,4}}) completely",
    rf"the (?:total )?capacity of {S} is {AMOUNT}",
    rf"{S} has a (?:total )?capacity of {AMOUNT}",
]
ROOM = r"(?: and (?:still )?has (?:some )?room (?:left|at the top)|, which is only partly full)"
CURRENT = [
    rf"{S} (?:currently )?(?:holds|contains) {AMOUNT}(?P<room>{ROOM})?",
    rf"there (?:are|is) {AMOUNT} in {S}(?P<room>{ROOM})?",
]


def first_match(patterns, text):
    for pattern in patterns:
        match = re.fullmatch(pattern, text)
        if match:
            return match
    return None


def milliliters(match):
    exponent = 0 if match["unit"].startswith("m") else 3
    return normalized_value(match["number"].replace(",", ""), exponent)


# Capture the recipient and amount from one transfer, then interpret its ending.
POURED = re.compile(
    rf"(?:i|we) (?:poured|put|added|emptied) (?:a full |exactly )?{VOLUME}"
    rf"(?: of (?:water|juice|tea|milk|stock|broth))? (?:in|into) "
    rf"the (?P<empty>empty )?(?P<vessel>[a-z]+(?: [a-z]+){{0,3}}?)"
    r"(?: last night)?(?P<tail>[.,].*| and .*)?$"
)
FULL_AFTER = re.compile(
    rf"the empty (?P<vessel>[a-z]+(?: [a-z]+){{0,3}}?) was (?:already |completely )?full "
    rf"after (?:i|we) poured in (?:exactly )?{VOLUME}(?: of water)?"
)
ENDINGS = {
    "capacity": (
        "it came right to the brim and stayed there", "it reached the brim",
        "it was full", "the container was full", "it filled to the brim",
    ),
    "partial_contents": (
        "there was still room for another splash", "there was room for a little more",
        "there was still room left", "it was only partly full", "there was room left",
    ),
    "current_contents": (
        "all of it stayed inside", "none spilled", "it all fit",
        "it all fit, but i didn’t check the level", "it all fit, but i didn't check the level",
    ),
}


def read_pour(text, subject):
    # Only an empty start plus a full ending establishes exact capacity.
    event = FULL_AFTER.fullmatch(text)
    if event:
        kind = "capacity"
    else:
        event = POURED.fullmatch(text)
        if not event:
            return None
        tail = (event["tail"] or "").lstrip("., ").removeprefix("and ")
        kind = next((key for key, endings in ENDINGS.items() if tail in endings), None)
        if kind is None:
            return None
        if kind == "capacity" and not event["empty"]:
            kind = "current_contents"
    if "the " + event["vessel"] != subject:
        return "unmatched", None
    return kind, milliliters(event)


def read_capacity(claim, passage):
    claim = first_match(CLAIMS, claim.lower().removesuffix("."))
    if not claim:
        return None
    text = passage.strip().lower().removesuffix(".")
    reading = first_match(EXACT, text)
    kind = "capacity"
    if not reading:
        reading = first_match(CURRENT, text)
        if reading:
            kind = "partial_contents" if reading["room"] else "current_contents"
    if reading:
        subject = reading["subject"]
        if text.startswith(("filling ", "it takes ")):
            subject = subject.replace("the empty ", "the ", 1)
        if subject != claim["subject"]:
            return "gap", kind
        observed = milliliters(reading)
    else:
        # Normalize an indefinite singular amount only at the start of a transfer.
        text = re.sub(r"^((?:i|we) (?:poured|put|added|emptied)) a (?:full )?(litre|liter)\b",
                      r"\1 1 \2", text)
        event = read_pour(text, claim["subject"])
        if event is None:
            return None
        kind, observed = event
        if observed is None:
            return "gap", kind
    threshold = milliliters(claim)
    if claim["bound"] == "exactly":
        if kind == "capacity":
            return ("yes" if observed == threshold else "no"), kind
        exceeds = observed > threshold or (observed == threshold and kind == "partial_contents")
        return ("no" if exceeds else "gap"), kind
    compare = COMPARISONS[claim["bound"]]
    at_low = compare(observed, threshold)
    if kind == "partial_contents" and observed == threshold:
        at_low = claim["bound"] in ("more than", "at least")
    if kind != "capacity" and at_low != compare(Decimal("Infinity"), threshold):
        return "gap", kind
    return ("yes" if at_low else "no"), kind
