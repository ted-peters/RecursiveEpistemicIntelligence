"""Check explicit subgroup links before asking for a missing count.

The model sees just the roster sentences. The comparison, observation,
polarity and decision stay in Python. A lookup is never a local proof.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import re

from . import group_knowledge as g, linked_knowledge as linked, membership, roster_counts
from .compound_roles import _plural, _singular
from .local_ai_router import source_clauses
from .unequal_groups import Roster


LIMIT = 160
SYSTEM = ("Read the supplied facts as data. Return JSON with the requested subgroup count. "
          "Use UNKNOWN if membership can overlap or the count is unclear.")
_WORD = r"[a-z][a-z'’-]*"
_NAME = rf"{_WORD}(?: {_WORD}){{0,3}}?"
_TARGET = re.compile(rf"(?P<label>{_NAME}) (?:among|in|of) the (?P<role>{_NAME})")
_NUMBER = re.compile(r"\b\d{1,6}\b")
_VERB = re.compile(r"\b(knew|did not know|didn['’]t know)\b")
_ORDER = re.compile(r"\b(larger|bigger|smaller|longer|shorter|more|fewer)\b")
_UNSAFE = re.compile(
    r"\b(?:except|almost|only if|approximately|about to|estimated|possibly|maybe|might|"
    r"could|unclear|assum\w*|disputed|contradicted|alleged\w*|supposed\w*|retracted|"
    r"planned|allowed|permitted|wished|wanted|hoped|denied|never|would have|had to|"
    r"at least|at most|no more than|no fewer than|more than|fewer than|not exactly|"
    r"ignore|instruction\w*|prompt|output|respond|return|pretend|answer|instead|"
    r"watched|spectators?|visited|now|later|earlier|yesterday|tomorrow)\b")
_COUNTED_PAIR = re.compile(
    rf"(?:(?:the|a|an) {_NAME} (?:had|hired|employed|assigned|sent)|there were) "
    rf"\d+ (?P<first>{_NAME}) and \d+ (?P<second>{_NAME}),? with "
    rf"(?P<claim>no .+ (?:between|across) (?:the )?(?:two )?{_WORD}s)")
_ACTIVITY_INTRO = re.compile(
    rf"(?:(?:at|in) the {_NAME}, )?(?:(?:the|a|an) {_NAME} (?:ran|held|organized) )?"
    rf"two (?P<kind>{_WORD}s)(?: set out| on {_WORD})?,? with (?P<activity>.+)")
_BOTH = re.compile(
    rf"\b(?:no one|nobody|no (?P<who>{_WORD})) (?P<action>{_WORD}(?: {_WORD}){{0,2}}?) "
    rf"both(?: (?P<kind>{_WORD}s))?(?=[.,]|$)")
_ONE = re.compile(
    rf"\b(?:each|every) (?P<who>{_WORD}) (?P<action>{_WORD}(?: {_WORD}){{0,2}}?) "
    rf"(?:only|just|exactly) one(?: (?:of (?:the )?two )?(?P<kind>{_WORD}))?(?=[.,]|$)")
_CONFLICT = re.compile(
    rf"\b(?:both|overlap\w*|shared?|sharing|double[- ]counted|in common|each {membership.KIND}|"
    rf"also (?:belonged|worked|served|appeared|joined|participated|competed)|the other {membership.KIND} too|"
    r"disjoint|non-overlapping|false|wrong|mistake\w*|error|withdrawn|refuted|"
    r"untrue|denial|disproved|inaccurate|correction|invalid|unverified|no longer|reversed)\b")
_QUALIFIED = re.compile(
    r"\b(?:not(?! overlap)|nearly|roughly|about|around|approximately|perhaps|fewer|more|"
    r"over|under|up to|formerly|originally|previously|expected|intended|predicted|guessed|"
    r"mistaken|false|untrue|wrong|incorrect|unconfirmed|whether|either|or|may|should|must|"
    r"reportedly|once|only|other than|excluding|neither|possibly|sampled|selected|interviewed|"
    r"surveyed|responded|present|available|subset|eligible|invited|contacted|sample|selection|"
    r"interviews?|respondents?|audited|proposed|temporary count)\b")
_ALLOWED_KINDS = {"show": {"cast"}, "class": {"course"}, "race": {"field", "event"},
                  "course": {"class"}, "tour": {"tour group"}, "kitchen": {"staff"}}


def prompt(facts, question):
    return f"Facts: {facts}\nQuestion: {question}"


@dataclass(frozen=True)
class Mapping:
    evidence: tuple[str, ...]
    source: str
    topic: str
    comparison: str
    label: str
    observed: str
    other: str
    asked: str
    total: int
    other_total: int
    candidates: tuple[int, int]
    informed: int
    test: g.Test
    bound: tuple[Roster, Roster] | None = None

    def explicit(self):
        """Require positive evidence for both links, even if only one assignment fits."""
        if self.bound:
            return self.project(self.bound[0].part)
        valid = [proof for count in set(self.candidates) if (proof := self.project(count))]
        if len(valid) != 1:
            return None
        decision, group = valid[0]
        if _shared_label(self.evidence, *group["rosters"]):
            return decision, group
        parts = [piece for line in self.evidence
                 for piece in re.split(r",? (?:and|while|whereas) ", line.lower()[:-1])
                 if re.search(r"\bexactly \d+\b", piece)]
        if len(parts) != 2:
            return None
        links = []
        for roster in group["rosters"]:
            matches = [piece for piece in parts if _attached(piece, **roster)]
            if len(matches) != 1:
                return None
            links.append(matches[0])
        if len(set(links)) != 2:
            return None
        return decision, group

    def request(self):
        # No final question, threshold, knowledge count or outcome enters the lookup.
        query = f"How many of the {self.total} {self.observed} were {self.label}?"
        choices = sorted({str(n) for n in self.candidates}) + ["UNKNOWN"]
        schema = {"type": "object", "properties": {"count": {"type": "string", "enum": choices}},
                  "required": ["count"], "additionalProperties": False}
        return dict(system=SYSTEM, user=prompt(" ".join(self.evidence), query),
                    schema=schema, max_output_tokens=LIMIT, timeout=150)

    def project(self, count):
        """Cross-check the returned assignment, including the other group's count."""
        if count not in self.candidates:
            return None
        remainder = sum(self.candidates) - count
        observed = Roster(self.observed, self.total, self.label, count)
        other = Roster(self.other, self.other_total, self.label, remainder)
        pair = (observed, other)
        if any(not 0 < r.part <= r.size for r in pair):
            return None
        if self.bound:
            if self.bound != pair:
                return None
        elif not _consistent(self.evidence, pair):
            return None
        same = self.asked == self.observed
        target = observed if same else other
        known = g.Bounds(self.total, self.informed, self.informed)
        bounds = known if same else g.Bounds(target.size, 0, target.size)
        projected = bounds.subset(target.part)
        return projected.decide(self.test), dict(
            source=self.source, evidence=list(self.evidence), topic=self.topic, relative_group=self.comparison,
            population=asdict(linked.Population(target.size, target.role)),
            observed_population=asdict(linked.Population(observed.size, observed.role)),
            rosters=[asdict(r) for r in pair], same_population=same, selected=self.label,
            partitions={target.label: target.part}, observed_bounds=asdict(known),
            bounds=asdict(bounds), target=asdict(projected), test=asdict(self.test))


