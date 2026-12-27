"""Separate people explicitly labeled on one result from those who prepared it.

A signature can identify the signer. It cannot supply the participant or
a reading. Keep literal names, document descriptions and user-turn numbers
so the distinction is inspectable without another model call.
"""
from dataclasses import dataclass
import re

from . import person_reference as people, record_source
from .speaker import normalize


# Require an actual first and last name for new inferences. Short names
# still use the existing conversational checks, including same-name rivals.
_NAME = (rf"{people._PREFIX}(?!(?:Under|Here|Meet|Head|Results|Race|Field|In|From|By|Official|Timer|Scorer|"
         rf"Referee|Operator|Writer|Recorder|Timekeeper|Runner|Participant|Athlete) ){people._PART} {people._PART}")
_PERSON = re.compile(rf"\b({_NAME})\b")
_ATHLETE = rf"(?:{people._ROLE}|shooter|server|rower|typist|cyclist|gymnast|student|rider|jumper|recipient)"
_STAFF = (rf"(?:{people._RECORDER}|writer|author|operator|official(?! (?:game|heat|round|lap|run) \d)|"
          r"editor|timer|marshal|verifier|signer|(?:track |race |meet )?supervisor)")
_IDENTIFIER = re.compile(
    r"\b(?:(?:bib|jersey) (?:number |no\.? )?#?|(?:player|competitor|runner) (?:number |no\.? |#))\d{1,5}\b", re.I)
_WEARER = re.compile(
    rf"\b({_NAME}) (?i:wore (?:bib|jersey) (?:number |no\.? )?#?\d{{1,5}} and (his|her|their) )")


def participant_id(text):
    """Only a single attributed identifier can be the subject of a follow-up."""
    labels = {m[0].casefold() for m in _IDENTIFIER.finditer(text)}
    if len(labels) == 1:
        return labels.pop()


_DOC = re.compile(rf"\b(?:{people._DOCUMENT}|{record_source._KIND}|roster|summary)\b", re.I)
_MISSING = re.compile(rf"\b(?:{record_source._OBSCURED}|covered up|unidentified|cuts? off|only shows the (?:time|score|distance) column|"
                      rf"(?:covers?|hides?|obscures?) (?:the )?{_ATHLETE}['’]s name|"
                      rf"name (?:is )?(?:off the (?:screen|page)|outside the (?:photo|frame)|on the other side)|"
                      rf"(?:can[’']t|cannot) make out (?:the )?(?:{_ATHLETE}[’']s )?name|"
                      rf"(?:no|without(?: a| the)?) (?:{_ATHLETE}['’]?s? )?name|"
                      rf"(?:doesn['’]t|does not|didn['’]t|fails? to) (?:identify|name|list) "
                      rf"(?:the |a )?{_ATHLETE}|(?:name|{_ATHLETE}) (?:field |box )?(?:is |was )?not (?:listed|shown|given))\b", re.I)


def _labels(role):
    # Role before or after the name, including a role-labeled box on a form.
    # In "A as the rower, B as the recorder", the first role belongs to
    # the name on its left. Do not read the comma as a second label.
    return (
        re.compile(rf'\b(?i:(?<!as )(?<!as the )(?<!as a )(?<!is the )(?<!was the )'
                   rf'{role}(?: name)?(?: is| was| as|[,:])?)[ ”":]+({_NAME})\b'),
        # In "Rower: A, Recorder: B", the colon introduces the next
        # field. It rules out a trailing description of A.
        re.compile(rf'\b({_NAME})\b(?i:(?:,? (?:is |was |as )?(?:the |a )?{role}\b(?!\s*:)|'
                   rf'(?:[’\x27]s name)? (?:is )?in the (?:box labeled )?[“"]?{role}\b))'),
    )


