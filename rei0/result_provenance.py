"""Track a user's account of how an opening source obtained a measurement.

These statements describe a channel. They cannot add a signed record,
resolve a conflict, or verify the account of the measurement.
"""
import re

from . import evidence_context, opening_claims, result_sources, source_trace, source_versions


_COPY = re.compile(
    r"\b(?:copied|repeated|reposted|republished|relayed|reprinted|transcribed|reproduced|"
    r"duplicated|echoed|mirrored|lifted|reused|quoted|forwarded|parroted|"
    r"read(?: off)?|entered|typed|input|posted|displayed|printed|took|taken|drew|pulled|obtained|got|used|adopted|picked up|passed on|"
    r"took down|based .{0,32}on|was taken|came (?:directly )?from)\b", re.I)
_ACTION = re.compile(
    r"\b(?:(?:re-?)?(?:measured|timed|clocked|calculated|computed|scored|tallied|"
    r"counted|summed|totalled|totaled|added(?: up)?|checked|constructed|"
    r"derived|worked out)|took (?:its|their|a) (?:own |separate )(?:measurement|time)|"
    r"used (?:its|their|an?|the) (?:own |separate |independent |backup )*(?:stopwatch|timer|tape|camera|video|clock))\b", re.I)
_SEPARATE = re.compile(
    r"\b(?:independently|separately|on (?:its|their|his|her) own|(?:its|their|his|her) own|"
    r"(?:a|an|the) (?:separate|independent|second|different|backup)|"
    r"(?:before|without) (?:ever )?(?:seeing|consulting|reading|using|receiving|looking at))\b", re.I)
_PRIMARY = re.compile(
    r"\b(?:marks?|score ?slips?|score ?cards?|raw scores?|measurements?|tape|footage|video|"
    r"frames?|camera|timestamps?|stopwatch|clock|timer|sensor|transponder|finish photo|photograph)\b", re.I)
_SECONDARY = re.compile(
    r"\b(?:from|using|based on|against|by copying|by repeating|relying on|according to) (?:the )?"
    r"(?:(?:[\w-]+ ){0,2}[\w-]+['’]s )?(?:(?:same|signed|final|official|previously|already|published|posted|"
    r"displayed|corrected|reported) ){0,3}(?:correction|total|reading|ruling|result|figure|"
    r"score|time|number|distance)\b(?! (?:slips?|sheets?|cards?|stamps?))", re.I)
_NEEDS_ORIGIN = re.compile(r"(?:took|taken|got|drew|obtained|pulled|read|entered|typed|input|posted|displayed|printed)", re.I)
# A desk can issue a signed record or just relay a result. Known issuers
# keep their official role, even if the same word could name a channel.
_SOURCE = re.compile(
    r"\b(?:(?:local|event|arena|venue|meet|track|race|field|poolside|stadium|regional|press|sports|news) ){0,2}"
    r"(?:results?|news|sports|press|media|timing|scoring) desk\b|" + opening_claims._CHANNEL.pattern
    + "|" + opening_claims._CHANNEL_PREFIX + r"(?:paper|application|web site)\b", re.I)
# A venue's staff and a website's staff are different possible actors.
# A form or a sheet of paper can also contain a score without being a report.
_ALTERNATE_NOUN = re.compile(r"\b(web site|website|site|newspaper|paper|application|app|television|tv)$")
_SITE_PERSONNEL = re.compile(
    r"(?:['’]s)?\s+(?:crew|staff|officials?|team|operators?|technicians?|timekeepers?|of)\b", re.I)
_NAME_START = re.compile(r"(?:(?:the(?: same)?|this|that|an?) )?", re.I)
_WITHDRAWAL_SUBJECT = re.compile(
    r"\b(?:about|of|regarding|that) (?:how )?(?:(?:the(?: same)?|this|that) )?$", re.I)
_FROM = re.compile(
    r"(?:(?:its |their |the |a )?(?:(?:published|reported|posted|final|lap) )?"
    r"(?:time|score|reading|number|figure|distance|result|total|mark|value|report) )?"
    r"(?:(?:straight |directly |exactly )?(?:from|off|out of) )?(?:the )?", re.I)
