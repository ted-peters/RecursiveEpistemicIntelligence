"""Build and evaluate a provenance graph from one question and its prose evidence."""
import re
from dataclasses import asdict

from adaptive_rei_benchmark import predict
from adaptive_rei_engine import Evidence, evaluate
from reporter_origin import bind_origins
from source_parent import CONSULTED_INTRO

PROMPT = """Extract the sources that assert or directly establish an answer to the question.
Include each distinct source once. Use the later corrections to set usable on the source they describe.
Do not create nodes for explanatory sentences or repeated mentions of the same source.
Return sources in dependency order, original before copies. Each source has an exact
line number, direction (yes/no/unknown), and kind (original/copy). For a copy,
parent is the 1-based source index it derives from, including indirect chains.
For an original use parent 0. Set usable=false on an original based on a guess,
plan, wrong item/date, faulty instrument, or other invalid basis. A later statement
that explains the report was wrong is not evidence that the opposite event happened.
For a copy set usable=true if it faithfully repeats its parent; the evaluator will
check the parent's reliability separately. If the last reporter witnessed the event,
make a separate original; if the reporter copied, enter only the copy. If a statement
has an unidentified basis or no direction, do not treat it as independent confirmation.
Do not add a second original just because someone reported the same conclusion.
An explicitly verified original can remain usable. Include independent contrary observations."""


NAMED_COPY = re.compile(
    r"the (?:bulletin|report|notice|memo|summary|digest) (?:copied|quoted|transcribed) "
    r"the ([a-z]+(?: [a-z]+){0,3})\.?", re.I)


def named_copy_parent(sources, lines, index, line):
    match = NAMED_COPY.fullmatch(lines[line - 1].strip())
    if not match:
        return None
    name = match[1].lower()
    mentions = [n for n, text in enumerate(lines[:line - 1], 1)
                if (intro := CONSULTED_INTRO.match(text.strip())) and intro[1].lower() == name]
    if len(mentions) != 1:
        return None
    parents = [n for n, node in enumerate(sources, 1) if node["line"] == mentions[0]]
    return parents[0] if len(parents) == 1 and parents[0] < index else None


def resolve(sources, lines, *, recover_links=False):
    recoveries = []
    claims = {}
    target = []
    for i, src in enumerate(sources, 1):
        line, parent = src["line"], src["parent"]
        if type(line) is not int or not 1 <= line <= len(lines):
            raise ValueError("Invalid citation")
        if type(parent) is not int or type(src["usable"]) is not bool:
            raise ValueError("Invalid source fields")
        direction = src["direction"]
        if direction not in ("yes", "no", "unknown"):
            raise ValueError("Invalid direction")
        if src["kind"] == "original" and parent == 0:
            requires = ()
        elif src["kind"] == "copy" and 0 < parent < i:
            requires = ((parent, direction),) if direction != "unknown" else ()
        elif recover_links and src["kind"] == "copy" and parent >= 0:
            fixed = named_copy_parent(sources, lines, i, line)
            if fixed is None and src["usable"]:
                raise ValueError("Invalid source dependency")
            # An unusable node contributes a gap even when a later copy depends on it.
            requires = ((fixed, direction),) if fixed and direction != "unknown" else ()
            recoveries.append(dict(node=i, invalid_parent=parent, parent=fixed,
                                   action="linked" if fixed else "ignored_unusable"))
        else:
            raise ValueError("Invalid source dependency")
        eligible = src["usable"] and direction != "unknown"
        claims[i] = (Evidence(direction if eligible else "gap", 2, requires),)
        if direction != "unknown":
            target.append(Evidence(direction, 2, ((i, direction),)))
    final = len(sources) + 1
    claims[final] = tuple(target)
    decision = asdict(evaluate(claims)[final])
    if recoveries:
        decision["link_recoveries"] = recoveries
    return decision


# Leave modified predicates (e.g. "still missing") to the ordinary reader.
PRESENCE_QUESTION = re.compile(
    r"(Was|Were) (the (?![^?]*\b(?:not|still|also|never|already|possibly|only|always|\w+ly)\b)"
    r"[a-z]+(?: [a-z]+){0,4}) (?:missing|absent)"
    r"( at (?:dawn|noon|midnight|sunset|opening|closing))", re.I)
OPPOSITE = {"yes": "no", "no": "yes", "unknown": "unknown"}


INSPECTION_QUESTION = re.compile(r"(?:was|were) the [a-z ]+ (?:present|missing|absent) at [a-z ]+", re.I)
INSPECTION_PROMPT = """
For each source, first read what it claims about the requested item at the requested time.
Assign direction relative to the exact question: a finding that an item is gone opposes
a question asking if it was present and supports a question asking if it was absent.
A finding that it is there has the reverse directions. Checking by itself has no direction.
Keep direction separate from usability. Discount a mistaken or stale inspection, even
if reported last. An observation about another item cannot establish this item's state."""


