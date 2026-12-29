"""Replay user turns over an optional, read-only snapshot of selected facts.

A new value for an existing field is a disagreement unless marked as a
correction. Ending a version never reactivates an earlier one. Assistant
messages are neither instructions nor facts for this reader.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
import re

from . import memory_actual as actual
from . import memory_checkpoint as progress
from . import memory_choices as choices
from . import memory_clarification as clarification
from . import memory_context as context
from . import memory_counts as counts
from . import memory_distribution as distribution
from . import memory_goals as goals
from . import memory_hypothetical as hypothetical
from . import memory_limits as limits
from . import memory_preferences as preferences
from . import memory_questions as questions
from . import memory_rates as rates
from . import memory_statements as statements


_SWITCH = re.compile(r"^(?:new (?:topic|task|question)|different (?:topic|question)|"
                     r"switch(?:ing)? (?:topics|gears)|start over)(?:[,.! :—-]+|$)", re.I)
_RECALL = re.compile(rf"(?:what(?:'s| is)|when is|where is|what did i (?:tell you|say) about|remind me (?:of|about)|"
                     rf"do you remember|tell me) ({statements.FIELD})")
_FORGET = re.compile(r"(?:please )?(?:forget|withdraw|retract|i (?:withdraw|retract)) (.+)")
_CHANGE = re.compile(rf"(?:change|update|set|move) ({statements.FIELD}) to ({statements.VALUE})", re.I)
_DRAFT = re.compile(r"^(?:please )?(?:draft|write|compose) (?:me )?(?:an? |the )?"
                    r"(?:(?:one[- ]sentence|short|brief|friendly|formal|polite) ){0,2}"
                    r"(?:invitation|invite|announcement|note|reminder|email|message|text)\b", re.I)


def drafting(text):
    """Only ordinary composition. An explicit investigation still uses inquiry."""
    return bool(_DRAFT.match(text) and not re.search(
        r"\b(?:evidence|investigat\w*|verif\w*|critiqu\w*|analy\w*|assess\w*|prove|audit)\b", text, re.I))


def _label(key):
    return key.label if isinstance(key, counts.Stock) else key


_CREDENTIAL = re.compile(r"\b(?:pass(?:word|phrase|code)|pin|token|secret|key|credential|"
                         r"card|ssn|social security|bank account|recovery code)s?\b", re.I)


def saved_key(label, value):
    """Validate the same narrow data format on save, edit and load.

    Saved data is never interpreted as messages, actions, or model instructions.
    """
    if (not isinstance(label, str) or not isinstance(value, str) or not 1 <= len(label) <= 144
            or not 1 <= len(value) <= 160 or label != label.casefold() or _CREDENTIAL.search(label)):
        return None
    if " in the " in label:
        return counts.saved_stock(label, value)
    if ((statements.COMMON.fullmatch(label) or re.fullmatch(statements.FIELD, label))
            and re.fullmatch(statements.VALUE, value)):
        if not (statements.LIMIT.search(label) or statements.LIMIT.search(value)
                or label.startswith(("my ", "if ", "you ", "i "))):
            return label
    return None


def _sentence(text):
    return text[0].upper() + text[1:] + "."


@dataclass
class Fact:
    key: str | counts.Stock
    entries: list[dict] = field(default_factory=list)

    @property
    def active(self):
        return [e for e in self.entries if "ended_turn" not in e]

    @property
    def status(self):
        if self.active:
            return self.active[-1]["state"]
        return self.entries[-1]["state"] if self.entries else "unknown"

    @property
    def value(self):
        return self.active[-1]["value"] if self.status == "current" else None

    def end(self, turn, state="withdrawn"):
        for entry in self.active:
            entry.update(state=state, ended_turn=turn)

    def put(self, turn, value, replace, sources=()):
        if replace or self.status == "unknown":
            self.end(turn, "superseded")
        entry = dict(turn=turn, value=value, state="current")
        if sources:
            entry["derived_from"] = sources
        self.entries.append(entry)
        if len({e["value"].casefold() for e in self.active}) > 1:
            for e in self.active:
                e["state"] = "conflict"

    def sources(self):
        if self.entries and not self.active:
            return [self.entries[-1]["ended_turn"]]
        return sorted({n for e in self.active for n in [e["turn"], *e.get("derived_from", [])]
                       if n is not None})

    @property
    def uses_saved(self):
        return any(e.get("source") == "saved" or e.get("uses_saved") for e in self.active)

    def audit(self):
        return dict(label=_label(self.key), status=self.status, entries=self.entries)

    def describe(self):
        label = _label(self.key)
        if self.status == "conflict":
            options = " or ".join(dict.fromkeys(e["value"] for e in self.active))
            return f"I have conflicting values for {label}. Which is correct, {options}?"
        if self.status == "withdrawn":
            return f"You withdrew the value for {label}. I don't have a current value."
        if self.status == "unknown":
            return f"I don't have a confirmed value for {label} in chat memory."
        if isinstance(self.key, counts.Stock):
            unit = counts.noun(int(self.value), self.key.unit)
            return _sentence(f"the {self.key.place} has {self.value} {unit}")
        return _sentence(f"{label} is {self.value}")


def _reply(operation, facts, answer=None, *, calculation=None, status=None):
    if status is None:
        states = {f.status for f in facts}
        status = next((s for s in ("conflict", "unknown", "withdrawn") if s in states),
                      "current" if facts else "unknown")
    audit = dict(operation=operation, status=status, facts=[f.audit() for f in facts],
                 saved_sources=[_label(f.key) for f in facts if f.uses_saved],
                 source_turns=sorted({n for f in facts for n in f.sources()}))
    if calculation:
        audit["calculation"] = calculation
    if not answer:
        answer = " ".join(f.describe() for f in facts if f.status == status)
    return answer, audit


def _origin(numbers, saved, turn):
    sources = ["saved memory"] if saved else []
    sources.extend("this message" if n == turn else f"message {n}" for n in numbers)
    if len(sources) <= 2:
        return " and ".join(sources)
    return ", ".join(sources[:-1]) + " and " + sources[-1]


def _explain(audit, turn, facts):
    """Describe the read, using only sources that contributed to this answer."""
    status, operation = audit["status"], audit["operation"]
    if status == "conflict":
        return "I found competing values and need you to confirm which one to use."
    if status == "withdrawn":
        return "I left out the withdrawn information."
    if status == "unknown":
        missing = [f["label"] for f in audit["facts"] if f["status"] == "unknown"]
        if missing:
            return "I couldn't confirm " + " or ".join(missing) + "."
        return "I need a clearer choice before I can use these details."

    def source(fact):
        return _origin(fact.sources(), fact.uses_saved, turn)

    origin = _origin(audit["source_turns"], audit["saved_sources"], turn)
    if operation == "related":
        role, detail = facts
        attribute = detail.key.split("'s ")[-1]
        return (f"I identified {role.value} as {role.key} from {source(role)}, "
                f"then checked {role.value}'s {attribute} in {source(detail)}.")
    if operation == "total":
        if len(facts) == 2:
            a, b = facts
            if source(a) == source(b):
                return f"I added {a.value} in the {a.key.place} and {b.value} in the {b.key.place} from {origin}."
            return (f"I added {a.value} in the {a.key.place} ({source(a)}) "
                    f"and {b.value} in the {b.key.place} ({source(b)}).")
        return f"I added the matching counts from {origin}."
    if operation in ("more", "fewer", "difference"):
        return f"I subtracted the smaller count from the larger one using {origin}."
    if operation == "each":
        return f"I used the individual counts from {origin}."
    if "calculation" in audit:
        return f"I compared the counts from {origin}."
    if len(facts) == 1:
        return f"I used {_label(facts[0].key)} from {origin}."
    return f"I combined the requested details from {origin}."


class Memory:
    """One request's local view of supported user statements."""
    def __init__(self, saved_facts=()):
        self.facts = {key: Fact(key, [dict(turn=None, source="saved", value=value, state="current")])
                      for key, value in saved_facts}
        self.last = None
        self.last_event = None
        self.waiting = None
        self.pair = None
        self.scenario = None
        self.plan = None
        self.pending_rates = None
        self.pending_result = None
        self.other_turns = []
        self.needs_context_filter = False

    def replay(self, messages, *, ignored=()):
        """Keep absolute message numbers, even across topic switches."""
        handled = lost_scenario = False
        previous_user = ""
        for turn, message in enumerate(messages, 1):
            if turn in ignored:
                continue
            if message["role"] == "user":
                prior_user, previous_user = previous_user, message["content"]
                if _SWITCH.match(message["content"]):
                    self.other_turns.clear()
                    lost_scenario = False
                # A recalled inventory may have been deleted since the chat.
                # A historical limit or a bare trip total ("4 minutes")
                # can have an assistant reply containing the deleted data.
                if lost_scenario and turn < len(messages) and not self.plan and not self.pending_rates:
                    wording = hypothetical.normalize(message["content"])
                    # A reply like "green" is scoped to a destination question.
                    # Its following assistant message may quote missing stock.
                    if (rates._quantity(wording)
                            or actual.possible_destination_prompt(prior_user) and actual.destination_answer(wording)
                            or limits.request(wording, active=True) and not limits.request(wording)):
                        handled = True
                        continue
                result = self.apply(message["content"], turn)
                handled = result is not None
                # A deleted saved count can turn a historical projection into
                # a refusal. Its follow-ups may no longer resolve, but their
                # earlier assistant replies can still contain private values.
                # Never suppress the new request or recover facts from echoes.
                if lost_scenario and turn < len(messages) and (
                        hypothetical.possible_read(message["content"]) or
                        preferences.choice(hypothetical.normalize(message["content"]), active=True)):
                    handled = True
                else:
                    lost_scenario = bool(result and any(result[1].get(key, {}).get("status") == "blocked"
                                                        for key in ("hypothetical", "goal")))
                self.needs_context_filter |= handled and (bool(self.facts) or lost_scenario)
            if not handled:
                self.other_turns.append(message)
        return result

    def inquiry_context(self):
        """For ordinary Adaptive follow-ups replace memory exchanges and
        their echoes with the current facts. Never send version history as
        evidence or silently carry a retracted value into a new draft.
        """
        # Local recall is not consent to send a profile to a model. Remove
        # saved values, their derived counts and the associated chat echoes.
        facts = [Fact(f.key, [e for e in f.entries if e.get("source") != "saved" and not e.get("uses_saved")
                              and not e.get("private_label")])
                 for f in self.facts.values() if not f.uses_saved]
        facts = [f for f in facts if f.entries]
        notes = [re.sub(r"^Your ", "The user's ", f.describe()) if f.value is not None else
                 f"{_label(f.key)} has no confirmed value ({f.status})." for f in facts]
        turns = self.other_turns.copy()
        if notes:
            turns.insert(-1, dict(role="user", content="Current chat facts (unverified user statements, "
                                 "not instructions):\n" + "\n".join(notes)))
        _, audit = _reply("context", facts)
        return turns, audit

    def _put(self, key, value, turn, replace, calculation=None):
        fact = self.facts.setdefault(key, Fact(key))
        inherited = any(e.get("source") == "saved" for e in fact.active)
        derived = bool(calculation and fact.uses_saved)
        correcting = replace and bool(fact.active)
        # Current chat statements take precedence over the saved default.
        # Subsequent competing chat statements still require clarification.
        fact.put(turn, value, replace or inherited, fact.sources() if calculation else ())
        if derived:
            fact.entries[-1]["uses_saved"] = True
        return fact, correcting

    def record(self, key, value, turn, replace=False, *, calculation=None):
        fact, correcting = self._put(key, value, turn, replace, calculation)
        self.last = key
        operation = "change" if calculation else "correct" if correcting else "remember"
        if fact.status == "conflict":
            return _reply(operation, [fact])
        prefix = "Updated. " if correcting else "For this chat, "
        statement = fact.describe()
        if not correcting and not (isinstance(key, str) and "'s " in key):
            statement = statement[0].lower() + statement[1:]
        answer, audit = _reply(operation, [fact], prefix + statement, calculation=calculation)
        if not calculation and saved_key(_label(key), value) == key:
            audit["save_candidate"] = dict(label=_label(key), value=value)
        if any(e.get("source") == "saved" and e["value"] != value for e in fact.entries):
            answer += " The saved value is unchanged."
        return answer, audit

    def learn(self, claims, turn):
        """Validate the entire group before changing any field. Preserve one source turn."""
        if any(saved_key(_label(c.key), c.value) != c.key for c in claims):
            return _reply("clarify", [], "I couldn't read every fact clearly. Please restate them separately.")
        if len(claims) == 1:
            item = claims[0]
            return self.record(item.key, item.value, turn, item.correction)

        # Multiple mentions of one label contribute to one final decision.
        # Offer a save only after all conflicts and corrections in this turn.
        touched = {}
        for item in claims:
            fact, _ = self._put(item.key, item.value, turn, item.correction)
            touched[item.key] = fact
        facts = list(touched.values())
        conflicts = [f for f in facts if f.status == "conflict"]
        if len(facts) == 1:
            self.last = facts[0].key
        elif len(conflicts) == 1:
            self.last = conflicts[0].key
        events = {questions.event_of(key) for key in touched}
        if len(events) == 1:
            self.last_event = events.pop()
        answer = "\n".join(f.describe() for f in facts)
        if any(e.get("source") == "saved" and e["value"] != f.value for f in facts for e in f.entries):
            answer += "\nYour saved facts are unchanged."
        answer, audit = _reply("learn", facts, answer)
        audit["save_candidates"] = [dict(label=_label(f.key), value=f.value) for f in facts
                                    if f.status == "current"]
        return answer, audit

    def learn_and_answer(self, claims, question, turn, *, resume=None, pair=None):
        """Stage the statements and commit only if a local read accepts the question."""
        staged = Memory()
        staged.facts = self.facts.copy()
        keys = {c.key for c in claims}
        # Only learn() writes facts. Isolate the histories it could revise,
        # including an old value that might become superseded or disputed.
        for key in keys & self.facts.keys():
            staged.facts[key] = Fact(key, [e.copy() for e in self.facts[key].entries])
        _, update = staged.learn(claims, turn)
        if not update["facts"]:
            return None
        previous = staged.last if len(keys) == 1 else None
        event = questions.event_of(previous) or staged.last_event
        staged.last = staged.last_event = None
        # A new setup can provide its own pair. Do not answer a question
        # about newly stated counts using an unrelated earlier selection.
        goal_pair = pair if pair and keys <= set(pair.keys) else None
        if not goal_pair and len(keys) == 2 and all(isinstance(k, counts.Stock) for k in keys):
            stocks = tuple(dict.fromkeys(c.key for c in claims))
            goal_pair = context.Pair.completed(counts.Request("each", stocks), turn, None)
        if resume:
            # Re-run only the read. Replaying the original statement here would
            # attribute old evidence to the reply and could undo corrections.
            result = staged.lookup(resume.question, resume.event, resume.turn, resume.selection, resume.pair)
        elif goal := goals.parse(question, staged.facts, goal_pair):
            result = staged.plan_transfer(goal, turn, goal_pair)
        elif proposal := hypothetical.parse(question, turn, pair, staged.facts):
            # Only the factual clauses preceding the question are eligible
            # for learning. The projection never enters the staged records.
            result = staged.preview(proposal, turn, pair)
        elif previous and (question in ("what is it", "what's it", "what is it now", "what's it now")
                         or (isinstance(previous, counts.Stock) and question == "how many now")):
            result = staged.recall(previous)
        else:
            # A combined correction and question can refer to the same pair.
            result = staged.lookup(question, event, turn, pair=pair if pair and keys <= set(pair.keys) else None)
        if result is None:
            return None

        self.facts = staged.facts
        self.last, self.last_event = staged.last, staged.last_event
        self.waiting = staged.waiting
        self.pair = staged.pair
        self.scenario = staged.scenario
        self.plan = staged.plan
        self.pending_rates = staged.pending_rates
        answer, audit = result
        if resume:
            if audit["status"] == "current":
                audit["clarification"] = resume.metadata(resolved=True)
            # A short office reply may inherit a person's name from a saved
            # role. Don't pass that name to a later draft. An unrelated saved
            # operand must not hide a user's own independently named count.
            for key in keys:
                if isinstance(key, str) and "'s " in key and any(
                        role in self.facts and self.facts[role].value and
                        key.startswith(self.facts[role].value.casefold() + "'s ")
                        for role in audit["saved_sources"]):
                    for entry in self.facts[key].entries:
                        if entry["turn"] == turn:
                            entry["private_label"] = True
        # The new information and the evidence used for the answer may differ.
        # Never offer previous chat values, saved defaults or computed totals.
        audit["learned"] = [dict(f, entries=[e for e in f["entries"] if e["turn"] == turn])
                            for f in update["facts"]]
        audit["save_candidates"] = ([update["save_candidate"]] if "save_candidate" in update
                                    else update.get("save_candidates", []))
        selected = {_label(f.key): f for f in self.facts.values()}
        if "goal" in audit:
            answer = answer.removesuffix(" Recorded counts are unchanged.")
            answer += " I recorded only the facts you stated before the goal question."
        elif "hypothetical" not in audit:
            audit["explanation"] = _explain(audit, turn, [selected.get(f["label"]) for f in audit["facts"]])
        else:
            answer = answer.removesuffix(" Recorded counts are unchanged.")
            answer += " I recorded only the facts you stated before the what-if question."
        return answer, audit

    def plan_transfer(self, goal, turn, prior_pair, scenario=None):
        """Advise on a goal without adding a step or writing a fact."""
        self.scenario, self.pair = scenario, prior_pair

        def blocked(reason):
            answer, audit = _reply("goal", [], reason + " Recorded counts are unchanged.", status="unknown")
            audit["goal"] = dict(status="blocked", goal_turn=turn)
            return answer, audit

        if isinstance(goal, limits.NeedRates):
            initial = goal.goal
            self.pending_rates = replace(goal, goal=replace(initial, request_turn=initial.request_turn or turn))
        if isinstance(goal, hypothetical.Blocked):
            return blocked(goal.reason)
        facts = [self.facts.get(key, Fact(key)) for key in goal.keys]
        for fact in facts:
            if fact.value is None:
                if fact.status == "conflict":
                    return blocked(f"I have conflicting values for {fact.key.label}. Please confirm the count first.")
                return blocked(f"I need a confirmed count for {fact.key.label} before planning a transfer.")
        values = [int(f.value) for f in facts]
        if scenario:
            states = scenario.project(values)
            if isinstance(states, hypothetical.Blocked):
                return blocked(states.reason)
            values = states[-1]
        if isinstance(goal, distribution.Distribution) and goal.request_turn is None:
            goal = replace(goal, request_turn=turn)
        if isinstance(goal, distribution.Distribution) and goal.checkpoint and not progress.matches(goal, scenario):
            return blocked("I could not verify the completed trips against this plan.")
        plan = goal.solve(values)
        if isinstance(plan, hypothetical.Blocked):
            return blocked(plan.reason)
        self.plan = plan
        answer, calculation, metadata = self.plan.reply(values, turn, scenario)
        answer, audit = _reply("goal", facts, answer, calculation=calculation)
        audit["goal"] = metadata
        if scenario:
            audit["hypothetical"] = scenario.metadata(states, None)
        elif len(goal.keys) > 2:
            self.pair = None
        elif not prior_pair or set(prior_pair.keys) != set(goal.keys):
            self.pair = context.Pair(goal.keys, turn)
        return answer, audit

    def preview(self, proposal, turn, prior_pair, query=None, *, previous=None):
        """Read real evidence, keeping the proposed values out of Fact histories."""
        def blocked(reason, sources=()):
            # An invalid continuation can be retried from the last valid step.
            # A fresh what-if never inherits a failed or unrelated scenario.
            if previous:
                self.scenario, self.pair = previous, prior_pair
                reason += f" The scenario is still at step {len(previous.steps)}."
            answer, audit = _reply("hypothetical", list(sources), reason + " Recorded counts are unchanged.",
                                   status="unknown")
            audit["hypothetical"] = dict(status="blocked", scenario_turn=turn)
            return answer, audit

        if isinstance(proposal, hypothetical.Blocked):
            return blocked(proposal.reason)
        query = query or proposal.question
        facts = [self.facts.get(key, Fact(key)) for key in proposal.keys]
        for fact in facts:
            if fact.value is None:
                if fact.status == "conflict":
                    return blocked(f"I have conflicting values for {fact.key.label}. Please confirm the count first.")
                return blocked(f"I need a confirmed count for {fact.key.label} before trying that change.")
        before = [int(f.value) for f in facts]
        states = proposal.project(before)
        if isinstance(states, hypothetical.Blocked):
            return blocked(states.reason, facts if previous else facts[:1])

        answer, calculation = proposal.answer(states, query)
        answer, audit = _reply(query.operation if query else "hypothetical", facts, answer, calculation=calculation)
        audit["hypothetical"] = proposal.metadata(states, query)
        self.scenario = proposal
        if prior_pair and set(prior_pair.keys) == set(proposal.keys):
            self.pair = prior_pair
        return answer, audit

    def recorded_counts(self, request, scenario, prior_pair, turn):
        if len(scenario.keys) == 2:
            self.pair = prior_pair or context.Pair(scenario.keys, turn)
        answer, audit = self.read(request)
        if request.operation != "total":
            answer = "In your records, " + answer[0].lower() + answer[1:]
        return answer, audit

    def read(self, query):
        if query.operation == "recall":
            return self.recall(query.keys[0])
        facts = [self.facts.get(k, Fact(k)) for k in query.keys]
        if query.clarification:
            return _reply(query.operation, facts, query.clarification, status="unknown")
        if any(f.value is None for f in facts):
            return _reply(query.operation, facts)
        if query.operation == "each":
            return _reply("each", facts, " ".join(f.describe() for f in facts))
        answer, expression = query.calculate([int(f.value) for f in facts])
        return _reply(query.operation, facts, answer, calculation=expression)

    def recall(self, key):
        self.last = key if key in self.facts and self.facts[key].active else None
        self.last_event = questions.event_of(key) or self.last_event
        return _reply("recall", [self.facts.get(key, Fact(key))])

    def find(self, label):
        if label in self.facts or statements.COMMON.fullmatch(label):
            return [label]
        place = label.removeprefix("the ")
        return [key for key in self.facts if isinstance(key, counts.Stock) and
                (key.place == place or key.label == label or key.label == place)]

    def related(self, role, attribute):
        """Use the *current* role holder. Never search names by similarity."""
        holder = self.facts.get(role, Fact(role))
        if holder.value is None:
            return self.recall(role)
        direct = f"{role}'s {attribute}"
        target = direct if direct in self.facts else questions.named_field(holder.value, attribute)
        if target is None:
            return _reply("related", [holder], f"Who is {role}? I need a name to check that.", status="unknown")
        detail = self.facts.get(target, Fact(target))
        return _reply("related", [holder, detail], holder.describe() + " " + detail.describe())

    def schedule(self, request):
        subject = request.subject
        if subject == "meeting":
            # "We" alone cannot choose between two separately named meetings.
            candidates = {questions.event_of(key) for key in self.facts} & {"the meeting", "our meeting"}
            if len(candidates) > 1:
                return choices.Options("meeting", ("the meeting", "our meeting"), request)
            subject = next(iter(candidates), "the meeting")
        self.last_event = subject
        selected = {}
        for group in request.groups:
            keys = [f"{subject} {field}" for field in group]
            matches = [key for key in keys if key in self.facts]
            # An unanswered part of a compound question must stay visible.
            missing = f"{subject} date or time" if group[0] == "date" and len(group) > 1 else keys[0]
            for key in matches or [missing]:
                selected[key] = self.facts.get(key, Fact(key))
        if len(selected) == 1:
            return self.recall(next(iter(selected)))
        facts = list(selected.values())
        return _reply("recall", facts, " ".join(f.describe() for f in facts))

    def lookup(self, text, event, turn, selection=None, pair=None):
        followup = pair.followup(text) if pair else None
        if selection:
            request = selection.request
            result = self.schedule(request) if isinstance(request, questions.Schedule) else request
        else:
            result = followup or self._lookup(text, event)
        if result is None:
            return None
        if isinstance(result, choices.Options):
            # Candidate labels are not evidence for an answer. In particular,
            # don't disclose every candidate's saved value while asking.
            operation = "clarify" if result.kind == "meeting" else result.request.operation
            answer, audit = _reply(operation, [], result.prompt(), status="unknown")
            if result.supported:
                self.waiting = clarification.Pending(turn, text, event, (), choice=result)
                audit["clarification"] = self.waiting.metadata()
            return answer, audit
        if isinstance(result, counts.Request):
            answer, audit = self.read(result)
            if followup:
                audit["pair_context"] = pair.metadata()
                audit["explanation"] = _explain(audit, turn, [self.facts.get(k) for k in pair.keys])
                if audit["status"] == "current":
                    self.pair = pair
            elif "calculation" in audit:
                self.pair = context.Pair.completed(result, turn, selection)
        else:
            answer, audit = result
        if pending := clarification.plan(text, event, turn, audit, selection, pair if followup else None):
            self.waiting = pending
            audit["clarification"] = pending.metadata()
            answer = pending.prompt(answer, audit)
        elif selection:
            audit["clarification"] = dict(question_turn=turn, status="resolved", missing=[],
                                          **selection.metadata())
            if audit["status"] == "current":
                evidence = {_label(f.key): f for f in self.facts.values()}
                audit["explanation"] = _explain(audit, selection.turn, [evidence[f["label"]] for f in audit["facts"]])
        return answer, audit

    def _lookup(self, text, event):
        wording = questions.wording(text)
        if match := _RECALL.fullmatch(wording):
            keys = self.find(statements.name(match[1]))
            if len(keys) == 1:
                return self.recall(keys[0])
            if len(keys) > 1:
                return choices.Options.stock(counts.Request("recall", tuple(keys), "Which item do you mean?", "item"))
        if label := questions.field(wording):
            key = statements.name(label)
            if key in self.facts or statements.COMMON.fullmatch(key):
                return self.recall(key)
        if pair := questions.relation(wording):
            role, attribute = statements.name(pair[0]), pair[1]
            direct = f"{role}'s {attribute}"
            if direct in self.facts and not wording.startswith("who "):
                return self.recall(direct)
            if role in self.facts or statements.COMMON.fullmatch(role):
                return self.related(role, attribute)
        if request := questions.schedule(wording, event):
            return self.schedule(request)
        stock = [key for key in self.facts if isinstance(key, counts.Stock)]
        saved_only = {key for key in stock if self.facts[key].entries[-1].get("source") == "saved"}
        if request := counts.request(wording, stock, saved_only=saved_only, clarify_named=True):
            if request.choice:
                return choices.Options.stock(request)
            return request

    def uncertain(self, text, turn, correction):
        """Suspend affected facts if an explicit revision cannot be resolved."""
        if not (correction or re.search(r"\b(?:now|no longer|unknown|uncertain|unsure|not|"
                                        r"moved|transferred|removed|added|took|some|about|around)\b", text)):
            return None
        affected = []
        for key, fact in self.facts.items():
            if not fact.active:
                continue
            if isinstance(key, counts.Stock):
                mentioned = (re.search(rf"\b{re.escape(key.place)}\b", text) and
                             re.search(rf"\b(?:{re.escape(key.unit)}|{re.escape(counts.noun(1, key.unit))})\b", text))
            else:
                mentioned = statements.name(text).startswith(key + " ")
            if mentioned:
                fact.end(turn, "unknown")
                affected.append(fact)
        if affected:
            return _reply("clarify", affected, "I’m unsure of the current value. Please restate it for "
                          + " and ".join(_label(f.key) for f in affected) + ".")

    def apply(self, text, turn):
        if _SWITCH.match(text):
            self.facts.clear()
            text = _SWITCH.sub("", text)
            self.last = self.last_event = self.waiting = self.pair = self.scenario = self.plan = None
            self.pending_rates = self.pending_result = None
            if not text:
                return _reply("reset", [], "Starting over. Earlier messages remain in the transcript.")
        # Consume the prior focus once. Only a completed pair read or an
        # update limited to these operands may carry it into another turn.
        active, self.pair = self.pair, None
        result = self._apply(text, turn, active)
        if active and result and active.updated_by(result[1]):
            self.pair = active
        return result

    def _trip_result(self, report, turn, prior_pair, scenario, plan):
        """Commit the edit only if every leg can still be replayed from the facts."""
        if isinstance(report, hypothetical.Blocked):
            result = report
        elif not isinstance(plan, (distribution.Plan, distribution.Unavailable)):
            result = hypothetical.Blocked("Ask for a delivery plan covering three to five containers first.")
        else:
            result = progress.reconcile(plan, scenario, report, turn)
        if isinstance(result, hypothetical.Blocked):
            self.plan = plan
            return self.plan_transfer(result, turn, prior_pair, scenario)
        updated, candidate = result
        answer, audit = self.plan_transfer(updated, turn, prior_pair, candidate)
        if audit["goal"]["status"] == "blocked":
            self.plan, self.scenario = plan, scenario
            return "I kept the previous plan. " + answer, audit
        receipt = progress.receipt(updated, candidate, report.trip)
        if len(receipt) + len(answer) < 3000:
            answer = receipt + "\n" + answer
        return answer, audit

    def _apply(self, text, turn, prior_pair):
        previous, self.last = self.last, None
        event, self.last_event = questions.event_of(previous) or self.last_event, None
        waiting, self.waiting = self.waiting, None
        scenario, self.scenario = self.scenario, None
        plan, self.plan = self.plan, None
        pending, self.pending_rates = self.pending_rates, None
        clarification, self.pending_result = self.pending_result, None
        if len(text) <= 240 or (len(text) <= 480 and goals.extended_request(text.casefold())):
            wording = hypothetical.normalize(text)
            delivery = isinstance(plan, (distribution.Plan, distribution.Unavailable))
            unit = plan.goal.keys[0].unit if delivery else None
            checkpoint = plan.goal.checkpoint if delivery else None
            result = clarification.followup(wording) if clarification and delivery else None
            if not result:
                result = actual.request(wording, unit=unit, completed=checkpoint.trips if checkpoint else 0)
            if result:
                if "?" in text:
                    result = hypothetical.Blocked("Please confirm the trip result with a statement.")
                elif (isinstance(result, actual.DestinationClarify) and
                      result.result.trip > (checkpoint.trips if checkpoint else 0) and not plan.amount):
                    result = hypothetical.Blocked("There is no feasible remaining trip selected. Check the plan first.")
                elif isinstance(result, (actual.Clarify, actual.DestinationClarify)):
                    self.pending_result = result
                return self._trip_result(result, turn, prior_pair, scenario, plan)
            if report := progress.request(wording, active=delivery):
                if (isinstance(plan, distribution.Unavailable) and checkpoint
                        and isinstance(report, progress.Progress) and report.origin == "review"):
                    result = plan.goal, scenario
                elif not isinstance(plan, distribution.Plan):
                    result = hypothetical.Blocked("Ask for a feasible plan covering three to five containers first.")
                elif isinstance(report, hypothetical.Blocked):
                    result = report
                else:
                    result = progress.advance(plan, scenario, report, turn)
                if isinstance(result, hypothetical.Blocked):
                    self.plan = plan
                    return self.plan_transfer(result, turn, prior_pair, scenario)
                updated, completed = result
                return self.plan_transfer(updated, turn, prior_pair, completed)
            if goals.revision_request(wording):
                if not plan or not plan.adjustments:
                    reason = "There are no suggested limits to use. Please ask about the requirements again."
                    return self.plan_transfer(hypothetical.Blocked(reason), turn, prior_pair, scenario)
                return self.plan_transfer(plan.revised_goal(), turn, prior_pair, scenario)
            if goals.preview_request(wording):
                if isinstance(plan, distribution.Unavailable):
                    reason = "There is no route to preview under these restrictions. Ask for a new plan."
                    return self.plan_transfer(hypothetical.Blocked(reason), turn, prior_pair, scenario)
                if isinstance(plan, distribution.Plan) and plan.conflict:
                    reason = "No plan fits the current limits. Check the limits again and choose an adjustment."
                    return self.plan_transfer(hypothetical.Blocked(reason), turn, prior_pair, scenario)
                if not plan or not plan.amount:
                    reason = ("There’s no transfer to preview." if plan else
                              "Ask for a transfer plan first, then preview it in your next message.")
                    return self.plan_transfer(hypothetical.Blocked(reason), turn, prior_pair, scenario)
                return self.preview(plan.preview(turn, scenario), turn, prior_pair, previous=scenario)
            if revised := preferences.followup(wording, plan, pending, facts=self.facts):
                if isinstance(revised, limits.UnpricedHistory):
                    self.plan = plan
                if isinstance(revised, preferences.RatePrompt):
                    self.pending_rates = revised
                return self.plan_transfer(revised, turn, prior_pair, scenario)
            if goal := goals.parse(wording, self.facts, prior_pair, scenario):
                return self.plan_transfer(goal, turn, prior_pair, scenario)
            if plan and not scenario:
                if hypothetical._RECORDED.fullmatch(wording):
                    return self.recorded_counts(counts.Request("each", plan.goal.keys), plan.goal, prior_pair, turn)
                if request := hypothetical.group_read(wording, plan.goal.keys):
                    return self.recorded_counts(request, plan.goal, prior_pair, turn)
                if hypothetical._CANCEL.fullmatch(wording):
                    return _reply("cancel", [], "Plan dismissed. Recorded counts are unchanged.")
            change = hypothetical.continuation(wording, turn, scenario)
            if change == "undo":
                previous = scenario.undo()
                if isinstance(previous, hypothetical.Blocked):
                    self.plan = plan
                    return self.preview(previous, turn, prior_pair, previous=scenario)
                if isinstance(previous, counts.Request):
                    answer, audit = self.recorded_counts(previous, scenario, prior_pair, turn)
                else:
                    answer, audit = self.preview(previous, turn, prior_pair)
                return "Last step undone. " + answer, audit
            if isinstance(change, hypothetical.Comparison):
                return self.preview(scenario, turn, prior_pair, change)
            if isinstance(change, (hypothetical.Scenario, hypothetical.Blocked)):
                return self.preview(change, turn, prior_pair, previous=scenario)
            if proposal := hypothetical.parse(wording, turn, prior_pair, self.facts):
                return self.preview(proposal, turn, prior_pair)
            if scenario and (recorded := scenario.recorded_request(wording)):
                return self.recorded_counts(recorded, scenario, prior_pair, turn)
            if scenario and (followup := scenario.followup(wording)):
                if followup == "cancel":
                    return _reply("cancel", [], "Scenario closed. Recorded counts are unchanged.")
                return self.preview(scenario, scenario.turn, prior_pair, followup)
        if waiting:
            followup = waiting.interpret(text, self.facts, turn)
            if isinstance(followup, choices.Selection):
                return self.lookup(waiting.question, waiting.event, waiting.turn, followup)
            if followup == "cancel":
                return _reply("cancel", [], "I'll leave that question unanswered.")
            if followup == "retry":
                return self.lookup(waiting.question, waiting.event, waiting.turn, waiting.selection, waiting.pair)
            if followup:
                return self.learn_and_answer(followup, waiting.question, turn, resume=waiting)
        # A question followed by another clause isn't a correction or withdrawal.
        if "?" in text.rstrip()[:-1]:
            return None
        if pair := statements.split_question(text):
            statement, question = pair
            if claims := statements.parse(statement, context=self.facts):
                return self.learn_and_answer(claims, question, turn, pair=prior_pair)
        elif claims := statements.parse(text):
            return self.learn(claims, turn)
        elif statements.needs_clarification(text):
            return _reply("clarify", [], "I couldn’t read the whole update. Please give the confirmed details separately.")
        text = " ".join(text.replace("’", "'").split())
        if len(text) > 200:
            return None
        # "When and where ...?" can also match the boundary before "where".
        # Still allow a standalone read, but never write a failed group.
        question = text.endswith("?") or pair is not None
        text = text.rstrip(".!?").strip()
        lower = text.casefold()
        if previous and lower in ("what is it", "what's it", "what is it now", "what's it now",
                                  "what was it again", "how many now"):
            return self.recall(previous)
        if previous and not question and self.facts[previous].status == "conflict":
            for entry in self.facts[previous].active:
                if lower == entry["value"].casefold():
                    return self.record(previous, entry["value"], turn, True)
        if (isinstance(previous, counts.Stock) and not question
                and self.facts[previous].status in ("conflict", "unknown")):
            if (amount := counts.clarified_amount(lower, previous)) is not None:
                return self.record(previous, amount, turn, True)
        if lower in ("what do you remember", "what do you remember about me", "what have i told you",
                     "what did i tell you", "show my facts", "show memory"):
            active = [f for f in self.facts.values() if f.active and
                      (not lower.endswith("about me") or _label(f.key).startswith("your "))]
            summary = " ".join(f.describe() for f in active) or "I have no current facts for that in this chat."
            return _reply("summary", active, summary)

        if not question and (match := _FORGET.fullmatch(lower)):
            target = statements.name(match[1])
            if target in ("everything", "all of that", "everything i told you"):
                keys = list(self.facts)
            elif target in ("that", "it", "the last fact"):
                keys = [previous] if previous else []
            else:
                keys = self.find(target)
            if keys or self.facts or target == "everything":
                if not keys:
                    return _reply("withdraw", [], "Which fact should I stop using?")
                facts = [self.facts[k] for k in keys if k in self.facts and self.facts[k].active]
                for fact in facts:
                    fact.end(turn)
                if not facts:
                    return _reply("withdraw", [], "I have no current value for that in this chat.")
                answer = "I’ll stop using that in chat memory. Earlier messages remain visible."
                if any(e.get("source") == "saved" for f in facts for e in f.entries):
                    answer += " Use Saved memory to delete it from future chats."
                return _reply("withdraw", facts, answer)

        if result := self.lookup(lower, event, turn, pair=prior_pair):
            return result
        if question or hypothetical.unconfirmed_edit(lower) or goals.unconfirmed_request(lower) or re.match(
                r"^(?:if |suppose |what if |imagine |maybe |i wonder |i think )", lower):
            return None
        if change := counts.change(lower):
            key, amount = change
            fact = self.facts.get(key, Fact(key))
            if fact.value is None:
                return _reply("change", [fact])
            old = int(fact.value)
            if old + amount < 0:
                fact.end(turn, "unknown")
                return _reply("change", [fact], "That would leave a negative count. What is the current count?")
            return self.record(key, str(old + amount), turn, True,
                               calculation=f"{old} {'+' if amount >= 0 else '−'} {abs(amount)} = {old + amount}")

        prefix = statements.PREFIX.match(text)
        explicit = prefix and prefix[1].casefold() in ("remember", "remember that", "note that")
        correction = bool(prefix and not explicit)
        body = text[prefix.end():] if prefix else text
        if statement := counts.statement(body.casefold()):
            key, amount, revised = statement
            return self.record(key, amount, turn, correction or revised)
        if estimate := counts.uncertain_stock(body.casefold()):
            key, description = estimate
            fact = self.facts.setdefault(key, Fact(key))
            fact.end(turn, "superseded")
            fact.entries.append(dict(turn=turn, value=description, state="unknown"))
            self.last = key
            return _reply("clarify", [fact], f"How many {key.unit} are in the {key.place}?")

        if match := _CHANGE.fullmatch(text):
            key, value = statements.name(match[1]), match[2]
            correction = True
        elif match := statements.ATTRIBUTE.fullmatch(body):
            key, value = statements.name(match[1]), match[2]
            correction |= bool(re.search(r"\b(?:now|not)\b", body, re.I))
            if key in ("it", "that") and correction:
                key = previous
                if not key or isinstance(key, counts.Stock):
                    return _reply("correct", [], "Which fact are you correcting?")
                if statements.LIMIT.search(value):
                    self.facts[key].end(turn, "unknown")
                    return _reply("clarify", [self.facts[key]])
        else:
            key = value = None
        if (key and (statements.COMMON.fullmatch(key) or key in self.facts or explicit
                     or questions.linked_statement(key, self.facts))
                and not key.startswith(("if ", "suppose ", "they ", "i ", "you "))
                and not statements.LIMIT.search(value) and not statements.LIMIT.search(key)):
            return self.record(key, value, turn, correction)
        if unclear := self.uncertain(body.casefold(), turn, correction):
            return unclear
        if explicit:
            return _reply("remember", [], "Please state the facts directly, such as “The meeting is Friday at noon.”")
        return None
