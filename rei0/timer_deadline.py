"""Evaluate finish-by goals for one timed run with two possible start times."""

from dataclasses import dataclass, replace
import re

from .timer_clock import DEVICE, SPAN, clock_minutes, duration_minutes
from .timer_question import scoped_question


_CLOCK = r"(?:[0-9]{1,2}:[0-9]{2}(?: ?[ap]m)?|(?:[1-9]|1[0-2]) ?[ap]m|noon|midnight)"
_FACTS = re.compile(
    rf"(?:my|the|a|an) (?P<device>{DEVICE}) (?:might start|may start|can start|starts) at (?:either )?"
    rf"(?P<first>{_CLOCK}) or (?P<second>{_CLOCK})\. it runs for (?P<duration>{SPAN})\. "
    rf"(?:it must run for at least (?P<minimum>{SPAN})\. )?"
    rf"(?:i need it off|it must be off|the run must finish) (?P<relation>by|(?:strictly )?before|no later than) "
    rf"(?P<deadline>{_CLOCK})(?:\.|$)"
    r"(?: i can only change (?:the|its) run (?:time|length)\.)?"
)
_CLARIFICATIONS = {
    "quantity_question": "Which time do you mean? For example, how many minutes to cut or how much of the current run you can keep?",
    "scope_question": "Do you mean whether at least one start works or whether both starts are guaranteed to work?",
}
_OBSERVATION = re.compile(rf"it (?:actually )?started at ({_CLOCK})\.?")
_MINIMUM_REPLY = re.compile(rf"(?:(?:it must run for )?at least )?({SPAN})\.?")
_QUESTION_CLOCK = re.compile(rf"\b(before|by|after|past|over) ({_CLOCK})\b")
_TIMER = r"(?:the timer|my timer|the run time|the run length|it)"
_SETTING_CHANGE = re.compile(
    rf"(?:(?P<preview>what if|suppose|if) (?:i (?:set|changed?|switch(?:ed)?) {_TIMER} to|{_TIMER} (?:were|was) set to)|"
    rf"(?:actually,? )?i(?:'ve| have)? (?:(?:just|now|actually) )?(?:set|changed|switched) {_TIMER} to|"
    rf"{_TIMER} is now set to) (?P<duration>{SPAN})(?: instead)?(?P<punct>[?.,]?)"
    r"(?: (?P<question>.+))?"
)
_SETTING_CHECK = re.compile(
    r"(?:will|would|does) (?P<subject>that setting|this setting|the new setting|it|that) "
    r"(?P<goal>work|meet the (?:deadline|cutoff)|finish on time|be off in time)"
    r"(?: (?:for (?:both|either) starts?|in both cases|either way))?\??"
)


def _minutes(n):
    return f"{n} minute" + ("" if n == 1 else "s")


def _daypart(text):
    return text.endswith(("am", "pm")) or text in ("noon", "midnight")


