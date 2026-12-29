"""Resolve only an offered interpretation of a pending Adaptive question.

The selected read is a typed request, never a new message or a statement.
It can therefore be repeated after a second question for a missing value.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from . import memory_counts as counts
from . import memory_questions as questions


_ORDINALS = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth")
_NUMBERED = ("1st", "2nd", "3rd", "4th", "5th", "6th", "7th", "8th")
_POSITION = re.compile(r"(?:the )?(?:option |number |#)?(\w+)(?: one)?")
_INTRO = re.compile(r"^(?:please )?(?:i (?:mean|meant|choose|want)|use|choose|go with|pick) ")
_SEPARATOR = re.compile(r",? (?:and|&) |, *")
_REJECT = re.compile(r"\b(?:not|except|maybe|perhaps|probably|either|or|if|unless|instead)\b")
_AMBIGUOUS = re.compile(r"(?:both|either|neither|all|any)(?: of them)?|(?:the|my|your|our) meeting")
Request = counts.Request | questions.Schedule


@dataclass(frozen=True)
class Selection:
    turn: int
    labels: tuple[str, ...]
    request: Request

    def metadata(self):
        return dict(selected=list(self.labels), selection_turn=self.turn)


def _position(text, size):
    if match := _POSITION.fullmatch(text):
        word = match[1]
        if word == "last":
            return size - 1
        if size == 2 and word in ("former", "latter"):
            return int(word == "latter")
        for forms in (_ORDINALS, _NUMBERED):
            if word in forms:
                return forms.index(word)
        if re.fullmatch(r"[1-9][0-9]?", word):
            return int(word) - 1


@dataclass(frozen=True)
class Options:
    kind: str
    labels: tuple[str, ...]
    request: Request

    @classmethod
    def stock(cls, request):
        labels = (k.place if request.choice == "pair" else k.unit for k in request.keys)
        return cls(request.choice, tuple(dict.fromkeys(labels)), request)

    @property
    def required(self):
        return 2 if self.kind == "pair" else 1

    @property
    def supported(self):
        return self.required < len(self.labels) <= len(_ORDINALS)

    def metadata(self):
        return dict(kind=self.kind, options=list(self.labels), required=self.required)

    def prompt(self):
        if self.kind == "meeting":
            return "Do you mean “the meeting” or “our meeting”?"
        if not self.supported:
            return self.request.clarification + " Please repeat the question with the names included."
        options = ", ".join(f"{index}. {label}" for index, label in enumerate(self.labels, 1))
        return f"{self.request.clarification}\n{options}"

    def _match(self, text):
        """Explicit labels win. A short name and a position must not disagree."""
        if text in self.labels:
            return text
        name = text.removeprefix("the ")
        if self.kind == "pair" and name in self.labels:
            return name
        matches = set()
        if self.kind == "pair":
            name = name.removesuffix(" one")
            for key in self.request.keys:
                parts = key.place.split()
                parts.remove(key.container)
                if name == parts[0]:
                    matches.add(key.place)
        elif self.kind == "item":
            matches.update(label for label in self.labels if name in (label, counts.noun(1, label)))
        if self.kind == "meeting":
            text = text.removesuffix(" meeting")
        elif self.kind == "item":
            text = text.removesuffix(" item")
        position = _position(text, len(self.labels))
        if position is not None:
            if position >= len(self.labels):
                return None
            matches.add(self.labels[position])
        if len(matches) == 1:
            return next(iter(matches))

    def _resolve(self, labels):
        if self.kind == "meeting":
            return questions.Schedule(labels[0], self.request.groups)
        if self.kind == "pair":
            keys = tuple(counts.Stock(place, self.request.keys[0].unit) for place in labels)
        elif self.request.scope:
            keys = tuple(counts.Stock(place, labels[0]) for place in self.request.scope)
        else:
            keys = tuple(k for k in self.request.keys if k.unit == labels[0])
        return counts.Request(self.request.operation, keys)

    def interpret(self, reply, turn):
        """Accept a whole answer. Never salvage a pair from a longer sentence."""
        if len(reply) > 160:
            return None
        text = _INTRO.sub("", reply.casefold()).removesuffix(", please").removesuffix(" please")
        if self.kind == "pair":
            text = text.removesuffix(" ones")
        parts = _SEPARATOR.split(text)
        if self.kind == "pair" and not _REJECT.search(text):
            # Shared words such as "the red and blue boxes" or "bins A and C".
            if places := counts._named_pair(text):
                if len(set(places)) == 2 and all(p in self.labels for p in places):
                    return Selection(turn, places, self._resolve(places))
                # "First and third boxes" is positional only when the
                # container type matches and neither name is ambiguous.
                plural = counts._PLURALS[self.request.keys[0].container]
                short = text.removesuffix(" " + plural)
                parts = _SEPARATOR.split(short)
                if short == text or not all(_position(p, len(self.labels)) is not None for p in parts):
                    return "retry"
        if len(parts) == self.required and not _REJECT.search(text):
            labels = tuple(self._match(part) for part in parts)
            if None not in labels and len(set(labels)) == self.required:
                return Selection(turn, labels, self._resolve(labels))

        # Let independent questions and updates retire the pending choice.
        # A visibly incomplete selection can be retried without starting over.
        if re.search(r"\b(?:is|are|has|holds|contains|what|where|when|which|who|how|"
                     r"forget|remember|write|translate|suppose|if|unless)\b", text):
            return None
        if _AMBIGUOUS.fullmatch(text) or (self.kind == "item" and text not in ("thanks", "yes", "cheers")
                                         and re.fullmatch(r"(?:the )?[a-z-]{1,30}s", text)):
            return "retry"
        text = re.sub(r"^(?:not|maybe|perhaps|probably|either) ", "", text)
        if any(self._match(p) or _position(p, len(self.labels)) is not None
               for p in re.split(r" or |,? and |, *| & ", text)):
            return "retry"
        if self.kind == "pair" and len(parts) >= 2 and all(re.fullmatch(r"[\w-]+(?: [\w-]+)?", p) for p in parts):
            return "retry"
