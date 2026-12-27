"""Evaluate an explicitly described household timer in local wall-clock minutes."""

import re

from .paired_timers import paired_timer_answer
from .timer_clock import DEVICE, SPAN, TIME, Schedule, clock_minutes, duration_minutes

_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_DAY = "|".join(_DAYS)
_TARGET = rf"(?:it|the {DEVICE})"

_ANCHOR = re.compile(rf"at (?P<clock>{TIME})(?: on (?P<day>{_DAY}))? (?P<facts>.+)")
_RUN = re.compile(rf"(?:a|an|the) (?P<device>{DEVICE}) (?:begins|starts) (?:a|an) (?P<length>{SPAN}) run\.")
_QUOTE = re.compile(
    rf'(?:(?:the (?P<device>{DEVICE}) is (?P<initial>on|off)\. (?:the only instruction is )?)|i say, )'
    r'"(?P<command>[^"]+)\."'
)
_SWITCH = re.compile(
    rf"(?:switch|turn) (?P<target>{_TARGET}) (?P<state>on|off) (?P<when>in|(?:now )?for) (?P<span>{SPAN})"
    rf"(?:, then turn it off after it has been on for (?P<run>{SPAN}))?"
)
_DELAYED_RUN = re.compile(rf"in (?P<delay>{SPAN}), start (?P<target>{_TARGET}) for (?P<run>{SPAN})")
_CANCEL = re.compile(
    rf"(?:a|an|the) (?P<device>{DEVICE}) is (?P<initial>on|off)(?: at (?P<anchor>{TIME}))?\. "
    rf"(?:an?|its) (?P<state>on|off) timer is set for (?P<due>{TIME})"
    rf"(?: and is cancel(?:l)?ed at (?P<cancel>{TIME})|\. at (?P<cancel_direct>{TIME}) i cancel that timer only)"
    r"\.(?: no other command is issued\.)?"
)
_QUERY_START = re.compile(rf'(?<=[."]) (?=(?:what |which day |give the scheduled |at {TIME} should ))')
_STATE = re.compile(rf"what is (?:its|the) state at ({TIME})(?: if nothing else happens)?\? reply on or off[.!]?")
_YES_NO = re.compile(rf"at ({TIME}) should ({_TARGET}) be (on|off)\? reply only yes or no[.!]?")
_CLOCK_QUERY = re.compile(
    r"(?:what time should it turn (on|off)\? use 24-hour hh:mm only"
    r"|give the scheduled (start|stop) time as hh:mm in 24-hour time)[.!]?"
)
_DAY_QUERY = re.compile(r"which day and time does it switch (on|off)\? use weekday hh:mm in 24-hour time[.!]?")


def _command_schedule(anchor, day, device, initial, command):
    switch = _SWITCH.fullmatch(command)
    delayed = _DELAYED_RUN.fullmatch(command)
    if not (switch or delayed):
        return None
    target = (switch or delayed)["target"]
    if target != "it":
        named = target.removeprefix("the ")
        if device and device != named:
            return None
        device = named
    if device is None:
        return None
    if delayed:
        delay, duration = duration_minutes(delayed["delay"]), duration_minutes(delayed["run"])
        state = "on"
    else:
        span = duration_minutes(switch["span"])
        state = switch["state"]
        if span is None:
            return None
        if switch["when"] != "in":
            if state != "on" or switch["run"]:
                return None
            delay, duration = 0, span
        else:
            if switch["run"] and state != "on":
                return None
            delay = span
            duration = duration_minutes(switch["run"]) if switch["run"] else None
            if switch["run"] and duration is None:
                return None
    if delay is None or duration == 0 or (delayed and duration is None):
        return None
    start = anchor + delay
    events = ((start, state),)
    if duration is not None:
        events += ((start + duration, "off"),)
    return Schedule(device, anchor, day, initial, events)


def _schedule(facts):
    origin = _ANCHOR.fullmatch(facts)
    if origin:
        anchor = clock_minutes(origin["clock"])
        if anchor is None:
            return None
        day = origin["day"]
        run = _RUN.fullmatch(origin["facts"])
        if run:
            duration = duration_minutes(run["length"])
            if duration:
                return Schedule(run["device"], anchor, day, None, ((anchor, "on"), (anchor + duration, "off")))
        quoted = _QUOTE.fullmatch(origin["facts"])
        if quoted:
            return _command_schedule(anchor, day, quoted["device"], quoted["initial"], quoted["command"])
        return None

    cancel = _CANCEL.fullmatch(facts)
    if not cancel:
        return None
    due, cancelled = clock_minutes(cancel["due"]), clock_minutes(cancel["cancel"] or cancel["cancel_direct"])
    if due is None or cancelled is None or due == cancelled:
        return None
    anchor = clock_minutes(cancel["anchor"]) if cancel["anchor"] else min(due, cancelled)
    if anchor is None or min(due, cancelled) < anchor:
        return None
    events = ((due, cancel["state"]),) if due < cancelled else ()
    return Schedule(cancel["device"], anchor, None, cancel["initial"], events)


def timer_answer(text: str) -> dict | None:
    normalized = " ".join(text.lower().replace("“", '"').replace("”", '"').split())
    split = _QUERY_START.split(normalized, maxsplit=1)
    if len(split) != 2:
        return paired_timer_answer(normalized)
    facts, query = split
    schedule = _schedule(facts)
    if not schedule:
        return paired_timer_answer(normalized)

    state = _STATE.fullmatch(query)
    yes_no = _YES_NO.fullmatch(query)
    if state or yes_no:
        at = clock_minutes((state or yes_no)[1])
        if at is None or at < schedule.anchor:
            return None
        if yes_no and yes_no[2] not in ("it", "the " + schedule.device):
            return None
        active = schedule.state_at(at)
        if active is None:
            return None
        value = active.upper() if state else ("YES" if yes_no[3] == active else "NO")
    else:
        clock = _CLOCK_QUERY.fullmatch(query)
        day_query = _DAY_QUERY.fullmatch(query)
        if not (clock or day_query) or (day_query and not schedule.day):
            return None
        action = day_query[1] if day_query else clock[1] or {"start": "on", "stop": "off"}[clock[2]]
        at = next((when for when, new_state in schedule.events if new_state == action), None)
        if at is None:
            return None
        days, minute = divmod(at, 1440)
        value = f"{minute // 60:02d}:{minute % 60:02d}"
        if day_query:
            weekday = _DAYS[(_DAYS.index(schedule.day) + days) % 7]
            value = weekday.title() + " " + value

    return {"value": value, "device": schedule.device, "anchor_minute": schedule.anchor,
            "weekday": schedule.day, "initial_state": schedule.initial, "answer_minute": at,
            "events": [{"minute": when, "state": new_state} for when, new_state in schedule.events]}
