"""Evaluate explicit device timelines, including alternative switch times."""

from dataclasses import dataclass, field
from itertools import pairwise, product
import re

from .quantities import parse_count
from .timer_clock import (DEVICE, INHERITED_TIME, OPENING_TIME, PAST_TIME, SPAN, SPOKEN_HOUR, TIME, Schedule,
                          anchored_minutes, clock_minutes, duration_minutes, minute_past_hour)

_LABEL = r"[a-z]+(?: [a-z]+){0,2}"
_PAIR = rf"({_LABEL})\s*/\s*({_LABEL})"
_KIND = r"(?:lamp|light|fan|plug)"
_FORMATS = {
    "use on or off in each slot.", "reply only on or off in each slot, separated by a slash.",
    "reply with the slash-separated pair only.",
    "use on, off, or unknown for each device. reply with the slash-separated pair only.",
}
_ORDER = re.compile(rf"(?:give|return) (?:their|the) states (?:(?P<in_order>in)|as) {_PAIR}(?(in_order) order)\. (.+)")
_SHORT_ORDER = re.compile(rf"what are their states\? use {_PAIR} with on or off in each slot\.")
_POINT = rf"(?:{TIME}|{INHERITED_TIME})"
_DIAL = r"(?:0?[1-9]|1[0-2]):[0-5][0-9]"
_MISSING_DAYPART = r"(?: \((?:the )?am(?: or |/)pm (?:mark )?(?:is |was )?(?:missing|unknown|not recorded)\)| ?am or pm)"
_EXPLICIT_CLOCK = rf"(?:{_DIAL} ?[ap]m|(?:[01][0-9]|2[0-3]):[0-5][0-9])"
_EITHER_CLOCK = rf"(?:either )?{_EXPLICIT_CLOCK} or {_EXPLICIT_CLOCK}"
_SWITCH_POINT = rf"(?:{_POINT}|{_DIAL}{_MISSING_DAYPART}|{_EITHER_CLOCK})"
_QUERY_POINT = rf"(?:{_POINT}|{PAST_TIME} {SPOKEN_HOUR})"
_NATURAL_ORDER = re.compile(rf"\. (?:what would i see|what are their states) at ({_QUERY_POINT})\? "
                            rf"({_LABEL}) first, then ({_LABEL})\. just on or off for each,? with a slash between them\.?$")
_SWITCH_QUERY = re.compile(rf"\. what time does the ({_LABEL}) (?:turn|switch) (on|off)\? "
                           r"(?:reply with the 24-hour time only, as hh:mm|use 24-hour hh:mm only|"
                           r"reply with the 24-hour time as hh:mm, or (unknown) if the time cannot be determined)\.?$")
_ABSOLUTE = re.compile(rf"(?:the )?({_LABEL}) ((?:switches|turns) (?:on|off)|comes on|goes off) at ({_SWITCH_POINT})"
                       rf"(?: and (?:the )?({_LABEL}) at ({_SWITCH_POINT}))?")
_TIMER = re.compile(rf"the ({DEVICE}) has an? (on|off) timer set for ({_SWITCH_POINT})")
_CANCEL = re.compile(rf"at ({_POINT}) only the ({DEVICE})'s timer is cancel(?:l)?ed")
_CONDITIONAL = re.compile(rf"the ({DEVICE}) (?:switches|turns) (on|off) if the (door|window|gate) opens")
_LATER = re.compile(rf"the ({DEVICE}) is set to turn (on|off) ({SPAN}) later")
_START = re.compile(rf"the ({DEVICE}) starts (in|now for) ({SPAN})")
_SINGLE_STATE = re.compile(
    rf"\. what(?: is|['’]s) (?:its|the (?P<device>{DEVICE})['’]s) state at (?P<at>{OPENING_TIME})"
    r"(?:, after any switch at that minute)?\?(?: (?:reply|answer) (?:only )?"
    r"(?:(?P<binary>on or off)(?: only)?[.!]?|on, off, or unknown(?: only)?[.!]?"
    r"(?: use unknown if the possible states differ\.)?))?$"
)
_SINGLE_TIMER = re.compile(rf"(?:its|the|the (?P<device>{DEVICE})['’]s) (?P<state>on|off) timer "
                           rf"(?:fires at|is set for) (?P<time>{_SWITCH_POINT})")
_FIXED_SWITCH = re.compile(rf"at ({OPENING_TIME}) (?:it|the ({DEVICE})) is set (on|off)")
_DAYPART_RELATION = re.compile(
    r"(?P<shared>(?:both timers|the timers|they) (?:share (?:one|an?|the same)|use the same) am/pm setting)|"
    r"(?P<independent>(?:the timers have independent am/pm settings|each timer has an independent am/pm setting"
    r"|their am/pm settings are independent))"
)
_SCHEDULE_NOTES = {"each timer sets the stated state once today", "nothing else changes it",
                   "that setting is unknown", "both settings are unknown"}


