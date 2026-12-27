"""Prove absolute limits on a subgroup without assuming its size.

A total for one roster bounds any subset of that roster. It cannot name
the roster, settle a comparison about the other group, or supply a lower
bound on the subset. Keep those checks separate from the arithmetic.
"""
from __future__ import annotations

from dataclasses import asdict
import re

from . import group_knowledge as g, group_mapping as mapping, linked_knowledge as linked
from . import membership, roster_counts as counts, standing_rosters, unequal_groups as unequal
from .compound_roles import _plural, _singular
from .local_ai_router import source_clauses
from .quantities import parse_count


_WORD = counts._WORD
_NAME = counts._NAME
_KIND = rf"(?:{membership.KIND}|desk)"
_SIZE = r"(?:exactly )?(\d{1,6})"
# An arbitrary leading phrase could switch the population or the venue.
_EVENT = (r"(?:morning |afternoon |evening |daily |first |last |safety |staff |team |dress )?"
          r"(?:briefing|meeting|session|rehearsal|inspection|check|shift|roll call|"
          r"registration|opening|closing|training|race|deadline|break|ceremony|departure)")
_DAY = r"(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)"
_CLOCK = (r"(?:[1-9]|1[0-2]|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
          r"(?::[0-5]\d)?(?: [ap]\.m\.)?")
_TIME = (rf"(?:{linked._PERIOD}|(?:at|by|before|after|during) (?:the )?{_EVENT}|"
         rf"(?:at|by) {_CLOCK}(?: (?:on {_DAY}|(?:this|in the) (?:morning|afternoon|evening)))?|"
         rf"on {_DAY} (?:morning|afternoon|evening)|at (?:intermission|the (?:first|last) bell)|"
         rf"at the (?:start|end) of the {_EVENT}|"
         rf"when the {_EVENT} (?:began|started|ended|closed)|when the {_WORD} started up|"
         rf"at (?:midday|night|feeding time|press time)|(?:at|by) lunchtime)")
_CLAIM = re.compile(
    rf"(?:(?P<time>{_TIME}), )?exactly (?P<n>\d{{1,6}}) of the (?P<size>\d{{1,6}}) "
    rf"(?:(?P<head>{_WORD}) (?:in|on|from|at(?= the (?:larger|smaller|bigger) desk )) the "
    rf"(?P<order>larger|smaller|bigger) (?P<kind>{_KIND})"
    rf"|(?P<role>{_NAME} {_WORD})) "
    r"(?P<verb>knew|(?:still )?(?:did not|didn['’]t) know) (?P<topic>.+)")
# Scope restrictions can also occur inside what looks like a venue name.
_RESTRICTED = re.compile(
    r"\b(?:sample\w*|survey\w*|poll\w*|study|experiment|questionnaire|census|respond\w*|"
    r"interview\w*|select\w*|subset|shortlist\w*|eligible|invited|"
    r"contacted|audited|available|present|temporary|partial|qualified|remaining|estimated|"
    r"reported\w*|withdraw\w*|withdrawn|denied|guessed|forecast|predicted|proposed|"
    r"imagined|hypothetical|former\w*|previous\w*|originally|mistake\w*|unconfirmed|"
    r"incorrect|either|nearly|roughly|approximately|perhaps|wrong|false|whether|possibly|"
    r"changed roles|excluding|previously|apparently|probably|could|would|should|might|may|"
    r"alleged|provisional|tentative|fictional|example|simulation|prediction|"
    r"exception|retired|potential|prospective|mistaken|about|under(?= \d)|over|around)\b")
_TARGET = re.compile(rf"(?P<label>{_WORD}(?: {_WORD}){{0,5}}) among the (?P<role>{_NAME} {_WORD})")


def decide(total: g.Bounds, test: g.Test):
    """A subset of unknown size can contain from zero up to all the knowers."""
    if test.value is None or test.kind not in {"at least", "more than", "exactly", "at most", "fewer than"}:
        return None
    # The parent size is an outer ceiling for evaluating absolute tests only.
    # It is never the declared size of the subgroup.
    value = g.Bounds(total.size, 0, total.maximum).decide(test)
    return None if value == "UNKNOWN" else value


def _separation(text, head):
    if m := re.fullmatch(rf"these were the complete ({_WORD}), and (each .+)", text):
        claim = membership.read(m[2])
        return claim if claim and _plural(claim.kind) == m[1] else None
    if claim := membership.read(text):
        return claim
    who = rf"(?:no {_singular(head)}|no one|nobody)"
    if re.fullmatch(rf"{who} (?:held|worked in) both (?:jobs|positions|roles)", text):
        return membership.Separation("group")
    if re.fullmatch(rf"{who} (?:worked|served) (?:on|at) both desks", text):
        return membership.Separation("desk")


