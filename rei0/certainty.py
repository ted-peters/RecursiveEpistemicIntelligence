"""Determine what follows from explicitly stated facts and binary rules."""

from collections import defaultdict, deque
from dataclasses import dataclass
import re

from .timer_clock import DEVICE

_CERTAINTY = re.compile(
    r"(?:(?:can (?:we|you) be|are (?:we|you)|is it) (?:certain|sure) (?:that )?|"
    r"can (?:we|you) (?:conclude|deduce|infer)(?: from (?:the|these|those|the given|the supplied) "
    r"(?:facts|rules|premises|statements))? that |"
    r"does it (?:necessarily )?follow(?: from (?:the|these) (?:facts|rules|premises))? that |"
    r"do (?:the|these|those) (?:facts|rules|premises) (?:imply|guarantee|establish) that )(.+)",
    re.I,
)
_SENTENCE_BREAK = re.compile(r'(?<=[."”])\s+|\n+')
_SHORT = re.compile(r"(?:reply|answer) only (YES) or (NO)\.?", re.I)
_EXPLAIN = re.compile(r"(?:please )?explain (?:why|in one sentence)\.?", re.I)


def certainty_request(messages):
    """Separate user premises, the certainty claim, and an optional binary answer format."""
    latest = messages[-1]["content"]
    if "?" not in latest or not _CERTAINTY.search(latest):
        return None
    head, _, directive = latest.partition("?")
    directive = directive.strip()
    short = _SHORT.fullmatch(directive)
    if directive and not short and not _EXPLAIN.fullmatch(directive):
        return None
    # Keep quotes paired when validating each fact. A partial or conditional
    # account must never be converted to a positive finding by dropping a clause.
    parts = _SENTENCE_BREAK.split(head.strip())
    ask = _CERTAINTY.fullmatch(parts.pop())
    if not ask:
        return None
    roles = [m["role"] for m in messages]
    if roles == ["user", "assistant", "user"]:
        parts = _SENTENCE_BREAK.split(messages[0]["content"].strip()) + parts
    elif roles != ["user"]:
        return None
    return parts, ask[1], (short[1], short[2]) if short else None


# Properties are independent Boolean conditions unless the account relates them.
_ATOM = re.compile(r"(?i:the) (?P<subject>[a-z]+(?: [a-z]+){0,2}) is (?P<negative>not )?(?P<property>[a-z]+)")
_FUNCTION_WORDS = frozenset("and or if then only neither either both unless who that is not nor".split())
_IF = re.compile(r"(?i:if) (.+?)(?:, (?:then )?| then )(.+)")
_EITHER = re.compile(r"(?i:either) (.+?) or (.+?), (or both|but not both)")


@dataclass(frozen=True)
class Literal:
    subject: str
    property: str
    positive: bool

    def opposite(self):
        return Literal(self.subject, self.property, not self.positive)

    def text(self):
        return f"the {self.subject} is {'' if self.positive else 'not '}{self.property}"


def _literal(text):
    match = _ATOM.fullmatch(text)
    if not match or _FUNCTION_WORDS.intersection(match["subject"].split() + [match["property"]]):
        return None
    prop = match["property"]
    positive = not match["negative"]
    if prop == "off" and re.fullmatch(DEVICE, match["subject"]):
        prop, positive = "on", not positive
    return Literal(match["subject"], prop, positive)


def _clauses(statement):
    """Return one or two disjunctions. A single fact is a repeated literal."""
    body = statement.removesuffix(".")
    if rule := _IF.fullmatch(body):
        left, right = _literal(rule[1]), _literal(rule[2])
        if left and right:
            return [(left.opposite(), right)]
    elif choice := _EITHER.fullmatch(body):
        left, right = _literal(choice[1]), _literal(choice[2])
        if left and right:
            clauses = [(left, right)]
            if choice[3] == "but not both":
                clauses.append((left.opposite(), right.opposite()))
            return clauses
    elif fact := _literal(body):
        return [(fact, fact)]
    return None


def _implications(graph, start):
    """Breadth-first predecessors give a shortest proof for each consequence."""
    reached = {start: None}
    queue = deque([start])
    while queue:
        node = queue.popleft()
        for other, index in graph.get(node, {}).items():
            if other not in reached:
                reached[other] = (node, index)
                queue.append(other)
    return reached


def _proof(reached, end):
    indices = set()
    while reached[end] is not None:
        end, index = reached[end]
        indices.add(index)
    return indices


def _example(graph, atoms, assumption):
    """Extend a consistent literal to one assignment satisfying the binary clauses."""
    chosen = set(_implications(graph, assumption))
    for atom in atoms:
        if atom in chosen or atom.opposite() in chosen:
            continue
        implied = _implications(graph, atom)
        if any(node.opposite() in implied or node.opposite() in chosen for node in implied):
            implied = _implications(graph, atom.opposite())
        chosen.update(implied)
    return {atom.text(): atom in chosen for atom in atoms}


def rule_certainty(messages):
    request = certainty_request(messages[-1:])
    if request is None:
        return None
    latest, question, labels = request
    target = _literal(question)
    if not target:
        return None
    statements = []
    for turn in messages[:-1]:
        if turn["role"] != "user":
            continue
        if "?" in turn["content"]:
            previous = certainty_request([turn])
            if previous is None or not _literal(previous[1]):
                return None
            statements.extend(previous[0])
        else:
            statements.extend(_SENTENCE_BREAK.split(turn["content"].strip()))
    statements.extend(latest)
    if not statements:
        return None

    return _assess_rules(statements, question, target, labels)


