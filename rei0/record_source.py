"""Trace whether a new measurement is derived from a disputed document.

Only the user describes the source. An apparent change in authority can
remove a repetition veto. It cannot authorize a value or verify a document.
"""
import re

from . import record_owner


# Attach qualifiers locally to a document. A "personal tally sheet" and
# the "official tally sheet" can have the same noun but different authors.
_KIND = (r"(?:score ?sheet|score ?card|scorebook|sheet|log|record|report|card|ledger|register|slip|"
         r"notebook|diary|book|chart|printout|form|worksheet|(?:online )?leaderboard|"
         r"(?:printed|online|published|posted) results)")
_MOD = (r"(?:own|original|personal|private|official|signed|certified|timing|race|event|tally|speed|"
        r"results?|score|individual|competition|measurement|weigh-in|distance|jump|long|time|"
        r"corrected|revised|amended|updated|separate|different|second|independent|final|verified)")
# Keep unfamiliar modifiers in the same noun phrase, e.g. "official
# cross-country finish sheet". Do not extend a qualifier over a second
# document, a predicate, a preposition, a conjunction or punctuation.
_QUALIFIER = r"(?:original|personal|own|private|official|signed|certified|independent|separate|different|corrected|revised|amended|updated)"
_WORD = (rf"(?!(?:{_KIND}s?|notes?|results? (?:are|were)|and|or|but|while|with|as|by|to|"
         r"the|an?|for|from|at|of|in|on|under|is|was|has|had|it|there|this|that|"
         r"my|our|his|her|their|kept|not|no|never|says?|shows?|lists?|signed by|marked|wrote|read|sent|checked)\b)"
         r"[a-z][a-z-]{0,28}")
# "It records 24 seconds" describes the preceding document.
_DOC = re.compile(
    rf"\b(?!(?<=it )records\b)(?!records (?=\d))(?P<owner>(?:my|his|her|our|their|[\w-]+['’]s|[\w-]+s['’]) )?"
    rf"(?P<mod>(?(owner)(?:{_WORD} ){{0,6}}|(?:{_QUALIFIER} (?:{_WORD} ){{0,5}}|(?:{_MOD} ){{0,6}})))"
    rf"(?P<kind>{_KIND})s?\b", re.I)
_OFFICIAL = {"official", "signed", "certified"}
_PERSONAL = {"personal", "private", "own"}
_DISTINCT = {"different", "independent", "separate"}
_COPY = re.compile(
    r"\b(?:cop(?:y|ies|ied|ying)|photocop\w*|duplicate[ds]?|transcrib\w*|reprint\w*|"
    r"quot(?:e[sd]?|ing)|transfer(?:red|s)?|taken directly from|based (?:solely|only) on)\b", re.I)
_REREAD = re.compile(
    r"\b(?:re-?read\w*|re-?opened|unchanged|as before|still (?:gives?|shows?|lists?|reads?|says?)|"
    rf"(?:same|that) (?:{_MOD} ){{0,4}}(?:entry|{_KIND})|"
    r"(?:again|repeats?|repeated))\b", re.I)
_AMENDMENT = re.compile(
    rf"\b(?:(?:amended|corrected|revised|updated|replacement) (?:the |that |same |this |their |a |{_MOD} ){{0,6}}"
    rf"(?:{_KIND}|entry|reading|result|measurement)|"
    r"(?:entry|reading|result|log|sheet|record|scorecard) (?:has been |was |is )?"
    r"(?:amended|corrected|updated|revised)|"
    r"(?:corrected|revised|amended|updated) (?:from|to) \d|(?:supersedes|replaces) (?:the )?(?:old|previous))\b", re.I)
_RECHECK = re.compile(
    r"\b(?:independently (?:measured|timed|recorded|confirmed|verified)|"
    r"(?:measured|timed|recorded|verified|confirmed) independently|remeasured|re-?timed)\b", re.I)