_POSSESSIVE = re.compile(
    r"(?:['’]s (?:reported |posted |published )?(?:time|score|reading|number|figure|distance|result|total|mark|value|report))?[.!]?", re.I)
_OFFICIAL_READING = re.compile(
    r"(?:" + source_versions.OBJECT.pattern + r"|['’]s? (?:(?:previously |already )?(?:published|reported|posted|official|final|signed|"
    r"original|corrected|earlier|previous|certified|revised|lap|race) ){0,4}"
    r"(?:correction|ruling|record|decision|time|score|distance|reading|measurement|"
    r"number|figure|total|mark|tally|result|value)\b)"
    r"(?: for this (?:dive|jump|throw|heat|lap|event|race))?", re.I)
_FIELDS = {
    # "Second signed correction" gives a position, not a unit of time.
    "time": re.compile(r"\b(?:time[ds]?|timing of|split|stopwatch|clocked|"
                       r"seconds?(?! (?:(?:signed|official|final|published) ){0,3}"
                       r"(?:correction|decision|ruling|record|one)\b))\b", re.I),
    "score": re.compile(r"\b(?:scores?|scored|points?|dive marks|judges['’] marks)\b", re.I),
    "distance": re.compile(r"\b(?:distances?|measuring tape|meters?|metres?)\b", re.I),
}
# A user can omit the unit when restating a measurement. Keep event and
# attempt numbers out of this comparison.
_READING_NUMBER = re.compile(
    rf"\b(?:time|score|reading|number|figure|distance|result|total|mark|value|"
    rf"totalled|totaled|calculated|scored|clocked|measured|timed|copied|repeated)"
    rf"\s+(?:(?:of|was|is|at|as)\s+)?({evidence_context._NUMBER})(?![\w.]|\s*:)", re.I)
_UNCERTAIN = re.compile(
    r"\b(?:may|might|could|would|unless|if|whether|perhaps|presumably|allegedly|"
    r"reportedly|rumou?rs?|unconfirmed|unsubstantiated|apparently|possibly|probably|believe|assume|suppose|"
    r"seems?|suspect|guess|claimed|suggested|unsure|doubt|unclear|unknown|"
    r"deny|denies|denied|disputed|never|no|not|neither|[a-z]+n['’]t|"
    r"considered|planned|proposed|intended|later retract\w*|false|hypothetical|"
    r"another|(?:different|previous|next|other) (?:event|race|athlete|competitor|participant|"
    r"round|heat|attempt|throw|jump|dive|lap|runner|swimmer|diver))\b", re.I)
_ABOUT = re.compile(
    r"\b(?:how|where|source|origin|method|provenance|cop(?:y|ying|ied)|"
    r"independen\w*|separat\w*|confirm\w*|unavailable|unclear|unknown|"
    r"undisclosed|based|obtained|came from|relied|calculation|measurement|"
    r"score|time|distance|reading|number|value)\b", re.I)
_QUESTION = re.compile(
    r"\b(?:independen\w*|corroborat\w*|cop(?:y|ied|ying)|separate (?:check|calculation|measurement)|"
    r"how (?:did|does|was|were|had)|where (?:did|does|was)|where .{1,70} (?:come|came) from|"
    r"(?:method|source|origin) (?:of|for|did)|calculate .{0,40}itself)\b", re.I)
_ACTOR = re.compile(
    r"(?:(?:the|its|their|a|an|['’]s|operator|operators|officials?|staff|team|crew|editor|"
    r"reporter|technician|producer|analyst|timekeeper|commentator|"
    r"own|only|simply|merely|just|also|actually|directly|itself|in turn|independently|"
    r"separately|had|has|was|were|number|figure|reading|result|time|score|distance|"
    r"mark|value|total|displayed|shown|published|lap|final|original|initial|"
    r"as|reported|been|first|manually|each|on|his|her|by|from|scratch)\b[\s,]*)*", re.I)
