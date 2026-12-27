"""Bind first-person event labels to a direct introduction in this exchange."""
from dataclasses import dataclass
import re

from .local_ai_router import source_clauses


# The name is a complete one- or two-part phrase. In particular, never
# shorten "I'm Alex Kim's coach" to "I'm Alex Kim".
_PART = r"[^\W\d_]+(?:['’-][^\W\d_]+)*"
_INTRO = re.compile(
    rf"^(?:(?:hi|hello|hey|actually|sorry|correction)[,:!]?\s+)?"
    rf"(?P<statement>(?:i(?:['’]m| am)|my name(?:['’]s| is)) (?:actually )?"
    rf"(?P<name>{_PART}(?: {_PART})?))(?=[.!;]|,\s| and (?:I|my|we)\b|$)", re.I)
_NOT_NAME = {
    "a", "an", "the", "my", "our", "your", "his", "her", "their", "not", "no", "also", "really",
    "actually", "just", "called", "named", "from", "with", "here", "sure", "unsure", "ready",
    "sorry", "coach", "judge", "referee", "doctor", "professor", "captain", "teammate",
}
_RETRACT = re.compile(
    r"(?i:\b(?:i(?:['’]m| am) not |my name (?:is not|isn['’]t) ))[A-Z]|"
    r"(?i:\b(?:not|isn['’]t) my name\b)")
_OTHER = (r"\b(?:(?:another|other|different) (?:\w+ (?:named |called )?)?|"
          r"(?:two|both|several) (?:of us |people |players |students )?(?:named |called )?|"
          r"(?:my|our|his|her|their) (?:\w+ )?(?:opponent|teammate|competitor|rival|partner|"
          r"friend|coach|witness|judge|sibling|sister|brother|cousin|classmate) )")


def normalize(text):
    return text.replace("’", "'").casefold()


@dataclass(frozen=True)
class Speaker:
    name: str
    statement: str
    turn: int

    def owns(self, owner):
        return normalize(owner) == normalize(self.name) + "'s"

    def partial(self, owner):
        """A lone name can be a shortened version of a fuller one."""
        label = normalize(owner)
        if not label.endswith("'s"):
            return False
        a, b = normalize(self.name).split(), label[:-2].split()
        return sorted((len(a), len(b))) == [1, 2] and bool(set(a) & set(b))

    def record_text(self, text):
        """Exclude a standalone introduction from the document heading."""
        match = _INTRO.match(text)
        if match and normalize(match["name"]) == normalize(self.name):
            tail = text[match.end():]
            if separator := re.match(r"[.!;]\s+", tail):
                return tail[separator.end():]
        return text

    def fields(self):
        return dict(name=self.name, statement=self.statement, user_turn=self.turn)


def identify(messages):
    """Read user turns only. Quotes, reports and conflicting names cannot establish a link."""
    found = None
    clauses = []
    for i, text in enumerate(messages):
        # A line break inside "My teammate wrote:\nI'm Alex." must not
        # promote the teammate's words to an introduction by the user.
        for clause in source_clauses(" ".join(text.splitlines())):
            clauses.append(clause)
            if _RETRACT.search(clause):
                return None
            match = _INTRO.match(clause)
            if not match:
                continue
            name = match["name"]
            if any(not word[0].isupper() or normalize(word) in _NOT_NAME
                   or normalize(word).endswith("'s") for word in name.split()):
                continue
            if found and normalize(name) != normalize(found.name):
                return None
            if not found:
                found = Speaker(name, match["statement"], 2 * i + 1)
    if found:
        collision = re.compile(_OTHER + re.escape(found.name) + r"(?:es|s)?\b", re.I)
        if any(collision.search(c) for c in clauses):
            return None
    return found