@dataclass(frozen=True)
class DeadlinePlan:
    device: str
    starts: tuple[int, int]
    duration: int
    deadline: int
    minimum: int | None
    clock_style: str
    relation: str = "by"

    @property
    def last_finish(self):
        """Last acceptable wall-clock minute for this whole-minute timer."""
        return self.deadline - (1 if self.relation == "before" else 0)

    @classmethod
    def parse(cls, match):
        clocks = [match[key] for key in ("first", "second", "deadline")]
        # A mix such as "7:00 or 7:10 PM" leaves a daypart unstated.
        if len({_daypart(c) for c in clocks}) != 1:
            return None
        first, second, deadline = map(clock_minutes, clocks)
        duration = duration_minutes(match["duration"])
        minimum = duration_minutes(match["minimum"]) if match["minimum"] else None
        if (None in (first, second, deadline) or first == second or max(first, second) > deadline
                or duration is None or duration <= 0
                or (match["minimum"] and (minimum is None or not 0 <= minimum <= duration))):
            return None
        if _daypart(clocks[0]):
            style = "meridiem"
        elif all(c.index(":") == 2 for c in clocks):
            style = "24h"
        else:
            # Without a daypart, retain only one unambiguous sequence on the dial.
            if max(first, second, deadline) >= 13 * 60 or duration >= 12 * 60:
                return None
            style = "dial"
        relation = "before" if match["relation"].endswith("before") else "by"
        return cls(match["device"], tuple(sorted((first, second))), duration, deadline, minimum, style, relation)

    def clock(self, minute):
        days, minute = divmod(minute, 1440)
        hour, remainder = divmod(minute, 60)
        if self.clock_style == "meridiem":
            value = f"{hour % 12 or 12}:{remainder:02d} {'PM' if hour >= 12 else 'AM'}"
        elif self.clock_style == "24h":
            value = f"{hour:02d}:{remainder:02d}"
        else:
            value = f"{hour % 12 or 12}:{remainder:02d}"
        if days > 1:
            return f"{value} ({days} days later)"
        return value + (" the next day" if days else "")

    def _duration_limit(self, intent, start):
        available = self.last_finish - start
        if available < (self.minimum or 0):
            return None
        if self.duration < (self.minimum or 0) and intent != "maximum":
            return self.minimum if intent == "minimum" else None
        return available if intent == "maximum" else min(self.duration, available)

    def setting_reply(self, change, current_duration, actual, *, whole_plan, has_question):
        """Assess the supplied duration while keeping its conversational status explicit."""
        result = self.evaluate("guarantee", actual, goal="work" if whole_plan else "deadline")
        latest = result["scenarios"][-1]
        verdict = "meets" if latest["meets_deadline"] else "misses"
        evidence = (f"With a {self.duration}-minute run, the later start finishes at "
                    f"{self.clock(latest['finish'])}, which {verdict} the deadline.")
        detail = evidence
        if self.minimum is not None and self.duration < self.minimum:
            detail += f" This setting falls short of the {_minutes(self.minimum)} required."
        lead = result["decision"].title() + ". " if has_question else ""
        return {**result, "setting_change": change,
                "current_duration_minutes": current_duration, "setting_evidence": evidence,
                "value": f"{lead}{detail} The current setting is {_minutes(current_duration)}."}

    def _duration_answer(self, intent, latest, latest_case):
        setting = self._duration_limit(intent, latest)
        if self.duration < (self.minimum or 0) and intent in ("cut", "retain", "allowed_cut"):
            return ("infeasible", f"Shortening this {self.duration}-minute run cannot meet the "
                    f"{self.minimum}-minute minimum.", {})
        if setting is None:
            floor = self.minimum or 0
            earliest = latest + floor
            minimum = f"the {floor}-minute minimum" if floor else "a zero-minute setting"
            answer = (f"Shortening the timer cannot guarantee the deadline. With the {self.clock(latest)} start, "
                      f"even {minimum} finishes at {self.clock(earliest)}.")
            return "infeasible", answer, {"earliest_finish_at_latest_start": earliest}
        if setting == 0 and self.minimum is None:
            return ("zero_only", "Only a zero-minute setting could meet the deadline. That would skip the run.",
                    {"setting_minutes": 0, "reduction_minutes": self.duration})
        if intent == "maximum":
            return ("maximum", f"The longest run is {_minutes(setting)}. With the {self.clock(latest)} start, "
                    f"it finishes at {self.clock(self.last_finish)}.", {"max_duration_minutes": setting})
        cut = self.duration - setting
        if cut < 0:
            return ("lengthen", f"Lengthen the run by {_minutes(-cut)}, to {_minutes(setting)}. "
                    f"With the {self.clock(latest)} start, it would finish at {self.clock(latest + setting)}.",
                    {"increase_minutes": -cut, "setting_minutes": setting})
        evidence = {"reduction_minutes": cut, "setting_minutes": setting}
        if intent == "allowed_cut":
            required = f"The deadline requires a cut of at least {_minutes(cut)}." if cut else "The current run meets the deadline."
            if self.minimum is None:
                return ("need_minimum", required + " To find the most you can remove, what minimum run time must you keep?",
                        evidence)
            largest = self.duration - self.minimum
            answer = (f"You can cut exactly {_minutes(cut)}." if largest == cut
                      else f"You can cut between {cut} and {_minutes(largest)}.")
            return "range", answer, {**evidence, "max_reduction_minutes": largest}
        if intent == "retain":
            lead = f"You can keep {_minutes(setting)} of the {self.duration}-minute run."
        elif intent == "cut":
            lead = f"Cut {_minutes(cut)}. The setting is {_minutes(setting)}."
        elif cut:
            lead = f"Shorten the timer by {_minutes(cut)}, to {_minutes(setting)}."
        else:
            lead = f"No change needed. Keep the {self.duration}-minute run."
        if cut == 0:
            return "keep", f"{lead} {latest_case}", evidence
        next_finish = latest + setting + 1
        answer = (f"{lead} With the {self.clock(latest)} start, "
                  f"it then finishes at {self.clock(latest + setting)}. A {setting + 1}-minute run "
                  f"would finish at {self.clock(next_finish)} and miss the deadline.")
        return "shorten", answer, {**evidence, "one_minute_longer_finish": next_finish}

    def _actual_need(self, cases, fits, latest_case, intent, ask):
        dependency = intent == "depends_on_start"
        if fits == len(cases):
            lead = "No. Neither start needs a change." if dependency else "No change needed."
            if intent == "which_start":
                lead = "Neither start needs a change."
            return "no", f"{lead} {latest_case}"
        details = []
        for case in cases:
            start = case["start"]
            available = self.last_finish - start
            if case["meets_deadline"]:
                action = "No change is needed."
            elif self.minimum is not None and self.minimum > available:
                action = f"Even the {self.minimum}-minute minimum would finish late at {self.clock(start + self.minimum)}."
            elif available < 0:
                action = "Even a zero-minute setting would miss the deadline."
            elif available == 0:
                action = "Only a zero-minute setting would fit."
            else:
                action = f"Shorten the run by at least {_minutes(self.duration - available)}."
            details.append(f"With the {self.clock(start)} start, it finishes at {self.clock(case['finish'])}. {action}")
        if fits == 0:
            if dependency:
                return "no", " ".join(["No. Both starts need a change.", *details])
            if intent == "which_start":
                return "yes", " ".join(["Both starts need a change.", *details])
            return "yes", " ".join(["Yes.", *details])
        if ask:
            details.append("Which start applies?")
        if dependency:
            return "yes", " ".join(["Yes.", *details])
        return "depends", " ".join(["It depends on when it starts.", *details])

    def evaluate(self, intent, actual_start=None, *, this_run=False, goal="deadline"):
        single = (this_run or intent == "actual") and actual_start is not None
        starts = (actual_start,) if single else self.starts
        cases = [{"start": s, "finish": s + self.duration, "meets_deadline": s + self.duration <= self.last_finish}
                 for s in starts]
        latest = starts[-1]
        fits = sum(case["meets_deadline"] for case in cases)
        below_minimum = self.duration < (self.minimum or 0)
        data = {"intent": intent, "goal": goal, "device": self.device, "duration_minutes": self.duration,
                "deadline": self.deadline, "deadline_relation": self.relation, "last_allowed_finish": self.last_finish,
                "scope": "this_run" if this_run or intent == "actual" else "all_starts",
                "observed_start": actual_start, "minimum_run_minutes": self.minimum, "scenarios": cases}
        finish = self.clock(latest + self.duration)
        latest_case = f"With the {self.clock(latest)} start, it finishes at {finish}."
        if intent == "current_duration":
            decision, answer = "current", f"The current setting is {_minutes(self.duration)}."
        elif intent == "setup":
            answer = (f"I’ll use the {self.duration}-minute run, the possible starts of {self.clock(starts[0])} "
                      f"and {self.clock(starts[1])}, and the {self.clock(self.deadline)} deadline.")
            if self.minimum is not None:
                answer += f" The run must last at least {_minutes(self.minimum)}."
            decision = "recorded"
        elif intent in _CLARIFICATIONS:
            decision, answer = "clarify", _CLARIFICATIONS[intent]
        elif intent in ("guarantee", "possible_miss"):
            holds = fits == len(starts) if intent == "guarantee" else fits < len(starts)
            if below_minimum and goal == "work":
                holds = False
            decision = "yes" if holds else "no"
            answer = f"{decision.title()}. {latest_case}"
        elif intent == "possible_finish":
            decision = "yes" if fits and not (below_minimum and goal == "work") else "no"
            answer = (f"{decision.title()}. With the earliest start at {self.clock(starts[0])}, "
                      f"it finishes at {self.clock(cases[0]['finish'])}.")
        elif intent in ("minimum", "cut", "retain", "maximum", "allowed_cut"):
            if this_run and not single and self._duration_limit(intent, starts[0]) != self._duration_limit(intent, latest):
                return {**data, "decision": "need_start",
                        "value": f"Which start applies to this run, {self.clock(starts[0])} or {self.clock(latest)}?"}
            decision, answer, evidence = self._duration_answer(intent, latest, latest_case)
            data.update(evidence)
        elif below_minimum:
            needs_change = goal != "shorten"
            decision = "yes" if needs_change and intent != "depends_on_start" else "no"
            answer = f"{decision.title()}. A shorter run cannot meet the stated minimum at either start."
            if intent == "which_start":
                data["starts_needing_change"] = list(starts) if needs_change else []
        else:
            decision, answer = self._actual_need(cases, fits, latest_case, intent,
                                                 ask=actual_start is None and intent != "which_start")
            if intent == "which_start":
                data["starts_needing_change"] = [case["start"] for case in cases if not case["meets_deadline"]]
        if below_minimum and intent in ("guarantee", "possible_finish", "possible_miss", "actual", "which_start", "depends_on_start"):
            answer += f" The {self.duration}-minute setting falls short of the {_minutes(self.minimum)} required."
        if self.relation == "before" and decision not in ("clarify", "current"):
            answer += f" The last on-time minute is {self.clock(self.last_finish)}."
        return {**data, "decision": decision, "value": answer}