class _Unclear(ValueError):
    """The evidence doesn't determine a supported pair of schedules."""


def _time(text):
    value = clock_minutes(text)
    if value is None:
        raise _Unclear
    return value


def _span(text):
    value = duration_minutes(text)
    if value is None:
        raise _Unclear
    return value


@dataclass
class _HourContext:
    anchor: int
    resolved: dict[str, int] = field(default_factory=dict)
    spans_hours: bool = False
    used_anchor_hour: bool = False

    def read(self, text, *, query=False):
        if re.fullmatch(INHERITED_TIME, text):
            when = anchored_minutes(text, self.anchor)
            self.used_anchor_hour = True
        elif " past " in text:
            amount, hour = text.split(" past ", 1)
            minute = minute_past_hour(amount + " past")
            if minute is None:
                raise _Unclear
            when = _time(hour) + minute
        else:
            when = clock_minutes(text)
        if when is None:
            raise _Unclear
        if not query and when // 60 != self.anchor // 60:
            self.spans_hours = True
        if text.endswith(" past") or " to " in text:
            self.resolved[text] = when
        return when

    def switch_times(self, text):
        if dial := re.fullmatch(rf"({_DIAL}){_MISSING_DAYPART}", text):
            clocks = (dial[1] + " am", dial[1] + " pm")
        elif re.fullmatch(_EITHER_CLOCK, text):
            clocks = text.removeprefix("either ").split(" or ")
        else:
            return (self.read(text),)
        return tuple(sorted({self.read(value) for value in clocks}))


@dataclass
class _DevicePlan:
    initial: str
    changes: list[tuple[tuple[int, ...], str]] = field(default_factory=list)
    timer: tuple[tuple[int, ...], str] | None = None
    cancelled: int | None = None
    conditional: tuple[str, str] | None = None

    def add_known_change(self, minute, state):
        self.changes.append(((minute,), state))

    def evaluate(self, name, anchor, at, daypart_relation=None):
        actions = self.changes if self.timer is None else [*self.changes, self.timer]
        times = [options for options, _ in actions]
        choices = [options for options in times if len(options) > 1]
        if daypart_relation:
            if len(choices) != 2 or any(pm - am != 720 for am, pm in choices):
                raise _Unclear
        elif len(choices) > 1:
            raise _Unclear
        if daypart_relation == "shared":
            selections = (tuple(options[i] for options in times) for i in (0, -1))
        else:
            selections = product(*times)
        alternatives = []
        for selection in selections:
            events = [(when, state) for when, (_, state) in zip(selection, actions, strict=True)]
            alternatives.append(self._outcome(name, anchor, at, events))
        if not choices:
            return alternatives[0]
        detail = {"initial_state": self.initial, "alternatives": alternatives}
        if daypart_relation:
            detail["daypart_relation"] = daypart_relation
        else:
            detail["possible_minutes"] = list(choices[0])
        if at is not None:
            states = {option["state_at_query"] for option in alternatives}
            detail["state_at_query"] = states.pop() if len(states) == 1 else "unknown"
        return detail

    def _outcome(self, name, anchor, at, changes):
        detail = {"initial_state": self.initial}
        if self.timer:
            due, state = changes.pop()
            if due < anchor or self.cancelled == due:
                raise _Unclear
            detail["timer"] = {"due_minute": due, "state": state, "cancelled_minute": self.cancelled}
            if self.cancelled is None or due < self.cancelled:
                changes.append((due, state))
        changes.sort()
        if changes and changes[0][0] < anchor:
            raise _Unclear
        if any(first[0] == second[0] and first[1] != second[1] for first, second in pairwise(changes)):
            raise _Unclear
        if self.conditional:
            trigger, possible = self.conditional
            if changes:
                raise _Unclear
            detail["unobserved_trigger"] = {"event": trigger + " opens", "state_if_triggered": possible}
        detail["events"] = [{"minute": when, "state": change} for when, change in changes]
        if at is not None:
            state = Schedule(name, anchor, None, self.initial, tuple(changes)).state_at(at)
            if self.conditional and at > anchor and state != self.conditional[1]:
                state = "unknown"
            detail["state_at_query"] = state
        return detail


