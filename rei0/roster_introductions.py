"""Read a single explicit job count with the employer after the subject.

The grammar consumes the complete roster sentence. A location on its own, a
department within an employer, and a list of other jobs cannot supply a
headcount. The rest of the account must still support the requested cohort.
"""
from __future__ import annotations

from functools import lru_cache
import re

from . import compound_time, standing_rosters as staff
from .compound_roles import _singular


_UNIT = r"(?:crew|staff|team|workforce|roster|payroll|staff roster)"
_FULL = r"(?:(?:entire|whole|full|complete) )?"
_LINK = r"(?:consisted of|comprised|was (?:made up|composed) of|numbered|totalled|totaled|had)"
_TOTAL = r"(?:(?:in all|in total|altogether) )?"
_TOTAL_EDGE = re.compile(r"^(?:in all|in total|altogether), | (?:in all|in total|altogether)$", re.I)
_LIST = r"(?:on (?:the )?(?:staff|roster|payroll))"
_SIZE = r"(?P<size>[1-9][0-9]{0,5})"
_COUNT = rf"(?:exactly |a total of )?{_SIZE}"
_OWNER = rf"(?P<owner>{staff._OWNER})"
_TERMS = re.compile(r"\b(?:benefits?|wages?|pay|salar(?:y|ies)|compensation|insurance|bonuses|"
                    r"overtime|leave|pensions?|tips|perks|disabilities|clearance)\b")
_MODIFIER = re.compile(
    r"\b(?:near|next|opposite|outside|inside|within|beside|across|between|around|per|"
    r"including|excluding|alongside|whose|which|where|each|every|all|there|both|some|"
    r"under|over|plus|minus|branch(?:es)?|shifts?|divisions?|sections?|departments?|locations?|sites?|"
    r"part[- ]time|full[- ]time|overnight|weekends?|seasonally|daily|weekly|annually|"
    r"first|once|months?|days?|years?|weeks?|seasons?|hours?|minutes?|seconds?|times?|nights?|"
    r"as|through|via|with|respective|incorrectly|falsely|erroneously|wrongly|mistakenly|"
    r"multiple|several|many|few|most|least|various|employers|companies|businesses|firms)\b")


def _employment_forms(role):
    """Bind a number to people, a closed roster or an explicit headcount.

    The quantity in '12 drivers held jobs' counts drivers. In 'drivers
    held 12 jobs' it counts jobs and supplies no workforce size.
    """
    job = re.escape(role)
    title = re.escape(_singular(role))
    workplace = rf"(?:at|with|for) {_OWNER}"
    # Keep employment phrases attached to the job. A second organization
    # cannot appear between that job and the employer.
    affiliation = (rf"(?:(?:at|with|for)|(?:who were )?employed (?:by|at)|"
                   rf"(?:working|who worked) (?:at|for)|on (?:the )?(?:payroll|staff) (?:at|of|for)) {_OWNER}")
    person = r"(?:(?:distinct|different|individual) )?(?:people|employees|workers|staff members)"
    holders = rf"{_COUNT} {person}"
    post = r"(?:jobs|positions|posts|roles)"
    work = rf"(?:(?:held|had) {post} as|worked as|served as) {job}"
    # Only a complete roster can make an inclusion statement exhaustive.
    whole = r"(?:full|entire|complete|whole)"
    roster = rf"the {whole} (?:(?:staff )?roster (?:of|for) {job}|{title} roster) {affiliation}"
    # A named profession can describe its own roster. A free adjective
    # here would also allow "weekend", "trainee" or an unrelated job.
    roster_title = rf"(?:{title}|editorial)" if role == "editors" else title
    complete = rf"the {whole} (?:(?:{roster_title}|staff) )?roster (?:at|of|for) {_OWNER}"
    workers = rf"{_COUNT} {job}"
    holding = rf"(?:holding|who (?:held|had)) (?:{title} )?{post}"
    payroll = rf"the {_FULL}payroll (?:for|of) {job} {affiliation}"
    exact = rf"(?:exactly|a total of) {_SIZE}"
    count = r"(?:(?:(?:payroll|staff|employee|workforce) )?head ?count|(?:payroll|employee|staff) count)"
    total = r"(?:was|stood at|came to|amounted to|totaled|totalled|numbered)"
    return (
        rf"{_COUNT} {job} (?:held|had) (?:{title} )?{post} {workplace}",
        rf"there were {workers} {_TOTAL}{holding} {workplace}",
        rf"there were {holders} holding (?:{title} {post}|{post} as {job}) {workplace}",
        rf"{holders} (?:{work}|(?:held|had) {title} {post}) {workplace}",
        rf"{holders} were employed as {job} (?:by|at|with) {_OWNER}",
        rf"{holders} (?:worked (?:at|for)|were employed (?:at|by)|"
        rf"(?:held|had) {post} (?:at|with|for)) {_OWNER} as {job}",
        rf"{roster} (?:included|listed|contained|had) {exact} (?:{person}|{job})",
        rf"{roster} (?:consisted of|was (?:made up|composed) of|comprised) {_COUNT} (?:{person}|{job})",
        rf"{roster} {total} {_COUNT}(?: (?:{person}|{job}))?",
        rf"{holders} (?:made up|constituted|formed|comprised) {roster}",
        rf"there were {holders} on {roster}",
        rf"{holders} were (?:on|listed on) {roster}",
        rf"(?:a (?:group|team|crew) of )?{workers} (?:made up|formed|constituted|comprised) {complete}",
        rf"there were {workers} {_TOTAL}(?:listed )?on {complete}",
        rf"{workers} were (?:listed )?on {complete}",
        rf"{payroll} covered {holders}",
        rf"{holders} were covered by {payroll}",
        rf"the {_FULL}payroll (?:at|of) {_OWNER} covered {workers}",
        rf"the (?:total )?{count} (?:of|for) {job} {affiliation} {total} {_COUNT}(?: {person})?",
        rf"the (?:total )?{title} {count} {workplace} {total} {_COUNT}(?: {person})?",
        rf"the (?:total )?{count} (?:at|for) {_OWNER} {total} {_COUNT} {job}",
        rf"the (?:total )?number of {job} {affiliation} {total} {_COUNT}",
    )