_PENDING = re.compile(
    r"\b(?:under review|(?:awaiting|pending|waiting for) (?:final |official )?(?:review|approval|confirmation)|"
    r"(?:correction|change|revision|amendment) request|"
    r"(?:proposed|requested|pending|unapproved) (?:change|correction|amendment|revision)|"
    r"(?:proposed|requested|submitted) (?:a |the )?(?:change|correction|revision|amendment) (?:of|to|for))\b", re.I)
_SOURCE_LABEL = (r"(?:heading|header|letterhead|logo|source|origin|owner|issuer|"
                 r"top of (?:the |this |that )(?:one|sheet|page|form|card|record)|"
                 r"(?:team|club|group|organization|organisation|school|source|issuer)['’]?(?:s)? (?:name|label))")
_OBSCURED = (r"(?:missing|lost|torn off|cut off|cropped(?: out| off)?|obscured|covered|hidden|blank|"
             r"unreadable|illegible|unknown|unclear|smudged|erased|omitted|redacted|not visible)")
_UNKNOWN_SOURCE = re.compile(
    rf"\b(?:(?:can['’]t|cannot|couldn['’]t) (?:see|read|make out) (?:the |its )?{_SOURCE_LABEL}|"
    rf"(?:{_OBSCURED}|without) (?:the )?(?:name|identity) of (?:the )?"
    r"(?:group|team|committee|organi[sz]ation|club|authority|issuer)|"
    rf"(?:identifying|naming|showing) (?:the )?(?:group|team|organi[sz]ation|issuer|club)"
    rf"(?: (?:behind|responsible for) (?:the |that |this )?{_KIND})? (?:is |was |has been )?{_OBSCURED}|"
    rf"{_SOURCE_LABEL} (?:is |was |has been |got |looks |is still )?{_OBSCURED}|"
    rf"(?:{_OBSCURED}|no|without(?: a| the)?) {_SOURCE_LABEL}|"
    rf"(?:showing|identifying|saying) (?:where (?:the |this )?{_KIND} came from|"
    rf"who (?:issued|prepared|produced) (?:it|the {_KIND})) (?:is |was |has been )?{_OBSCURED}|"
    r"(?:unmarked|unlabeled|unlabelled|unattributed|unidentified|anonymous) (?:[\w-]+ ){0,3}"
    rf"{_KIND}|(?:(?:cannot|can['’]t|couldn['’]t|doesn['’]t|didn['’]t|hard to|no way to) "
    r"(?:see|tell|show|say|identify|determine|make out)|(?:nobody|no one) knows|"
    r"(?:don['’]t|do not) know|unclear|no (?:indication(?: of)?|way to tell)) "
    rf"(?:who (?:issued|made|kept|produced|prepared|wrote|owns|supplied)|whose (?:[\w-]+ ){{0,2}}{_KIND}|"
    rf"which (?:group|team|club|one|{_KIND}))|"
    r"(?:one of (?:the|their|those|these) (?:two )?(?:[\w-]+ ){0,2}"
    rf"{_KIND}s))\b", re.I)


def missing_source(statement):
    """An unreadable source label cannot establish which group's reading this is."""
    return bool((_DOC.search(statement) or re.search(r"\b(?:page|entry|row|results)\b", statement, re.I))
                and _UNKNOWN_SOURCE.search(statement))


def _pending_change(statement):
    """A forwarded proposal cannot settle a dispute. A rejected proposal
    mentioned before a separately confirmed result need not disqualify it.
    """
    intro, _, rest = statement.partition(". ")
    if (not re.search(r"\d", intro) and re.search(
            r"\b(?:rejected|denied|declined) (?:the )?(?:proposed|requested) (?:correction|change|amendment)$",
            intro, re.I) and re.search(r"\b(?:confirms?|confirmed|verified)\b", rest, re.I)):
        statement = rest
    return bool(_PENDING.search(statement))