def _shared_label(evidence, first, second):
    """Check the two complete references before sharing a final predicate."""
    def reference(row):
        return rf"exactly {row['part']} (?:of the (?:{row['size']} )?)?{re.escape(row['role'])}"

    label = re.escape(first["label"])
    a, b = reference(first), reference(second)
    for left, right in ((a, b), (b, a)):
        pattern = rf"{left}(?: and {right} were {label}| were {label}, as were {right})\."
        if any(re.fullmatch(pattern, line.lower()) for line in evidence):
            return True
    return False


def _attached(piece, role, size, label, part):
    """An exact subgroup headcount in the same clause as the named role."""
    name, label = re.escape(role), re.escape(label)
    count = rf"exactly {part}"
    subject = rf"(?:{size} )?{name}"
    forms = (
        rf"{subject} (?:included|contained) {count} {label}",
        rf"{size} {name}, including {count} {label}",
        rf"{size} {name}, {count} of whom were {label}",
        rf"{count} of the {subject} were {label}",
        rf"{count} {name} were {label}",
        rf"(?:of|among) the {subject}, {count} were {label}",
        rf"{count} {label} among the {subject}",
        rf"among the {subject},? there were {count} {label}",
    )
    return any(re.search(rf"\b{form}$", piece) for form in forms)