@lru_cache(maxsize=128)
def _forms(role):
    """Keep the complete requested job title in each count position."""
    job = re.escape(role)
    people = rf"{_COUNT} {job}"
    located = rf"(?:at|for) {_OWNER}"
    at_work = rf"(?:(?:{_LIST} |who worked |working )?(?:at|for)|(?:who were )?employed (?:at|by)) {_OWNER}"
    unit = rf"the {_FULL}{_UNIT}"
    made_up = rf"(?:made up|formed|constituted|comprised|accounted for) {unit}"
    standard = (
        # The group or the name of its roster comes first.
        rf"{unit} (?:at|of|for) {_OWNER} {_LINK} {people}",
        rf"{unit} of {job} {located} (?:numbered|totalled|totaled|came to|stood at) {_COUNT}",
        rf"the (?:total )?(?:number|count) of {job} {at_work} (?:was|stood at|came to) {_COUNT}",
        rf"the {job} {at_work} (?:numbered|totalled|totaled|came to) {_COUNT}",
        rf"the {_FULL}(?:roster|payroll) (?:at|of|for) {_OWNER} (?:listed|showed) {people}",
        # A count can lead, including passive employment and payroll forms.
        rf"there were {people} {_TOTAL}(?:{_LIST} (?:at|of)|employed (?:at|by)|working (?:at|for)) {_OWNER}",
        rf"there were {people} {_TOTAL}{located}",
        rf"{people} (?:worked (?:on staff )?(?:at|for)|were employed (?:at|by)|"
        rf"were {_LIST} (?:at|of)|were on the staff of) {_OWNER}",
        rf"(?:a (?:crew|team|group|staff) of )?{people} {made_up} (?:at|of|for) {_OWNER}",
        rf"all {_COUNT} (?:employees|workers|staff members) (?:at|of|working for) {_OWNER} were {job}",
        rf"{unit} (?:at|of|for) {_OWNER} (?:consisted|was made up) entirely of {people}",
        rf"there were {people} on {_OWNER}['’]s (?:staff|payroll|roster)",
        rf"{people} were on {_OWNER}['’]s (?:staff|payroll|roster)",
        rf"on the (?:payroll|roster) (?:at|of) {_OWNER},? (?:there )?were {people}",
    )
    return tuple((re.compile(p), False) for p in standard) + tuple(
        (re.compile(p), True) for p in _employment_forms(role))


