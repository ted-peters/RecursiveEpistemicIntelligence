"""Learn from labelled development failures. No fresh test or live chat input."""
from __future__ import annotations

from dataclasses import dataclass
import re

from . import adapt, adapt_holdout, intent, intent_holdout, neural, neural_holdout, successor, successor_holdout

KINDS = ("missing", "misread", "blocked")
MAX_SOURCES = 32
MAX_LESSONS = 6
EPOCHS = 4


@dataclass(frozen=True)
class Candidate:
    model: neural.Network
    training: dict
    diagnoses: tuple


def development():
    return neural_holdout.ROWS + successor_holdout.ROWS + intent_holdout.ROWS + adapt_holdout.ROWS


def diagnose(model, prompt, expected):
    """Only an externally labelled, missed calculation can supply feedback."""
    if not expected:
        return None
    successor.target(prompt, expected)  # Validate reference and both positions.
    original = adapt.check(model, prompt)
    if original.expression == expected:
        return None
    raw = model.predict(prompt)
    if not raw.expression:
        kind = "missing"
    elif raw.expression != expected:
        kind = "misread"
    else:
        kind = "blocked"
    return dict(kind=kind, prompt=prompt, expected=expected, raw=raw.expression,
                raw_reason=raw.reason, baseline=original.expression)


# Replace whole phrases, keeping the two number positions fixed. These
# transformations are hand-authored and restricted to the labelled material.
_VARIATIONS = (
    ("a warehouse", "a store"), ("items", "units"), ("shipped", "sold"),
    ("how many remain", "how many are left"), ("spend", "take"),
    ("what balance remains", "how much is left"), ("i packed", "we packed"),
    ("books", "items"), ("boxes", "groups"), ("how many boxes did i fill", "how many boxes did i use"),
    ("go into", "fit into"), ("exactly", "in all"), ("if the divisor", "when the divisor"),
    ("is the quotient", "is the result"), ("units", "items"), ("make", "produce"),
    ("get Y more", "receive Y more"), ("the new total", "the total now"),
    ("orders", "items"), ("my orders", "my purchases"), ("dollars", "cents"),
    ("stores", "shops"), ("sold", "shipped"), ("sell in total", "sell altogether"),
    ("what number", "what value"), ("do you get", "do we get"), ("increasing", "raising"),
    ("are in each box", "does each box hold"), ("hold Y items equally", "share Y items equally"),
    ("how much", "what amount"),
    ("what is left", "what remains"), ("a decrease", "a reduction"),
    ("if you subtract", "when you subtract"), ("split evenly", "divided equally"),
    ("shared equally", "split evenly"), ("add up to", "total"), ("altogether", "in all"),
)


def _variants(text, kind, label):
    # Teach a missing reading in more than one context. For a misreading
    # explicitly contrast the confusing operation with the intended one.
    if kind == "misread":
        if label == "reverse_divide":
            yield "if X boxes contain Y items in total how many items are in each box", label
            yield "if X boxes contain Y items each how many items are there altogether", "multiply"
        elif label == "add":
            yield "what number do i get by increasing X by Y", label
            yield "what number do i get by dividing X by Y", "divide"
    if kind == "blocked":
        # Keep the positive reading while teaching the limit on when to use it.
        yield "do not calculate " + text, "other"
    yield text + " please", label
    for old, new in _VARIATIONS:
        if re.search(r"\b" + old + r"\b", text):
            variant = re.sub(r"\b" + old + r"\b", new, text)
            if old == "boxes":
                variant = variant.replace("each box", "each group")
            elif old == "sold":
                variant = variant.replace("did they sell", "did they ship")
            elif old == "i packed":
                variant = variant.replace("did i", "did we")
            yield variant, label
    yield "please tell me " + text, label
    yield "tell me " + text, label


def generate(source, seen):
    """Produce distinct labelled examples. No magnitude-only duplicates."""
    label = successor.target(source["prompt"], source["expected"])
    shape, _ = neural.parse(source["prompt"])
    text = " ".join(shape).replace("#1", "X").replace("#2", "Y")
    examples = []
    limit = {"missing": 5, "misread": MAX_LESSONS, "blocked": 3}[source["kind"]]
    for phrase, target in _variants(text, source["kind"], label):
        # Exact groups and nonnegative inventory in the practice lessons.
        a, b = ("4", "24") if (label if target == "other" else target).startswith("reverse_") else ("24", "4")
        prompt = phrase.replace("X", a).replace("Y", b)
        parsed = neural.parse(prompt)
        if not parsed or parsed[1] != (a, b) or parsed[0] in seen:
            continue
        seen.add(parsed[0])
        examples.append(dict(prompt=prompt, label=target))
        if len(examples) == limit:
            break
    if not examples:
        raise ValueError("No distinct lesson for this source")
    return examples


def examples(diagnoses):
    return tuple((e["prompt"], e["label"]) for d in diagnoses for e in d["examples"])


def lessons(previous, parent):
    seen = {neural.parse(q)[0] for q, _ in intent.samples(previous)}
    seen.update(neural.parse(q)[0] for _, q, _ in development())
    rows = []
    for _, prompt, expected in adapt_holdout.ROWS:
        source = diagnose(parent, prompt, expected)
        if source:
            rows.append(dict(**source, examples=generate(source, seen)))
            if len(rows) == MAX_SOURCES:
                break
    return tuple(rows)


def train(previous, parent):
    diagnoses = lessons(previous, parent)
    samples = intent.samples(previous) + examples(diagnoses)
    model, training = neural.fit(samples, initial=parent, epochs=EPOCHS)
    return Candidate(model, training, diagnoses)


