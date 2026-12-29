"""Resolve schedule references and corrections in the supplied conversation."""

from dataclasses import asdict, dataclass, field, replace
import re

from .arithmetic import ArithmeticContext
from .timer_clock import DEVICE, SPAN, clock_minutes, duration_minutes
from .timer_wording import lesson, timer_clarification, wording_shift


_ARTICLE = r"(?:the|my|our) "
_MEETING = r"(?:[a-z]+ ){0,2}meeting"
_FACT = re.compile(
    rf"{_ARTICLE}(?:(?P<device>{DEVICE}) (?:turns|switches) (?P<action>on|off) at"
    rf"|(?P<run>{DEVICE}) (?P<edge>starts|stops|ends) at"
    rf"|(?P<timer>{DEVICE})'s (?P<setting>on|off) timer (?:is set for|fires at)"
    rf"|(?P<meeting>{_MEETING}) (?:is at|starts at|is scheduled for)) (?P<time>[\w :]+)"
)
_TARGET = r"(?:it|that|(?:the |my |our )?[a-z]+(?:'s)?(?: [a-z]+(?:'s)?){0,5}?)"
_SHIFT = re.compile(rf"(?:move|make|push|shift) (?P<target>{_TARGET}) (?:by )?(?P<span>{SPAN}) (?P<way>later|earlier)")
_SET = re.compile(rf"(?:move|change|set|make) (?P<target>{_TARGET}) (?:to |at )?(?P<time>(?:\d.*|noon|midnight))")
_WHEN = re.compile(rf"what time is (?P<target>{_TARGET})(?: set for| scheduled for| at)(?: now)?\?")
_NAMED_WHEN = re.compile(rf"(?:what time|when) is {_ARTICLE}(?P<target>{_TARGET})(?: now)?\?")
_WHEN_SWITCH = re.compile(rf"what time does {_ARTICLE}({DEVICE}) (?:turn|switch) (on|off)(?: now)?\?")
_ACK = re.compile(r"(?:ok(?:ay)?|got it|understood|noted|thanks|thank you|you're welcome)[.!]?")
_OFFER = re.compile(r"(?:would you like (?:me )?to|shall we|should we|could we|can we) ((?:move|change|shift|push) .+?)\?")
_OFFER_TIME = re.compile(r"(?:what about |how about |could we do )(.+?)(?: instead)?\?")
_WOULD_WORK = re.compile(r"would (.+?) work(?: instead)?\?")
_CONFIRM_OFFER = re.compile(r"(?:would you like (?:me )?to|should (?:i|we)) (?:use|confirm|go with) "
                            r"(?:that|the proposed|the suggested) time\?")
_ACCEPT = re.compile(r"(?:yes(?:,? (?:please|move it|do that|let's do that|that works))?"
                     r"|that works|let's (?:do that|use that time)|ok(?:ay)?)")
_DECLINE = re.compile(r"(?:no(?:,? (?:thanks|thank you|leave it(?: at the original time)?|keep the original time))?"
                      r"|keep the original time)")
_DECIDE_PROPOSAL = re.compile(rf"(use|accept|decline|reject) the (?:proposed|suggested) time for (?P<target>{_TARGET})")
_CANCEL = re.compile(rf"(?:cancel (?P<target>{_TARGET})|(?P<subject>{_TARGET}) (?:is|was|has been) cancel(?:l)?ed)")
_ASIDE = re.compile(r"(?:(?:by the way|on another topic|quick question)[,:] )?"
                    r"(?:how|what|where|who|which|when|why|(?:can|could) you (?:explain|define|translate|convert))"
                    r"\b[^?!.]*\?")
_PLAN_WORDS = re.compile(r"\b(?:it|that|they|them|this|those|mine|ours|instead|meeting|appointment|timer|"
                         r"schedule\w*|reschedul\w*|cancel\w*|postpone\w*|move|shift|earlier|later)\b")
_ASK_EDGE = "Do you mean move the start time later or the stop time later?"


def _normal(text):
    return " ".join(text.casefold().replace("’", "'").split())


def _offer_decision(text):
    if _ACCEPT.fullmatch(text):
        return "accept"
    if _DECLINE.fullmatch(text):
        return "decline"
    return None