def _kind(match):
    kind = match["kind"].lower().replace(" ", "")
    return "sheet" if kind == "scoresheet" else kind


def _personal(doc):
    mods = set(doc["mod"].lower().split())
    if group := record_owner.identify(doc):
        return group.role == "observer" and not mods & _OFFICIAL
    owner = (doc["owner"] or "").strip()
    personal = mods & _PERSONAL or owner.lower() in {"my", "his", "her", "their", "our"} or owner[:1].isupper()
    return not mods & _OFFICIAL and bool(personal)


def disputed_document(facts):
    """A request for the same record would just repeat the opening."""
    return bool(_DOC.search(facts))


def descriptions(text):
    """Keep literal record descriptions in the audit, without certifying them."""
    return [m[0] for m in _DOC.finditer(text)]


def owners(text):
    """Keep the user's owner phrase and the basis of each local link."""
    return [group.fields(doc[0]) for doc in _DOC.finditer(text) if (group := record_owner.identify(doc))]


def lists_reading(statement):
    """Include a quoted title only when followed by an explicit statement."""
    return any(re.match(r'(?: (?:headed|titled|labeled) [“"][^"”\n]{1,80}[”"])?'
                        r"\s*(?:[.:]\s*it )?(?:lists|shows|gives|reads|says|records|confirms)\b",
                        statement[doc.end():], re.I) for doc in _DOC.finditer(statement))


def personal_form(facts):
    """Reuse a common form name only when the opening cites personal forms."""
    forms = set()
    for doc in _DOC.finditer(facts):
        mods = doc["mod"].casefold().split()
        if not _personal(doc) or not set(mods) & _PERSONAL:
            return None
        form = " ".join([word for word in mods if word not in _PERSONAL] + [doc["kind"].casefold()])
        forms.add(form)
    if len(forms) == 1:
        return forms.pop()


def repeated_author(facts, statement, values):
    """Only attribute a repeat to a named person who gave that same reading."""
    authors = []
    for doc in _DOC.finditer(statement):
        owner = doc["owner"]
        if not owner or not set(doc["mod"].lower().split()) & _PERSONAL:
            continue
        name = re.fullmatch(r"([A-Z][\w-]+)['’]s ", owner)
        if name:
            authors.append(name[1])
        elif owner.lower() in ("his ", "her ", "their "):
            sender = re.fullmatch(r"([A-Z][\w-]+ [A-Z][\w-]+) (?:sent|showed|gave) (?:me |us )?"
                                  r"(?:a (?:photo|picture|scan) of )?", statement[:doc.start()])
            if sender:
                authors.append(sender[1])
    if copied := re.search(r"\b(?:from|of) ([A-Z][\w-]+(?: [A-Z][\w-]+)?)['’]s (?:[\w-]+ ){0,3}"
                           r"(?:notes?|log|report|sheet|card|scorecard)\b", statement):
        authors.append(copied[1])
    for author in authors:
        for value in values:
            if re.search(r"\b" + re.escape(value) + r"\b", statement, re.I) and re.search(
                    rf"\b{re.escape(author)} (?:marked|wrote|reported|recorded|said|says|listed|noted|put) "
                    rf"(?:down )?{re.escape(value)}\b", facts):
                return author


def _delivery(statement, documents, groups, old):
    """A copy OF an independently owned log can convey its original reading.

    Copying a reading INTO an official log still duplicates a claim. Only
    the first construction can pass, with a single explicit source.
    """
    if len(documents) != 1 or not groups[0] or groups[0].role != "official":
        return False
    doc = documents[0]
    return (bool(re.search(r"\bcopy of (?:the )?(?:[\w-]+ ){0,2}$", statement[:doc.start()], re.I))
            and len(_COPY.findall(statement)) == 1
            and all(_personal(d) for d in old if _kind(d) == _kind(doc))
            and not re.search(r"\b(?:earlier|original|previous|same|witness|personal|private)\b", statement, re.I))


