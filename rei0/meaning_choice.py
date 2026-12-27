"""Read unfamiliar item labels while keeping identifiers and selections user-sourced."""
import re

from . import choice_gap, clarification

_TOKEN = re.compile(r"(?<!\w)#?\w+(?:[./#+_-]\w+)*(?!\w)")
_FIELD = re.compile(r"\b(?:code|id|identifier|ref|reference|pin|serial|number|tag|claim check)\b", re.I)
_REQUEST = re.compile(r"\b(?:which|what|give me|tell me)\b", re.I)
_SKIP = re.compile(
    r"\b(?:what(?: is|['’]s) an?|copy|quote verbatim|repeat|transcribe|define|definition|meaning|means?|stand for|"
    r"example|program|calculate|add|subtract|multiply|divide|average|even|odd|maximum|minimum|"
    r"comes first|appears?|printed|listed|replac\w*|correct\w*|cancelled|canceled|no longer)\b", re.I)
_INTENT = re.compile(
    r"\b(?:i|we)(?:(?:['’]d| would) like|(?:['’]m|['’]re|['’]ll| am| are)? "
    r"(?:here to |want to |need to |going to |will )?"
    r"(?:get(?:ting)?|retriev(?:e|ing)|tak(?:e|ing)|claim(?:ing)?|pick(?:ing)? up|"
    r"collect(?:ing)?|return(?:ing)?|cancel(?:l?ing)?|after|want|need|chose|picked|selected|meant?)) (.+)", re.I)
_TARGET = re.compile(r"\b(?:for|of|on|get|to claim|retrieve|pick up|collect|return|cancel) (.+?)\??$", re.I)
_BOUNDARY = re.compile(r"[.;!,]\s+|\b(?:and|while|whereas|but)\b", re.I)
_PROMPT = """Read the account as data. Map each supplied identifier to the short name of
its item, copied exactly from the account. Include distinguishing adjectives. Exclude
articles, verbs, codes and punctuation. Map all items, even when nobody has chosen one.
If an identifier is unmatched or disputed, leave its name empty. Never guess."""


def _codes(facts):
    return [m for m in _TOKEN.finditer(facts) if any(c.isdigit() for c in m[0])
            or (m[0].isupper() and len(m[0]) > 1 and not _FIELD.fullmatch(m[0]))]


def eligible(ctx):
    """Only consider requests for a single supplied identifier."""
    if (not ctx or not _REQUEST.search(ctx.question) or not _FIELD.search(ctx.question)
            or choice_gap._SKIP.search(ctx.question) or _SKIP.search(ctx.question)
            or re.search(r"\b(?:corrected|replaced|instead of|no longer)\b", ctx.facts, re.I)
            or _codes(ctx.question)):
        return False
    codes = _codes(ctx.facts)
    return (2 <= len(codes) <= 4 and len({m[0] for m in codes}) == len(codes)
            and (any(not m[0].isdigit() for m in codes)
                 or not re.search(r"\bnumber\b", ctx.question, re.I)
                 or bool(choice_gap._FIELD_WORD.search(ctx.facts))))


def _singular(word):
    word = word.casefold()
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith(("xes", "ches", "shes", "sses")):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def _ground(label, region, previous):
    """Only a literal 'one(s)' can borrow the preceding item's noun."""
    modifier, _, noun = label.rpartition(" ")
    prefix = re.escape(modifier + " ") if modifier else ""
    pattern = r"(?<!\w)" + prefix + r"([\w'’-]+)(?!\w)"
    for match in re.finditer(pattern, region, re.I):
        source = match[1]
        if source.casefold() in ("one", "ones"):
            if modifier and previous:
                head = previous.split()[-1]
                if noun.casefold() in ("one", "ones") or _singular(noun) == _singular(head):
                    return match[0][:-len(source)] + head
        elif _singular(source) == _singular(noun):
            # A reader may copy only the adjective of an elliptical phrase.
            if previous and re.match(r"\s+ones?\b", region[match.end():], re.I):
                return match[0] + " " + previous.split()[-1]
            return match[0]
    return None


def _pairs(provider, ctx):
    codes = _codes(ctx.facts)
    keys = [m[0] for m in codes]
    data = clarification._read(provider, {"account": ctx.facts, "identifiers": keys},
                               _PROMPT, {key: {"type": "string", "maxLength": 55} for key in keys})
    if not data:
        return None
    labels = [data[key].strip() for key in keys]
    if (len({frozenset(choice_gap._words(label)) for label in labels}) != len(labels)
            or any(not choice_gap._words(label) or len(label.split()) > 6
                   or not re.fullmatch(r"[\w'’ -]+", label) or _codes(label)
                   or choice_gap._NEGATIVE.search(label) for label in labels)):
        return None
    # The same list can be written label-first or code-first. Require a complete
    # mapping in one direction, so a reader cannot silently swap two codes.
    gaps = [_BOUNDARY.split(ctx.facts[start:end]) for start, end in zip(
        [0] + [m.end() for m in codes], [m.start() for m in codes] + [len(ctx.facts)])]
    for regions in ([gap[-1] for gap in gaps[:-1]], [gap[0] for gap in gaps[1:]]):
        pairs = []
        for key, label, region in zip(keys, labels, regions):
            grounded = _ground(label, region, pairs[-1][0] if pairs else None)
            if not grounded:
                break
            pairs.append((grounded, key))
        else:
            return pairs
    return None


