"""Attach a group to its document within one user statement.

These are local grammatical links. A person who sends, signs or opens a
document need not be the group that produced it.
"""
from dataclasses import dataclass
import re


_AUTHORITY = (r"(?:officials?|judges?|timekeepers?|referees?|umpires?|stewards?|scorers?|"
              r"organizers?|organisers?|timing crew|tournament committee)")
_OBSERVER = (r"(?:coach(?:es)?|parents?|spectators?|teammates?|competitors?|athletes?|"
             r"participants?|volunteers?|fans?|players?|observers?|witness(?:es)?|runners?|mechanics?|"
             r"paddlers?|reporters?|announcers?|newspapers?|school paper|club members?|"
    r"family|families|(?:first|second|other) group)")
_GROUP = re.compile(
    rf"\b(?:(?:race|meet|field|event|track|finish(?:[ -]line)?|tournament|competition|"
    rf"match|league|contest|course|timing|scoring|club|team|home|away|visiting|official|distance|hill|rink|"
    rf"diving|swimming|cycling|athletics|gymnastics|archery|skiing) ){{0,2}}"
    rf"(?P<role>{_AUTHORITY}|{_OBSERVER})\b", re.I)
_START = re.compile(r"(?:(?:now|then|later|finally)[, ]+)?"
                    r"(?:(?:the|our|my|his|her|both|two|three|some|those|these|a|an) )?", re.I)
_CONTACT = re.compile(r"(?:I|we) (?:just )?(?:spoke to|contacted|asked|called|heard (?:back )?from|met with|"
                      r"got a reply from|checked with) (?:(?:the|her|his|my|our) )?", re.I)
_NAMED_CONTACT = re.compile(r"(?:I|We) (?:just )?(?:spoke to|contacted|heard (?:back )?from|checked with) "
                            r"[A-Z][\w-]+(?: [A-Z][\w-]+)?['’]s ")
_ACTION = re.compile(r"(?:(?:behind|by|at|near|in|on) the (?:[\w-]+ ){1,3})?"
                     r"(?:(?:have|had|just|also|now|each|finally|personally|double|already|independently) )*"
                     r"(?:(?:re-?)?check(?:ed)?|consulted|opened|used|kept|compiled|maintained|made|prepared|"
                     r"looked at|reviewed|read|pulled up|sent|forwarded|gave|showed|shared|published|submitted|"
                     r"reported|recorded|measured|timed|entered|posted|put|listed|logged|verified|confirmed|pencill?ed in|"
                     r"have|had|corrected|updated|issued|released|found|wrote|provided)\b", re.I)
_CREATE = re.compile(r"(?:each )?(?:kept|compiled|maintained|made|prepared|produced|created|filled out|"
                     r"used|submitted) (?:(?:an?|the|separate|individual|informal|unofficial) )*", re.I)
_RIVAL = re.compile(r"\b(?:and(?! (?:corrected|updated|checked|verified|confirmed|reviewed|opened)\b)|"
                    r"or|with|alongside|together|either|between|both groups)\b", re.I)
_JOINT = re.compile(rf"\b(?:{_AUTHORITY}|{_OBSERVER})(?:['’]s?)? (?:and|or|alongside|with) (?:the )?$", re.I)
_UNAVAILABLE = re.compile(r"\b(?:lost|unavailable|misplaced|blank|empty|unreadable|inaccessible|"
                          r"unverified|missing|destroyed|illegible|withheld|unpublished)\b", re.I)
_REPORT = re.compile(
    rf"\b(?:{_OBSERVER} (?:still |also )?(?:timed|measured|recorded|reported|saw|wrote|put|"
    r"counted|estimated|gave|logged|observed|listed)|"
    r"claims?|said|says|recalls?|remembers?|thinks?|believes?|guessed|insists?)\b", re.I)
_NEW_REPORTER = re.compile(r"[.!?;]\s+(?!(?:It|They|The|This|That)\b)[A-Z][\w-]+(?: [A-Z][\w-]+)? "
                           r"(?:timed|counted|measured|reported|observed|estimated|saw)\b")
_BORROWED = re.compile(
    rf"\b(?:based on|taken from|derived from|drawn from|relies on|uses?|used|carried over|"
    rf"came from|supplied by|provided by)\b[^.!?;]{{0,70}}\b{_OBSERVER}\b", re.I)


def issue(statement):
    """Keep record ownership from lending authority to a separate assertion."""
    if _BORROWED.search(statement):
        return "copied"
    if _UNAVAILABLE.search(statement):
        return "uncertain"
    # "It says" can introduce the entry. "A coach says" introduces a claim.
    claims = re.sub(r"\b(?:it|sheet|log|card|record|report|book|chart|slip) says\b", "", statement, flags=re.I)
    if _REPORT.search(claims) or _NEW_REPORTER.search(claims):
        return "uncorroborated"


