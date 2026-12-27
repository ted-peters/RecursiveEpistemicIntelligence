"""Attribute independently checked sports records and retire specific evidence."""
import re

from . import evidence_context


# "Official" in "signed final official correction" describes the document.
# It is never sufficient to name its issuer.
_ROLE = re.compile(
    r"\b(?:(?:chief|head|lead|senior|backup|assistant|meet|race|event|field|track|"
    r"finish(?:[ -]line)?|competition|tournament|judging|appeals?|timing|scoring|"
    r"results|technical|review|video|distance|diving|course|line|match|records) ){0,2}"
    r"(?:referees?|judges?|timekeepers?|umpires?|stewards?|scorers?|timers?|"
    r"jury|panel|committee|director|marshal|office|department|board|crew|desk|team)\b", re.I)
_DOCUMENT = (r"(?:signed |final |independent |separate |official |original |own |first |second ){0,6}"
             r"(?:correction|amendment|decision|record|time|score|ruling|result|entry|sheet|report|mark)\b")
_OWNER = re.compile(r"['’]s? " + _DOCUMENT, re.I)
_ORIGIN = re.compile(r"\b(?:from|issued by|signed by|published by|verified by) (?:the )?$", re.I)
# A second sentence can identify a single earlier ruling. Match the whole
# link so it cannot lend the new correction a missing number or identity.
_PRIOR = (r"(?:(?:old|first|original|earlier|prior|previous|own|signed|final|official) ){0,6}"
          r"(?:correction|decision|record|entry|ruling|one)")
_SINGLE = re.compile(
    r"(?<=[.!;])\s+(?:it|this(?: (?:correction|ruling|decision|record))?) "
    r"(?:only )?(?:replaces|supersedes|overrides) (?:only )?(?:the )?"
    rf"(?:(?:(?P<owner>{_ROLE.pattern})['’]s?|(?P<self>its|their|his|her)) {_PRIOR}|"
    rf"{_PRIOR} (?:from|issued by|signed by) (?:the )?(?P<origin>{_ROLE.pattern}))"
    r"(?: only)?[.!]?$", re.I)
# A check can precede issuance ("after reviewing") or be the main verb.
# Distinguish a fresh calculation from checking an already reported total.
_CHECK = (r"(?:re-?)?(?:(?:check|review|record|confirm|assess|audit|summ|totall?|count|"
          r"inspect|comput|calculat|measur|tim|scor|examin|evaluat)(?:ed|ing)|"
          r"(?:verif|tall)(?:ied|ying)|add(?:ed|ing) up)")
_ISSUES = re.compile(r"\s+(?:(?:has|have|had|also|just|now|then|originally|initially|later|earlier|previously|"
                     r"separately|independently) )*"
                     rf"(?:issued|signed|published|approved|released|{_CHECK}|"
                     r"(?:did|made|carried out|conducted|performed|used) (?:an? independent|its own|their own))\b", re.I)
_INDEPENDENT = re.compile(
    rf"\b(?:(?:independently|separately) {_CHECK}|{_CHECK} independently|"
    r"(?:independent|separate) (?:re-?)?(?:check|review|measurement|timing|verification|calculation|"
    r"reading|audit|tally|count|assessment|total)|"
    r"independent (?:signed |official |final )*correction|"
    r"re-?(?:timed|measured|calculated)|(?:its|their|his|her) own (?:timing|measurements?|"
    r"check|review|verification|stopwatch|timer|reading|footage|video|scorecards?|calculation|tally|"
    r"count|recalculation|backup (?:clock|timer|video)))\b", re.I)
# A calculation using the original score slips can check the published
# total. Using the original score itself cannot. Match the whole object.
_INPUT = r"(?:score (?:slips?|cards?|sheets?)|time (?:stamps?|splits?|logs?))"
_DEPENDENT = re.compile(
    r"\b(?:(?:not|never|without|no|wasn['’]t|didn['’]t) (?:an? |any |its own |checked |"
    r"verified |measured |timed |made |actually )*(?:independent\w*|re-?check\w*|verify\w*|"
    r"verif\w*|review\w*|measur\w*|timed|timing|calculat\w*|recalculat\w*|total\w*|tall\w*)|"
    r"(?:based on|drawn from|taken from|relie[sd] (?:entirely |exclusively )?on|using|used|derived from|from) "
    r"(?:the |that |this )?(?:same |other |first |original |earlier |previous |[\w-]+['’]s |"
    rf"[\w-]+ [\w-]+['’]s )(?:signed |official |final |published )*(?!{_INPUT}\b)(?:correction|reading|record|"
    r"figure|number|report|time|score|mark|decision|sheet|result|entry|data|total)|"
    r"(?:passed|forwarded|relayed|republished|reposted|repeated) (?:on )?(?:the |a |an )?"
    r"(?:same |earlier |original |first )?(?:signed )?(?:correction|record|report|reading))\b", re.I)