def _prior_copy(doc, group, updates):
    """Relabeling a log we already know contains a copy adds no evidence."""
    for update in updates:
        if not (_COPY.search(update) or record_owner.issue(update) == "copied"):
            continue
        documents = list(_DOC.finditer(update))
        groups = [record_owner.identify(d) for d in documents]
        if _delivery(update, documents, groups, ()) and record_owner.issue(update) != "copied":
            continue
        for item, earlier in zip(documents, groups):
            if (earlier and earlier.role == "official" and _kind(item) == _kind(doc)
                    and earlier.name.casefold() == group.name.casefold()):
                return True
    return False


def _checked_change(statement, docs, groups):
    """An official can check a primary record before correcting a publication.

    Require one explicit change, no reading or competing owner in the
    verification clause, and a result attributed to the same subject.
    """
    if (len(docs) != 2 or groups[0] or not groups[1] or groups[1].role != "official"
            or groups[1].basis != "subject" or _personal(docs[0])):
        return False
    before = statement[:docs[0].start()]
    link = statement[docs[0].end():docs[1].start()]
    return (not re.search(r"[\d.!?;]", before)
            and re.search(r"\b(?:(?:re-?)?checked|reviewed|verified|consulted)\b", before, re.I)
            and re.fullmatch(r" and (?:corrected|amended|revised|updated|confirmed (?:a|the) "
                             r"(?:change|correction|amendment) to) ", link, re.I))