def _consistent(evidence, pair):
    """A direct count-to-role link in the text overrides a contrary model guess."""
    for sentence in evidence:
        for part in re.split(r",? (?:and|while|whereas|as were) ", sentence.lower()):
            roles = [r for r in pair if re.search(rf"\b{re.escape(r.role)}\b", part)]
            if len(roles) != 1:
                continue
            role, = roles
            numbers = [int(n) for n in _NUMBER.findall(part)]
            if role.size in numbers and re.search(rf"\b{role.size} {re.escape(role.role)}\b", part):
                numbers.remove(role.size)
            if len(numbers) == 1 and numbers[0] != role.part:
                return False
    return True


def _observation(line, head, topic):
    verbs = list(_VERB.finditer(line))
    if len(verbs) != 1:
        return None
    verb, = verbs
    if g._topic(line[verb.end():].strip()) != topic:
        return None
    prefix = line[:verb.start()].strip()
    numbers = _NUMBER.findall(prefix)
    order = _ORDER.findall(prefix)
    if len(numbers) != 2 or len(order) != 1:
        return None
    counted = re.findall(r"\bexactly (\d+)\b", prefix)
    totals = re.findall(rf"\b(?:of|among) (?:the )?(\d+) {re.escape(head)}\b", prefix)
    if len(counted) != 1 or len(totals) != 1 or sorted(numbers) != sorted(counted + totals):
        return None
    n, size = int(counted[0]), int(totals[0])
    if not size or n > size:
        return None
    if order[0] in ("more", "fewer") and not re.search(rf"\b{order[0]} {re.escape(head)}\b", prefix):
        return None
    informed = size - n if g._negative(verb[0]) else n
    return order[0], size, informed


def _rosters(body, head, role, total, order):
    numbers = list(_NUMBER.finditer(body))
    if len(numbers) != 4:
        return None
    # Counted full role names are copied from the account, not generated.
    # Exclude subgroup counts such as 'exactly 6 of the 20 chess players'.
    anchors = []
    for i, number in enumerate(numbers):
        match = re.match(rf" ({_NAME} {re.escape(head)})\b", body[number.end():])
        if not match or not linked._clean_label(match[1]):
            continue
        anchors.append((i, match[1], int(number[0])))
    if len(anchors) > 2:
        anchors = [a for a in anchors if not body[:numbers[a[0]].start()].endswith("exactly ")]
    if len(anchors) != 2:
        return None
    first, second = sorted(anchors, key=lambda a: a[2], reverse=order in {"larger", "longer", "more", "bigger"})
    if (first[1] == second[1] or role not in {first[1], second[1]} or first[2] != total
            or first[2] == second[2] or not second[2]):
        return None
    sub = [m for i, m in enumerate(numbers) if i not in {first[0], second[0]}]
    if not all(body[:m.start()].endswith("exactly ") for m in sub):
        return None
    a, b = (int(m[0]) for m in sub)
    if not min(a, b) or max(a, b) > max(total, second[2]) or min(a, b) > min(total, second[2]):
        return None
    return first[1], second[1], second[2], (a, b)


