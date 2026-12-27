"""Read the status of a correction to a disputed sports result.

A signature may be on a proposal or an unrelated document. Only allow
a completed decision about the result to reach the regular evidence checks.
"""
import re

from . import record_owner, record_source


# A title ending in an organizational noun is not a competitor, including
# when the sport or place name is unfamiliar. Authority is checked separately.
_BODY = re.compile(
    r"\b(?:(?!The |For |From |By |At |In |On |After |Race |Event )[A-Z][\w'’-]* (?:and )?){1,7}"
    r"(?:Association|Federation|Council|Union|League|Board|Commission|Committee|Authority)\b")
_SPORT = re.compile(r"\b(?:Sports|Athletics|Track|Swimming|Swim|Aquatics|Diving|Running|Cycling|"
                    r"Skating|Skiing|Rowing|Gymnastics|Racing|Competition|Triathlon|Marathon)\b")
# A short title like "Coastal Cycling" lacks an organization suffix.
# Require a direct connection to issuance or to a named official's job.
_SHORT_TITLE = re.compile(
    r"\b(?:(?!The |For |From |In |After |By |Race |Event )[A-Z][\w'’-]* ){1,3}[A-Z][\w-]*\b")
_ISSUER_LINK = re.compile(r" (?:has )?(?:issued|signed|published|released)\b|"
                          r"['’]s (?:chief |head )?(?:referee|judge|commissaire|timekeeper|jury)\b", re.I)
_ORIGIN = re.compile(r"\b(?:correction|amendment|revision) (?:from|issued by|signed by) (?:the )?$", re.I)
_NON_OFFICIAL = re.compile(r"\b(?:Fans?|Supporters?|Media|Press|Bloggers?|Broadcasters?|"
                           r"Spectators?|Parents?|Writers?|Journalists?)\b", re.I)
_CHANGE = (r"(?:correction|amendment|revision|(?:ruling|decision)(?= (?:corrects|amends|revises|changes|replaces))|"
           r"(?:corrected|amended|revised) "
           r"(?:result|entry|score|time|mark|record|sheet|report|scorecard|log))")
_MENTION = re.compile(rf"\b{_CHANGE}\b", re.I)
_DESCRIPTOR = r"(?:final|official|independent|separate|approved|certified|formal|written|results?|timing|score|issued)"
_MOD = rf"(?:{_DESCRIPTOR}(?:,(?= {_DESCRIPTOR}\b))? ){{0,4}}"
_SIGNED = re.compile(
    rf"\b(?:signed(?:,(?= {_DESCRIPTOR}\b))? (?:and (?:issued|approved|published|released) )?"
    rf"(?:(?:an?|the|its|their) )?{_MOD}{_CHANGE}"
    rf"|{_CHANGE} (?:was |is |has been )?(?:issued and )?signed)\b", re.I)
_AUTHORITY = re.compile(
    rf"\b(?:{record_owner._AUTHORITY}|panel|jury|committee|director|marshal|"
    r"(?:timing|meet|race|event|competition|results|scoring) (?:office|team|department|board))\b", re.I)
_EFFECTIVE = re.compile(
    r"\b(?:issued|published|released|ratified|approved|adopted|final|effective|binding|"
    r"confirms?|confirmed|independent(?:ly)?|separate|verified|supersedes|replaces)\b", re.I)
_ADJUDICATOR = re.compile(r"\b(?:jury|referee|judges?|stewards?|umpire|panel)\b", re.I)
_ISSUED = re.compile(r"\bissued (?:an?|the|its) (?:final (?:official )?correction|"
                     r"correction to the official results)\b", re.I)
_REVIEW = re.compile(r"\b(?:checking|checked|reviewing|reviewed|confirming|confirms|verified)\b", re.I)
_REVIEWED = re.compile(r"^(?:has )?(?:recalculated|reviewed|verified|checked|remeasured|audited|"
                       r"rechecked|examined|compared)\b", re.I)
_WITHDRAWN = re.compile(
    r"\b(?:revok(?:e[sd]?|ing)|withdraw(?:n|s)?|withdrew|retract(?:ed|s)?|rescinded|overturned|"
    r"invalidated|void(?:ed)?|annulled|discarded|cancelled|canceled|rejected|denied|no longer valid|"
    r"struck (?:it|the correction) from|set aside|ruled out|reversed|suspended)\b", re.I)
_PENDING = re.compile(
    r"\b(?:await\w*|pending|draft\w*|proposal|proposed|unapproved|provisional|tentative|"
    r"request(?:ed)?|submitted for|subject to|under (?:appeal|review)|on hold|needs? approval|"
    r"conditional(?:ly)?|contingent|(?:once|until|unless) [^.?!]{0,45}(?:approv|sign|ratif|confirm)\w*|"
    r"requires? (?:final |further )?(?:approval|ratification|review|confirmation)|"
    r"unsigned|unconfirmed|unofficial|not yet|has yet to|may|might|could|would|will|if)\b", re.I)