_TAKE_BACK = re.compile(
    r"(?:i (?:hereby )?(?:retract|withdraw|take back) (?:only )?(?:my |the )?"
    r"(?:(?:earlier|previous|original) )?(?:statement|description|account|claim|explanation|note) "
    r"(?:about|of|regarding|that) [^.!?]+[.!]?|"
    r"my (?:earlier |previous )?(?:statement|description|account|claim|explanation) "
    r"(?:about|of|regarding|that) [^.!?]+ was (?:wrong|mistaken|incorrect)\. "
    r"i (?:take (?:it|that statement) back|take back (?:that statement|what i said)|retract it)[.!]?)", re.I)

# A remark about an earlier mistake can precede a separate, valid report.
# Only a first-person admission with an explicit method and subject can
# actually withdraw evidence. Never infer this from the word "wrong" alone.
_MISTAKE = re.compile(r"\b(?:wrong|incorrect|mistaken|mistake|misunderstood|error)\b", re.I)
_CORRECTION = re.compile(
    r"i (?:(?:was (?:wrong|mistaken|incorrect)|got it wrong|made (?:a mistake|an error)) "
    r"(?:about|regarding)|misunderstood|(?:hereby )?(?:withdraw|retract|take back) "
    r"(?:only )?(?:my |the )?(?:(?:earlier|previous|original) )?"
    r"(?:statement|description|account|claim|explanation|note) (?:about|regarding)) "
    r"(?:how|where) (?:the (?:same )?|this |that )"
    rf"(?P<source>{_SOURCE.pattern}) (?:got|obtained|came by|came up with|arrived at|worked out|determined) "
    r"(?:its|their|the|that) (?P<field>score|time|distance|result|reading|number|figure|total|split)[.!]?", re.I)
_WRONG_CLAIM = re.compile(
    r"i was (?:wrong|mistaken|incorrect) (?:when i said|to say|in saying) (?:that )?"
    r"(?P<account>[^.!?]+)[.!]?", re.I)

# Only break at a new assertion. In particular, leave a decimal point,
# a compound object and an introductory "For ...," with the same clause.
_CONNECTOR = r"(?:and(?: then)?|but|yet|while|whereas|then|so|however|meanwhile)"
_BREAK = re.compile(
    rf"(?:[.!](?=\s)|;|[—–]|\n|,)\s*(?:{_CONNECTOR},?\s+)?|\s+{_CONNECTOR},?\s+", re.I)
_SUBJECT = re.compile(
    r"(?:(?:the|a|an) )?(?:" + _SOURCE.pattern + r")|"
    r"(?:for|on|in|how|where|nobody|no one|we|i|my|it is|the method|"
    r"perhaps|maybe|apparently|it's|it’s|whether|neither)\b", re.I)
_NONASSERTION = re.compile(
    r"\b(?:if|unless|suppose|supposing|hypothetically|imagine|either|or|neither|"
    r"it is false that|it isn['’]t true that|untrue that|can you|is it true)\b", re.I)
_SENTENCE_END = re.compile(r"[.!](?=\s)|[;\n]")
_OFFICIAL_CHANGE = re.compile(
    r"\b(?:issued|reissued|replaced|revised|superseded|overruled|rescinded|revoked|withdrew|"
    r"withdrawn|retracted|invalidated|overturned|ratified|annulled|canceled|cancelled)\b", re.I)
_RULING_END = re.compile(
    r"(?:the )?(?:" + result_sources._ROLE.pattern + r") "
    r"(?:(?:never )?(?:withdrew|rescinded|revoked|retracted)|"
    r"(?:did not|didn['’]t) withdraw|(?:might|may|could) have withdrawn) (?:the|its|their|his|her) "
    r"(?:signed |final |official ){0,3}(?:correction|ruling|decision)\b", re.I)
_DENIAL = re.compile(
    r"\b(?:(?:did not|didn['’]t) (copy|repeat|relay|transcribe|repost|quote)|"
    r"never (copied|repeated|relayed|transcribed|reposted|quoted))\b", re.I)