def timer_deadline_context(messages):
    """Use the stated plan and later questions only within a recognized exchange."""
    plan = result = actual = None
    duration_turn = 1
    for index, msg in enumerate(messages):
        text = " ".join(msg["content"].casefold().replace("’", "'").split())
        if msg["role"] != ("assistant" if index % 2 else "user"):
            return None
        if msg["role"] == "assistant":
            prior = result["value"].casefold().replace("’", "'")
            ack = text.rstrip(".!") in ("ok", "okay", "got it")
            corroborated = result.get("setting_evidence")
            if text != prior and not (corroborated and text == corroborated.casefold()) and not (
                ack and (result["intent"] == "setup" or "setting_change" in result)
            ):
                return None
            continue
        if index == 0:
            facts = _FACTS.match(text)
            if not facts or not (plan := DeadlinePlan.parse(facts)):
                return None
            text = text[facts.end():].strip()
            if not text:
                result = plan.evaluate("setup")
                continue
        if change := _SETTING_CHANGE.fullmatch(text):
            duration = duration_minutes(change["duration"])
            preview = bool(change["preview"])
            query = _SETTING_CHECK.fullmatch(change["question"]) if change["question"] else None
            if (duration is None or duration <= 0 or (plan.clock_style == "dial" and duration >= 12 * 60)
                    or (change["question"] and (not query or not change["punct"]))
                    or (not preview and change["punct"] == "?")
                    or (not query and (change["preview"] == "if" or change["punct"] == ","))):
                return None
            evaluated = replace(plan, duration=duration)
            if not preview:
                plan = evaluated
                duration_turn = index + 1
            result = evaluated.setting_reply("hypothetical" if preview else "confirmed", plan.duration, actual,
                                             whole_plan=not query or query["goal"] == "work",
                                             has_question=preview or bool(query))
            continue
        reference = _SETTING_CHECK.fullmatch(text)
        if (reference and reference["subject"] in ("that setting", "the new setting", "that")
                and result and "setting_change" in result):
            evaluated = replace(plan, duration=result["duration_minutes"])
            result = evaluated.setting_reply(result["setting_change"], plan.duration, actual,
                                             whole_plan=reference["goal"] == "work", has_question=True)
            continue
        if result and result["decision"] == "need_minimum" and (reply := _MINIMUM_REPLY.fullmatch(text)):
            minimum = duration_minutes(reply[1])
            if minimum is None or minimum > plan.duration:
                return None
            plan = replace(plan, minimum=minimum)
            requested = replace(plan, relation=result["deadline_relation"])
            result = requested.evaluate("allowed_cut", actual, this_run=result["scope"] == "this_run")
            continue
        observation = _OBSERVATION.fullmatch(text)
        if not observation and result and ((result["decision"] == "depends" and result["intent"] == "actual") or
                result["decision"] == "need_start" or
                (result["intent"] == "depends_on_start" and result["decision"] == "yes" and actual is None)):
            observation = re.fullmatch(rf"({_CLOCK})\.?", text)
        if observation:
            when = clock_minutes(observation[1])
            if when not in plan.starts or (_daypart(observation[1]) != (plan.clock_style == "meridiem")):
                return None
            actual = when
            if result and result["decision"] == "need_start":
                requested = replace(plan, relation=result["deadline_relation"])
                result = requested.evaluate(result["intent"], actual, this_run=True)
            else:
                result = plan.evaluate("actual", actual)
            continue
        if literal := _QUESTION_CLOCK.search(text):
            if clock_minutes(literal[2]) != plan.deadline or _daypart(literal[2]) != (plan.clock_style == "meridiem"):
                return None
            text = text[:literal.start(2)] + "the cutoff" + text[literal.end(2):]
        question = scoped_question(text, plan.device, plan.duration, result)
        if question is None:
            return None
        intent, this_run, relation, goal = question
        requested = replace(plan, relation=relation) if relation and relation != plan.relation else plan
        result = requested.evaluate(intent, actual, this_run=this_run, goal=goal)
    if result:
        result["current_duration_minutes"] = plan.duration
        result["current_duration_user_turn"] = duration_turn
    return result