_DERIVED = re.compile(
    r"\b(?:repeat(?:s|ed|ing)?|repost\w*|restat(?:es|ed)|carried over|parrots?|reproduces?|duplicat\w*|"
    r"mirrors?|lifted from|based (?:only|solely) on|(?:only|sole) source|relied (?:only|solely) on|"
    r"unchanged|without (?:an? |any )?(?:independent )?"
    r"(?:review|check|verification)|no (?:independent )?(?:review|check|verification))\b", re.I)
_OTHER = re.compile(
    r"\b(?:personal|private|unidentified|anonymous|spelling|typo|address|date of birth|"
    r"(?:bib|jersey|lane) number|clerical change|unrelated|rumou?r|alleged|"
    r"(?:webcast|scoreboard|blog|radio|display|broadcast|app) (?:says|shows|lists|reported|gave))\b", re.I)
_UNOFFICIAL = re.compile(
    rf"\b(?:{record_owner._OBSERVER}(?:['’]s (?:signed |official )*{_CHANGE}| (?:issued|signed|submitted|drafted|released|approved))"
    rf"|(?:by|from) (?:the |a |an )?{record_owner._OBSERVER})\b", re.I)
_SENTENCE = re.compile(r"(?<=[.!?])\s+|;\s*")
_REPOST = re.compile(r"\b(?:repost\w*|repeat(?:s|ed|ing)?)\b[^.!?;]{0,100}\b"
                     r"(?:unverified|disputed|without (?:checking|verifying|reviewing))\b", re.I)

REASONS = {
    "withdrawn": "The correction was withdrawn or rejected.",
    "pending": "The correction isn’t confirmed as final.",
    "copied": "Repeating a disputed reading doesn’t independently confirm it.",
    "unconfirmed": "I need the officials’ final correction for this result.",
}
DECISIONS = {"issued": "signed correction", "official_ruling": "official correction"}


def organizations(text):
    """Return named sports bodies separately from the people on a correction."""
    if not _MENTION.search(text):
        return []
    bodies = list(_BODY.finditer(text))
    for title in _SHORT_TITLE.finditer(text):
        if (not _SPORT.search(title[0]) or any(b.start() <= title.start() < b.end() for b in bodies)):
            continue
        if _ISSUER_LINK.match(text[title.end():]) or _ORIGIN.search(text[:title.start()]):
            bodies.append(title)
    return [m[0] for m in sorted(bodies, key=lambda m: m.start())]


def _same_issuer(sentences, index):
    """Link 'the correction it signed' only to an adjacent review by one body."""
    if not index or not re.search(r"\b(?:correction|amendment|revision) it signed and issued\b",
                                  sentences[index], re.I):
        return False
    prior = sentences[index - 1].removeprefix("The ")
    body = _BODY.match(prior)
    return bool(body and _REVIEWED.match(prior[body.end():].lstrip())
                and not re.search(r"\d|\bparticipant\b", prior)
                and len(_BODY.findall(prior)) == 1)


def unverified_repost(text):
    """A repost can repeat an original claim without mentioning a correction."""
    return bool(_REPOST.search(text))


def status(text, participants=()):
    """Return the reported decision, or None for an ordinary record."""
    if not _MENTION.search(text):
        return None
    # A participant named Will or May supplies no information about
    # whether the officials have already made a decision.
    for name in participants:
        text = re.sub(r"\b" + re.escape(name) + r"\b", "participant", text)
    if _WITHDRAWN.search(text):
        return "withdrawn"
    if _PENDING.search(text) or record_source._pending_change(text):
        return "pending"
    if record_source._COPY.search(text) or _DERIVED.search(text) or record_owner.issue(text) == "copied":
        return "copied"
    # A signature must modify the correction itself. A signature or
    # authority on some other item cannot establish its provenance.
    sentences = _SENTENCE.split(text)
    clauses = [i for i, s in enumerate(sentences) if _MENTION.search(s)]
    if (len(clauses) != 1 or _OTHER.search(text) or _UNOFFICIAL.search(text)
            or any(_NON_OFFICIAL.search(name) for name in organizations(text))):
        return "unconfirmed"
    index = clauses[0]
    decision = sentences[index]
    sporting_body = any(_SPORT.search(name) for name in organizations(decision))
    if (_SIGNED.search(decision) and (_AUTHORITY.search(decision) or sporting_body) and _EFFECTIVE.search(decision)):
        return "issued"
    if _same_issuer(sentences, index) and _AUTHORITY.search(decision):
        return "issued"
    # A named federation's adjudicator can explicitly issue a final
    # ruling after review without the user describing the signature.
    if sporting_body and _ADJUDICATOR.search(decision) and _ISSUED.search(decision) and _REVIEW.search(decision):
        return "official_ruling"
    return "unconfirmed"