def relation(facts, statement, prior_updates=(), *, participant=None):
    """Classify evidence for one numbered performance, or defer to normal checks."""
    old = list(_DOC.finditer(facts))
    current = list(_DOC.finditer(statement))
    groups = [record_owner.identify(doc) for doc in current]
    if _pending_change(statement):
        return "pending_change"
    # Explicit derivation wins even on an official form or a new medium.
    if _COPY.search(statement) and not _delivery(statement, current, groups, old) and (old or any(groups) or re.search(
            r"\b(?:original|earlier|previous|same|claim|witness|personal|own)\b", statement, re.I)):
        return "copied"
    # A group copying a witness's result adds no confirmation. A user
    # transcribing an official score sheet may still supply its entries.
    if re.search(r"\b(?:copied|transcribed|duplicated) (?:the )?(?:[\w-]+ ){0,3}"
                 r"(?:[\w-]+['’]s|[\w-]+s['’]|their|his|her|earlier) "
                 r"(?:report|reading|claim|time|score|result|mark|entry|measurement)\b"
                 r"(?! (?:sheet|card|log|book)\b)", statement, re.I):
        return "copied"
    if re.search(r"\b(?:copied|transcribed|taken|quoted|duplicated|transferred) (?:[^.!?]{1,55} )?from\b",
                 statement, re.I):
        return "copied"
    if (old or re.search(r"\b(?:website|printed results|published results)\b", facts, re.I)) and re.search(
            r"\b(?:scan|image|photo|picture|screenshot) of (?:the |that )?(?:same|original|earlier|previous) "
            r"(?:[\w-]+ ){0,3}(?:results|entry|printout|sheet|record|card|report|log)\b", statement, re.I):
        return "copied"
    if (re.search(r"\b(?:scan|photo|image|picture|screenshot) of\b", statement, re.I)
            and any(g and g.role == "observer" for g in groups)):
        return "copied"
    if missing_source(statement):
        return "ambiguous_source"
    if any(groups) and (issue := record_owner.issue(statement)):
        return issue
    if any(g and g.role == "ambiguous" for g in groups):
        return "ambiguous_source"
    # A clarification or a general introduction to the records can precede
    # an explicitly attributed result. Never discard a competing reading.
    if len(current) == 2 and groups[1] and groups[1].role == "official":
        intro, _, rest = statement.partition(". ")
        if (rest and not re.search(r"[\d!?;]", intro) and current[0].end() <= len(intro)
                and current[1].start() > len(intro) and (
                    re.fullmatch(r"I meant (?:the )?[^.!?]+", intro, re.I)
                    or (groups[1].basis == "possessive" and not groups[0]
                        and _kind(current[0]) == _kind(current[1])
                        and re.search(r"\b(?:(?:each|both) (?:brought|had|kept|submitted)|"
                                      r"(?:kept|produced|submitted) separate)\b", intro, re.I)))):
            current, groups = current[1:], groups[1:]
    checked_change = _checked_change(statement, current, groups)
    if len(current) > 1 and any(groups) and not checked_change:
        return "ambiguous_source"
    for doc, group in zip(current, groups):
        mods = set(doc["mod"].lower().split())
        if mods & {"private", "personal", "informal", "unofficial"} or (
                "own" in mods and not (group and group.role == "official")):
            return "personal"
        if group and group.role == "observer" and not _RECHECK.search(statement):
            return "observer_record"
    if re.search(r"\b(?:personal|private|own) (?:[\w-]+ ){0,3}notes?\b", statement, re.I):
        return "personal"
    if checked_change or _AMENDMENT.search(statement) or re.search(
            r"\b(?:signed|issued|approved|official|certified|verified|confirmed) (?:(?:the|an?|a signed) )?"
            r"(?:amendment|correction)\b", statement, re.I):
        # Only the tense check can ignore a known name such as Will Boyd.
        status = re.sub(r"\b" + re.escape(participant) + r"\b", "", statement) if participant else statement
        if re.search(r"\b(?:unchanged|still (?:reads|shows|lists)|pending|proposed|requested|awaiting|promised|"
                     r"denied|rejected|refused|rescinded|will|might)\b",
                     status, re.I):
            return "uncertain"
        return "amended"
    if _RECHECK.search(statement) or re.search(
            r"\b(?:verified|checked|confirmed) (?:[^.!?]{1,45} )?against (?:the |an? )?(?:official|certified|signed)\b",
            statement, re.I):
        return "independent_check"
    # A signature on a separate document cannot corroborate a later
    # bare statement by a witness.
    if re.search(r"\b(?:officials?|signed|verified|certified)\b[^.!?;]*[.!?;]\s+"
                 r"(?!(?:it|this|that) (?:says|said)\b)[\w-]+(?: [\w-]+)? (?:says|said|thinks|claims|believes|remembers)\b",
                 statement, re.I):
        return "uncorroborated"
    if old and _REREAD.search(statement):
        return "repeated"
    # Do not combine the authority of one document with a different
    # document's reading. Mixed sources still go through the usual checks.
    if len(current) != 1:
        return None
    doc = current[0]
    group = groups[0]
    mods = set(doc["mod"].lower().split())
    matching = [item for item in old if _kind(item) == _kind(doc)]
    if matching and re.search(r"\b(?:scan|photo|screenshot|image) of\b", statement, re.I) and not all(
            _personal(item) for item in matching):
        return "copied"
    if group:
        if _prior_copy(doc, group, prior_updates):
            return "copied"
        if matching:
            return "official_after_personal" if all(_personal(item) for item in matching) else "same_kind"
        return "official_group"
    if mods & _DISTINCT:
        return "distinct"
    if not matching:
        return None
    # When the dispute was between copies, a direct confirmation by
    # the organizer can establish what the official document itself says.
    if (mods & _OFFICIAL and re.search(r"\bcop(?:y|ies) of\b", facts, re.I)
            and re.fullmatch(r"(?:the )?(?:(?:tournament|race|meet|event) director|head judge|"
                             r"organizer) confirmed (?:that )?the ", statement[:doc.start()], re.I)
            and re.search(r"\b(?:says|shows|lists|gives) \d", statement[doc.end():], re.I)):
        return "independent_check"
    if mods & _OFFICIAL and all(_personal(item) for item in matching):
        return "official_after_personal"
    return "same_kind"