def _time(text):
    # In ordinary conversation an unmarked dial time can be morning or evening.
    if re.fullmatch(r"(?:[1-9]|1[0-2]):[0-5][0-9]", text):
        return None
    return clock_minutes(text)


def _facts(text):
    items = []
    switch = r"(?:(?:turns |switches )?(?:on|off)|starts|stops|ends) at "
    for clause in re.split(rf"\.\s+|;\s*|,? and (?=(?:the|my|our) |{switch})",
                           text.rstrip(".")):
        if items and items[-1][1] and re.match(switch, clause):
            if clause.startswith(("on ", "off ")):
                clause = "turns " + clause
            clause = f"the {items[-1][0]} {clause}"
        match = _FACT.fullmatch(clause)
        if not match:
            return []
        time = _time(match["time"])
        if time is None:
            return []
        name = match["meeting"] or match["device"] or match["timer"] or match["run"]
        action = match["action"] or match["setting"] or {"starts": "on", "stops": "off", "ends": "off"}.get(match["edge"], "")
        items.append((name, action, time))
    return items


def _clock(minute):
    days, minute = divmod(minute, 1440)
    hour, minute = divmod(minute, 60)
    stamp = f"{hour % 12 or 12}:{minute:02d} {'AM' if hour < 12 else 'PM'}"
    if days == 0:
        return stamp
    if abs(days) == 1:
        return stamp + (" the next day" if days > 0 else " the previous day")
    return f"{stamp}, {abs(days)} days {'later' if days > 0 else 'earlier'}"


@dataclass(frozen=True)
class Proposal:
    minute: int
    turn: int
    role: str


@dataclass
class Event:
    name: str
    action: str
    minute: int | None
    turns: tuple[int, ...]
    proposal: Proposal | None = None
    accepted_proposal: Proposal | None = None

    @property
    def label(self):
        return f"{self.name} {self.action.upper()} timer" if self.action else self.name

    def matches(self, target):
        if self.action:
            kind = self.name.split()[-1]
            return target in {self.name, kind, "timer", self.name + " timer", self.action + " timer",
                              self.label.lower(), f"{kind} {self.action} timer", f"{self.name}'s {self.action} timer"}
        return target in {self.name, "meeting"}

    def sentence(self):
        if self.minute is None:
            return f"The {self.name} is canceled."
        verb = f"turns {self.action} at" if self.action else "is at"
        return f"The {self.name} {verb} {_clock(self.minute)}."


@dataclass(frozen=True)
class Request:
    target: str
    turn: int
    offset: int | None = None
    at: int | None = None
    operation: str = "recall"
    phrase: str | None = None
    needs_edge: bool = False
    clarification_turns: tuple[int, ...] = ()

    def new_minute(self, previous):
        if self.offset is not None:
            return previous + self.offset
        return previous // 1440 * 1440 + self.at


def _request(text, turn):
    if switch := _WHEN_SWITCH.fullmatch(text):
        return Request(f"{switch[1]} {switch[2]} timer", turn)
    if match := _WHEN.fullmatch(text) or _NAMED_WHEN.fullmatch(text):
        return Request(match["target"], turn)
    if text.startswith(("can you ", "could you ")):
        text = text.partition("you ")[2].removesuffix("?")
    if match := _SHIFT.fullmatch(text.rstrip(".!")):
        span = duration_minutes(match["span"])
        if span is not None:
            return Request(match["target"], turn, offset=span if match["way"] == "later" else -span, operation="correct")
    if match := _SET.fullmatch(text.rstrip(".!")):
        minute = _time(match["time"])
        if minute is not None:
            return Request(match["target"], turn, at=minute, operation="correct")
    if match := _CANCEL.fullmatch(text.rstrip(".!")):
        return Request(match["target"] or match["subject"], turn, operation="cancel")
    if match := _DECIDE_PROPOSAL.fullmatch(text.rstrip(".!")):
        return Request(match["target"], turn, operation="decline" if match[1] in {"decline", "reject"} else "accept")
    return None