def _opening(text, rest, anchor):
    individual = re.fullmatch(rf"the ({DEVICE}) (?:is (on|off)|starts an? ({SPAN}) run) and the ({DEVICE}) is (on|off)", text)
    if individual:
        first, initial, duration, second, other = individual.groups()
        plans = {first: _DevicePlan(initial or "on"), second: _DevicePlan(other)}
        if duration:
            length = _span(duration)
            if length == 0:
                raise _Unclear
            plans[first].add_known_change(anchor + length, "off")
        return plans

    common = re.fullmatch(rf"both ({_KIND})s (?:are|start) (on|off)", text)
    if common:
        kind, state = common.groups()
        names = set()
        for sentence in rest:
            named = re.match(rf"the ({DEVICE}|{_LABEL} one) (?:has|switches|turns|comes|goes|starts|is) ", sentence)
            if named:
                name = named[1]
                names.add(name.removesuffix(" one") + " " + kind if name.endswith(" one") else name)
        if len(names) != 2 or any(not re.fullmatch(DEVICE, name) or name.split()[-1] != kind for name in names):
            raise _Unclear
        return {name: _DevicePlan(state) for name in sorted(names)}

    joined = re.fullmatch(rf"(?:the |an? )?({_LABEL}) and (?:the |an? )?({_LABEL}) are (?:both )?(on|off)", text)
    if not joined:
        raise _Unclear
    first, second, state = joined.groups()
    if second.endswith("s"):
        second = second[:-1]
        if not re.fullmatch(DEVICE, second) or " " not in second or re.fullmatch(DEVICE, first):
            raise _Unclear
        first += " " + second.split()[-1]
    if not all(re.fullmatch(DEVICE, name) for name in (first, second)):
        raise _Unclear
    return {name: _DevicePlan(state) for name in (first, second)}


def _resolve(label, plans):
    label = label.removesuffix(" one")
    matches = []
    for name in plans:
        qualifier, _, kind = name.rpartition(" ")
        if label in (name, qualifier, kind):
            matches.append(name)
    if len(matches) != 1:
        raise _Unclear
    return matches[0]


def _singular_name(name):
    return all(word not in {"other", "another", "both", "each", "several", "many", "few", "some", "either", "neither"}
               and parse_count(word) is None for word in name.split()[:-1])


def _single_daypart_answer(facts, query):
    opening, *sentences = facts.split(". ")
    start = re.fullmatch(rf"at ({OPENING_TIME}) the ({DEVICE}) is (on|off)", opening)
    if not start:
        return None
    time, device, initial = start.groups()
    anchor, at = clock_minutes(time), clock_minutes(query["at"])
    references = {device, device.split()[-1]}
    if (anchor is None or at is None or at < anchor or not _singular_name(device)
            or (query["device"] and query["device"] not in references)):
        return None
    clock = _HourContext(anchor)
    plan = _DevicePlan(initial)
    timer_states = set()
    relation = None
    for sentence in sentences:
        if match := _SINGLE_TIMER.fullmatch(sentence):
            state = match["state"]
            if state in timer_states or (match["device"] and match["device"] not in references):
                return None
            times = clock.switch_times(match["time"])
            if len(times) != 2:
                return None
            timer_states.add(state)
            plan.changes.append((times, state))
        elif match := _FIXED_SWITCH.fullmatch(sentence):
            fixed_at, target, state = match.groups()
            if target and target not in references:
                return None
            plan.add_known_change(_time(fixed_at), state)
        elif match := _DAYPART_RELATION.fullmatch(sentence):
            if relation:
                return None
            relation = match.lastgroup
        elif sentence not in _SCHEDULE_NOTES:
            return None
    if not relation or len(timer_states) != 2:
        return None
    detail = plan.evaluate(device, anchor, at, relation)
    state = detail["state_at_query"]
    if state == "unknown" and query["binary"]:
        return None
    return {"value": state.upper(), "answer_minute": at, "anchor_minute": anchor,
            "requested_order": [device], "devices": {device: detail}}


