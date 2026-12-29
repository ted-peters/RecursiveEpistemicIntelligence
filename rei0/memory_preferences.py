"""Read an explicit priority for one distribution request, never a saved fact."""
from __future__ import annotations

from dataclasses import dataclass, replace
import re

from . import memory_counts as counts
from . import memory_distribution as distribution
from . import memory_limits as limits
from . import memory_rates as rates
from . import memory_reserves as reserves
from . import memory_route_capacities as route_loads
from . import memory_route_rates as pricing
from . import memory_routes as routes
from . import memory_storage as storage
from .memory_hypothetical import Blocked
from .quantities import parse_count


_COMPARE = re.compile(r"(?:(?:can|could) you )?(?:please )?"
                      r"(?:compare (?:the |these )?(?:two |both |all )?(?:plans|options|priorities|outcomes)"
                      r"|(?:show|explain) (?:me )?the trade-?offs?|what(?:'s| is) the trade-?off"
                      r"|which plan (?:moves fewer items|takes fewer transfers))")
_LEAD = re.compile(r"^(?:please )?(?:now |actually,? |instead,? )?"
                   r"(?:(?:i(?:'d| would)? )?(?:prefer|prioriti[sz]e|choose)|switch to|"
                   r"i want(?: to)?|i'd rather|i care more about|what if i (?:prefer|prioriti[sz]e|care more about)) ")
_MINIMIZE = re.compile(r"^(?:please )?(?:minimi[sz](?:e|ing)|i would rather minimi[sz]e) "
                       r"(?:the (?:number|amount) of )?")
_MANY = re.compile(r"(?:the )?(?:fewer|fewest) (.+)")
_MOVE = re.compile(r"(?:move|moving|transfer|transferring) (?:the )?(?:fewer|fewest) (.+)"
                   r"|(?:move|moving|transfer|transferring) as few (.+) as possible")
_AS_FEW = re.compile(r"(?:use |make |using |making )?as few (.+) as possible")
_SUFFIX = re.compile(r"^(.+?)(?:,? (?:while )?(?:prioriti[sz]ing|preferring|favo[u]?ring|with) "
                     r"|,? (?:and |while )(?=(?:minimi[sz]ing|moving as few|using as few)))(.+)$")
_PREFIX = re.compile(r"^(.+?)[.,:] ((?:how|can|could) .+)$")
_EXPIRED = ("Ask for a plan covering three to five containers first. "
            "Then compare plans or choose a priority in your next message.")
_CARRY = r"(?:i|we) can (?:only )?(?:carry|move|transfer)"
_SET = r"(?:set|change|update) (?:the )?(?:(?:per-)?trip )?capacity to"
_PER_TRIP = r"(?:per|each|a) trip"
_LOAD = re.compile(rf"(?:(?:at most|up to|no more than|only) )?({counts._AMOUNT})"
                   rf"(?: ({counts._ITEM}))?(?: (?:{_PER_TRIP}|per transfer))?")
_REMOVE = re.compile(r"(?:remove|clear|drop) (?:the )?(?:trip limit|(?:per-trip |trip )?capacity(?: limit)?)")
_SET_LOAD = re.compile(rf"(?:please )?(?:{_SET}|(?:what if )?(?:the )?(?:trip |per-trip )?capacity is) (.+)")
_CAN_CARRY = re.compile(rf"(?:what if )?{_CARRY} (.+)")
_INLINE_LOAD = re.compile(rf",? (with (?:a )?(?:(?:per-)?trip )?capacity of|if {_CARRY}) "
                          r"(.+?)(?=$|,? (?:if|with|at|and|while|assuming|prioriti[sz]ing|preferring|favo[u]?ring) )")
_TRIP_WORDS = re.compile(rf"\b(?:per trip|each trip|trip limit|(?:per-)?trip capacity|{_SET}|"
                         rf"{_CARRY} .+ per transfer)\b")