def _normalize(text, kind, head, label):
    """Convert explicit roster constructions to the existing clause grammar."""
    role = rf"({_NAME} {head})"
    place = rf"(?:at (?:the|a|an) {_NAME}, )?"
    # "The team of X had N members" counts X, not the following subgroup.
    text = re.sub(rf"^{place}the {kind} of {role} had {_SIZE} members(?=,|$)",
                  r"there were exactly \2 \1", text)
    # Two named assignments, even when the second omits the group noun.
    owner = rf"(?:a|an|the) {_NAME}"
    if m := re.fullmatch(
        rf"{owner} (?:employed|hired|had|assigned|put|placed) {_SIZE} {role} (in|on|to) one {kind} "
        rf"and {_SIZE} {role} \3 (?:another|the other|a second)(?: {kind})?", text
    ):
        return f"there were {m[1]} {m[2]} and {m[4]} {m[5]}"
    text = re.sub(rf"^at {_NAME}, (?=one {kind} )", "", text)
    if m := re.fullmatch(
        rf"{owner} (?:staffed one {kind} with|had two {_plural(kind)}, one with) "
        rf"{_SIZE} {role} and (?:another|one|the other)(?: {kind})? with {_SIZE} {role}", text
    ):
        return f"there were {m[1]} {m[2]} and {m[3]} {m[4]}"
    if m := re.fullmatch(rf"{owner} accredited {_SIZE} {role} and {_SIZE} {role} for the {_NAME}", text):
        return f"there were {m[1]} {m[2]} and {m[3]} {m[4]}"
    # The pronoun must refer to the only role in the complete sentence.
    if m := re.fullmatch(rf"{place}exactly (\d{{1,6}}) {role} worked on the {_NAME}, and "
                         rf"exactly (\d{{1,6}}) of them were {label}", text):
        return f"there were {m[1]} {m[2]}, including exactly {m[3]} {label}"
    text = re.sub(rf"^({owner}) also used (?=exactly )", r"\1 employed ", text)
    return text


def _full_list(text, head):
    """An explicit full roster can establish the two totals."""
    owner = rf"(?:(?:the|a|an) {_NAME}['’]s|the)"
    noun = r"(?:rosters?|lists?|staff)"
    m = re.fullmatch(
        rf"{owner} (?:complete|entire|full) (?:{_WORD} )?{noun} "
        rf"(?:listed|showed|comprised|contained|consisted of|had) "
        rf"({_SIZE} {_NAME} {head} and {_SIZE} {_NAME} {head})", text)
    if m:
        return "there were " + m[1]