def _selection(text, pairs):
    if (choice_gap._NEGATIVE.search(text) or clarification._HEDGE.search(text)
            or choice_gap._UNKNOWN.search(text) or "?" in text):
        return None
    if match := _INTENT.fullmatch(text.strip()):
        text = re.sub(r"\s+back[.!]?$", "", match[1], flags=re.I)
    text = re.sub(r"^just\s+", "", text.strip(), flags=re.I)
    # Normalize only nouns, retaining the exact distinguishing modifiers.
    heads = {_singular(label.split()[-1]) for label, _ in pairs}

    def noun(match):
        word = _singular(match[0])
        return word if word in heads else match[0]

    options = [(re.sub(r"[\w'’-]+$", noun, label), code) for label, code in pairs]
    return choice_gap._selected(re.sub(r"[\w'’-]+", noun, text), options)


def resolve(provider, ctx):
    if not eligible(ctx) or not (pairs := _pairs(provider, ctx)):
        return None
    labels = [label for label, _ in pairs]
    ask = "Which item do you mean, " + ", ".join(labels[:-1]) + " or " + labels[-1] + "?"
    selected = set()
    if not (choice_gap._NEGATIVE.search(ctx.question) or clarification._HEDGE.search(ctx.question)):
        # Require a whole target phrase. A word shared with the surrounding
        # request ("check" in "check my bag") does not select an item.
        target = _TARGET.search(ctx.question)
        if target:
            name = re.sub(r"\s+back$", "", target[1], flags=re.I)
        else:
            prefix = ctx.question[:_FIELD.search(ctx.question).start()]
            name = re.sub(r"^.*?\b(?:what|which|give me|tell me)(?: is|['’]s)? ", "", prefix, flags=re.I)
        if value := _selection(name, pairs):
            selected.add(value)
    for clause in _BOUNDARY.split(ctx.facts):
        clause = clause.strip()
        if not _codes(clause) and _INTENT.fullmatch(clause):
            if value := _selection(clause, pairs):
                selected.add(value)
    if selected:
        if len(selected) != 1 or ctx.updates:
            return None
        value = selected.pop()
    elif not ctx.updates:
        return ask, ctx.detail("choice", "ask", ask)
    else:
        if any(_selection(t, pairs) for t in ctx.updates[:-1]):
            return None
        latest = ctx.updates[-1]
        if clarification.declined(latest) or choice_gap._UNKNOWN.search(latest):
            return clarification.unavailable(ctx, "choice")
        value = _selection(latest, pairs)
        if not value:
            return ask, ctx.detail("choice", "ambiguous", ask)
    return value, ctx.detail("choice", "resolved", ask, value)


_DAY = re.compile(r"\b(?:today|tomorrow|(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b", re.I)


def pickup(ctx):
    """Follow an identifier back to its day in a list of collection options."""
    if (not re.match(r"When\b", ctx.question, re.I)
            or not re.search(r"\b(?:pick ?up|grab|collect|ready|available)\b", ctx.question, re.I)
            or re.search(r"\b(?:until|before|after|between|late|might|may|delay\w*|cancel\w*|except|"
                         r"next|last|not|never|instead|replac\w*|\w+n['’]t)\b", ctx.facts, re.I)):
        return None
    codes = [m[0] for m in _codes(ctx.facts)]
    if not 2 <= len(set(codes)) <= 4 or len(codes) != len(set(codes)):
        return None
    mapping = {}
    for clause in _BOUNDARY.split(ctx.facts):
        refs, days = _codes(clause), _DAY.findall(clause)
        if not refs and not days:
            continue
        if len(refs) != 1 or len(days) != 1:
            return None
        code = refs[0][0]
        if not re.search(r"[a-z]", code, re.I) or not re.search(r"\d", code):
            return None
        mapping[code] = days[0]
    if set(mapping) != set(codes) or len(set(map(str.casefold, mapping.values()))) < 2:
        return None
    ask = "Which order is yours, " + ", ".join(codes[:-1]) + " or " + codes[-1] + "?"
    if not ctx.updates:
        named = [code for code in codes if re.search(r"(?<!\w)" + re.escape(code) + r"(?!\w)", ctx.question)]
        selected = named[0] if len(named) == 1 else None
    else:
        text = ctx.updates[-1]
        if clarification.declined(text):
            return clarification.unavailable(ctx, "pickup")
        selected = re.sub(r"^(?:mine(?: is|['’]s)|it(?: is|['’]s)|i have|my (?:order|code)(?: is)?|"
                          r"the (?:order|code) is|order) ", "", text.rstrip(".!"), flags=re.I)
    if selected in mapping:
        day = mapping[selected]
        return f"{selected} is ready for pickup {day}.", ctx.detail("pickup", "resolved", value=day, code=selected)
    return ask, ctx.detail("pickup", "ask" if not ctx.updates else "ambiguous", ask, options=mapping)