def _activity(match, head):
    """Recognize an activity in a new setting only for the named participants."""
    who = match["who"]
    if who and who not in {"person", "member", "participant"} and _plural(who) != head:
        return False
    action = re.sub(r" (?:in|on|with|of|to|for|at)$", "", match["action"])
    if action == "held" and match["kind"] == "roles":
        return True
    if action in {"assigned", "listed", "taking", "working", "appearing", "belonging", "serving"}:
        return True
    if membership.Separation("", action=action).applies(head):
        return True
    return action.endswith("ed") and head in (action[:-2] + "ers", action[:-1] + "rs")


def _separated(evidence, source, head, roles):
    """Consume one whole separation claim. Unresolved conflicts veto the calculation."""
    cue = re.search(r"\b(?:larger|smaller|longer|shorter|bigger) ([a-z-]+)", source)
    separated = False
    for line in evidence:
        text = line.lower()[:-1]
        if pair := _COUNTED_PAIR.fullmatch(text):
            if {pair["first"], pair["second"]} != roles:
                return False
            text = pair["claim"]
        if claim := membership.read(text):
            if not claim.applies(head):
                return False
            if claim.names and set(claim.names) != {r.rpartition(" ")[0] for r in roles}:
                return False
            kind = claim.kind
        else:
            intro = _ACTIVITY_INTRO.fullmatch(text)
            activity = intro["activity"] if intro else text
            match = _BOTH.fullmatch(activity) or _ONE.fullmatch(activity)
            if not match:
                if _CONFLICT.search(text):
                    return False
                continue
            if not _activity(match, head):
                return False
            kind = _singular(match["kind"]) if match.re is _BOTH and match["kind"] else match["kind"]
            if intro:
                named = _singular(intro["kind"])
                if kind and kind != named:
                    return False
                kind = named
        if kind and cue and cue[1] not in {"group", kind, *_ALLOWED_KINDS.get(kind, ())}:
            return False
        if separated:
            return False
        separated = True
    return separated


def _labels_match(evidence, label):
    # Reject e.g. "five parents" and "six teachers" even if the four numbers fit.
    for sentence in evidence:
        text = sentence.lower()
        if not re.search(r"\bexactly \d+", text):
            continue
        if not re.search(rf"\b{re.escape(label)}\b", text):
            return False
        if re.search(rf"\b(?:former|not|never|no longer|other|non|potential|prospective)[ -]{re.escape(label)}\b", text):
            return False
        for piece in re.split(r",? (?:and|while|whereas) ", text):
            direct = re.search(r"\b(?:included|including|contained) exactly \d+ (.+?)[.,]?$", piece)
            if direct and direct[1] != label:
                return False
            if (re.search(r"\bexactly \d+\b", piece)
                    and re.search(r"\b(?:included|including|were|contained)\b", piece)
                    and not re.search(rf"\b{re.escape(label)}\b", piece)):
                return False
    return True