_PASSIVE = re.compile(
    r"\b(?:was|were|is|are|(?:has|have|had) (?:(?P<perfect_negative>not|never) )?been|"
    r"(?:may|might|could) have been|(?P<contracted>(?:was|were|is|are)n['’]t|"
    r"(?:has|have|had)n['’]t been)) (?P<adverbs>(?:[\w-]+ ){0,3}?)"
    rf"(?P<verb>{_COPY.pattern}|{_ACTION.pattern})\b", re.I)


def passive(text):
    """An unattached passive verb says nothing about who performed the action."""
    match = _PASSIVE.search(text)
    if match and not (_COPY.search(text, 0, match.start()) or _ACTION.search(text, 0, match.start())):
        return match


def _passive_start(piece):
    """Test just the next clause, so a later passive cannot split an earlier object."""
    first = _BREAK.split(piece, maxsplit=1)[0]
    return bool(re.match(r"the ", first, re.I) and passive(first))


def question(text):
    return bool(opening_claims.requested(text) and _QUESTION.search(text)
                and not opening_claims._OTHER_TOPIC.search(text)
                and not re.search(r"\b(?:how (?:far|fast|many)|should|which score|winner|weather)\b", text, re.I))


def related(text):
    """Recognize a method update even when it supplies no new number."""
    if ("?" not in text and passive(text) and not _OFFICIAL_CHANGE.search(text)
            and re.search(r"\b(?:score|marks?|time|distance|lap|split|reading|correction|result|total)\b", text, re.I)):
        return True
    return bool("?" not in text and (_SOURCE.search(text) or re.match(r"(?:the |this |that )desk\b", text, re.I))
                and (_ABOUT.search(text) or _COPY.search(text) or _ACTION.search(text)
                     or _TAKE_BACK.fullmatch(text) or _CORRECTION.fullmatch(text)))


def ruling_end(text):
    """Only a named issuer can end a ruling in a combined source update."""
    return bool(_RULING_END.fullmatch(text))


def clauses(text, *, after_correction=False):
    """Return offsets of separately attributed method descriptions, in reading order.

    Allow one explicit withdrawal with source descriptions. Leave other
    official changes and single statements to their existing validation paths.
    """
    if "?" in text:
        return []
    spans = []
    start = 0
    for boundary in _BREAK.finditer(text):
        part = text[start:boundary.start()].rstrip()
        # A clear admission still retracts the old account when the next
        # sentence supplies no identifiable actor or usable method.
        if not start and boundary[0].startswith((".", "!")):
            correction = _CORRECTION.fullmatch(part)
            # A later, separately named statement can disagree with "It
            # copied ...". Keep both clauses and their original positions.
            tail = text[boundary.end():]
            actor = after_correction and (re.search(r"(?:^|\bby )it\b", part, re.I)
                                          or re.match(r"it\b", tail, re.I))
            if (correction or _WRONG_CLAIM.fullmatch(part) or actor) and not _OFFICIAL_CHANGE.search(tail):
                follow = clauses(tail, after_correction=bool(correction or actor))
                follow = follow or [(0, len(tail.rstrip(" \r\n\t.!;")))]
                return [(0, len(part))] + [(a+boundary.end(), b+boundary.end()) for a, b in follow if b > a]
        subject = _SUBJECT.match(text, boundary.end())
        # "A and B, which ..." names two candidates for the same clause.
        if subject and re.match(r"(?:\s*,\s*|\s+)(?:which|that)\b", text[subject.end():], re.I):
            continue
        if not (subject or _RULING_END.match(text, boundary.end()) or _passive_start(text[boundary.end():])):
            continue
        comment = _MISTAKE.search(part) and not _OFFICIAL_CHANGE.search(part)
        # Keep the condition and its consequence together up to the next
        # sentence. A new sentence can still assert an ordinary report.
        if comment and boundary[0].startswith(",") and _NONASSERTION.search(part):
            continue
        if not (comment or related(part) or ruling_end(part)):
            continue
        spans.append((start, start + len(part)))
        start = boundary.end()
    if not spans:
        return []
    spans.append((start, len(text.rstrip(" \r\n\t.!;"))))
    withdrawals = 0
    for a, b in spans:
        piece = text[a:b]
        if ruling_end(piece):
            withdrawals += 1
        elif _MISTAKE.search(piece) and not _OFFICIAL_CHANGE.search(piece):
            continue
        elif (not (_SUBJECT.match(text, a) or _passive_start(piece)) or not related(piece) or _OFFICIAL_CHANGE.search(piece)
              or not (_COPY.search(piece) or _ACTION.search(piece) or _UNCERTAIN.search(piece)
                      or _TAKE_BACK.fullmatch(piece) or re.search(r"\b(?:nobody|knows?|method)\b", piece, re.I))):
            return []
    if withdrawals > 1:
        return []
    return spans


