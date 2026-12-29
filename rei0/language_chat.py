"""Replay user-taught wording in order, without committing anything to disk."""
from __future__ import annotations

from dataclasses import dataclass, field
import re

from . import language
from .timer_wording import lesson as timer_lesson


_QUOTED = r'"([^"\n]+)"'
_LESSON = re.compile(rf'(?:when i say {_QUOTED},? i mean {_QUOTED}|{_QUOTED} means {_QUOTED})[.!]?', re.I)
_COMMAND = re.compile(r'^(?:/teach\b|/forget\b|/vocabulary\b|when i say ["“]|["“][^"”]+["”] means )', re.I)
_USAGE = 'Try “When I say "huddle", I mean "meeting".” Use /vocabulary to review your wording.'


@dataclass
class Reading:
    messages: list
    ignored: set = field(default_factory=set)
    audit: dict = field(default_factory=dict)
    answer: str = ""


def is_lesson(text):
    return bool(_COMMAND.match(text))


def practice_target(text):
    """An empty string selects automatically. None is ordinary conversation."""
    words = text.split()
    if words and words[0].casefold() == "/practice":
        return " ".join(words[1:]).translate(language._DELIMITERS).lower()
    if re.fullmatch(r"(?:run an experiment|test what you learned|test this wording)[.!?]?", text, re.I):
        return ""


def user_lesson(text):
    return is_lesson(text) and not timer_lesson(" ".join(text.casefold().split()))


def _pair(text):
    text = text.translate(language._DELIMITERS)
    if match := _LESSON.fullmatch(text):
        return dict(phrase=match[1] or match[3], meaning=match[2] or match[4])
    if text.lower().startswith("/teach ") and text.count("=") == 1:
        phrase, meaning = text[7:].split("=")
        return dict(phrase=phrase.strip(), meaning=meaning.strip())
    raise ValueError(_USAGE)


def _describe(rule):
    return f'“{rule["phrase"]}” → “{rule["meaning"]}”'


class Vocabulary:
    def __init__(self, saved):
        language.check_rules(saved)
        self.rules = {r["phrase"]: r for r in saved}
        self.source = {key: "saved" for key in self.rules}
        self.turns = {}
        self.pending = {}

    def command(self, text, turn):
        if text.lower() == "/vocabulary":
            lines = [f"{_describe(rule)} ({self.source[key]})" for key, rule in self.rules.items()]
            lines += [f"{_describe(rule)} (needs another example)" for rule in self.pending.values()]
            if len("\n".join(lines)) > 2900:
                # Keep the full phrase for /forget even on a long list.
                lines = [f"“{key}” ({self.source.get(key, 'pending')})"
                         for key in (*self.rules, *self.pending)]
            return ("\n".join(lines) or "No wording learned yet. " + _USAGE,
                    dict(action="list", rules=list(self.rules.values()), pending=list(self.pending.values())))
        if text.lower().startswith("/forget "):
            name = language.normalize(text[8:].strip())
            names = self.rules.keys() | self.pending.keys()
            matches = [n for n in names if "{a}" in n or "{color}" in n
                       if n.split()[0] == name]
            if name not in names and len(matches) == 1:
                name = matches[0]
            if name not in names:
                raise ValueError("Choose a phrase shown in /vocabulary, including any placeholders.")
            rule = self.rules.pop(name, None) or self.pending.pop(name)
            source = self.source.pop(name, "chat")
            self.turns.pop(name, None)
            return (f'I stopped using “{name}” in this chat. Saved wording stays on this device until deleted.',
                    dict(action="forgotten", rule=rule, phrase=name, source=source))

        pair = _pair(text)
        try:
            rule = language.compile_rule([pair])
            turns = [turn]
        except language.NeedsExample as exc:
            provisional = exc.rule
            key = provisional["phrase"]
            if key in self.rules:
                raise ValueError("That pattern is already learned. Review /vocabulary before changing it.")
            if key not in self.pending:
                if len(self.rules) + len(self.pending) >= language.MAX_RULES:
                    raise ValueError("Review /vocabulary and forget a lesson before adding another.")
                self.pending[key] = provisional
                self.turns[key] = [turn]
                return (f"The first example suggests {_describe(provisional)}. {exc} I won’t use it yet.",
                        dict(action="pending", rule=provisional, source="chat", example_turns=[turn]))
            rule = language.compile_rule(self.pending[key]["examples"] + [pair])
            turns = self.turns[key] + [turn]
        key = rule["phrase"]
        language.check_rules([*self.rules.values(), rule])
        if key not in self.pending and len(self.rules) + len(self.pending) >= language.MAX_RULES:
            raise ValueError("Review /vocabulary and forget a lesson before adding another.")
        self.pending.pop(key, None)
        self.rules[key] = rule
        self.source[key] = "chat"
        self.turns[key] = turns
        return (f"I learned {_describe(rule)} for this chat.",
                dict(action="learned", rule=rule, source="chat", example_turns=turns))

    def interpret(self, text):
        try:
            normalized = language.normalize(text)
        except ValueError:
            return None
        for key, rule in self.rules.items():
            if result := language.expand(rule, normalized):
                return dict(action="applied", interpretation=result, rule=rule, source=self.source[key],
                            example_turns=self.turns.get(key, []))
        for key, rule in self.pending.items():
            if language.expand(rule, normalized):
                return dict(action="pending", rule=rule, source="chat", example_turns=self.turns[key])


def prepare(messages, saved):
    """Preserve original turn numbers. Never use assistant text as a lesson."""
    reading = Reading(messages)
    if not saved and not any(m["role"] == "user" and _COMMAND.match(m["content"]) for m in messages):
        return reading
    vocab = Vocabulary(saved)
    reading.messages = list(messages)
    for turn, entry in enumerate(messages, 1):
        if entry["role"] != "user":
            continue
        text = entry["content"]
        latest = turn == len(messages)
        if user_lesson(text):
            try:
                answer, audit = vocab.command(text, turn)
            except ValueError as exc:
                answer, audit = f"I didn’t learn or change anything. {exc}", dict(action="rejected")
            if latest:
                reading.answer, reading.audit = answer, audit
            else:
                reading.ignored.add(turn)
                if messages[turn]["role"] == "assistant":
                    reading.ignored.add(turn + 1)
            continue
        if not (audit := vocab.interpret(text)):
            continue
        if audit["action"] == "applied":
            reading.messages[turn - 1] = dict(role="user", content=audit["interpretation"])
        elif latest:
            reading.answer = "I need a second matching example with different inputs before I can use that pattern."
        else:
            # Earlier attempts at a pending pattern produced no result and
            # cannot contribute an operand after the pattern is confirmed.
            reading.ignored.add(turn)
            if messages[turn]["role"] == "assistant":
                reading.ignored.add(turn + 1)
        if latest:
            reading.audit = audit
    return reading