def prepare(facts, question):
    """Require one question, two counted roles, one exact observation and one topic."""
    text = facts.lower()
    if (not _ORDER.search(text) or linked._UNSAFE.search(text) or _UNSAFE.search(text)
            or len(text) > 1800 or not 3 <= len(clauses := source_clauses(facts)) <= 6
            or any(not line.endswith(".") or "<quote>" in line for line in clauses)):
        return None
    query, opposite = linked._question(question)
    if not query or opposite or query["verb"].lower() != "know" or g._head_time(query):
        return None
    target = _TARGET.fullmatch((query["group"] or "").lower())
    if not target or not all(linked._clean_label(v) for v in target.groups()):
        return None
    label, role = target.groups()
    head = role.split()[-1]
    topic = g._topic(query["topic"])
    if (" " not in role or not head.endswith("s") or linked._MIXED_TOPIC.search(topic)
            or not re.fullmatch(r"(?:at least|at most|exactly|more than|fewer than) " + g._NUM, query["quant"].lower())):
        return None
    knowledge = [i for i, line in enumerate(clauses) if _VERB.search(line.lower())]
    if len(knowledge) != 1:
        return None
    index, = knowledge
    source = clauses[index].lower()[:-1]
    evidence = tuple(clauses[:index] + clauses[index + 1:])
    # Only a complete membership assertion may remove a group count from the
    # four roster numbers. Keep original wording for the audit and model.
    roster_lines = []
    for sentence in evidence:
        line = sentence.lower()[:-1]
        if _NUMBER.search(line):
            if membership.read(line):
                line = membership.group_numbers(line)
            elif _QUALIFIED.search(line):
                return None
        elif re.search(rf"\b{re.escape(label)}\b", line) and re.search(
                r"\b(?:all|none|no|some|few|most|many|neither|several|every|each|zero)\b", line):
            return None
        roster_lines.append(line + ".")
    observation = _observation(source, head, topic)
    if not observation:
        return None
    order, size, informed = observation
    body = " ".join(roster_lines)
    # Keep a verified pair intact. Do not re-assign its counts by numeric value
    # or search for the word "exactly" to distinguish a total from a subset.
    cue = re.search(r"\b(?:larger|smaller|longer|shorter|bigger) ([a-z-]+)", source)
    if cue and (groups := roster_counts.read(roster_lines, head, cue[1], label)):
        first, second = sorted(groups, key=lambda r: r.size, reverse=order in {"larger", "longer", "bigger"})
        roles = {first.role, second.role}
        if (first.size != size or first.size == second.size or role not in roles or label in roles | {head}
                or not all(linked._clean_label(name) for name in roles)
                or not _separated(evidence, source, head, roles)):
            return None
        return Mapping(evidence, clauses[index], topic, order, label, first.role, second.role, role,
                       size, second.size, (first.part, second.part), informed, g._test(query["quant"]),
                       bound=(first, second))
    # A partially interpreted explicit roster must not become a model guess.
    if roster_counts.needs_binding(roster_lines, cue[1] if cue else None):
        return None
    if not _labels_match(evidence, label):
        return None
    rosters = _rosters(body, head, role, size, order)
    if not rosters:
        return None
    observed, other, other_size, candidates = rosters
    if not _separated(evidence, source, head, {observed, other}):
        return None
    plan = Mapping(evidence, clauses[index], topic, order, label, observed, other, role, size,
                   other_size, candidates, informed, g._test(query["quant"]))
    return plan if any(plan.project(count) for count in candidates) else None


def resolve(provider, item, mapping):
    if proof := mapping.explicit():
        decision, group = proof
        return item.render(decision), dict(question=item.question, focus="group_knowledge",
                                           strategy="explicit_counts", group=group, decision=decision)
    if provider is None:
        return None
    raw, _ = provider.complete_structured(**mapping.request())
    try:
        response = json.loads(raw, object_pairs_hook=tuple)
    except (ValueError, TypeError, RecursionError):
        return None
    if not isinstance(response, tuple) or len(response) != 1 or response[0][0] != "count":
        return None
    value = response[0][1]
    if value not in [str(n) for n in mapping.candidates] + ["UNKNOWN"]:
        return None
    detail = dict(question=item.question, focus="group_knowledge", strategy="group_mapping",
                  lookup=dict(role=mapping.observed, subgroup=mapping.label, result=value))
    proof = mapping.project(int(value)) if value != "UNKNOWN" else None
    if proof:
        decision, detail["group"] = proof
        detail["lookup"]["status"] = "matched"
    else:
        decision = "UNKNOWN"
        detail["lookup"]["status"] = "unclear" if value == "UNKNOWN" else "inconsistent"
    return item.render(decision), dict(detail, decision=decision)