@dataclass
class _Dialogue:
    events: dict[tuple[str, str], Event] = field(default_factory=dict)
    focus: Event | None = None
    pending: Request | None = None
    choices: list[Event] = field(default_factory=list)
    offered: Event | None = None
    away: bool = False

    def candidates(self, target, events):
        if target in ("it", "that"):
            if self.away:
                return []
            return [self.focus] if self.focus else list(events)
        target = re.sub(rf"^{_ARTICLE}", "", target)
        return [event for event in events if event.matches(target)]

    def propose(self, text, turn, role):
        if match := _OFFER.fullmatch(text):
            change = _request(match[1].removesuffix(" instead"), turn)
        elif match := _OFFER_TIME.fullmatch(text) or _WOULD_WORK.fullmatch(text):
            time, _, target = match[1].partition(" for ")
            minute = _time(time)
            change = Request(target or "it", turn, at=minute, operation="correct") if minute is not None else None
        else:
            return None
        if change is None or change.operation != "correct":
            return None
        candidates = self.candidates(change.target, self.events.values())
        if len(candidates) != 1:
            return None
        event = candidates[0]
        if event.action or event.minute is None:
            return None
        minute = change.new_minute(event.minute)
        event.proposal = Proposal(minute, turn, role)
        self.focus = self.offered = event
        self.pending, self.choices = None, []
        return self.result("propose", [event], f"{event.sentence()} Move it to {_clock(minute)}?")

    def leave_for_aside(self, text):
        if not _ASIDE.fullmatch(text) or _PLAN_WORDS.search(text) or text.startswith(("how about ", "what about ")):
            return False
        words = set(re.findall(r"[a-z]+", text))
        if any(words.intersection(e.name.split()) for e in self.events.values()):
            return False
        self.pause_for_aside()
        return True

    def pause_for_aside(self):
        self.focus = self.offered = self.pending = None
        self.choices = []
        self.away = True

    def timer_candidates(self, target):
        if target in ("it", "that"):
            if self.away:
                return []
            events = list(self.events.values())
            if self.focus:
                events = [e for e in events if e.name == self.focus.name]
            return events if all(e.action for e in events) else []
        return [e for e in self.candidates(target, self.events.values()) if e.action]

    def choose_edge(self, request, candidates, edge, turn):
        action = "on" if edge == "start" else "off"
        selected = [e for e in candidates if e.action == action]
        if selected:
            return self.resolve(replace(request, needs_edge=False), selected, turn)
        self.pending, self.choices = None, []
        return self.result("missing_time", candidates, f"I need the current {edge} time to move it later.")

    def ask_edge(self, request, candidates, turn):
        if turn != request.turn:
            request = replace(request, clarification_turns=(*request.clarification_turns, turn))
        self.pending, self.choices, self.focus = request, candidates, None
        return self.result("clarify", candidates, _ASK_EDGE)

    def answer(self, text, turn, wording):
        text, corrected = re.subn(r"^(?:actually|correction)[,:]? ", "", text)
        definition = re.sub(r"^for (?:timers|timer requests),? ", "", text)
        if taught := lesson(definition):
            phrase, edge = taught
            if definition == text and self.events and not self.timer_candidates("it") and not (
                self.pending and self.pending.phrase == phrase
            ):
                return None
            wording[phrase] = edge
            note = f'For timer requests, I understand “{phrase}” to mean move the {edge} time later.'
            if self.pending and self.pending.phrase == phrase:
                result = self.choose_edge(self.pending, self.choices, edge, turn)
                result["value"] = note + " " + result["value"]
            else:
                result = self.result("learn_wording", [], note)
            result["timer_wording_update"] = {"phrase": phrase, "edge": edge}
            return result
        if shift := wording_shift(text):
            candidates = self.timer_candidates(shift.target)
            if not candidates:
                return None
            self.offered = None
            learned = wording.get(shift.phrase)
            action = {"start": "on", "stop": "off"}.get(learned)
            needs_edge = shift.edge is None and not all(e.action == action for e in candidates)
            request = Request(shift.target, turn, offset=shift.minutes, operation="correct",
                              phrase=shift.phrase, needs_edge=needs_edge)
            if shift.edge:
                result = self.choose_edge(request, candidates, shift.edge, turn)
            elif not needs_edge:
                result = self.resolve(request, candidates, turn)
            else:
                result = self.ask_edge(request, candidates, turn)
            result["timer_wording"] = {"phrase": shift.phrase, "learned_edge": learned, "explicit_edge": shift.edge}
            return result
        if proposal := self.propose(text, turn, "user"):
            return proposal
        if facts := _facts(text):
            if len({(name, action) for name, action, _ in facts}) != len(facts):
                return None
            stated = []
            for name, action, minute in facts:
                previous = self.events.get((name, action))
                if previous and previous.minute != minute and not corrected:
                    return None
                event = Event(name, action, minute, (turn,))
                self.events[name, action] = event
                stated.append(event)
            self.focus = stated[0] if len(stated) == 1 and (corrected or len(self.events) == 1) else None
            self.offered = None
            self.pending = None
            self.choices = []
            return self.result("stated", stated, " ".join(e.sentence() for e in stated))

        if self.offered and (operation := _offer_decision(text.rstrip(".!"))):
            request = Request(self.offered.name, turn, operation=operation)
            candidates = [self.offered]
        elif (request := _request(text.removeprefix("yes, "), turn)) is not None:
            target = request.target
            if self.offered and target in ("it", "that") and request.offset is not None:
                return None
            candidates = self.candidates(target, self.events.values())
            if request.operation in ("accept", "decline"):
                candidates = [e for e in candidates if e.proposal is not None]
        elif self.pending:
            target = text.rstrip(".!").removeprefix("i meant ").removeprefix("i mean ")
            if self.pending.phrase and (clarification := timer_clarification(target)):
                name, edge, minutes = clarification
                request = self.pending if minutes is None else replace(self.pending, offset=minutes)
                if edge:
                    choices = self.choices if name == "it" else [e for e in self.choices if e.matches(name)]
                    return self.choose_edge(request, choices, edge, turn) if choices else None
                if request.needs_edge:
                    return self.ask_edge(request, self.choices, turn)
                return self.resolve(request, self.choices, turn)
            if target in ("it", "that"):
                return None
            candidates = self.candidates(target, self.choices)
            request = self.pending
            if request.needs_edge and candidates and not any(e.label.lower() == target.removeprefix("the ") for e in candidates):
                return self.ask_edge(request, candidates, turn)
        else:
            return None

        return self.resolve(request, candidates, turn)

    def resolve(self, request, candidates, turn):
        if not candidates:
            return None
        if request.phrase and request.turn != turn:
            request = replace(request, clarification_turns=(*request.clarification_turns, turn))
        self.offered = None
        if len(candidates) > 1:
            self.pending, self.choices, self.focus = request, candidates, None
            labels = ["the " + e.label for e in candidates]
            answer = "Which did you mean, " + ", ".join(labels[:-1]) + " or " + labels[-1] + "?"
            return self.result("clarify", candidates, answer)

        event = candidates[0]
        if request.phrase and request.offset is None:
            self.pending, self.choices, self.focus = request, candidates, event
            edge = "start" if event.action == "on" else "stop"
            return self.result("clarify", candidates, f"How much later should the {event.name} {edge}?")
        self.focus, self.pending, self.choices = event, None, []
        operation = request.operation
        if operation == "correct":
            if event.minute is None:
                return None
            event.minute = request.new_minute(event.minute)
            event.accepted_proposal = None
        elif operation == "cancel":
            if event.action:
                return None
            event.minute = None
            event.accepted_proposal = None
        elif operation in ("accept", "decline"):
            if event.proposal is None:
                return None
            if operation == "accept":
                event.accepted_proposal = event.proposal
                event.minute = event.proposal.minute
                if event.proposal.role == "user":
                    event.turns += (event.proposal.turn,)
        if operation != "recall":
            event.proposal = None
            if request.phrase:
                event.turns += (request.turn, *request.clarification_turns)
            else:
                event.turns += (request.turn,) if request.turn == turn else (request.turn, turn)
        return self.result(operation, [event], event.sentence())

    @staticmethod
    def result(operation, events, answer):
        return {"value": answer, "operation": operation, "events": [
            {"name": e.name, "action": e.action or "meeting", "minute": e.minute, "user_turns": list(e.turns),
             **({"status": "canceled"} if e.minute is None else {}),
             **({"proposal": asdict(e.proposal)} if e.proposal else {}),
             **({"accepted_proposal": asdict(e.accepted_proposal)} if e.accepted_proposal else {})}
            for e in events
        ]}

    def accepts_reply(self, text, previous):
        if text == _normal(previous["value"]):
            return True
        if previous["operation"] == "propose":
            if _CONFIRM_OFFER.fullmatch(text):
                return True
            if _ACK.fullmatch(text) or text.rstrip(".!") in {"that's an option", "sounds good"}:
                # The assistant acknowledged a suggestion without asking the user to choose.
                self.offered = None
                return True
        if _ACK.fullmatch(text):
            return True
        # A paraphrased clarification can name the pending choices. Its text
        # supplies neither a new time nor the user's selection.
        if self.pending:
            question = re.fullmatch(r"which (?:one|timer|meeting|event) (?:do|did) you mean, (.+)\?", text)
            if not question:
                return False
            options = re.split(r", (?:or )?| or ", question[1])
            matches = [[e.label for e in self.choices if e.matches(label.removeprefix("the "))] for label in options]
            return all(len(m) == 1 for m in matches) and {m[0] for m in matches} == {e.label for e in self.choices}
        expected = {(e["name"], "" if e["action"] == "meeting" else e["action"], e["minute"]) for e in previous["events"]}
        return set(_facts(text)) == expected


