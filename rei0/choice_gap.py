"""Resolve which labelled identifier a user wants, using only user statements."""
import re

_FIELD = r"(?:codes?|ids?|identifiers?|refs?|references?|pins?|numbers?|serials?)"
_CODE = r"[\w/#-]+(?:[.:+][\w/#-]+)*"
_VALUE = rf"""["'“‘]?(?P<value>{_CODE})["'”’]?[.!]?"""
_FIELD_WORD = re.compile(rf"\b{_FIELD}\b", re.I)
_FOR = re.compile(rf"(?:the )?(?:\w+ )?{_FIELD} (?:for|on|of) (.+?)\s*(?: is | was |[:=]\s*){_VALUE}", re.I)
_PAIR = re.compile(
    rf"(.+?)\s*(?:\b{_FIELD}\b\s*(?:(?:is|was|reads|says)\s+|[:=]\s*)?|"
    rf"[:=]\s*| (?:is|uses|reads|shows|has|(?:is )?(?:listed |marked |shown )?as) ){_VALUE}", re.I)
_SUFFIX = re.compile(
    r"(?:\s+(?:has|uses|shows|lists|carries|says|reads|is|was|with|under|shows up as|is booked under)"
    r"(?: (?:the|a|its|my))?(?: (?:pickup|claim|booking|reservation|confirmation|tracking|order|"
    r"ticket|serial|access|entry|reference|record|locker|collection|voucher|parcel|flight|ref))?|['’]s)$", re.I)
_INTRO = re.compile(r"^(?:the |my |our |for |i (?:have|booked) (?:a |an |the )?|a |an )", re.I)
_QUESTION = re.compile(r"(.+[.!][\"”']?)\s+((?:what|which|can you give me|could you give me)\b[^?!]+)\?", re.I)
_SKIP = re.compile(
    r"\b(?:length|digit[s]?|first (?:two|three)|ending|starts?|prefix|suffix|character[s]?|"
    r"spell|explain|translate|both|letters?|format|rewrite|make|invent|generate|guess|"
    r"mean|symbol|valid|corrected|replaced|compare|longer|shorter|difference|missing|larger|"
    r"smaller|highest|lowest|biggest|smallest|sum|total|count|includes?|contains?)\b", re.I)
_ACTION = r"collecting|picking up|returning|cancel(?:l)?ing|ordering|tracking|booking|buying"
_INTENT = re.compile(r"^to (?:cancel|order|collect|pick up|book|return|buy|change|track) ", re.I)
_WANT = re.compile(
    r"^(?:(?:actually|sorry|please)[, ]+)?(?:(?:i|we) (?:want|mean|meant|need|picked|selected|"
    rf"chose|booked|took|will (?:pick up|collect)|(?:am|are) (?:{_ACTION}))|"
    rf"(?:i['’]m|we['’]re) (?:{_ACTION}|after)|it(?:['’]s| is| was)|mine is|for|use|go with) (.+)$", re.I)
_UNKNOWN = re.compile(
    r"\b(?:unknown|unsure|not sure|neither|no idea|don['’]t know|do not know|can['’]t (?:tell|remember)|"
    r"cannot (?:tell|remember)|haven['’]t (?:picked|decided)|no way to (?:know|tell)|take .* back)\b", re.I)
_NEGATIVE = re.compile(r"\b(?:not|never|no|maybe|perhaps|possibly|either|or|if|might|probably|instead of|\w+n['’]t)\b", re.I)
_FILLER = {"the", "my", "our", "an", "one", "ones", "please", "for", "on", "in", "to", "of", "from"}


def _words(text):
    words = re.findall(r"[\w'-]+", text.casefold())
    return {w for i, w in enumerate(words) if w != "a" or i == len(words)-1} - _FILLER


def _pair(clause):
    match = _FOR.fullmatch(clause) or _PAIR.fullmatch(clause)
    if not match:
        return None
    value = match["value"]
    if not any(c.isdigit() for c in value) and not (value.isupper() and len(value) > 1):
        return None
    label = _INTRO.sub("", match[1].strip())
    label = _SUFFIX.sub("", label)
    label = re.sub(r"^.{1,55}?\b(?:lists|shows|labels) (?:the )?", "", label, flags=re.I)
    if not _words(label) or len(label.split()) > 6 or _FIELD_WORD.search(label) or _NEGATIVE.search(label):
        return None
    return label, value