def _apply_events(sentences, plans, clock):
    anchor = clock.anchor
    remaining = iter(sentences)
    for index, sentence in enumerate(remaining):
        if match := _ABSOLUTE.fullmatch(sentence):
            device, action, due, second, second_due = match.groups()
            state = action.split()[-1]
            plans[_resolve(device, plans)].changes.append((clock.switch_times(due), state))
            if second:
                plans[_resolve(second, plans)].changes.append((clock.switch_times(second_due), state))
        elif match := _TIMER.fullmatch(sentence):
            device, state, due = match.groups()
            plan = plans[_resolve(device, plans)]
            if plan.timer is not None:
                raise _Unclear
            plan.timer = (clock.switch_times(due), state)
        elif match := _CANCEL.fullmatch(sentence):
            time, device = match.groups()
            at = clock.read(time)
            plan = plans[_resolve(device, plans)]
            if plan.timer is None or plan.cancelled is not None or at < anchor:
                raise _Unclear
            plan.cancelled = at
        elif match := _CONDITIONAL.fullmatch(sentence):
            device, state, trigger = match.groups()
            plan = plans[_resolve(device, plans)]
            if plan.conditional or next(remaining, None) != f"nobody recorded whether the {trigger} opened":
                raise _Unclear
            plan.conditional = (trigger, state)
        elif match := _START.fullmatch(sentence):
            device, when, span = match.groups()
            plan = plans[_resolve(device, plans)]
            after = _span(span)
            if when == "in":
                plan.add_known_change(anchor + after, "on")
            elif after:
                plan.add_known_change(anchor, "on")
                plan.add_known_change(anchor + after, "off")
            else:
                raise _Unclear
        elif (match := _LATER.fullmatch(sentence)) and index == 0:
            device, state, delay = match.groups()
            plans[_resolve(device, plans)].add_known_change(anchor + _span(delay), state)
        else:
            raise _Unclear


def _state_query(query):
    query_time = re.fullmatch(rf"({_QUERY_POINT}),? (.+)", query)
    if not query_time:
        return None
    order = _ORDER.fullmatch(query_time[2])
    if order:
        _, first, second, output = order.groups()
        if output not in _FORMATS:
            return None
        allow_unknown = "unknown" in output
    elif short := _SHORT_ORDER.fullmatch(query_time[2]):
        first, second = short.groups()
        allow_unknown = False
    else:
        return None
    return query_time[1], (first, second), allow_unknown


def _switch_time(detail, state):
    if "unobserved_trigger" in detail:
        return None
    current = detail["initial_state"]
    matches = []
    for event in detail["events"]:
        if event["state"] == state and current != state:
            matches.append(event["minute"])
        current = event["state"]
    return matches[0] if len(matches) == 1 else None


def paired_timer_answer(text: str) -> dict | None:
    if single := _SINGLE_STATE.search(text):
        try:
            return _single_daypart_answer(text[:single.start()], single)
        except _Unclear:
            return None
    switch = _SWITCH_QUERY.search(text)
    if switch:
        facts = text[:switch.start()]
        labels = (switch[1],)
    elif natural := _NATURAL_ORDER.search(text):
        facts = text[:natural.start()]
        query_time, first, second = natural.groups()
        labels = (first, second)
        allow_unknown = False
    else:
        facts, sep, query = text.rpartition(". at ")
        state_query = _state_query(query) if sep and "/" in query else None
        if not state_query:
            return None
        query_time, labels, allow_unknown = state_query

    opening, *sentences = facts.replace(", and the ", ". the ").split(". ")
    start = re.fullmatch(rf"at ({OPENING_TIME}) (.+)", opening)
    end = re.fullmatch(rf"(.+) at ({OPENING_TIME})", opening)
    if not (start or end):
        return None
    time, description = start.groups() if start else (end[2], end[1])
    anchor = clock_minutes(time)
    if anchor is None:
        return None
    clock = _HourContext(anchor)
    if " to " in time:
        clock.resolved[time] = anchor
    try:
        at = None if switch else clock.read(query_time, query=True)
        plans = _opening(description, sentences, anchor)
        if (at is not None and at < anchor) or len(plans) != 2:
            return None
        if not all(_singular_name(name) for name in plans):
            return None
        names = [_resolve(label, plans) for label in labels]
        if len(set(names)) != len(names):
            return None
        _apply_events(sentences, plans, clock)
        details = {name: plan.evaluate(name, anchor, at) for name, plan in plans.items()}
    except _Unclear:
        return None
    audit = {"anchor_minute": anchor, "requested_order": names, "devices": details}
    if clock.used_anchor_hour:
        if clock.spans_hours or any(event["minute"] // 60 != anchor // 60
                                    for device in details.values() for option in device.get("alternatives", [device])
                                    for event in option["events"]):
            return None
    if clock.resolved:
        audit["resolved_times"] = clock.resolved
    if switch:
        device = details[names[0]]
        options = device.get("alternatives", [device])
        times = {_switch_time(option, switch[2]) for option in options}
        if len(times) == 1 and None not in times:
            at = times.pop()
            value = f"{at // 60 % 24:02d}:{at % 60:02d}"
        elif switch[3] and len(times) > 1:
            value = "UNKNOWN"
        else:
            return None
    else:
        states = [details[name]["state_at_query"] for name in names]
        if "unknown" in states and not allow_unknown:
            return None
        value = "/".join(state.upper() for state in states)
    return {"value": value, "answer_minute": at, **audit}