def _part(text, roles, label, kind):
    """Check ancillary counts without upgrading a partial count to an exact size."""
    if m := re.fullmatch(rf"each (?:{kind}|group) (?:had|included) exactly (\d{{1,6}}) {label}", text):
        return {role: int(m[1]) for role in roles}
    if m := re.fullmatch(rf"there were {_SIZE} {label} among the ({_NAME} {_WORD}) "
                         rf"and {_SIZE} among the ({_NAME} {_WORD})", text):
        if m[2] != m[4]:
            return {m[2]: int(m[1]), m[4]: int(m[3])}
    for role, size in roles.items():
        name = role.rpartition(" ")[0]
        n = rf"({g._NUM})"
        for pattern in (
            rf"{n} of the {role} were {label}", rf"the {role} included {n} {label}",
            rf"at least {n} {role} were {label}", rf"of the {role}, all but {n} were {label}",
            rf"there were {n} {label} on the {name} {kind}",
        ):
            if m := re.fullmatch(pattern, text):
                value = parse_count(m[1])
                return {role: size - value if "all but " in text else value}
        if re.fullmatch(rf"more than half of the {role} were {label}", text):
            return {role: size // 2 + 1}
        if re.fullmatch(rf"the {name} {kind} employed a dozen {label}", text):
            return {role: 12}
        if label.endswith(" members"):
            organization = label.removesuffix(" members")
            if m := re.fullmatch(rf"the {_NAME} named {n} of the {role} as members of the {organization}", text):
                return {role: parse_count(m[1])}
    return None


def _subgroup_list(text, head, label):
    """A second list can describe a smaller association, not a second set of totals."""
    member_of = label.removeprefix("members of ").removesuffix(" members")
    prefixes = [rf"the {_NAME}['’]s (?:only )?{label} were", rf"of the {_NAME}['’]s (?P<total>\d{{1,6}}) {label},"]
    if member_of != label:
        prefixes.append(rf"(?:the (?:entire )?)?{member_of} (?:had|consisted of)")
    role = rf"({_NAME} {head})"
    item = rf"exactly (\d{{1,6}}) (?:were )?{role}"
    match = re.fullmatch(rf"(?:{'|'.join(prefixes)}) {item} and {item}(?: on its roster)?", text)
    if not match:
        return None
    _, a, left, b, right = match.groups()
    if left == right or (match["total"] and int(match["total"]) != int(a) + int(b)):
        return None
    return {left: int(a), right: int(b)}


def _rosters(lines, head, kind, label):
    totals, parts, places = {}, {}, {}
    other = []
    for line in lines:
        if re.search(r"\b(?:no|not|never|neither|nor|or|except|other than|non|the same)\b", line):
            return None
        if sub := _subgroup_list(line, head, label):
            if parts.keys() & sub.keys():
                return None
            parts.update(sub)
            continue
        if (re.search(r"\b(?:at least|more than|at most|less than|fewer than|only)\b", line)
                or line.startswith("each ") or (line.startswith("there were ") and " among the " in line)):
            other.append(line)
            continue
        text = _full_list(line, head) or _normalize(line, kind, head, label)
        text = text.removesuffix(" in all")
        if pair := unequal._totals(text, kind):
            items = [counts._Count(role, size, None) for role, size in pair[1].items()]
        else:
            items = counts._sentence(text, head, kind, label)
        if not items:
            other.append(text)
            continue
        for item in items:
            if not item.role or not linked._clean_label(item.role) or not item.role.endswith(" " + head):
                return None
            if item.place:
                if item.place in places:
                    return None
                places[item.place] = item.role
            for table, value in ((totals, item.size), (parts, item.part)):
                if value is not None:
                    if item.role in table or not 0 < value <= 999999:
                        return None
                    table[item.role] = value
    if len(totals) != 2 or len(set(totals.values())) != 2 or label in (*totals, head):
        return None
    a, b = totals
    if a.endswith(" " + b) or b.endswith(" " + a):
        return None
    for name, role in places.items():
        if name + " " + head in totals and role != name + " " + head:
            return None
    for text in other:
        # A repeated register entry is corroboration only for an existing,
        # identical count. It never introduces a new role or a new total.
        repeated = (re.fullmatch(rf"the {_NAME} listed those same (\d{{1,6}}) {label} under ({_NAME} {head})", text)
                    or re.fullmatch(rf"the {_NAME} also listed (\d{{1,6}}) {label} on the ({_WORD}) {kind}", text))
        if repeated:
            ref = repeated[2]
            role = ref if ref.endswith(" " + head) else ref + " " + head
            if parts.get(role) != int(repeated[1]):
                return None
            continue
        extra = _part(text, totals, label, kind)
        if not extra or parts.keys() & extra.keys():
            return None
        parts.update(extra)
    if any(role not in totals or not 0 <= n <= totals[role] for role, n in parts.items()):
        return None
    return totals


def _population(lines, claim, head, label, role, size):
    """Check an explicitly named population or resolve two separate rosters."""
    if standing_rosters.conflicting_context(lines):
        return None
    if claim["role"] and len(lines) <= 1:
        # A direct denominator is sufficient. A separate total, if given,
        # must refer to the same role and agree exactly.
        if label in (role, head) or _RESTRICTED.search(role):
            return None
        if lines and (_RESTRICTED.search(lines[0]) or linked._UNSAFE.search(lines[0]) or not re.fullmatch(
            rf"(?:there were|(?:a|an|the) {_NAME} (?:had|hired|employed|consisted of)) "
            rf"(?:exactly )?{size} {role}(?: in total| in all)?", lines[0]
        )):
            return None
        return {role: size}

    # A trailing membership assertion can qualify a complete roster list.
    expanded = []
    for line in lines:
        body, marker, tail = line.partition(", with ")
        if marker and _full_list(body, head):
            if tail == f"no {_singular(head)} listed twice" and " lists " in body:
                tail = f"no {_singular(head)} appeared on both lists"
            tail = re.sub(r"^no one (on|in) both ", r"no one was \1 both ", tail)
            expanded.extend((body, tail))
        else:
            expanded.append(line)
    lines = expanded
    claims = [(i, c) for i, line in enumerate(lines) if (c := _separation(line, head))]
    if len(claims) != 1:
        return None
    i, separation = claims[0]
    statement = lines.pop(i)
    # A separate owner or location in a membership statement can introduce
    # a different pair. Do not remove the qualifier and equate the two.
    if (re.match(r"(?:at|on|in|by|before|after|during|for) ", statement)
            or re.search(r"['’]s | (?:at|for|during|in) (?:the|a|an) ", statement)):
        return None
    kind = claim["kind"]
    if (not separation.applies(head) or kind not in (None, separation.kind, "group")
            or _RESTRICTED.search(statement)
            or any(_RESTRICTED.search(line) or linked._UNSAFE.search(line) for line in lines)):
        return None
    if lines and re.fullmatch(
        rf"(?:a|an|the) {_NAME} had two {_plural(separation.kind)} of {head}", lines[0]
    ):
        lines.pop(0)
    names = None
    if lines and (heading := re.fullmatch(
        rf"(?:a|an|the) {_NAME} (?:kept|had) separate {_plural(separation.kind)} of "
        rf"({_NAME} {head}) and ({_NAME} {head})", lines[0]
    )):
        names = set(heading.groups())
        lines.pop(0)
    totals = _rosters(lines, head, separation.kind, label)
    if not totals or (names and names != set(totals)) or totals.get(role) != size:
        return None
    if separation.names and set(separation.names) != {s.rpartition(" ")[0] for s in totals}:
        return None
    select = min if claim["order"] == "smaller" else max
    if claim["order"] and select(totals.values()) != size:
        return None
    return totals


def solve(facts, question):
    """Require an exact full-group observation and a verified subset reference."""
    if len(facts) > 1800 or len(question) > 420 or "exactly " not in facts.lower():
        return None
    query, opposite = linked._question(question)
    if not query or opposite or query["verb"].lower() != "know":
        return None
    group = (query["group"] or "").lower()
    named = standing_rosters.NAMED_TARGET.fullmatch(group)
    target = named or _TARGET.fullmatch(group)
    if not target or not all(linked._clean_label(s) for s in (target["label"], target["role"])):
        return None
    label, role = target["label"], target["role"]
    # "Friends of trainees among the drivers" may count people outside
    # the roster. A fronted scope binds the entire question to the role.
    if re.search(r"\b(?:of|for|to|in|on|among)\b", label) and not linked._FRONT_QUESTION.fullmatch(question):
        return None
    head = (named["people"] if named else role).split()[-1]
    if not head.endswith("s") or linked._MIXED_TOPIC.search(query["topic"].lower()):
        return None
    test = g._test(query["quant"])
    clauses = source_clauses(facts)
    if not 1 <= len(clauses) <= 7 or any(not s.endswith(".") or "<quote>" in s for s in clauses):
        return None
    lines = [s[:-1].lower() for s in clauses]
    matches = [(i, m) for i, line in enumerate(lines) if (m := _CLAIM.fullmatch(line))]
    if len(matches) != 1:
        return None
    index, claim = matches[0]
    # A time may precede the question or follow "know". Compare that time
    # literally and never strip a period embedded in the event itself.
    when = g._head_time(query)
    asked = query["topic"].lower()
    if timed := re.fullmatch(rf"({_TIME}) (that .+)", asked):
        if when:
            return None
        when, asked = timed.groups()
    if (when and when != claim["time"]) or claim["topic"] != asked:
        return None
    topic = g._topic(asked)
    if claim["role"] != role and claim["head"] != head:
        return None
    prefix = lines[index][:claim.start("topic")]
    if linked._UNSAFE.search(prefix) or _RESTRICTED.search(prefix) or mapping._UNSAFE.search(prefix):
        return None
    size, n = int(claim["size"]), int(claim["n"])
    if not 0 <= n <= size or not size:
        return None
    known = g.Bounds(size, n, n)
    if g._negative(claim["verb"]):
        known = known.complement()
    if not (decision := decide(known, test)):
        return None
    evidence = clauses[:index] + clauses[index + 1:]
    lines.pop(index)
    totals = None if named else _population(lines, claim, head, label, role, size)
    standing = False
    if not totals and not any(_RESTRICTED.search(line) or linked._UNSAFE.search(line) for line in lines):
        totals = standing_rosters.resolve(lines, claim, head, label, role, size)
        standing = bool(totals)
    if not totals:
        return None
    population = asdict(linked.Population(size, role))
    return decision, dict(source=clauses[index], evidence=evidence, topic=topic,
                          relative_group=claim["order"], time=claim["time"], population=population,
                          observed_population=population,
                          totals=totals, selected=label, same_population=True, observed_bounds=asdict(known),
                          target=dict(size=None, minimum=0, maximum=known.maximum), test=asdict(test),
                          **({"standing_roster": True} if standing else {}))
