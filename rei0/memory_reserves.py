"""Read one minimum stock rule for a distribution, independent of final targets."""
from __future__ import annotations

import re

from . import memory_counts as counts
from . import memory_hypothetical as hypothetical
from . import memory_storage as storage
from .quantities import parse_count


_PLACE = hypothetical._PLACE
_RULE = r"(?:the )?(?:minimum |inventory |stock )?reserve"
_AT_LEAST = r"(?:(?:at least|no fewer than|a minimum of) )?"
_ALWAYS = r"(?:at all times|throughout(?: the (?:plan|transfer|delivery))?|after every trip)"
_MUST = (r"(?:must (?:always )?(?:keep|have|retain|hold)|needs to (?:always )?keep|"
         r"(?:must|can) never (?:drop|fall|go) below)")
_AMOUNT = re.compile(rf"{_AT_LEAST}({counts._AMOUNT})(?: ({counts._ITEM}))?")
_SET = re.compile(rf"(?:please )?(?:set|change|update) {_RULE} (?:for|in|on) {_PLACE} to (.+)")
_STATE = re.compile(rf"(?:what if )?{_RULE} (?:for|in) {_PLACE} is (.+)")
_SUBJECT = re.compile(rf"(?:what if )?{_PLACE} {_MUST} (.+?)(?: {_ALWAYS})?")
_KEEP = re.compile(rf"(?:please )?(?:what if (?:i|we) )?(?:always keep|keep|reserve) (.+?) "
                   rf"(?:in reserve )?in {_PLACE}(?: {_ALWAYS})?")
_CLEAR = re.compile(rf"(?:please )?(?:clear|remove|drop) {_RULE} (?:for|in|on|from) {_PLACE}")
_RESET = re.compile(r"(?:please )?(?:clear|remove|drop) all (?:the )?(?:minimum |inventory |stock )?reserves")
_COMMAND = re.compile(rf"(?:please )?(?:set|change|update|clear|remove|drop) (?:all )?{_RULE}s?\b")
_WORDS = re.compile(rf"\b(?:reserves?|{_MUST}|always keep|{_ALWAYS})\b")
# Remove a reserve only at a marked question boundary. "Green has at least
# two" in the list of final requirements must remain an endpoint condition.
_INLINE = re.compile(rf",? (?:(?:if|assuming) ({_PLACE} {_MUST} .+?)"
                     r"|while keeping (.+?)|with a reserve of (.+?))"
                     r"(?=$|,? (?:if|with|while|assuming|prioriti[sz]ing|preferring|at(?! (?:least|all) )) )")
_HELP = ("Give one reserve from 0 to 999999 whole items for a container in this plan. "
         "For example, “Keep at least 1 bolt in the green box at all times.”")


def request(text, *, active=False):
    """Explicit reserve edits can never also change the stock or start a preview."""
    if _RESET.fullmatch(text):
        return storage.Edit(reserve=True)
    if match := _CLEAR.fullmatch(text):
        return storage.Edit(match[1], reserve=True)
    if match := _SET.fullmatch(text) or _STATE.fullmatch(text):
        name, body = match.groups()
    elif match := _SUBJECT.fullmatch(text) or _KEEP.fullmatch(text):
        if match.re is _KEEP:
            body, name = match.groups()
        else:
            name, body = match.groups()
        if name in ("i", "we", "you", "it", "they", "he", "she") or (not active and " " not in name):
            return None
    elif _COMMAND.match(text):
        return hypothetical.Blocked(_HELP)
    else:
        return None
    amount = _AMOUNT.fullmatch(body)
    value = parse_count(amount[1]) if amount else None
    if value is None:
        if match.re is _KEEP and " " not in name and text.removeprefix("please ").startswith(("reserve ", "keep ")):
            return None
        return hypothetical.Blocked(_HELP)
    item = amount[2]
    unit = None if item in (None, "item", "items", "unit", "units") else counts.canonical_unit(item, value)
    return storage.Edit(name, value, unit, reserve=True)


def split(text):
    if match := _INLINE.search(text):
        subject, _, keep, reserve = match.groups()
        rule = subject or "keep " + (keep or reserve)
        edit = request(rule, active=True) or hypothetical.Blocked(_HELP)
        return text[:match.start()] + text[match.end():], edit
    return text, None


def explicit(text):
    return _COMMAND.match(text) or _STATE.fullmatch(text)


def unconfirmed(text):
    return _WORDS.search(text)
