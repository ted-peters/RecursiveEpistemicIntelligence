"""A completed comparison or total can supply two subjects for the next read.

Keep only the identifiers. The current facts, including any correction or
disagreement, must be consulted on every turn.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from . import memory_counts as counts
from .memory_questions import wording


_INTRO = re.compile(r"^(?:and|so|now|then),? ")
_UNIT = rf"(?P<unit>{counts._ITEM})"
_KIND = rf"(?P<kind>{counts._CONTAINER})"
_PLURAL = rf"(?P<plural>{counts._PLACES})"
_TWO = rf"(?:them|(?:the|these|those) two(?: {_PLURAL})?)"
# Prefer the verb in "how many are in each" over treating "are" as an item.
_MANY = rf"how many(?: {_UNIT})??"
_READS = (
    ("compare", re.compile(rf"which(?: (?:one|{_KIND}))?(?: of {_TWO})? "
                           rf"(?:has|holds|contains) (?P<direction>more|fewer|less)(?: {_UNIT})?")),
    ("difference", re.compile(rf"(?:what(?:'s| is) )?(?:the )?(?:difference|gap)"
                              rf"(?: in {_UNIT})?(?: between {_TWO})?")),
    ("difference", re.compile(rf"(?:by )?how many (?:more|fewer|less)(?: {_UNIT})?(?: does it have)?"
                              r"|by how (?:much|many)|how much (?:more|less)")),
    ("total", re.compile(rf"(?:what(?:'s| is) )?(?:the|their) (?:(?:new|current|combined) )?total"
                         rf"(?: (?:number of |of )?{_UNIT})?")),
    ("total", re.compile(rf"{_MANY}(?: are there| do (?:they|the two) have)? "
                         rf"(?:in total|together|altogether|combined|between {_TWO})")),
    # Keep the complete "in both boxes" question available to choose a new pair.
    ("total", re.compile(rf"{_MANY}(?: are(?: there)?)? (?:in|across) both"
                         r"(?: of them)?(?: combined)?")),
    ("total", re.compile(r"together|combined|altogether|in total|(?:add|sum) them(?: up| together)?")),
    ("each", re.compile(rf"{_MANY}(?: are(?: there)?)? in each(?: one| {_KIND})?")),
    ("each", re.compile(rf"{_MANY} does each(?: one| {_KIND})? (?:have|hold|contain)")),
)


def short_read(text):
    """Recognize the question even if the original pair is no longer available."""
    text = wording(_INTRO.sub("", text)).removesuffix(" now")
    for operation, pattern in _READS:
        if match := pattern.fullmatch(text):
            return operation, match.groupdict()


@dataclass(frozen=True)
class Pair:
    keys: tuple[counts.Stock, counts.Stock]
    question_turn: int
    selection_turn: int | None = None

    @classmethod
    def completed(cls, request, turn, selection):
        if len(request.keys) == 2:
            a, b = request.keys
            if a.place != b.place and a.unit == b.unit:
                return cls((a, b), turn, selection.turn if selection else None)

    def metadata(self):
        result = dict(places=[k.place for k in self.keys], unit=self.keys[0].unit,
                      question_turn=self.question_turn)
        if self.selection_turn is not None:
            result["selection_turn"] = self.selection_turn
        return result

    def updated_by(self, audit):
        """A change to the pair keeps it in focus. Other topics end it."""
        if audit["operation"] in ("remember", "correct", "learn", "change", "clarify") and audit["facts"]:
            labels = {k.label for k in self.keys}
            return all(f["label"] in labels for f in audit["facts"])
        return False

    def followup(self, text):
        """Match a complete short question. Explicit names and global scopes
        such as 'all boxes' or 'the most' belong to the ordinary reader.
        """
        if read := short_read(text):
            operation, fields = read
            if fields.get("unit") and fields["unit"] != self.keys[0].unit:
                return None
            for key in self.keys:
                if fields.get("kind") and fields["kind"] != key.container:
                    return None
                if fields.get("plural") and fields["plural"] != counts._PLURALS[key.container]:
                    return None
            if operation == "compare":
                operation = "greater" if fields["direction"] == "more" else "lesser"
            return counts.Request(operation, self.keys)