@dataclass(frozen=True)
class Owner:
    name: str
    role: str
    basis: str
    candidates: tuple[str, ...] = ()

    def fields(self, document):
        data = dict(document=document, owner=self.name or None, role=self.role, basis=self.basis)
        if self.candidates:
            data["candidates"] = list(self.candidates)
        return data


def _owner(group, basis):
    official = re.fullmatch(_AUTHORITY, group["role"], re.I)
    return Owner(group[0], "official" if official else "observer", basis)


def identify(doc):
    """Resolve a possessive, an active subject, or one adjacent antecedent.

    Never cross a user turn. An intervening group or a compound subject
    makes 'their' ambiguous, even if only one of the groups is official.
    """
    possessive = (doc["owner"] or "").strip()
    before = doc.string[:doc.start()]
    if possessive and possessive.casefold() != "their":
        if possessive.endswith(("’", "'", "’s", "'s")):
            phrase = before[-80:] + re.sub(r"['’]s?$", "", possessive)
            for group in _GROUP.finditer(phrase):
                if group.end() == len(phrase):
                    if _JOINT.search(phrase[:group.start()]):
                        return Owner("", "ambiguous", "joint_possession")
                    return _owner(group, "possessive")
        return None
    sentences = re.split(r"(?:[!?;\n]|(?<!\d)\.|\.(?!\d))\s*", before)
    clause = sentences[-1].strip()
    pronoun = bool(possessive)
    previous = pronoun and not clause and len(sentences) > 1
    if previous:
        clause = sentences[-2].strip()
    # A location or affiliation in a subject ("the parents in the
    # first family") does not introduce a second holder.
    groups = list(_GROUP.finditer(clause))
    if (len(groups) == 2 and groups[1]["role"].casefold() in {"family", "club members"}
            and re.fullmatch(r" in the (?:first|second|other) ",
                             clause[groups[0].end():groups[1].start()], re.I)):
        groups = groups[:1]
    if len(groups) == 1:
        group = groups[0]
        lead, tail = clause[:group.start()], clause[group.end():].strip()
        if _START.fullmatch(lead):
            if not pronoun and _CREATE.fullmatch(tail + " "):
                return _owner(group, "producer")
            if pronoun and not _RIVAL.search(tail):
                if previous and tail and not tail.startswith(("'", "’")):
                    return _owner(group, "previous_sentence")
                if not previous and _ACTION.match(tail):
                    return _owner(group, "subject")
        if pronoun and (_CONTACT.fullmatch(lead) or _NAMED_CONTACT.fullmatch(lead)):
            if previous and not tail:
                return _owner(group, "previous_sentence")
            if not previous and tail.casefold() == "for":
                return _owner(group, "requested_from")
    if pronoun and (groups or "own" not in doc["mod"].casefold().split()):
        return Owner("", "ambiguous", "unresolved_pronoun", tuple(g[0] for g in groups))
    return None


def alternatives(statement):
    """Return only groups explicitly paired in the user's account of this record."""
    # A club or team can be one of two possible owners. Recognizing the
    # choice for a question does not certify either group as an authority.
    groups = list(re.finditer(rf"{_GROUP.pattern}|\b(?:(?:cycling|swim|athletics|running|local) )?"
                              r"(?:club|team)\b", statement, re.I))
    if len(groups) == 2:
        a, b = groups
        link = statement[a.end():b.start()]
        if (a[0].casefold() != b[0].casefold() and re.fullmatch(
                r"(?:['’]s?)?(?: [\w-]+){0,3} (?:and|or|with) (?:the )?", link, re.I)):
            return a[0], b[0]
    return ()


def proposer(statement):
    """A sender is not necessarily the person requesting a change."""
    names = {m[0] for m in _GROUP.finditer(statement) if re.match(
        r"(?:['’]s? (?:proposed|requested|pending) (?:change|correction|amendment|revision)|"
        r" (?:asked for|requested|proposed|submitted) (?:a |the )?(?:change|correction|amendment|revision))\b",
        statement[m.end():], re.I)}
    names.update(m[0] for m in _GROUP.finditer(statement) if re.search(
        r"\b(?:change|correction|revision|amendment) request (?:from|by) (?:the |(?:[\w-]+ ){0,1}[\w-]+['’]s )?$",
        statement[:m.start()], re.I))
    if len(names) == 1:
        return names.pop()