_CHECKS_REPORT = re.compile(
    rf"\b{_CHECK} (?:only |just )?(?:the |that |this )?(?:same |other |previous |first |"
    r"original |earlier |[\w-]+(?: [\w-]+)?['’]s )(?:signed |official |final )*"
    r"(?:correction|ruling|decision|reported (?:total|figure|time|score))\b", re.I)


def _owner(text, role):
    return _OWNER.match(text[role.end():]) or _ORIGIN.search(text[:role.start()])


def issuer(text):
    """The author of a document takes precedence over whoever delivered it."""
    roles = list(_ROLE.finditer(text))
    owners = {r[0].lower() for r in roles if _owner(text, r)}
    if not owners:
        owners = {r[0].lower() for r in roles if _ISSUES.match(text[r.end():])}
    return next(iter(owners)) if len(owners) == 1 else ""


def _related_roles(left, right):
    return (" " + left).endswith(" " + right) or (" " + right).endswith(" " + left)


def derived(text):
    return bool(_DEPENDENT.search(text))


def supersedes(text):
    return bool(re.search(r"\b(?:supersed\w*|replac(?:es|ed|ing)|in (?:place|lieu) of|overrides?)\b", text, re.I))


def single_replacement(text):
    link = _SINGLE.search(text)
    if not link:
        return text, None
    statement = text[:link.start()]
    target = link["owner"] or link["origin"] or issuer(statement)
    return statement, target.lower()


def withdrawal_clause(text):
    """A separate assurance that another decision stands does not negate a withdrawal."""
    return re.split(r"[,;.]? (?:but|while|and) (?=(?:the )?[^.,;!?]{0,62}"
                    r"(?:still stands|remains (?:valid|in (?:force|effect))))", text, maxsplit=1, flags=re.I)[0]


def clarifies(text):
    return bool(evidence_context._QUANTITY.fullmatch(text.rstrip(".!"))
                or re.fullmatch(r"(?:it was |only )?(?:the )?(?:(?:first|second) (?:correction|one)|"
                                + _ROLE.pattern + r"(?:['’]s? " + _DOCUMENT + r")?)[.!]?", text, re.I))


def _target(text):
    roles = list(_ROLE.finditer(text))
    owners = {r[0].lower() for r in roles if _owner(text, r)}
    if owners:
        return owners
    return {r[0].lower() for r in roles}


def reading(value):
    """Compare equivalent decimals without changing the literal citation."""
    match = evidence_context._QUANTITY.fullmatch(value)
    return (evidence_context.number_key(match[1]), match[2].casefold()) if match else value