def ambiguous(text, start):
    """A hypothetical may span a conjunction. It ends with its sentence."""
    if re.search(r'["“”?]', text):
        return True
    left = 0
    for stop in _SENTENCE_END.finditer(text):
        if stop.start() >= start:
            return bool(_NONASSERTION.search(text, left, stop.start()))
        left = stop.end()
    return bool(_NONASSERTION.search(text, left))


def _unique(label, names):
    hits = {n for n in names if n and (n == label or n.endswith(" " + label))}
    return next(iter(hits)) if len(hits) == 1 else None


def channel_name(label, claims):
    """A full broadcast job title can also name the channel it represents."""
    names = {c["source"] for c in claims}
    if label in names:
        return label
    hits = {name for name in names if name.endswith(" " + label)}
    base = re.sub(r" (?:announcer|broadcaster|commentator|reporter)$", "", label)
    if base != label:
        hits.update(n for n in names if n == base or n.endswith(" " + base))
        if label.split()[-1] in names:
            hits.add(label.split()[-1])
    return next(iter(hits)) if len(hits) == 1 else None


def _roles(text, records):
    names = {r["source"] for r in records}
    return {_unique(m[0].lower(), names) for m in result_sources._ROLE.finditer(text)}


def _other_use(text, match):
    """Require a channel reading of a word before attributing or retracting its method."""
    name = match[0].lower()
    tail = text[match.end():]
    if name.endswith("web site"):
        return False
    noun = name.split()[-1]
    if noun == "site":
        return bool(_SITE_PERSONNEL.match(tail))
    if noun == "paper":
        return bool(re.match(r"\s+(?:copy|form|score ?sheet|score ?card|record|slip)\b", tail, re.I))
    if noun == "application":
        return bool(re.match(r"\s+(?:form|for|of|to)\b", tail, re.I))
    return False


def _partial_name(text, match):
    # A search can find only the tail of an unfamiliar name. Don't turn
    # "the scientific paper" into a previously unnamed source called "paper".
    return (_ALTERNATE_NOUN.search(match[0].lower())
            and not _NAME_START.fullmatch(text[:match.start()]))


