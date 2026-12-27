"""Attach a relative clause to the source of a reported reading."""
import re

from . import result_provenance as methods


_RELATIVE = re.compile(r"(?:,\s*|\s+)(which|that)\s+(?=\S)", re.I)
_PAIR = re.compile(r"\s+(and|or) (?:the )?", re.I)
_NESTED = re.compile(
    r"\s+(?:(?:published|printed|distributed|produced|managed|run|operated|posted|shared|"
    r"maintained|compiled|provided|supplied|released) by|of|from|on|in) (?:the )?", re.I)
_CHOOSE = re.compile(
    r"(?:(?:i (?:meant|mean|was referring to)|i'm referring to|that was|it was) )?"
    r"(?:the )?(?P<name>" + methods._SOURCE.pattern + r")[.!]?", re.I)
_UNSURE = re.compile(r"(?:i['’]m not sure|i (?:am not sure|don['’]t know|do not know|can['’]t tell|"
                     r"cannot tell)|not sure|neither|both|either)(?: which one)?[.!]?", re.I)


def _span(statement, turn, start, end):
    return dict(turn=turn, statement=statement, start=start, end=end, clause=statement[start:end])


def _source(match, offset):
    return dict(source=match[0].lower(), start=offset+match.start(), end=offset+match.end())


def _parts(tail):
    """Split after a source, never before a qualifier like 'marks that were for X'."""
    text, offset = tail["clause"], tail["start"]
    start = 0
    for marker in _RELATIVE.finditer(text):
        end = start + len(text[start:marker.start()].rstrip())
        names = list(methods._SOURCE.finditer(text, start, end))
        if not names or names[-1].end() != end:
            continue
        yield _span(tail["statement"], tail["turn"], offset+start, offset+end), offset+marker.start(1)
        start = marker.start(1)
    yield _span(tail["statement"], tail["turn"], offset+start, tail["end"]), None


def _pending(records, tail, candidates, path, links, request, different, kind=None):
    """Keep the known path separate from the question about the next subject."""
    if (candidates[0]["source"] == candidates[1]["source"]
            or different(tail["clause"], request) or methods.ambiguous(tail["clause"], 0)):
        return
    ref = dict(channel=path[0], link=links[-1], relative=tail, candidates=candidates,
               selected=None, clarification=None)
    if len(path) > 1:
        ref.update(path=path, prefix=links[:-1])
    if kind:
        ref["kind"] = kind
    records.reference = ref


def _follow(tail, subject, parent, claims, records, request, different, choice=None, prefix=()):
    """Walk one connected path, restricting every step to the same reading."""
    path = [n["channel"] for n in prefix] + [parent["channel"]]
    evidence = [n["evidence"] for n in prefix] + [parent["evidence"]]
    for part, rest in _parts(tail):
        text = part["clause"]
        if (different(text, request) or methods.ambiguous(text, 0)
                or methods._OFFICIAL_CHANGE.search(text)):
            break
        names = list(methods._SOURCE.finditer(text))
        publisher = (rest and len(names) == 2
                     and _NESTED.fullmatch(text[names[0].end():names[1].start()]))
        if publisher:
            # The report is a known supplier. Its publisher is a second
            # possible subject only for the words following the report.
            part = _span(part["statement"], part["turn"], part["start"], part["start"]+names[0].end())
            text = part["clause"]
        part["antecedent"] = subject
        if choice:
            part["clarification"] = choice
            choice = None
        note = methods.read_note(text, part, claims, records, request.field, readings=parent["values"])
        # A phrase about marks from a website is not a copy from that
        # website. Don't discard a trailing qualifier to certify a method.
        if not note or note["channel"] in path or (rest and not note["via"]):
            break
        records.methods.append(note)
        path.append(note["channel"])
        evidence.append(part)
        if note["denied"] or not note["via"] or note["origin"] in path:
            break
        if publisher:
            remaining = _span(tail["statement"], tail["turn"], rest, tail["end"])
            candidates = [_source(m, part["start"]) for m in names]
            _pending(records, remaining, candidates, path, evidence, request, different)
            break
        if not rest or len(names) != 1 or names[0].end() != len(text):
            break
        subject = _source(names[0], part["start"])
        parent = note


