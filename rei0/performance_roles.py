"""Attribute names in one sports account without consulting the requested answer.

An explicit job, reporting verb or passive attribution can explain a second
name. A participant in a multi-person entry also needs independent evidence
of their own role. None of these decisions can authorize a measurement.
"""
import re

from . import record_roles


_LABELS = {
    "participants": record_roles._ATHLETE + r"|snowboarder|sprinter|paddler|vaulter|racer|competitor",
    "observers": r"observer|witness|spectator|onlooker|eyewitness",
    "recorders": r"recorder|timekeeper|timer|scorekeeper|scorer|clerk|scribe|writer",
    "reporters": r"reporter|announcer|commentator|broadcaster|journalist|correspondent",
}
_TITLE = re.compile(r"\b(?i:" + "|".join(_LABELS.values()) + r")\b(?=[: ]+[A-Z])")
# The job ends the introductory clause in "According to the sheet signed
# by the timer, Alex Wade ran ...". Preserve commas in role-labeled fields.
_SOURCE_CLAUSE = re.compile(
    r"^(?i:according to [^,.!?]{1,120}\b(?:signed|verified|certified|prepared) by (?:the |a |an )?"
    r"(?:chief |head |official )?(?:" + _LABELS["recorders"] + r"|referee|judge|official)),(?= [A-Z])")
# A comma in "according to the reporter, Maya ran..." ends the attribution.
_BEFORE = {key: re.compile(rf"\b(?:{terms})(?: name)?(?: is| was| as)?[: ]+$", re.I)
           for key, terms in _LABELS.items()}
_AFTER = {key: re.compile(
    rf"[, ]+(?:(?:was|is) )?(?:only )?(?:(?:(?:identified|listed|named|described|"
    rf"designated|shown|served|acted) )?(?:only )?as )?(?:(?:a|the|an) )?"
    rf"(?:(?:official|named|designated|only|race|event|track|field|finish line|timing|score|long|"
    rf"high|triple|discus|javelin) )?(?:{terms})\b(?!:)", re.I)
    for key, terms in _LABELS.items()}

_PASSIVE = {
    "observers": re.compile(r"\b(?:(?:seen|observed|watched|witnessed) by |"
                            r"witness to (?:the )?[\w-]+ [:–—-] )$", re.I),
    "recorders": re.compile(r"\b(?:timed|clocked|logged|entered|recorded|written(?: down)?|noted|measured)"
                            r"(?: (?:in|on|into) the (?:official |timing |field )?(?:ledger|book|log|sheet|card))?"
                            r" by $", re.I),
    "reporters": re.compile(r"\b(?:according to|(?:reported|announced|called|relayed|read out) by) $", re.I),
}
_ACTIVE = {
    "observers": re.compile(r" (?:saw|observed|watched|witnessed|looked on)\b", re.I),
    "recorders": re.compile(r"(?: (?:logged|entered|wrote|noted|timed|measured|transcribed|"
                            r"kept (?:the |a )?(?:field |timing |score )?(?:time|log|ledger|records?|score))"
                            r"|['’]s (?:stopwatch|clock|notes?|log|tally))\b", re.I),
    "reporters": re.compile(r"(?: (?:says?|said|reports?|reported|claims?|claimed|announces?|announced|"
                            r"broadcast|commented|called out|read out|relayed|"
                            r"covered [^.!?]{1,65} (?:on|for) (?:[\w-]+ ){0,3}(?:radio|tv|news|paper|press|broadcast))"
                            r"|['’]s (?:report|commentary|broadcast|recap))\b", re.I),
}
_CLOCK_OPERATOR = re.compile(
    r" clocked (?:the |a |an |another |his |her |their )?(?:winner|leader|runner|competitor|"
    r"athlete|swimmer|rider|racer|teammate|opponent|skier|others?|him|her|them)\b", re.I)
# In "sent the discus 42 meters" the object travels a distance. A person
# who sent a results sheet is still a document sender.
_THROW = re.compile(r"\bsent (?=(?:the |a )?(?:discus|javelin|hammer|shot) \d+(?:\.\d+)? "
                    r"(?:met(?:er|re)s?|m|feet|ft|yards?)\b)", re.I)
_PERFORMED = re.compile(
    r" (?:finished|completed|ran|swam|skated|jumped|threw|landed|earned|scored|got|posted|took|clocked|"
    r"cleared|made|reached|was credited|was awarded|was timed|was observed|was seen|"
    r"run|jump|throw|finish|complete|swim|score|earn|receive)"
    r"\b", re.I)
_OWN_MARK = re.compile(
    r"['’]s (?:actual |official |final )?(?:time|score|distance|mark|result|performance|"
    r"(?:(?:first|second|third|fourth|fifth|last) )?(?:jump|dive|lap|run|attempt|heat|throw))\b", re.I)
_RESULT_FOR = re.compile(
    r"\b(?:for|credited to|awarded to|credits|awards|lists|gives|puts|timed|clocked|saw|watched|"
    r"observed|witnessed|result of|time of|score of|mark of|earned by|scored by|"
    r"completed by|thrown by|jumped by|run by|swum by) $", re.I)
_DENIED = re.compile(r"\b(?:not|neither|never|no one|didn['’]t|wasn['’]t|isn['’]t|dnf|dns|"
                     r"(?:fail(?:ed|s)? to|couldn['’]t|could not) (?:start|finish|compete|complete)|"
                     r"unlisted|unnamed|anonymous|uncertain|disputed|no (?:athlete|participant|competitor)|"
                     r"unresolved|under (?:review|protest|dispute)|(?:appeal|protest|dispute) (?:over|about|pending)|"
                     r"(?:whether|unclear if) [^.?!]{1,65}\b(?:wore|assigned|bib|jersey|competed))\b", re.I)


def name_view(text):
    """Keep a capitalized role title out of the following personal name."""
    return _TITLE.sub(lambda m: m[0].lower(), text)


def classify(text, names):
    """Return literal names by role, with unresolved assignments kept explicit."""
    if not names:
        return {}
    text = _THROW.sub("threw ", text)
    labels = _SOURCE_CLAUSE.sub(lambda m: m[0][:-1] + ".", text)
    roles = record_roles.extract(name_view(labels))
    groups = {}
    for name in sorted(names):
        tags = set()
        athlete = name in roles.participants
        if name in roles.writers:
            tags.add("recorders")
        if name in (*roles.signers, *roles.verifiers, *roles.senders, *roles.staff):
            tags.add("staff")
        for match in re.finditer(r"\b" + re.escape(name) + r"\b", text):
            before, after = text[:match.start()], text[match.end():]
            for key in _LABELS:
                if _BEFORE[key].search(before) or _AFTER[key].match(after):
                    tags.add(key)
            for key in _ACTIVE:
                if _ACTIVE[key].match(after) or _PASSIVE[key].search(before):
                    tags.add(key)
            # A person clocking someone else is operating the timer.
            if _CLOCK_OPERATOR.match(after) or any(after.startswith(" clocked " + other) for other in names - {name}):
                tags.add("recorders")
            elif _PERFORMED.match(after):
                tags.add("participants")
            elif _OWN_MARK.match(after) or _RESULT_FOR.search(before):
                athlete = True

        if "participants" in tags and len(tags) > 1:
            tags = {"ambiguous"}
        elif not tags:
            tags.add("participants" if athlete or len(names) == 1 else "unassigned")
        for key in sorted(tags):
            groups.setdefault(key, []).append(name)
    return groups


def uncertain(roles, text):
    return (bool(roles.get("ambiguous") or roles.get("unassigned"))
            or bool(_DENIED.search(text)))