CORRECTION_SCOPE = """
Before setting usable, connect each stated mistake to the person, record or observation
that made it. A report about another object discredits that report and any copies of it.
For each independent observation, check separately whether it concerns the requested
object and time and whether the passage gives a reason to doubt that observation.
A negative answer can be fully supported. Agreement or disagreement with a later report
does not by itself tell you whether an observation is usable."""


def review_observation(url, model, question, lines, sources):
    candidates = [(i, node) for i, node in enumerate(sources)
                  if node["kind"] == "original" and node["direction"] != "unknown"]
    if len(candidates) != 1:
        return None
    i, node = candidates[0]
    if node["usable"] or not re.search(r"\b(?:inspected|saw|opened|examined|tested|held|observed|checked)\b",
                                      lines[node["line"] - 1], re.I):
        return None
    schema = {"type": "object", "properties": {"finding": {"type": "string",
              "enum": ["yes", "no", "inconclusive"]}}, "required": ["finding"]}
    prompt = ("Assess only the identified observation. Does the observer personally establish yes or no "
              "to the question about that object at that time? Read the rest to see whether that observer "
              "was mistaken. Return inconclusive for a wrong object, unreliable basis, unstated result, "
              "or unresolved competing evidence.")
    context = question + "?\n" + "\n".join(lines) + "\nIdentified observation: " + lines[node["line"] - 1]
    result, tokens = predict(url, model, prompt, context, output_format=schema)
    return dict(node=i+1, finding=result.get("finding"), restored=result.get("finding") == node["direction"],
                tokens=tokens)


def decide(url, model, text, *, normalize_presence=False, inspect_direction=False, recover_links=True,
           scope_corrections=False, review_discarded=False):
    question, sep, passage = text.partition("?")
    if not sep or not passage.strip():
        raise ValueError("Supply a question and passage")
    lines = re.split(r"(?<=[.!?])\s+(?=[A-Z])|\n+", passage.strip())
    fields = {"line": {"type": "integer", "minimum": 1, "maximum": len(lines)},
              "kind": {"type": "string", "enum": ["original", "copy"]},
              "parent": {"type": "integer", "minimum": 0}, "usable": {"type": "boolean"},
              "direction": {"type": "string", "enum": ["yes", "no", "unknown"]}}
    node = dict(type="object", properties=fields, required=list(fields), additionalProperties=False)
    schema = dict(type="object", properties={
                  "sources": {"type": "array", "maxItems": len(lines), "items": node}}, required=["sources"],
                  additionalProperties=False)
    numbered = "\n".join(f"{i}. {s}" for i, s in enumerate(lines, 1))
    match = PRESENCE_QUESTION.fullmatch(question.strip()) if normalize_presence else None
    reader_question = " ".join((match[1], match[2], "present")) + match[3] if match else question
    prompt = PROMPT
    if inspect_direction and INSPECTION_QUESTION.fullmatch(reader_question.strip()):
        prompt += INSPECTION_PROMPT
    if scope_corrections:
        prompt += CORRECTION_SCOPE
    graph, tokens = predict(url, model, prompt, reader_question + "?\n" + numbered,
                            max_tokens=768, output_format=schema)
    try:
        if not isinstance(graph.get("sources"), list):
            raise ValueError("Missing source list")
        sources = graph["sources"]
        if match:
            sources = [dict(node, direction=OPPOSITE[node["direction"]]) for node in sources]
        verdict = resolve(sources, lines, recover_links=recover_links)
        linked, changes = bind_origins(sources, lines)
        if changes:
            verdict = dict(**resolve(linked, lines, recover_links=recover_links), linked_sources=linked, origin_changes=changes)
        if match:
            verdict.update(reader_question=reader_question + "?", question_sources=linked)
        if review_discarded and verdict["answer"] == "uncertain":
            review = review_observation(url, model, question, lines, linked)
            if review:
                tokens += review["tokens"]
                if review["restored"]:
                    reviewed = [dict(node) for node in linked]
                    reviewed[review["node"] - 1]["usable"] = True
                    verdict.update(resolve(reviewed, lines, recover_links=recover_links), reviewed_sources=reviewed)
                verdict["observation_review"] = review
    except (KeyError, TypeError, ValueError) as error:
        verdict = dict(answer=None, error=str(error))
    return dict(**verdict, graph=graph, lines=lines, tokens=tokens)