@dataclass(frozen=True)
class Choice:
    priority: str
    unit: str | None = None
    request: rates.Request | None = None
    check: limits.Check | None = None
    capacity: int | None = None
    route: routes.Edit | None = None
    number: int | None = None
    price: pricing.Edit | Blocked | None = None
    space: storage.Edit | Blocked | None = None
    route_load: route_loads.Edit | Blocked | None = None

    def apply(self, goal, report=None):
        if isinstance(goal, Blocked):
            return goal
        if not isinstance(goal, distribution.Distribution):
            return Blocked(_EXPIRED)
        if self.unit and self.unit != goal.keys[0].unit:
            return Blocked("Please use the same item as the original plan.")
        if self.route_load:
            return self.route_load if isinstance(self.route_load, Blocked) else self.route_load.apply(goal)
        if self.space:
            return self.space if isinstance(self.space, Blocked) else self.space.apply(goal)
        if self.price:
            return self.price if isinstance(self.price, Blocked) else self.price.apply(goal)
        if self.route:
            return self.route.apply(goal)
        if self.priority == "invalid_route" or self.number is not None:
            return Blocked("Give one route change at a time. For example, block the route from red to blue.")
        if self.priority == "capacity":
            if self.capacity == 0:
                return Blocked("Use one positive whole number from 1 to 999999 for the capacity. "
                               "For example, set capacity to 2 items per trip.")
            return goal.reroute(capacity=self.capacity)
        if self.priority == "compare":
            return replace(goal, compare=True)
        if self.check:
            return self.check.apply(goal, report)
        if self.request:
            if goal.limits:
                return limits.reprice(goal, self.request)
            quote = self.request.resolve(goal.keys[0].unit, goal.rates)
            if isinstance(quote, Blocked):
                return quote
            return replace(goal, rates=quote, compare=False)
        if goal.limits:
            return replace(goal, limits=replace(goal.limits, objective=self.priority), compare=False)
        return replace(goal, preference=self.priority, compare=False, rates=None)


def _load(body):
    match = _LOAD.fullmatch(body)
    size = (parse_count(match[1]) if match else None) or 0
    item = match[2] if match else None
    unit = None if item in (None, "items", "item", "unit", "units") else counts.canonical_unit(item, size)
    return Choice("capacity", unit, capacity=size)


def split_capacity(text):
    """Leave a whole-plan item limit alone, even when expressed as 'I can move'."""
    for match in _INLINE_LOAD.finditer(text):
        if match[1].startswith("with ") or match[2].endswith((" per trip", " each trip", " a trip", " per transfer")):
            return text[:match.start()] + text[match.end():], _load(match[2])
    return text, None


def choice(text, *, active=False, item=None):
    """Use a full match so a partial request can never drop a condition."""
    if edit := route_loads.request(text):
        return Choice("route_capacity", route_load=edit)
    if edit := reserves.request(text, active=active):
        return Choice("reserve", space=edit)
    if edit := storage.request(text, active=active):
        return Choice("storage", space=edit)
    if edit := pricing.request(text):
        return Choice("price", price=edit)
    if edit := routes.request(text):
        return Choice("route", route=edit)
    if routes.incomplete(text):
        return Choice("invalid_route")
    if match := routes.PICK.fullmatch(text):
        return Choice("pick", number=int(match[1]))
    if _REMOVE.fullmatch(text):
        return Choice("capacity")
    if match := _SET_LOAD.fullmatch(text):
        if active or _TRIP_WORDS.search(text):
            return _load(match[1])
    if match := _CAN_CARRY.fullmatch(text):
        if _TRIP_WORDS.search(text) or (text.endswith(" a trip") and _LOAD.fullmatch(match[1])):
            return _load(match[1])
    if check := limits.request(text, active=active):
        return Choice("limits", check=check)
    if quote := rates.request(text, active=active, item=item):
        return Choice("estimate", request=quote)
    if _COMPARE.fullmatch(text):
        return Choice("compare")
    text = _LEAD.sub("", text).removesuffix(" instead").removesuffix(" please")
    text = text.removeprefix("please ")
    if move := _MOVE.fullmatch(text):
        target = move[1] or move[2]
        if not re.fullmatch(counts._ITEM, target):
            return None
        return Choice("items", None if target in ("items", "units") else target)
    if match := _MANY.fullmatch(text) or _AS_FEW.fullmatch(text):
        target = match[1]
    elif minimize := _MINIMIZE.match(text):
        target = text[minimize.end():]
    else:
        return None
    if target in ("transfers", "moves", "steps"):
        return Choice("transfers")
    if target in ("items", "items moved", "units", "units moved", "items i move", "items i have to move"):
        return Choice("items")
    if match := re.fullmatch(rf"({counts._ITEM}) moved", target):
        return Choice("items", match[1])


def split(text):
    """Isolate a priority only at a complete question boundary."""
    if match := re.fullmatch(r"((?:how|can|could) .+?),? (?:if|assuming) (.+)", text):
        if edit := pricing.request(match[2]):
            return match[1], Choice("price", price=edit)
    question, check = limits.split(text)
    if check:
        return question, Choice("limits", check=check)
    question, quote = rates.split(text)
    if quote:
        return question, Choice("estimate", request=quote)
    if prefix := _PREFIX.fullmatch(text):
        selected = choice(prefix[1])
        if selected:
            return prefix[2], selected
    if suffix := _SUFFIX.fullmatch(text):
        selected = choice(suffix[2])
        if selected:
            return suffix[1], selected
    return text, None