def _identified(name, role, size, history):
    """'With benefits' or 'for minimum wage' does not name an employer.

    The new forms take a named workplace or one corroborated by the
    replacement sentence. The caller validates that entire sentence.
    """
    words = re.sub(r"^(?:the|an|a) ", "", name, flags=re.I).split()
    # Capitalization alone cannot turn "Minimum Wage" into an employer.
    # A company like Harbor Insurance can recur by name.
    if words and all(w[0].isupper() for w in words) and not _TERMS.search(name.lower()):
        return True
    return len(history) == 1 and transfer(history[0], name.lower(), role, size, require_owner=True)


def _workplace(owner):
    """Reject a description of an event, time or limited scope."""
    name = owner.removeprefix("the ")
    if _MODIFIER.search(owner) or re.fullmatch(compound_time._POINT, name):
        return False
    if re.fullmatch(compound_time._EVENT, name) and not name.endswith(" market"):
        return False
    # A name such as New Dawn Coaches still requires confirmation in the
    # handover. Never drop a time or a staffing change after the name.
    if re.fullmatch(r"new (?:dawn|dusk|sunrise|sunset|midnight) \S+", owner):
        return not staff._TIME_OR_CHANGE.search(owner.split()[-1])
    return not staff._TIME_OR_CHANGE.search(owner)


def confirmed_new_name(owner, opening, history, role, size):
    """Distinguish a repeated business name from a change to the staff.

    Both references must name the employer. The adjective in "14 new
    drivers" and a pronoun such as "it" supply no such confirmation.
    """
    if len(history) != 1 or not owner.startswith("new "):
        return False
    words = owner.split()
    if (len(words) != 3 or not _workplace(owner)
            or re.search(r"\b(?:company|employer|manager|workers?|employees?|hires?|"
                         r"staff|team|crew|roster|group|workforce|personnel|positions?|jobs?)\b", owner)
            or owner.endswith(" " + role)):
        return False
    # Retain the original casing in both sentences. A lower-case
    # description like "the new bus depot" is deliberately insufficient.
    match = re.search(rf"\b{re.escape(owner)}\b", opening, re.I)
    if not match or not all(w[0].isupper() for w in match[0].split()):
        return False
    return transfer(history[0], owner, role, size, require_owner=True, spelling=match[0])


def read(line, role, *, history=()):
    """Return the same owner, title and total used for employer-first rosters."""
    if len(line) > 240 or not any(c.isdigit() for c in line):
        return None
    # Only an explicit total can move to the outside of a complete clause.
    # Keep "in all branches", approximations and other restrictions intact.
    line = _TOTAL_EDGE.sub("", line, count=1)
    lower = line.lower()
    for form, needs_name in _forms(role):
        if m := form.fullmatch(lower):
            owner = m["owner"]
            spelling = line[m.start("owner"):m.end("owner")]
            size = int(m["size"])
            if owner == role or not _workplace(owner):
                return None
            if (needs_name or _TERMS.search(owner)) and not _identified(spelling, role, size, history):
                return None
            return owner, size
    return None


def transfer(line, owner, role, size, *, require_owner=False, spelling=None):
    """Require a complete change of this exact job at this exact workplace.

    Validate any employer named next to the verb or following a worker count.
    Matching a collection of name fragments would also accept another branch
    or a permutation of the employer's name.
    """
    # Capture only employer slots, never a word inside the job description.
    company, job = rf"({re.escape(owner)})", re.escape(role)
    site = rf"(?: at {company})?"
    actor = rf"(?:{company}|it|the (?:employer|company|manager))"
    team = r"(?:crew|team|staff|group|workforce)"
    old = rf"(?:all (?:the |its )?{size} (?:original )?{job}|(?:its|the) (?:entire|whole) {team} of {size} {job})"
    new = rf"{size} (?:new|different|other|replacement) (?:{job}|people|workers|hires|employees)"
    prefix = rf"(?:later, |after that, |since then, |at {company}, )?"
    later = r"(?:(?:later|then|subsequently) )?"
    match = re.fullmatch(
        rf"{prefix}(?:{actor} {later}(?:replaced {old} with {new}|"
        rf"(?:hired|brought in) {new} (?:to replace|in place of) {old})|"
        rf"{old}{site} (?:were|was) {later}replaced (?:by|with) {new}{site}|"
        rf"{size} (?:new|different) {job} {later}replaced {old}{site})", line, re.I)
    if not match:
        return False
    names = [name for name in match.groups() if name]
    return (not require_owner or bool(names)) and (not spelling or all(name == spelling for name in names))
