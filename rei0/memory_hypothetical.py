"""Read-only sequences of changes to confirmed counts.

A scenario holds only the proposed actions and their operands. Recompute
each step from the current records on every read, never from assistant text.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import re
from typing import TYPE_CHECKING

from . import memory_capacity as loads
from . import memory_counts as counts
from .memory_context import Pair, short_read
from .quantities import parse_count

if TYPE_CHECKING:
    from .memory_route_rates import Rate
    from .memory_checkpoint import Completion


_INTRO = re.compile(r"^(?:and )?(?:what if|what would happen if|suppose|imagine|let's say|if) (?:i|we) ")
_CONDITIONAL = re.compile(r"\b(?:if|would|could|should|might|suppose|imagine|let's say|assume[ds]?|"
                          r"pretend|hypothetical(?:ly)?)\b", re.I)
_ACTION = re.compile(r"\b(?:moved?|transfer(?:red)?|add(?:ed)?|put|take|took|removed?)\b", re.I)
_AMOUNT = rf"({counts._AMOUNT})(?: more| of the)?(?: ({counts._ITEM}))?"
_PLACE = rf"(?:the )?({counts._PLACE}|{counts._NAME}|a)"
_TRANSFER = re.compile(rf"(?:moved?|transfer(?:red)?) {_AMOUNT} from {_PLACE} (?:to|into) {_PLACE}")
_ADD = re.compile(rf"(?:add(?:ed)?|put) {_AMOUNT} (?:in|into|to) {_PLACE}")
_REMOVE = re.compile(rf"(?:take|took|removed?) {_AMOUNT} (?:from|out of) {_PLACE}")
_BACK = re.compile(rf"(?:moved?|transfer(?:red)?|put) {_AMOUNT} back")
_CONTINUE = re.compile(
    r"^(?:and )?(?:(?:then|next|after that|in (?:that|this) scenario),? (?:what if )?(?:(?:i|we) )?"
    r"|(?:what if|suppose|if) (?:i|we) then )")
_UNDO = re.compile(r"(?:(?:and )?then,? )?(?:undo (?:the |that |my )?(?:last |previous )?(?:step|move|change)"
                   r"|go back (?:one|1|a) step)")
_COMPARE = re.compile(
    r"(?:what(?:'s| has)? changed since|compare (?:this |now |the result )?(?:with|to)) "
    r"(?:step (\S+)|(?:the )?(first|second|third|fourth|fifth|previous|last) step)")
_NO_SCENARIO = "There’s no active scenario. Start with a “What if” question about your counts."
_RECORDED = re.compile(
    r"(?:(?:show|give|tell|remind)(?: me)?(?: of)?|what (?:are|were|about)|back to|go back to) "
    r"(?:the |my |our )?(?:actual|real|recorded|original|current|starting) (?:counts|numbers|values|amounts)"
    r"|what(?:'s| is) (?:actually )?recorded|how many (?:are (?:there )?)?(?:really|actually) in each"
    r"|back to reality|(?:end|exit|close|stop) (?:the )?(?:scenario|simulation|what-if)")
_REAL = re.compile(r"\b(?:actual|recorded|real|original|current|actually|really)\b")
_CANCEL = re.compile(r"cancel|never ?mind|forget it|stop|cancel (?:the )?scenario")
_ONE = re.compile(rf"how many(?: ({counts._ITEM}))? would (?:be (?:left )?in {_PLACE}|{_PLACE} (?:have|hold|contain))")
_SINGLE = re.compile(rf"how many(?: ({counts._ITEM}))?? (?:would (?:it have|be left|remain)|"
                     r"are left|in each|does it have)")
_SINGLE_TOTAL = re.compile(rf"what(?:'s| is) the (?:new )?total(?: (?:of )?({counts._ITEM}))?"
                           rf"|how many(?: ({counts._ITEM}))? (?:in total|altogether)")
_INVALID = "Please give one whole-number amount and name the containers for the change."


@dataclass(frozen=True)
class Blocked:
    reason: str


@dataclass(frozen=True)
class Step:
    action: str
    amount: int
    index: int  # affected container, or source of a transfer, in the fixed row order
    turn: int
    destination: int | None = None
    capacity: int | None = None
    blocked_routes: tuple[tuple[int, int], ...] = ()
    route_rates: tuple[Rate, ...] = ()
    storage_limits: tuple[tuple[int, int], ...] = ()
    reserves: tuple[tuple[int, int], ...] = ()
    route_capacities: tuple[tuple[int, int, int], ...] = ()
    completed: Completion | None = None

    @property
    def recipient(self):
        # Older two-container plans only specify the source.
        return self.destination if self.destination is not None else 1 - self.index


@dataclass(frozen=True)
class Comparison:
    step: int
    operation = "compare_steps"


def normalize(text):
    return " ".join(text.replace("’", "'").casefold().split()).rstrip(".?!").strip()


def unconfirmed_edit(text):
    """Keep unhandled conditionals out of the fallback for uncertain real edits."""
    return (_CONTINUE.match(text) or
            (_ACTION.search(text) and (_CONDITIONAL.search(text) or re.search(r'["“”]|\bthen\b', text))))


def _scope(text):
    return re.sub(r"^(?:in (?:that|this) (?:case|scenario)|then),? ", "", text).removesuffix(" then")


def _read_wording(text):
    text = re.sub(r"^what would (.+) be$", r"what is \1", text)
    text = text.replace(" would have ", " has ").replace(" would each ", " does each ")
    return text.replace(" would be in each", " are in each")


def group_read(text, keys):
    """Keep immediate totals and individual counts scoped to the selected group."""
    if len(keys) < 3 or re.search(r"\b(?:both|two)\b", text):
        return None
    if (read := short_read(text)) and read[0] in ("each", "total"):
        operation, fields = read
        if (not fields.get("unit") or fields["unit"] == keys[0].unit) and all(
                not fields.get("kind") or fields["kind"] == key.container for key in keys):
            return counts.Request(operation, keys)


def possible_read(text):
    """Filter old replies when replay can no longer reconstruct a saved operand.

    This deliberately checks wording alone. It cannot establish a projection.
    """
    if len(text) > 240:
        return False
    text = normalize(text)
    if _RECORDED.fullmatch(text) or text == "undo":
        return True
    text = _scope(" ".join(_REAL.sub("", text.removesuffix(" in reality")).split()))
    direct = _read_wording(text)
    return bool(_ONE.fullmatch(text) or _SINGLE.fullmatch(text) or
                _SINGLE_TOTAL.fullmatch(direct) or short_read(direct))


def _resolve(name, keys):
    """Full names are explicit. A shorthand must identify exactly one place."""
    if re.fullmatch(counts._PLACE, name):
        return name
    places = {k.place for k in keys if name in k.place.split() and name != k.container}
    if len(places) == 1:
        return next(iter(places))


def continuation(text, turn, scenario):
    """Require an explicit link to the active proposal. Never infer a real edit."""
    if _UNDO.fullmatch(text) or (scenario and text == "undo"):
        return "undo" if scenario else Blocked(_NO_SCENARIO)
    if match := _COMPARE.fullmatch(text):
        if not scenario:
            return Blocked(_NO_SCENARIO)
        size = len(scenario.steps)
        ordinals = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5,
                    "previous": size - 1, "last": size - 1}
        if match[1]:
            number = parse_count(match[1]) if re.fullmatch(counts._AMOUNT, match[1]) else None
        else:
            number = ordinals[match[2]]
        if size == 1:
            return Blocked("There’s only one step. Add another step before comparing.")
        if not number or number >= size:
            choices = "step 1" if size == 2 else f"a step from 1 to {size - 1}"
            return Blocked(f"Choose {choices} to compare with step {size}.")
        return Comparison(number)
    if intro := _CONTINUE.match(text):
        rest = text[intro.end():]
        body, question = _split(rest)
    elif match := re.fullmatch(r"((?:which|what|how) .+?) if (?:i|we) then (.+)", text):
        question, body = match.groups()
    else:
        return None
    named = re.search(rf"\b(?:{counts._CONTAINER})\b", body)
    if not _ACTION.match(body):
        if scenario and named and not re.match(r"(?:which|how|what)\b", body):
            return Blocked(_INVALID)
        return None
    if re.fullmatch(r"add them(?: up| together)?", body):
        return None
    if not scenario:
        # Leave unrelated instructions such as "Next add a heading" to the model.
        if (named or _TRANSFER.fullmatch(body) or _BACK.fullmatch(body) or _ADD.fullmatch(body)
                or _REMOVE.fullmatch(body)):
            return Blocked(_NO_SCENARIO)
        return None
    return _proposal(body, question, turn, scenario.keys, scenario.keys[0].unit, scenario)


def _split(rest):
    parts = re.split(r"(?:[,?] | and | )(?=(?:which|how|what) )", rest, maxsplit=1)
    return parts[0], parts[1] if len(parts) == 2 else ""


def parse(text, turn, pair, facts):
    if len(text) > 240:
        return None
    # Accept one dependent question either before or after a proposal.
    # Both parts must match in full before consulting the starting values.
    if intro := _INTRO.match(text):
        body, question = _split(text[intro.end():])
    elif match := re.fullmatch(r"((?:which|what|how) .+?) if (?:i|we) (.+)", text):
        question, body = match.groups()
    else:
        return None
    available = pair.keys if pair else [k for k in facts if isinstance(k, counts.Stock)]
    return _proposal(body.removesuffix(" instead"), question, turn, available, pair.keys[0].unit if pair else None)


def _proposal(body, question, turn, available, default_unit, previous=None):
    for action, pattern in (("transfer", _TRANSFER), ("add", _ADD), ("remove", _REMOVE)):
        if match := pattern.fullmatch(body):
            break
    else:
        # A malformed inventory request must not be salvaged as a real edit.
        if previous and (match := _BACK.fullmatch(body)):
            if previous.steps[-1].action != "transfer":
                return Blocked("The last step wasn’t a transfer. Name both containers and the direction.")
            action = "transfer"
        elif _ACTION.match(body) and (default_unit or re.search(rf"\b(?:{counts._CONTAINER})\b", body)):
            return Blocked(_INVALID)
        else:
            return None

    amount, unit, *names = match.groups()
    amount = 1 if amount in ("a", "an") else parse_count(amount)
    if amount is None:
        return Blocked(_INVALID)
    if not unit or unit in ("them", "more"):
        if not default_unit:
            return Blocked("Which item should I use? Specify the item and the full container names.")
        unit = default_unit
    else:
        unit = counts.canonical_unit(unit, amount)

    if not names:  # "back" reverses only the immediately preceding transfer.
        step = previous.steps[-1]
        names = [available[step.recipient].place, available[step.index].place]
    places = [_resolve(name, available) for name in names]
    if None in places:
        return Blocked("Please use the full name of each container so I can tell which counts you mean.")
    if len(set(places)) != len(places):
        return Blocked("A transfer needs two different containers.")
    keys = tuple(counts.Stock(place, unit) for place in places)
    if previous:
        if any(k not in previous.keys for k in keys):
            return Blocked("Keep the same item and containers, or start a new “What if” question.")
        destination = previous.keys.index(keys[1]) if action == "transfer" else None
        step = Step(action, amount, previous.keys.index(keys[0]), turn, destination)
        scenario = Scenario(previous.keys, previous.steps + (step,))
    else:
        if action != "transfer" and default_unit and keys[0] in available:
            keys += tuple(k for k in available if k != keys[0])
        scenario = Scenario(keys, (Step(action, amount, 0, turn),))
    if question:
        read = scenario.followup(question)
        if not isinstance(read, counts.Request):
            return Blocked("Please ask about one projected count, comparison or total at a time.")
        return replace(scenario, question=read)
    return scenario


@dataclass(frozen=True)
class Scenario:
    keys: tuple[counts.Stock, ...]
    steps: tuple[Step, ...]
    question: counts.Request | None = None

    @property
    def turn(self):
        return self.steps[-1].turn

    def undo(self):
        """Only proposed changes can be undone. No question survives a rewind."""
        if self.steps[-1].completed:
            return Blocked("That trip was reported complete. Only a proposed step can be undone.")
        if len(self.steps) == 1:
            return counts.Request("each", self.keys)
        return Scenario(self.keys, self.steps[:-1])

    def recorded_request(self, text):
        """An explicit return to the records closes the projection."""
        if _RECORDED.fullmatch(text):
            return counts.Request("each", self.keys)
        if _REAL.search(text) or text.endswith(" in reality"):
            direct = " ".join(_REAL.sub("", text.removesuffix(" in reality")).split())
            if len(self.keys) == 2:
                return Pair(self.keys, self.turn).followup(direct)
            if (match := _SINGLE_TOTAL.fullmatch(direct)) and (match[1] or match[2]) in (None, self.keys[0].unit):
                return counts.Request("total", self.keys)

    def followup(self, text):
        """A direct factual lookup ends the scenario. Only scoped reads continue it."""
        if _CANCEL.fullmatch(text):
            return "cancel"
        text = _scope(text)
        if len(self.keys) == 1 and (match := _SINGLE.fullmatch(text)):
            if not match[1] or match[1] == self.keys[0].unit:
                return counts.Request("recall", self.keys)
        if match := _ONE.fullmatch(text):
            unit, first, second = match.groups()
            place = _resolve(first or second, self.keys)
            if (not unit or unit == self.keys[0].unit) and any(k.place == place for k in self.keys):
                return counts.Request("recall", (counts.Stock(place, self.keys[0].unit),))
            return None
        text = _read_wording(text)
        if len(self.keys) == 2:
            return Pair(self.keys, self.turn).followup(text)
        if group := group_read(text, self.keys):
            return group
        if (match := _SINGLE_TOTAL.fullmatch(text)) and (match[1] or match[2]) in (None, self.keys[0].unit):
            return counts.Request("total", self.keys)

    def project(self, before):
        """Position zero is the evidence. Each later position is one accepted step."""
        states = [before]
        for number, step in enumerate(self.steps, 1):
            if step.completed is not None:
                from .memory_checkpoint import Completion
                if (not isinstance(step.completed, Completion) or step.action != "transfer"
                        or not step.completed.valid(step, self.keys)):
                    return Blocked(f"The charge for completed trip {number} is inconsistent.")
            index = step.index
            after = states[-1].copy()
            after[index] += step.amount if step.action == "add" else -step.amount
            if after[index] < 0:
                key = self.keys[index]
                where = f" after step {number - 1}" if number > 1 else ""
                return Blocked(f"That would require {step.amount} {counts.noun(step.amount, key.unit)}, "
                               f"but the {key.place} has only {states[-1][index]}{where}.")
            if step.action == "transfer":
                edge = index, step.recipient
                if edge in step.blocked_routes:
                    return Blocked(f"Step {number} uses a blocked route. Please ask for a new plan.")
                if step.capacity is not None and step.amount > step.capacity:
                    return Blocked(f"Step {number} exceeds the overall trip capacity. Please ask for a new plan.")
                if not loads.valid_routes(step.route_capacities, len(self.keys)):
                    return Blocked(f"Step {number} has invalid route capacities. Please ask for a new plan.")
                for i, j, cap in step.route_capacities:
                    if (i, j) == edge and step.amount > cap:
                        return Blocked(f"Step {number} would exceed the route capacity of {cap} from "
                                       f"the {self.keys[i].place} to the {self.keys[j].place}. Ask for a new plan.")
                after[step.recipient] += step.amount
            # Recheck both ends of a trip when replaying a saved-count history.
            # Later plans can set different limits without rewriting this step.
            for i, cap in step.storage_limits:
                if max(states[-1][i], after[i]) > cap:
                    return Blocked(f"Step {number} would exceed the storage limit of {cap} "
                                   f"in the {self.keys[i].place}. Please ask for a new plan.")
            for i, minimum in step.reserves:
                if min(states[-1][i], after[i]) < minimum:
                    return Blocked(f"Step {number} would break the reserve of {minimum} "
                                   f"in the {self.keys[i].place}. Please ask for a new plan.")
            states.append(after)
        return states

    def metadata(self, states, query):
        def changes(before, after):
            return [dict(place=k.place, before=v, after=w)
                    for k, v, w in zip(self.keys, before, after, strict=True)]

        steps = [dict(turn=s.turn, action=s.action, amount=s.amount, place=self.keys[s.index].place,
                      changes=changes(states[i], states[i + 1])) for i, s in enumerate(self.steps)]
        if len(self.keys) > 2:
            for record, step in zip(steps, self.steps):
                if step.action == "transfer":
                    record["destination"] = self.keys[step.recipient].place
                    if step.capacity is not None:
                        record["capacity"] = step.capacity
                    if step.completed:
                        record["completed"] = step.completed.metadata(self.keys)
                    if step.route_capacities:
                        record["route_capacities"] = loads.describe_routes(self.keys, step.route_capacities)
                    if step.reserves:
                        record["reserves"] = [dict(place=self.keys[i].place, minimum=v) for i, v in step.reserves]
                    if step.storage_limits:
                        record["storage_limits"] = [dict(place=self.keys[i].place, limit=cap)
                                                    for i, cap in step.storage_limits]
                    if step.route_rates:
                        record["route_rates"] = [r.metadata(self.keys) for r in step.route_rates]
                    if step.blocked_routes:
                        record["blocked_routes"] = [dict(source=self.keys[i].place, destination=self.keys[j].place)
                                                    for i, j in step.blocked_routes]
        last = self.steps[-1]
        result = dict(status="projected", scenario_turn=last.turn, action=last.action, amount=last.amount,
                      unit=self.keys[0].unit, changes=changes(states[0], states[-1]), steps=steps)
        if isinstance(query, Comparison):
            result["compare_step"] = query.step
        return result

    def compare(self, states, number):
        rows, calculations = [], []
        for key, start, end in zip(self.keys, states[number], states[-1], strict=True):
            delta = end - start
            if delta:
                direction = "more" if delta > 0 else "fewer"
                rows.append(f"the {key.place} would have {abs(delta)} {direction} "
                            f"{counts.noun(abs(delta), key.unit)} ({start} to {end})")
            else:
                rows.append(f"the {key.place} would still have {end} {counts.noun(end, key.unit)}")
            calculations.append(f"{end} − {start} = {str(delta).replace('-', '−')}")
        prefix = f"From step {number} to step {len(self.steps)} in this scenario, "
        return prefix + " and ".join(rows) + ". Recorded counts are unchanged.", " · ".join(calculations)

    def answer(self, states, query):
        """Keep all projected statements conditional, including the total."""
        if isinstance(query, Comparison):
            return self.compare(states, query.step)
        before, after = states[-2:]
        operation = query.operation if query else "hypothetical"
        if operation in ("hypothetical", "each", "recall"):
            rows = [f"the {k.place} would have {v} {counts.noun(v, k.unit)}"
                    for k, v in zip(self.keys, after) if not query or k in query.keys]
            body = " and ".join(rows) + "."
            calculation = None
            if not query:
                step = self.steps[-1]
                i = step.index
                sign = "+" if step.action == "add" else "−"
                calculation = f"{before[i]} {sign} {step.amount} = {after[i]}"
                if step.action == "transfer":
                    j = step.recipient
                    calculation += f" · {before[j]} + {step.amount} = {after[j]}"
        else:
            body, calculation = query.calculate(after)
            body = body.replace("The recorded total is", "The total would be")
            body = body[0].lower() + body[1:]
        prefix = "In this scenario" if len(self.steps) == 1 else f"After step {len(self.steps)} in this scenario"
        return f"{prefix}, {body} Recorded counts are unchanged.", calculation