def conversation_context(messages, *, timer_wording=None, help_turns=0, ignored=()):
    """Replay the plan and handle ordinary arithmetic when earlier turns allow it."""
    dialogue = _Dialogue()
    wording = dict(timer_wording or {})
    reply = None
    ordinary_math = True
    arithmetic = ArithmeticContext()
    previous_calculation = None
    for turn, message in enumerate(messages, 1):
        # Keep source numbers tied to the complete, visible transcript.
        if turn <= help_turns or turn in ignored:
            continue
        text = _normal(message["content"])
        if message["role"] == "user":
            if previous_calculation is not None:
                # Two user turns in a row contain no answer to reference.
                arithmetic = ArithmeticContext()
            calculation = arithmetic.answer(text, turn)
            if calculation is not None:
                if turn == len(messages):
                    if ordinary_math:
                        return {"operation": "arithmetic", "calculation": calculation, "value": calculation["value"]}
                    return None
                previous_calculation = calculation
                dialogue.pause_for_aside()
                reply = None
                continue
            previous_calculation = None
            arithmetic = ArithmeticContext()
            if turn < len(messages):
                if reply is not None and _ACK.fullmatch(text) and not (
                    dialogue.offered and _offer_decision(text.rstrip(".!"))
                ):
                    continue
                if dialogue.away and re.fullmatch(r"(?:yes|no|ok(?:ay)?|thanks)[.!]?", text):
                    continue
            reply = dialogue.answer(text, turn, wording)
            if reply is not None:
                dialogue.away = False
            elif dialogue.events and turn < len(messages) and dialogue.leave_for_aside(text):
                ordinary_math = False
                continue
        elif dialogue.away:
            # Preserve the plan. An unrecognized exchange could introduce a
            # number base, custom operation, or standing output instruction.
            if previous_calculation is None or not arithmetic.confirm(previous_calculation, text, turn):
                ordinary_math = False
                arithmetic = ArithmeticContext()
            previous_calculation = None
            continue
        elif reply is not None and (proposal := dialogue.propose(text, turn, "assistant")):
            reply = proposal
        elif reply is None or not dialogue.accepts_reply(text, reply):
            reply = None
        if reply is None:
            dialogue = _Dialogue()
            if not (_ACK.fullmatch(text) or text.rstrip(".!") in {"hi", "hello"}):
                ordinary_math = False
    return reply


def schedule_context(messages):
    """Return only a schedule interpretation, preserving the schedule-only API."""
    result = conversation_context(messages)
    return result if result and result["operation"] != "arithmetic" else None