def withdraw(text, citation, claims, records, *, resolved=None):
    """Retracting a method description must not revoke the ruling it mentions."""
    if not _TAKE_BACK.fullmatch(text) or not re.search(
            r"\b(?:how|method|origin|independently|independent|copied|copying|obtained|transcribed)\b", text, re.I):
        return False
    known = {n[k] for n in records.methods for k in ("channel", "origin") if n[k]}
    labels = list(_SOURCE.finditer(text))
    if any(_other_use(text, match) for match in labels):
        return True
    if (labels and _ALTERNATE_NOUN.search(labels[0][0].lower())
            and not _WITHDRAWAL_SUBJECT.search(text[:labels[0].start()])):
        return True
    names = [(resolved or {}).get(m.start()) or channel_name(m[0].lower(), claims)
             or _unique(m[0].lower(), known) for m in labels]
    if not names or not names[0]:
        return False
    target = None
    if len(names) > 1:
        # Removing A's report of B must preserve B's own account and
        # unrelated descriptions of A. Require an explicit A-to-B link.
        if len(names) != 2 or not names[1] or not re.fullmatch(
                r"\s+(?:operator )?(?:copied|repeated|transcribed) "
                r"(?:(?:its |the )?(?:score|time|distance|reading|result) )?"
                r"(?:from )?(?:the )?", text[labels[0].end():labels[1].start()], re.I):
            return False
        target = names[1]
    elif re.search(r"\b(?:copied|transcribed)\b", text, re.I) and result_sources._ROLE.search(text):
        origins = {_unique(m[0].lower(), set(records.sources.values()))
                   for m in result_sources._ROLE.finditer(text)}
        if len(origins) != 1 or None in origins:
            return False
        target = origins.pop()
    scope = set()
    if re.search(r"\b(?:copying|copied|transcribed)\b", text, re.I):
        scope.add("copied")
    if re.search(r"\bindependent(?:ly)?\b", text, re.I):
        scope.add("independent")
    version = source_versions.bind(text, target, records) if target else None
    if not target and "copied" in scope and source_versions.SHORT.search(text):
        verb = re.search(r"\b(?:copying|copied|transcribed)\b", text, re.I)
        obj = source_versions.short_object(text[verb.end():])
        if not obj:
            return True
        target, version = source_versions.bind_short(obj, records)
        if not target:
            return True
    retire(records, citation, names[0], scope, target, version)
    return True


def retire(records, citation, channel, scope=None, target=None, version=None):
    """End only the specified channel's explanation. Keep citations for replay."""
    def position(item):
        return item["turn"], item.get("start", 0)

    # Clarification can arrive a turn after the correction. A new account
    # later in the very same message must survive the eventual choice.
    ended = [n for n in records.methods if n["channel"] == channel
             and position(n["evidence"]) < position(citation) and not (scope and n["denied"])
             and (not scope or n["method"] in scope) and (not target or n["origin"] == target)
             and source_versions.applies(version, n)]
    if ended:
        records.method_withdrawals.append(dict(citation, channel=channel,
                                               withdrawn=[n["evidence"] for n in ended]))
        records.methods = [n for n in records.methods if n not in ended]


def _read(text, channel, records, field):
    """Require the source to be the actor. A denial of copying proves no method."""
    if ("?" in text or _UNCERTAIN.search(text)
            or re.search(r"[.!;]\s+\D|\b(?:issued|replaced|revised|superseded)\b", text, re.I)):
        return None
    before, body = text[:channel.start()], text[channel.end():].strip()
    if any(pattern.search(body) for kind, pattern in _FIELDS.items() if kind != field):
        return None
    if (_COPY.search(before) or _ACTION.search(before) or result_sources._ROLE.search(before)
            or re.search(r"\b(?:via|from|by|to|and|or) (?:the )?$", before, re.I)):
        return None
    action, copy = _ACTION.search(body), _COPY.search(body)
    # In a passive description the named agent performs the action, even
    # when an adverb separates the verb from "by".
    for agent in re.finditer(r"\bby (?:the |an? )?", body, re.I):
        if _SOURCE.match(body, agent.end()) or result_sources._ROLE.match(body, agent.end()):
            return None
    if action and _ACTOR.fullmatch(body[:action.start()]):
        # Checking an already published total is not a fresh calculation.
        inputs = re.split(r"\b(?:before|without) (?:ever )?(?:reading|seeing|consulting|receiving|looking at)\b",
                          body[action.end():], maxsplit=1, flags=re.I)[0]
        if (_SECONDARY.search(body) or (copy and copy.start() != action.start())
                or re.search(r"\b(?:from|using|based on|relying on|according to|with)\b", inputs, re.I)
                and _SOURCE.search(inputs) and not _PRIMARY.search(inputs)):
            return None
        if (_SEPARATE.search(body) or _PRIMARY.search(body)) and (
                not re.fullmatch(r"(?:re-?)?checked", action[0], re.I) or _PRIMARY.search(body)):
            return "independent", None, False
    if copy and _ACTOR.fullmatch(body[:copy.start()]):
        tail = body[copy.end():]
        # In "was copied by the judge" the judge is the reader.
        if _PRIMARY.search(tail) or re.match(r"\s+(?:directly )?by\b", tail, re.I):
            return None
        if re.search(r"\b(?:before|without|instead|excluding|other than|rather than|to the|through)\b", tail, re.I):
            return None
        if _NEEDS_ORIGIN.fullmatch(copy[0]) and not re.search(r"\bfrom\b", tail, re.I):
            return None
        if source_versions.short_object(tail):
            # Defer identification until both voices have passed the same checks.
            if not before or _NAME_START.fullmatch(before):
                return "copied", None, False
            return None
        if source := _SOURCE.search(tail):
            name = source[0].lower()
            if name not in {r["source"] for r in records}:
                prefix = evidence_context._QUANTITY.sub("reading", tail[:source.start()].lstrip())
                if not (_FROM.fullmatch(prefix) and _POSSESSIVE.fullmatch(tail[source.end():].strip())):
                    return None
                if not (re.search(r"\b(?:from|off|out of)\b", prefix, re.I)
                        or re.fullmatch(r"(?:the )?", prefix, re.I)):
                    return None
                return "copied", name, True
        owners = _roles(tail, records)
        if len(owners) == 1 and None not in owners:
            # Copying the judge's name or signature says nothing about the
            # score. A possessive must identify a reading or a ruling.
            for role in result_sources._ROLE.finditer(tail):
                obj = tail[role.end():]
                if obj.startswith(("'", "’")) and not _OFFICIAL_READING.fullmatch(obj.rstrip(" .!")):
                    return None
            return "copied", owners.pop(), False
    return None


