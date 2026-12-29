"""A single, local follow-up to a specific memory read.

The question and its missing fields come from replaying user turns. Assistant
messages can neither open a request nor choose the field for a short reply.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import re

from . import memory_choices as choices
from . import memory_context as context
from . import memory_counts as counts
from . import memory_events as events
from . import memory_questions as questions
from . import memory_statements as statements


_CANCEL = re.compile(r"(?:never ?mind|cancel|skip|stop|forget it|leave it|no thanks|i (?:do not|don't) know)")
# Acknowledgments and task changes are not names, even when capitalized.
_NON_VALUE = re.compile(
    r"\b(?:ok(?:ay)?|thank(?:s|you)?|cheers|fine|hello|hey|hi|goodbye|bye|great|cool|nice|"
    r"perfect|correct|right|sure|done|yes|yeah|yep|no|nope|none|nothing|wait|later|sorry|"
    r"who|what|why|which|how|where|when|whose|pardon|hmm+|wrong|many|unknown|never|"
    r"try|please|explain|repeat|more|continue|go|again|remind|skip|pass|cancel|stop|next|"
    r"help|question|topic|forget|start|actually|unsure|whatever|nevermind|maybe|"
    r"uncertain|guess|unconfirmed|there|somewhere|it|that|this|me|you|i|not)\b", re.I)
_ROOM = re.compile(r"(?:(?i:in )?(?i:room) )?([A-Z][A-Za-z-]{0,23}|[0-9][A-Za-z0-9-]{0,12})")
_RELATED = re.compile(r"(.+)'s (office|room|location|city)")
_EVENT_FIELDS = ("day", "date", "time", "room", "location", "venue", "date or time")


def _subject(key):
    if isinstance(key, str) and not statements._ROLE_KEY.fullmatch(key):
        if key.endswith(" date or time"):
            return key.removesuffix(" date or time")
        return questions.event_of(key)


def _label(key):
    return key.label if isinstance(key, counts.Stock) else key


def _choices(key, question, event):
    """An open 'where' accepts a room. A specific 'what room' requires a room."""
    subject = _subject(key)
    if subject:
        request = questions.schedule(questions.wording(question), event)
        if request:
            for group in request.groups:
                if (key == subject + " date or time" and "date" in group or
                        key == subject + " location" and "location" in group):
                    return tuple(subject + " " + field for field in group)
    return (key,)


def _short_event(subject, choices, reply):
    owner = re.sub("^your ", "my ", subject)
    # Use the same calendar, room and clock validation as a full statement.
    for prefix in ("", "in "):
        fields = events.statement(f"{owner} is {prefix}{reply}")
        if fields and all(k in choices for k, _ in fields):
            return [statements.Claim(k, v) for k, v in fields]
    # A bare "3" following a time question cannot establish Room 3.
    if choices == [subject + " room"] and _ROOM.fullmatch(reply):
        fields = events.statement(f"{owner} is in Room {reply}")
        if fields:
            return [statements.Claim(*fields[0])]


def _valid(claim):
    key = claim.key
    if isinstance(key, counts.Stock):
        return True
    if _NON_VALUE.search(claim.value):
        return False
    if (subject := _subject(key)) and key.endswith((" date", " day")):
        owner = re.sub("^your ", "my ", subject)
        return events.statement(f"{owner} is {claim.value}") == ((key, claim.value),)
    return True


@dataclass(frozen=True)
class Pending:
    turn: int
    question: str
    event: str | None
    fields: tuple[str | counts.Stock, ...]
    partner: bool = False
    choice: choices.Options | None = None
    selection: choices.Selection | None = None
    pair: context.Pair | None = None

    def metadata(self, resolved=False):
        missing = [_label(key) for key in self.fields]
        if self.partner:
            known = self.fields[0]
            missing = [f"{known.unit} in the other {known.container}"]
        result = dict(question_turn=self.turn, status="resolved" if resolved else "waiting",
                      missing=[] if resolved else missing)
        if self.choice and not resolved:
            result["choice"] = self.choice.metadata()
        if self.selection:
            result.update(self.selection.metadata())
        return result

    def prompt(self, answer, audit):
        """Ask for one identifiable value, preserving confirmed partial answers."""
        key = self.fields[0]
        if self.partner:
            return (f"I have a count for the {key.place}. What is the other {key.container} "
                    f"called and how many {key.unit} does it have?")
        if audit["status"] == "conflict" and "?" in answer and len(self.fields) == 1:
            return answer
        if isinstance(key, counts.Stock):
            ask = f"How many {key.unit} are in the {key.place}?"
            if len(self.fields) > 1:
                return f"I need a count for each container. First, {ask[0].lower() + ask[1:]}"
            return ask
        if subject := _subject(key):
            slot = key[len(subject)+1:]
            if slot == "date or time":
                ask = f"When is {subject}?"
            elif slot == "location":
                ask = f"Where is {subject}?"
            elif slot == "room":
                ask = f"Which room is {subject} in?"
            else:
                ask = f"What {slot} is scheduled for {subject}?"
        elif statements._ROLE_KEY.fullmatch(key):
            ask = f"Who is {key}?"
        else:
            holder, prop = key.rsplit("'s ", 1)
            ask = f"What is {holder.title()}'s {prop}?"
        # Keep concrete details in a partial answer. One follow-up is easier
        # to act on than a list of every unfilled field.
        if len(self.fields) > 1 and not any(f["status"] == "current" for f in audit["facts"]):
            return f"I need a few details. {ask}"
        return f"{answer} {ask}"

    def accepts(self, key):
        if self.partner:
            known = self.fields[0]
            return (isinstance(key, counts.Stock) and key.container == known.container and
                    key.unit == known.unit and key != known)
        return any(key in _choices(k, self.question, self.event) for k in self.fields)

    def confirmed(self, claims, facts):
        """Restating one offered option is a choice, not another vote."""
        mentions = Counter(c.key for c in claims)
        result = []
        for claim in claims:
            prior = facts.get(claim.key)
            if (prior and prior.status == "conflict" and mentions[claim.key] == 1
                    and self.accepts(claim.key)
                    and any(e["value"].casefold() == claim.value.casefold() for e in prior.active)):
                claim = statements.Claim(claim.key, claim.value, True)
            result.append(claim)
        return result

    def interpret(self, text, facts, turn):
        """Return a selection, claims, retry, cancel or None for an unrelated turn."""
        if len(text) > statements.MAX_CHARS:
            return None
        reply = " ".join(text.replace("’", "'").split()).rstrip(".!").strip()
        if not reply:
            return None
        if "?" in text:
            # A tentative "red and blue?" cannot authorize a selection.
            if self.choice and reply.endswith("?") and self.choice.interpret(reply[:-1].strip(), turn):
                return "retry"
            return None
        if _CANCEL.fullmatch(reply.casefold()):
            return "cancel"
        if self.choice:
            return self.choice.interpret(reply, turn)
        if claims := statements.parse(text, context=facts):
            if any(self.accepts(c.key) for c in claims):
                return self.confirmed(claims, facts) if all(_valid(c) for c in claims) else "retry"
            return None
        # Failed typed fields must not go through the more permissive
        # standalone reader and become facts (for example, a 28:90 clock).
        body = statements.PREFIX.sub("", reply, count=1)
        if (match := statements.ATTRIBUTE.fullmatch(body)) and self.accepts(statements.name(match[1])):
            return "retry"
        if len(reply) > 80 or any(c in text for c in '"“”\x60\n'):
            return None
        key = self.fields[0]
        current = facts.get(key)
        if not self.partner and current and current.status == "conflict":
            for entry in current.active:
                if entry["value"].casefold() == reply.casefold():
                    return [statements.Claim(key, entry["value"], True)]
        if isinstance(key, counts.Stock):
            if result := counts.contextual_amount(reply.casefold(), key):
                target, value = result
                if self.accepts(target):
                    return [statements.Claim(target, value, True)]
                return "retry" if self.partner else None
            # A different unit is not an answer. Do not silently reinterpret it.
            if counts.looks_like_amount(reply.casefold()):
                return "retry"
            return None
        if _NON_VALUE.search(reply) or statements._UNRELIABLE.search(reply):
            return None
        if subject := _subject(key):
            choices = [option for field in self.fields for option in _choices(field, self.question, self.event)]
            if found := _short_event(subject, choices, reply):
                return self.confirmed(found, facts)
            if re.fullmatch(r"(?:at )?[0-9:]{1,6}(?: ?[ap]m)?", reply, re.I):
                return "retry"
        elif statements._ROLE_KEY.fullmatch(key) and statements._person(reply):
            return [statements.Claim(key, reply)]
        elif _RELATED.fullmatch(key) and (match := _ROOM.fullmatch(reply)):
            if match[1].casefold() not in events._UNSPECIFIED:
                return self.confirmed([statements.Claim(key, match[1])], facts)


def plan(question, event, turn, audit, selection=None, pair=None):
    """Identify exact unresolved fields, never infer a value for a withdrawn fact."""
    if audit["status"] not in ("unknown", "conflict") or not audit["facts"]:
        return None
    fields = []
    for fact in audit["facts"]:
        if fact["status"] == "current":
            continue
        label = fact["label"]
        key = counts.stock_label(label) or label
        if fact["status"] == "withdrawn":
            return None
        if isinstance(key, str):
            subject = _subject(key)
            if not ((subject and key[len(subject)+1:] in _EVENT_FIELDS) or
                    statements._ROLE_KEY.fullmatch(key) or _RELATED.fullmatch(key)):
                return None
        fields.append(key)
    if fields:
        return Pending(turn, question, event, tuple(fields), selection=selection, pair=pair)
    # "Both boxes" with just one known box requires a name as well as a count.
    if len(audit["facts"]) == 1 and audit["operation"] in ("total", "greater", "lesser", "most", "fewest"):
        if known := counts.stock_label(audit["facts"][0]["label"]):
            return Pending(turn, question, event, (known,), partner=True)