_SUBJECTS = (
    *_labels(_ATHLETE),
    re.compile(rf"\b(?i:(?:signed|official) (?:score)?card for )({_NAME})"
               r"(?=\.\s+(?i:they|it) (?i:confirmed|shows|lists|gives) \d)"),
    re.compile(rf'\b(?i:section (?:headed|labeled|labelled|titled) )[“"]({_NAME})(?=[”"]| (?:and|or) )'),
    re.compile(rf"\b(?i:(?:header|heading) for {_ATHLETE}s? (?:names|lists|shows|reads) (?:only |just )?)({_NAME})\b"),
    re.compile(rf"\b(?i:(?:entry|line|row|reading|time|score|result) (?:for|under|credited to)|"
               rf"(?:heading|header) (?:lists|names|shows|reads|says) (?:(?:just|only) )?)\s*[“\"]?({_NAME})\b"),
    re.compile(rf"\b({_NAME}) (?i:is the (?:only|sole) (?:name|{_ATHLETE}) (?:listed |named )?"
               rf"(?:in|on|at|under) (?:this |the )?(?:top|heading|header|page|section|{people._DOCUMENT}))\b"),
    re.compile(rf"\b(?i:(?:heading|header) on (?:the |this )?[\w -]{{1,52}}? "
               rf"(?:names|shows|lists|reads|says) (?:just |only )?)[“\"]?({_NAME})\b"),
    re.compile(rf"\b(?i:(?:row|entry|card|record|it) (?:shows|lists|has) )({_NAME})[’']s name "
               r"(?i:(?:and|alongside|beside|next to) \d)"),
)
_WRITERS = (
    *_labels(r"(?:recorder|writer|author)"),
    re.compile(rf"\b({_NAME}) (?i:wrote|entered|recorded|transcribed|prepared|filled out|typed up|compiled)\b"),
    re.compile(rf"\b(?i:(?:written|prepared|entered|recorded|compiled|filled out) by )({_NAME})\b"),
)
# In a signed list of performances, "A recorded 6 meters on jump 2"
# can describe the athlete's mark. Keep "recorded by", role labels,
# additional names and free-standing observations on the recorder path.
_RESULTS_HEADER = (
    r"(?:(?:(?:i|we) (?:checked|read|found) (?:the (?:correct )?(?:line|row|entry) (?:on|in) )?)?"
    r"(?:the )?(?:signed|official|certified) (?:official |final )?results"
    r"|(?:the )?(?:(?:meet|field|head|chief|race) )?(?:referee|judge|timer|timekeeper|official) "
    r"signed (?:the )?(?:official |final )?results)"
    r"(?: for (?:event|race) #?\d{1,4})?(?:[.:]| (?:list|sheet) (?:says|shows))")
_RESULT_CLAUSE = (r"(?:(?:the|a) )?(?:signed |certified |official ){1,2}"
                  r"(?:(?:jump|throw|timing|score|race|field|result|results|measurement) )?"
                  r"(?:results|sheet|report|log|card) (?:shows?|states?|says|confirms?|lists?) (?:that )?")
_SPORT_RESULT = re.compile(
    rf"^(?i:{_RESULTS_HEADER} |{_RESULT_CLAUSE})({_NAME}) "
    r"(?i:recorded [\d.]+ (?:met(?:er|re)s?|feet|points?|seconds?) (?:on|in) "
    r"(?:[\w-]+ ){0,2}(?:jump|throw|attempt|game|heat|run|race|round|lap|dive) (?:#?\d+|one|two|three)"
    r"(?: (?:in|of) (?:event|race) #?\d{1,4})?[.!]?)$")
_SIGNERS = (
    re.compile(rf"\b({_NAME}) (?i:(?:has )?(?:signed|countersigned|initialed))\b"),
    re.compile(rf"\b(?i:(?:signed|countersigned|initialed) by (?:the )?(?:{_STAFF} )?)({_NAME})\b"),
)
_VERIFIERS = (
    re.compile(rf"\b({_NAME}) (?i:(?:has )?(?:verified|certified|confirmed|validated|approved))\b"),
    re.compile(rf"\b(?i:(?:verified|certified|confirmed|validated|approved) by (?:the )?(?:{_STAFF} )?)({_NAME})\b"),
)
_SENDERS = (re.compile(rf"\b({_NAME}) (?i:sent|forwarded|supplied|showed|handed|brought)\b"),)
_HOLDER = re.compile(rf"\b({_NAME})['’]s (?i:(?:[\w-]+ ){{0,4}}{record_source._KIND})\b")
_OTHERS = _labels(_STAFF)
_SHARED = re.compile(r"\b(?:shared|both|either|another participant|two (?:people|names|players|athletes)|"
                     r"two \w+s|one of them|someone else)\b", re.I)