def _history(records):
    return [dict(r, source=records.sources[r["support_turn"]]) for r in records.history]


def read_note(text, citation, claims, records, field, *, readings=None, subject=None, supplier=None):
    """Validate the direction and possible readings before recording a claim."""
    if _TAKE_BACK.fullmatch(text):
        return
    # Resolve the subject separately from the predicate. Never rewrite
    # "which" to a name in the original words supplied by the user.
    antecedent = citation.get("antecedent")
    if subject:
        channel, label = subject
    else:
        channel = re.match(r"(?:which|that)\b", text, re.I) if antecedent else _SOURCE.search(text)
        if not channel:
            return
        label = antecedent["source"] if antecedent else channel[0].lower()
    if _other_use(text, channel) or _partial_name(text, channel):
        return
    name = channel_name(label, claims) or label
    if name in records.sources.values():
        return
    history = _history(records)
    # Match a denial to the same directed edge using the ordinary reader.
    # Its original wording stays in the citation. A denial alone is never
    # a source of a reading or a claim of independent measurement.
    denial = _DENIAL.search(text, channel.end())
    if denial:
        if not _ACTOR.fullmatch(text[channel.end():denial.start()].strip()):
            return
        text = text[:denial.start()] + "copied" + text[denial.end():]
    found = _read(text, channel, history, field)
    if not found:
        return
    return validate_note(text, citation, claims, records, name, found, supplier, bool(denial), readings)


def validate_note(text, citation, claims, records, name, found, supplier, denied, readings=None):
    """Bind either grammatical voice to the same readings and official records."""
    if name in records.sources.values():
        return
    method, origin, via = found
    if supplier:
        # Resolve only a supplier identified by the copy parser. A short
        # source name cannot change an official issuer or reverse the link.
        if not via or origin != supplier[0]:
            return
        origin = supplier[1]
    if via:
        origin = channel_name(origin, claims) or origin
    version = source_versions.bind(text, origin, records) if origin and not via else None
    if method == "copied" and not origin and not via:
        obj = source_versions.SHORT.search(text)
        if not obj:
            return
        origin, version = source_versions.bind_short(obj, records)
    # A method may be described without a number. An explicit number or
    # signed source constrains which opening reading it can explain.
    values = {result_sources.reading(m[0]) for m in evidence_context._QUANTITY.finditer(text)}
    numbers = {evidence_context.number_key(m[1]) for m in _READING_NUMBER.finditer(text.rstrip(".!"))}
    candidates = []
    opening = {a["source"] for a in claims}
    history = _history(records)
    for c in claims:
        value = result_sources.reading(c["value"])
        if readings is not None and value not in readings:
            continue
        if ((values and values != {value}) or (numbers and numbers != {value[0]})
                or (name in opening and c["source"] != name)):
            continue
        # A named edition can disagree with the reported value. Keep the
        # original channel as the trace key so we can expose the discrepancy.
        if origin and not via and not version and sum(
                r["source"] == origin and result_sources.reading(r["value"]) == value for r in history) != 1:
            continue
        if via and any(a["source"] == origin and result_sources.reading(a["value"]) != value for a in claims):
            continue
        candidates.append(value)
    if not candidates:
        return
    note = dict(channel=name, method=method, origin=origin, via=via, values=candidates,
                denied=denied, evidence=citation)
    if version:
        note["version"] = version
    return note