def attach(text, citation, claims, records, request, different, ambiguous):
    """Require a validated copy before interpreting its source's method."""
    marker = _RELATIVE.search(text)
    if not marker or methods._TAKE_BACK.fullmatch(text):
        return False
    left = text[:marker.start()].rstrip()
    names = list(methods._SOURCE.finditer(left))
    if len(names) not in (2, 3) or names[-1].end() != len(left):
        return False
    kind = None
    if len(names) == 3:
        join = left[names[1].end():names[2].start()]
        if pair := _PAIR.fullmatch(join):
            kind = "alternatives" if pair[1].lower() == "or" else "joint"
        elif not _NESTED.fullmatch(join):
            return False
    # An uncertain relative clause need not invalidate a clear first step.
    # Never detach a conclusion from a conditional or quoted premise.
    if ambiguous and (methods.ambiguous(left[:names[1].end()], 0) or re.search(r'["“”?]', text)
                      or not (kind == "alternatives" or methods.ambiguous(text[marker.start():], 0))):
        return False
    channel = methods.channel_name(names[0][0].lower(), claims)
    if (not channel or not (methods._COPY.search(left) or methods._DENIAL.search(left))
            or methods._OFFICIAL_CHANGE.search(left)):
        return False
    offset = citation.get("start", 0)
    statement, turn = citation["statement"], citation["turn"]
    link = _span(statement, turn, offset, offset+names[1].end())
    note = methods.read_note(link["clause"], link, claims, records, request.field)
    if different(left, request) or not note:
        # A speculative or denied first step cannot introduce a new path.
        return True
    if not kind:
        records.methods.append(note)
    if note["denied"] or not note["via"] or note["method"] != "copied":
        return True
    tail = _span(statement, turn, offset+marker.start(1), offset+len(text.rstrip(" \t\r\n.!;")))
    candidates = [_source(m, offset) for m in names[1:]]
    if len(candidates) == 2:
        if kind:
            # Keep both names. The truncated head above verified the verb,
            # but is not evidence that the first candidate alone supplied it.
            link = _span(statement, turn, offset, offset+len(left))
        _pending(records, tail, candidates, [channel], [link], request, different, kind)
    else:
        _follow(tail, candidates[0], note, claims, records, request, different)
    return True


def possible_choice(text):
    return bool(_CHOOSE.fullmatch(text) or _UNSURE.fullmatch(text))


def still_active(records):
    ref = records.reference
    if ref.get("kind"):
        return not any(w["channel"] == ref["channel"] and w["turn"] > ref["link"]["turn"]
                       for w in records.method_withdrawals)
    return all(any(n["evidence"] == link for n in records.methods)
               for link in [*ref.get("prefix", []), ref["link"]])


def clarify(text, statement, turn, claims, records, request, different):
    """An explicit user choice ties the original words to one of their subjects."""
    ref = records.reference
    if not ref or ref["selected"] or not possible_choice(text):
        return False
    answer = _CHOOSE.fullmatch(text)
    if not answer:
        return True
    choices = {c["source"]: c for c in ref["candidates"]}
    name = methods._unique(answer["name"].lower(), choices)
    if len(choices) != 2 or not name:
        return True
    choice = dict(turn=turn, statement=statement)
    if ref.get("kind"):
        link = ref["link"]
        head = link["clause"][:ref["candidates"][0]["end"] - link["start"]]
        note = methods.read_note(head, dict(link, clarification=choice), claims, records, request.field)
    else:
        note = next((n for n in records.methods if n["evidence"] == ref["link"]), None)
    if not note:
        return False
    if ref.get("kind") and (name in records.sources.values() or methods.channel_name(name, claims)):
        # A conflicting opening report or a signed issuer needs separate
        # validation before it can serve as an intermediary.
        return True
    ref.update(selected=name, clarification=choice)
    if ref.get("kind") == "alternatives":
        # The question asked which source supplied the reading. It did
        # not ask which source performed the calculation.
        records.methods.append(dict(note, origin=name))
        return True
    if not ref.get("kind") and name != ref["candidates"][0]["source"]:
        # A statement about the publisher cannot extend the supplier's path.
        return True
    prefix = [next(n for n in records.methods if n["evidence"] == link)
              for link in ref.get("prefix", [])]
    _follow(ref["relative"], choices[name], note, claims, records, request, different, choice, prefix)
    return True


def prompt(ctx, request, revision):
    ref = revision["reference"]
    first, second = [c["source"] for c in ref["candidates"]]
    word = ref["relative"]["clause"].split()[0].lower()
    question = f"Does “{word}” refer to the {first} or the {second}?"
    path = ref.get("path", [ref["channel"]]) + [first]
    text = f"According to your account, the {path[0]} copied its reading from the {path[1]}. "
    for source, origin in zip(path[1:], path[2:]):
        text += f"The {source} copied its reading from the {origin}. "
    if ref.get("kind") == "alternatives":
        question = f"Which source did the {ref['channel']} copy from, the {first} or the {second}?"
        text = ""
    elif ref.get("kind") == "joint":
        text = f"You named both the {first} and the {second} as sources for the {ref['channel']}. "
    if not revision["active_supports"]:
        text += f"The current {request.field} is unresolved. "
    _, detail = request.ask(ctx, "source", revision=revision)
    return text + question, dict(detail, question=question)


def asks_about(query, ref, claims):
    if not methods.question(query):
        return False
    names = {methods.channel_name(m[0].lower(), claims) for m in methods._SOURCE.finditer(query)}
    return ref["channel"] in names