class Records:
    """Keep live evidence, even when the records cannot support one answer.

    Details are keyed by the turn on which the evidence was given. Ending
    a record changes the live set. A disagreement alone never ends it.
    """

    def __init__(self, first):
        self.history = []
        # A matching report can be a distinct document even when it
        # gives the result no additional independent support.
        self.other_documents = []
        # Descriptions of opening channels never enter the official history.
        self.methods = []
        self.method_withdrawals = []
        # A possible pronoun referent exists only in this conversation replay.
        self.method_focus = None
        self.competing_reports = False
        self.reference = None
        self.source_choice = None
        self.details = {}
        self.sources = {}
        self.unconfirmed = set()
        self.pending = None
        self.resolution = None
        self.add(first, issuer(first["support"]))

    @property
    def disputed(self):
        return len({reading(d["value"]) for d in self.details.values()}) > 1

    @property
    def current(self):
        if self.disputed or self.pending:
            return None
        return next(iter(self.details.values()), None)

    @property
    def live(self):
        return [dict(source=self.sources[k], support_turn=k, support=d["support"], value=d["value"])
                for k, d in self.details.items()]

    def _refresh(self):
        status = "contested" if self.disputed else "current"
        for row in self.history:
            if row["support_turn"] in self.details:
                row["status"] = status

    def add(self, detail, source, *, independent=True):
        key = detail["support_turn"]
        self.sources[key] = source
        self.details[key] = detail
        self.history.append(dict(value=detail["value"], support=detail["support"],
                                 support_turn=key, status="current"))
        if not independent:
            self.unconfirmed.add(key)
            self.history[-1]["independence"] = "unconfirmed"
        self._refresh()
        if self.disputed:
            self.resolution = None

    def independent(self, text, source):
        """Different wording or a second office alone cannot create independence."""
        others = (self.sources[k] for k in self.details)
        return bool(source and all(o and not _related_roles(source, o) for o in others)
                    and _INDEPENDENT.search(text) and not _CHECKS_REPORT.search(text))

    def end(self, keys, status, turn, statement):
        for row in self.history:
            key = row["support_turn"]
            if key in keys and key in self.details:
                row.update(status=status, ended_turn=turn, ended_by=statement)
                del self.details[key]
        self._refresh()
        if not self.details:
            self.resolution = None

    def withdraw(self, keys, turn, statement):
        was_disputed = self.disputed
        self.end(keys, "withdrawn", turn, statement)
        if not self.details:
            return "withdrawn"
        if self.disputed:
            return "still_disputed"
        # A second issuer can challenge a result without having described
        # its own check. Losing the original does not validate that challenge.
        unchecked = self.unconfirmed.intersection(self.details)
        if unchecked:
            self.end(unchecked, "unconfirmed", turn, statement)
            if not self.details:
                return "needs_check"
        if was_disputed:
            self.resolution = dict(withdrawal_turn=turn, withdrawn=sorted(keys), surviving=list(self.details))
            return "conflict_resolved"
        return "partial"

    def revise(self, target, source, candidate):
        """A source changing its own decision cannot revoke a rival's decision."""
        keys = {k for k in self.details if self.sources[k] == target}
        if not target or source != target or len(keys) != 1:
            return "replacement_scope"
        key, = keys
        was_disputed = self.disputed
        self.end(keys, "superseded", candidate["support_turn"], candidate["support"])
        self.add(candidate, source)
        self.history[-1]["replaces_turn"] = key
        if self.disputed:
            return "conflict"
        if was_disputed:
            self.resolution = dict(replacement_turn=candidate["support_turn"], superseded=[key],
                                   surviving=list(self.details))
            return "reconciled"
        return "replaced"

    def end_all(self, status, turn, statement):
        self.end(set(self.details), status, turn, statement)

    def targets(self, text, values=()):
        """Require a named source and a supplied measurement to agree."""
        keys = self._by_source(text)
        if not values:
            return keys
        if len(set(map(reading, values))) != 1:
            return set()
        matches = {k for k, d in self.details.items() if reading(d["value"]) == reading(values[0])}
        if keys is not None:
            return keys if keys <= matches else set()
        if len(matches) > 1:
            return None
        return matches

    def _by_source(self, text):
        """Return the keys to end, an empty set for a mismatch or None to ask.

        Include inactive issuers in name resolution. Repeating an earlier
        withdrawal cannot silently remove the last independent source.
        """
        live = set(self.details)
        if re.search(r"\b(?:both|all) (?:of (?:the |their ))?(?:signed |official |independent )*"
                     r"(?:corrections|records|rulings|decisions)\b", text, re.I):
            return live
        names = _target(text)
        if re.search(r"\b(?:original|earlier|prior|older|previous|superseded) (?:signed |official )*"
                     r"(?:correction|record|decision|one|ruling)\b", text, re.I):
            # When an issuer has a chain of revisions, an explicit reference
            # to its old document must not be routed to its live one.
            if any(h.get("replaces_turn") and self.sources[h["support_turn"]] in names for h in self.history):
                return set()
        if re.search(r"\b(?:original|first|second|older|previous|superseded) (?:signed |official )*"
                     r"(?:correction|record|decision|one|ruling)\b", text, re.I) and len(self.history) > 1:
            index = 1 if re.search(r"\bsecond\b", text, re.I) else 0
            return {self.history[index]["support_turn"]} & live
        linked = {k for k, source in self.sources.items() if source in names}
        if not linked:
            linked = {k for k, source in self.sources.items() if source
                      and any(_related_roles(name, source) for name in names)}
        if linked:
            matches = live & linked
            return matches if len(matches) <= 1 else None
        if names and any(self.sources.values()):
            # An explicit owner cannot be replaced with a different issuer.
            # A decision about "that correction" can come from a third party.
            if any(_owner(text, r) for r in _ROLE.finditer(text)) or not re.search(
                    r"\b(?:that|this) (?:signed |official )*(?:correction|ruling|record)\b", text, re.I):
                return set()
        return live if len(live) <= 1 else None