def _selected(text, pairs, *, question=False):
    clean = text.strip(" .!,")
    if not question:
        clean = re.sub(r"^just ", "", clean, flags=re.I)
    if not question and (m := _WANT.fullmatch(clean)):
        clean = m[1]
    if not question:
        clean = _INTENT.sub("", clean)
    words = _words(clean)
    labels = [_words(label) for label, _ in pairs]
    if not question:
        if words in ({"first"}, {"second"}, {"last"}) and len(pairs) == 2:
            return pairs[0 if words == {"first"} else 1][1]
        if _NEGATIVE.search(clean) or "?" in clean:
            return None
    else:
        words &= set.union(*labels)
    matches = [value for (_, value), keys in zip(pairs, labels) if words and words <= keys]
    return matches[0] if len(matches) == 1 else None


def resolve(original: str, updates: list[str]):
    """Ask only for the item, then copy its identifier intact after a clear choice."""
    match = _QUESTION.fullmatch(" ".join(original.split()))
    if (not match or not _FIELD_WORD.search(match[2]) or _SKIP.search(match[2]) or "?" in match[1]
            or re.search(r"\b(?:corrected|replaced|cancelled|canceled|instead of|no longer)\b", match[1], re.I)):
        return None
    pairs, selections = [], []
    for clause in re.split(r"(?<=[.!])\s+|[,;]\s*(?:and |while |whereas |but )?|\s+(?:and|while|whereas|but)\s+",
                           match[1], flags=re.I):
        clause = clause.strip(" .!")
        if pair := _pair(clause):
            pairs.append(pair)
        elif _WANT.fullmatch(clause):
            selections.append(clause)
        elif _FIELD_WORD.search(clause) and re.search(r"\d", clause):
            return None
    if len(pairs) not in (2, 3, 4) or len({label.casefold() for label, _ in pairs}) != len(pairs):
        return None
    if not _FIELD_WORD.search(match[1]) and all(code.isdigit() for _, code in pairs):
        return None
    if any(re.search(r"(?<!\w)" + re.escape(code) + r"(?!\w)", match[2], re.I) for _, code in pairs):
        return None
    qualifier = re.search(rf"\b{_FIELD} (?:for|of|on) (.+)$", match[2], re.I)
    if qualifier and not _selected(qualifier[1], pairs):
        return None
    labels = [label for label, _ in pairs]
    choices = ", ".join(labels[:-1]) + " or " + labels[-1]
    question = f"Which item do you mean, {choices}?"

    def result(status, answer, value=None):
        return answer, {"kind": "choice", "status": status, "question": question, "value": value}

    if _NEGATIVE.search(match[2]) and not re.search(r"\bor\b", match[2], re.I):
        return None
    value = _selected(match[2], pairs, question=True)
    # A request about a generic shared noun leaves the choice open.
    shared = set.intersection(*(_words(label) for label in labels))
    selected = []
    for statement in selections:
        selected_value = _selected(statement, pairs)
        if not selected_value:
            subject = _INTENT.sub("", _WANT.fullmatch(statement)[1])
            if (re.fullmatch(r"one of (?:them|these|those)", subject, re.I)
                    or {w.rstrip("s") for w in _words(subject)} <= {w.rstrip("s") for w in shared}):
                continue
        selected.append(selected_value)
    if selected and (None in selected or len(set(selected + ([value] if value else []))) != 1):
        return None
    if selected:
        value = selected[-1]
    if len({v for _, v in pairs}) == 1:
        value = pairs[0][1]
    if value:
        return None if updates else result("resolved", value, value)
    if not updates:
        return result("ask", question)
    if any(_selected(t, pairs) for t in updates[:-1]):
        return None
    latest = updates[-1]
    if _UNKNOWN.search(latest):
        return result("unavailable", "The applicable code is still unknown until you choose an item.")
    if value := _selected(latest, pairs):
        return result("resolved", value, value)
    return result("ambiguous", f"That leaves more than one possibility. {question}")