# Independently read the request. These are full clauses, not keywords or
# learned probabilities. Arithmetic alone cannot answer a comparison, an
# inventory question with mixed units or an unspecified rounding rule.
_LEFT = r"(?:what remains|what is left|how many remain|how many are left|how much is left|what balance remains)"
_ASK = r"what (?:number|value|result|answer) (?:do|would|will) (?:you|i|we) get by "
_TOTAL = r"(?:in total|altogether|in all|together)"
_STORIES = {
    "subtract": (
        _LEFT + r" of X after (?:a )?(?:decrease|reduction|deduction|withdrawal) of Y",
        r"(?:if )?(?:a |the )?(?:warehouse|store|shop) (?:had|held|has) X (?:items|units|books|boxes) "
        r"and (?:shipped|sold|lost) Y(?: of them)? " + _LEFT,
        _ASK + r"(?:decreasing|reducing) X by Y",
    ),
    "reverse_subtract": (
        r"what (?:number|value|amount) is X (?:less than|below|fewer than) Y",
        r"(?:if|when) (?:i|we|you) (?:spend|take|withdraw|remove|deduct) X "
        r"(?:from|out of) (?:a |the |my )?(?:balance|total|sum) of Y " + _LEFT,
        _ASK + r"(?:subtracting|removing|deducting) X from Y",
    ),
    "add": (
        r"(?:how much|what amount|what) do X and Y (?:add up to|total)",
        _ASK + r"(?:increasing|raising) X by Y",
        r"how (?:much|many) do (i|we|you) have (?:if|when) \1 start with X and (?:get|gain|receive|add) Y(?: more)?",
        r"(?:if )?(?:i|we|you) have X and (?:get|receive|gain) Y more "
        r"(?:what is the (?:new )?total|how many do (?:i|we|you) have)",
        r"(?:if )?(?:my |the |our )?(?:orders|purchases|items|books) cost X and Y "
        r"(?:dollars|cents) what do they cost " + _TOTAL,
    ),
    "multiply": (
        *(rf"(?:if )?(?:there are )?X {plural} with Y (seats|units|items|books) in each {unit} "
          r"how many \1 (?:is that|are there)(?: in total| in all| altogether)?"
          for plural, unit in (("boxes", "box"), ("rows", "row"), ("groups", "group"))),
        r"how many (items|units|books|seats) (?:would|do|will|can) X (?:boxes|groups|rows|sets) "
        r"with Y \1 each (?:hold|contain|have) " + _TOTAL,
        r"(?:if )?each of X (?:stores|shops|warehouses) (?:sold Y (?:units|items|books) how many did they sell|"
        r"shipped Y (?:units|items|books) how many did they ship) " + _TOTAL,
        r"(?:if )?X (?:boxes|groups|rows|sets) (?:hold|contain|have) Y (items|units|books) each "
        r"how many \1 are there " + _TOTAL,
    ),
    "divide": (
        _ASK + r"dividing X by Y",
        r"(?:if )?X (people|items|books|units) are (?:split|shared|divided) (?:evenly|equally) "
        r"(?:across|among|into|between) Y (?:groups|teams|boxes|sets) how many \1 are in each",
        r"(?:if )?(i|we|you) (?:packed|put) X (books|units|items) into (boxes|groups|sets) "
        r"of Y \2 each how many \3 did \1 (?:fill|use)",
        r"what is the (?:quotient|result) (?:if|when) (?:the )?dividend is X and (?:the )?divisor is Y",
    ),
    "reverse_divide": (
        r"how (?:often|many times) can (?:i|we|you) take a (?:group|set) of X (?:out of|from) Y",
        *(rf"(?:with|at) X (units|items|books) per {unit} how many {plural} (?:will|can) Y \1 fill"
          for plural, unit in (("cases", "case"), ("boxes", "box"), ("groups", "group"), ("sets", "set"))),
        r"how (?:often|many times) (?:does|can|will) X (?:go|fit|divide) (?:in|into) Y (?:exactly|in all)",
        r"(?:how much|what amount) does each of X people (?:get|receive) from Y "
        r"(?:shared|split|divided) (?:equally|evenly)",
        r"what is the (?:quotient|result) (?:if|when) (?:the )?divisor is X and (?:the )?dividend is Y",
        *(rf"(?:if )?X {plural} (?:hold|contain|share) Y (items|units|books) "
          rf"(?:equally|evenly|in total) how many \1 (?:are in each {unit}|does each {unit} hold)"
          for plural, unit in (("boxes", "box"), ("groups", "group"), ("sets", "set"))),
        r"at X (units|items|books) per (day|hour|minute) how many \2s (?:will|does|would) it take "
        r"to (?:make|produce|pack) Y \1",
    ),
}
_PATTERNS = {label: tuple(map(re.compile, patterns)) for label, patterns in _STORIES.items()}
_FRAME = re.compile(r"^what is the (?:result|answer|value) (?:if|when) (?:i|you|we) ")


def check(model, prompt):
    initial = adapt.check(model, prompt)
    if initial.reason not in ("unclear", "order"):
        return initial
    terms, (a, b) = neural.parse(prompt)
    if "or" in terms or "whether" in terms:
        return initial
    text = " ".join(terms).replace("#1", "X").replace("#2", "Y")
    text = adapt._END.sub("", adapt._POLITE.sub("", text)).removeprefix("tell me ")
    labels = {label for label, patterns in _PATTERNS.items() if any(p.fullmatch(text) for p in patterns)}
    clause = _FRAME.sub("", text)
    if clause != text:
        labels.update(k for k, p in intent._READERS.items() if p.fullmatch(clause))
        labels.update(adapt._labels(clause))
    if len(labels) != 1:
        return initial
    return adapt.confirm(model, prompt, labels.pop(), a, b)