@dataclass(frozen=True)
class RatePrompt(Blocked):
    """Ask once for rates, keeping the request but no previewable plan."""
    goal: distribution.Distribution
    dimension: str


def followup(text, plan, pending=None, *, facts=()):
    if isinstance(pending, limits.NeedRates):
        if answer := limits.complete(pending, text):
            return answer
        pending = None
    group = plan.goal if isinstance(plan, (distribution.Plan, distribution.Unavailable)) else None
    selected = choice(text, active=bool(group), item=group.keys[0].unit if group else None)
    if not selected:
        return None
    # A booking such as "reserve two seats in Boston" is unrelated to the offer.
    if isinstance(selected.space, storage.Edit) and selected.space.name:
        implicit = selected.space.reserve and not reserves.explicit(text)
        if implicit or text.removeprefix("please ").startswith("limit "):
            if routes.unrelated_names((selected.space.name,), group.keys if group else ()):
                return None
    if selected.route_load:
        keys = group.keys if group else tuple(k for k in facts if isinstance(k, counts.Stock))
        if route_loads.unrelated(text, keys):
            return None
    if isinstance(selected.price, pricing.Edit) and text.startswith("what if "):
        keys = group.keys if group else tuple(k for k in facts if isinstance(k, counts.Stock))
        if routes.unrelated_names(selected.price.names, keys):
            return None
    if selected.route:
        keys = group.keys if group else tuple(k for k in facts if isinstance(k, counts.Stock))
        if routes.unrelated_status(text, selected.route, keys):
            return None
    if selected.number is not None:
        index = selected.number - 1
        if (not isinstance(plan, distribution.Plan) or not (plan.middle or plan.goal.numbered)
                or index >= len(plan.options)):
            return Blocked("Choose a route number from the current numbered list of alternatives.")
        if plan.report and not plan.report["fits"][index]:
            return Blocked("That route exceeds your limits. Ask for the plan again to check its limits.")
        selected = Choice(plan.option_names[index])
    if pending and selected.request:
        request = selected.request
        if request.dimension and request.dimension != pending.dimension:
            return Blocked("Please ask for a new plan when changing the type of estimate.")
        # Don't inherit an earlier estimate or accept a lone rate as an answer.
        request = replace(request, dimension=pending.dimension, update=False)
        return replace(selected, request=request).apply(pending.goal)
    if not plan:
        # The switch controls must fail closed even after a reset. A generic
        # comparison has no inventory meaning without an active offer, no
        # matter which old chat or profile facts are present.
        if selected.priority == "compare" or (selected.unit and selected.priority != "capacity"):
            return None
        return Blocked(_EXPIRED)
    if group and not group.limits and selected.request and not selected.request.body:
        dimension = selected.request.dimension
        if not group.rates or group.rates.unit != dimension:
            example = ("$1 per transfer and $2 per item" if dimension == "cents" else
                       "2 minutes per transfer and 30 seconds per item")
            question = ("How much does a transfer cost, and how much does each item add?" if dimension == "cents"
                        else "How long does a transfer take, and how much time does each item add?")
            return RatePrompt(f"{question} Reply with both rates, for example “{example}”.",
                              replace(group, rates=None), dimension)
    return selected.apply(plan.goal, plan.report if group else None)


def unconfirmed(text):
    """Don't interpret quoted or malformed choices as uncertain real edits."""
    if storage.unconfirmed(text) or reserves.unconfirmed(text) or route_loads.unconfirmed(text):
        return True
    if _TRIP_WORDS.search(text) or routes.unconfirmed(text) or re.search(r"\b(?:route rates|rates (?:from|between))\b", text):
        return True
    if limits.unconfirmed(text) and not re.fullmatch(
            r"(?:(?:please )?(?:remember(?: that)?|note that|correction|actually|update)[,: ]+)?"
            r"(?:my|the|our) (?:[a-z-]+ )?(?:budget|deadline|time limit) is (?:[\w:/-]+ ){0,4}[\w:/-]+", text):
        return True
    return rates.unconfirmed(text) or re.search(r"\b(?:fewer|fewest|as few|prioriti[sz](?:e|ing)|minimi[sz](?:e|ing)|"
                     r"compare (?:both |the |these |two )?(?:plans|options|outcomes|priorities)|trade-?offs?)\b", text)