def _names(patterns, text):
    return people._distinct(m[1] for pattern in patterns for m in pattern.finditer(text))


@dataclass(frozen=True)
class Roles:
    participants: tuple
    writers: tuple
    signers: tuple
    verifiers: tuple
    holders: tuple
    senders: tuple
    staff: tuple
    other_names: tuple

    def fields(self, text, turn):
        data = {"user_turn": turn, "documents": record_source.descriptions(text)}
        if groups := record_source.owners(text):
            data["document_owners"] = groups
        for key in ("participants", "writers", "signers", "verifiers", "holders", "senders", "staff"):
            if names := getattr(self, key):
                data[key] = list(names)
        return data


def extract(text):
    writers = _names(_WRITERS, text)
    signers = _names(_SIGNERS, text)
    verifiers = _names(_VERIFIERS, text)
    holders = _names((_HOLDER,), text)
    senders = _names(_SENDERS, text)
    staff = _names(_OTHERS, text)
    participants = _names(_SUBJECTS, text)
    if (writers and not (staff or signers or verifiers or participants or senders)
            and (mark := _SPORT_RESULT.fullmatch(text))):
        participants, writers = (mark[1],), ()
    companions = []
    for name in participants:
        joined = re.search(rf"\b{re.escape(name)} (?:and|or|/) ({_NAME})\b", text)
        if joined and joined[1] not in (*staff, *writers, *signers, *verifiers):
            companions.append(joined[1])
    participants = people._distinct((*participants, *companions))
    known = {*writers, *signers, *verifiers, *staff, *participants, *holders, *senders}
    others = tuple(n for n in _names((_PERSON,), text) if n not in known)
    return Roles(participants, writers, signers, verifiers, holders, senders, staff, others)


def explicit_owner(row):
    """Only a full name from the entry can identify a person on its own."""
    name = people._name(row.owner)
    return name if _PERSON.fullmatch(name) else None


def resolve(ctx, event, rows):
    """Use a labeled performer only for a single matching result."""
    previous = people.resolve(ctx, event, rows)
    text = ctx.updates[-1]
    if not _DOC.search(text) or not people._name(event.owner):
        return previous
    roles = extract(text)
    staff = {*roles.writers, *roles.verifiers, *roles.signers, *roles.staff}
    names = roles.participants
    turn = 2 * len(ctx.updates) + 1
    if not rows and (staff or _MISSING.search(text)) and not names and not record_source.missing_source(text):
        return people.Reference("", "", "ambiguous", turn, roles.other_names)
    if len(rows) != 1 or rows[0].number != event.number:
        return previous
    row = rows[0]
    direct = people._name(row.owner)

    def ambiguous(candidates=()):
        return people.Reference(row.owner, "", "ambiguous", turn, people._distinct(candidates))

    # Link a named wearer directly to the following performance, never
    # import a bib assignment from an earlier rejected or unrelated line.
    match = _WEARER.search(text)
    if (match and participant_id(text) and not staff and not names and roles.other_names == (match[1],)
            and match[2].casefold() == row.owner.casefold()
            and text[match.end():].startswith(row.phrase) and not people._UNSAFE.search(text)):
        return people.Reference(row.owner, match[1], "named_wearer", turn)
    if not direct and not names and _IDENTIFIER.search(text):
        return ambiguous()
    # A missing source heading does not erase an explicitly labeled performance.
    # The separate source check still blocks the value.
    if _MISSING.search(text) and not (direct and record_source.missing_source(text)):
        return ambiguous()
    if direct:
        # A named measurement outranks a heading only if they agree.
        if names and any(normalize(n) != normalize(direct) for n in names):
            return ambiguous((*names, direct))
        return previous
    if names:
        possible = people._distinct((*names, *roles.other_names))
        if (len(possible) > 1 or _SHARED.search(text) or people._UNSAFE.search(text)
                or re.search(r"\b(?:and|or) [A-Z]", text) and not staff):
            return ambiguous(possible)
        if names[0] in staff:
            return ambiguous()
        if previous and previous.name == names[0]:
            return previous
        return people.Reference(row.owner, names[0], "participant_label", turn)
    if staff or roles.senders:
        if previous and previous.name and previous.name not in staff:
            return previous
        candidates = tuple(n for n in roles.other_names if n not in staff)
        return ambiguous(candidates)
    return previous