def observe(text, citation, claims, records, field, *, readings=None):
    """Remember only user statements. An intermediary may be named before its reader."""
    # A description with an unrecognized subject is still a method update.
    # Do not fall through and treat its mention of a correction as a new ruling.
    if (match := _SOURCE.search(text)) and _partial_name(text, match):
        return bool(_read(text, match, _history(records), field))
    note = read_note(text, citation, claims, records, field, readings=readings)
    if note:
        records.methods.append(note)
    return bool(note and not note["denied"])


def describe(claim, record, notes, reference=None, *, history=()):
    """Keep competing descriptions visible and preserve unknowns."""
    channel = claim["source"]
    issuer = record["source"] if record else None
    value = result_sources.reading(claim["value"])
    relevant, method = source_trace.identify(channel, value, notes)
    data = dict(channel=channel, issuer=issuer, method=method, claim=claim, record=record,
                evidence=[n["evidence"] for n in relevant])
    if method == "copied" and relevant[0]["via"]:
        data["trace"], text = source_trace.explain(claim, relevant[0]["origin"], notes, history, data)
    elif method == "copied" and (edition := source_trace.versioned(relevant)):
        detail = source_versions.describe(edition, claim, history, data)
        if data["record"] is None:
            text = detail
        else:
            text = "According to your account, the " + detail.removeprefix("The ")
            text += " That gives us no independent check."
    elif method == "copied":
        origin = relevant[0]["origin"]
        text = (f"According to your account, the {channel} copied its reading from the {origin}. "
                "That gives us no independent check.")
    elif method == "independent":
        verb = "calculated the score" if "point" in claim["value"].lower() else "measured the result"
        text = f"According to your account, the {channel} {verb} independently."
        if record and result_sources.reading(record["value"]) == result_sources.reading(claim["value"]):
            text += f" Its reading matches the {issuer}’s."
    elif method == "conflicting":
        if source_trace.versioned(relevant):
            data.update(record=None, issuer=None)
        text = (f"Your account gives conflicting descriptions of how the {channel} obtained its reading. "
                "Which description applies to this reading?")
    elif (reference and reference.get("kind") == "joint" and reference["channel"] == channel
          and reference["selected"]):
        first, second = [c["source"] for c in reference["candidates"]]
        name = reference["selected"]
        data.update(method="joint", evidence=[reference["link"]], sources=[first, second])
        text = f"You named both the {first} and the {second} as sources for the {channel}."
        rows, selected_method = source_trace.identify(name, value, notes)
        if selected_method == "independent":
            verb = "calculated the score" if "point" in claim["value"].lower() else "measured the result"
            text += f" You said the {name} independently {verb}."
            data["evidence"].extend(n["evidence"] for n in rows)
        text += f" How the {channel} used the two sources is unknown."
    else:
        text = f"How the {channel} obtained its reading is unknown."
    record, issuer = data["record"], data["issuer"]
    if record and "version" not in data and result_sources.reading(record["value"]) != result_sources.reading(claim["value"]):
        text += f" Its reading differs from the {issuer}’s."
    if record and record["status"] in ("withdrawn", "superseded"):
        text += f" The {issuer}’s correction was later {record['status']}."
    return data, text