def _assess_rules(statements, question, target, labels=None):
    graph = defaultdict(dict)
    for index, statement in enumerate(statements):
        clauses = _clauses(statement)
        if clauses is None:
            return None
        # (A or B) is equivalent to both (not A -> B) and (not B -> A).
        for left, right in clauses:
            graph[left.opposite()].setdefault(right, index)
            graph[right.opposite()].setdefault(left, index)

    # A binary-clause theory is inconsistent exactly when some literal and its
    # opposite imply each other. Check all variables, including unrelated ones.
    atoms = sorted({node if node.positive else node.opposite() for node in (*graph, target)},
                   key=lambda atom: (atom.subject, atom.property))
    examples = {}
    for atom in atoms:
        from_atom = _implications(graph, atom)
        if atom.opposite() in from_atom:
            from_opposite = _implications(graph, atom.opposite())
            if atom in from_opposite:
                status = "conflicting"
                basis = _proof(from_atom, atom.opposite()) | _proof(from_opposite, atom)
                reason = f"the premises conflict over whether {atom.text()}"
                break
    else:
        # Once consistency is established, the target is forced exactly when
        # assuming its opposite leads back to the target.
        from_opposite = _implications(graph, target.opposite())
        from_target = _implications(graph, target)
        if target in from_opposite:
            status, basis = "supported", _proof(from_opposite, target)
            reason = f"the supplied premises establish that {target.text()}"
        elif target.opposite() in from_target:
            status, basis = "contradicted", _proof(from_target, target.opposite())
            reason = f"the supplied premises establish that {target.opposite().text()}"
        else:
            status, basis = "undetermined", set()
            examples = {"claim_true": _example(graph, atoms, target),
                        "claim_false": _example(graph, atoms, target.opposite())}
            reason = f"both “{target.text()}” and “{target.opposite().text()}” fit the stated rules"

    if len(basis) > 1 and status in {"supported", "contradicted"} and not labels:
        quotes = [f'“{statements[i].removesuffix(".")}”' for i in sorted(basis)]
        premises = ", ".join(quotes[:-1]) + " and " + quotes[-1]
        conclusion = target if status == "supported" else target.opposite()
        reason = f"given {premises}, {conclusion.text()}"
    yes = status == "supported"
    answer = labels[0 if yes else 1] if labels else f"{'Yes' if yes else 'No'}, {reason}."
    return answer, {"scope": "stated_rules", "claim": question, "claim_status": status,
                    "premises": statements, "decisive_premises": [i + 1 for i in sorted(basis)],
                    **({"examples": examples} if examples else {})}


def _neighbors(premises, target):
    for premise in premises:
        for a, b in _clauses(premise):
            for contact, other in ((a, b), (b, a)):
                if contact in (target, target.opposite()) and other not in (target, target.opposite()):
                    yield contact, other


def open_rule_example(finding):
    """Describe two checked possibilities around a condition in the user's rule."""
    target = _literal(finding["claim"])
    examples = finding["examples"]
    for _, other in _neighbors(finding["premises"], target):
        atom = other if other.positive else other.opposite()
        with_target, without = [atom if world[atom.text()] else atom.opposite()
                                for world in (examples["claim_true"], examples["claim_false"])]
        if with_target == without:
            return (f'The rules allow “{with_target.text()}” alongside either “{target.text()}” '
                    f'or “{target.opposite().text()}”.')
        return (f'One allowed case has “{target.text()}” and “{with_target.text()}”. '
                f'Another has “{target.opposite().text()}” and “{without.text()}”.')
    return f'Both “{target.text()}” and “{target.opposite().text()}” fit the supplied premises.'


def rule_variation(finding):
    """Check one hypothetical edit to a parsed account. Never alter the original premises."""
    claim = finding["claim"]
    target = _literal(claim)
    premises = finding["premises"]
    status = finding["claim_status"]

    if status == "undetermined":
        # Prefer evidence about another condition that would force an outcome.
        # A witness from the original check ensures that addition is consistent.
        addition = target
        for contact, other in _neighbors(premises, target):
            witness = finding["examples"]["claim_true" if contact == target else "claim_false"]
            atom = other if other.positive else other.opposite()
            if witness[atom.text()] != other.positive:
                addition = other.opposite()
                break
        fact = addition.text().capitalize() + "."
        _, changed = _assess_rules([*premises, fact], claim, target)
        return {"added": [fact], "withheld": [], "claim_status": changed["claim_status"]}

    # Each withdrawal comes from a proof that still holds. Independent proofs
    # and conflicts may take more than one withdrawal. Keep original indices.
    remaining = list(enumerate(premises, 1))
    changed = finding
    withheld = []
    while changed["claim_status"] == status:
        proof = [remaining[i - 1][1] for i in changed["decisive_premises"]]
        chosen = next((p for p in proof if _literal(p.removesuffix("."))), proof[0])
        withheld.extend(i for i, p in remaining if p == chosen)
        remaining = [(i, p) for i, p in remaining if p != chosen]
        _, changed = _assess_rules([p for _, p in remaining], claim, target, ("Yes", "No"))
    return {"added": [], "withheld": sorted(withheld), "claim_status": changed["claim_status"]}
