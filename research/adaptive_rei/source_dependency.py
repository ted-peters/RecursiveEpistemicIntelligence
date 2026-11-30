"""Build and evaluate a provenance graph from one question and its prose evidence."""
import re
from dataclasses import asdict

from adaptive_rei_benchmark import predict
from adaptive_rei_engine import Evidence, evaluate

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


def resolve(sources, lines):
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
        else:
            raise ValueError("Invalid source dependency")
        eligible = src["usable"] and direction != "unknown"
        claims[i] = (Evidence(direction if eligible else "gap", 2, requires),)
        if direction != "unknown":
            target.append(Evidence(direction, 2, ((i, direction),)))
    final = len(sources) + 1
    claims[final] = tuple(target)
    return asdict(evaluate(claims)[final])


RELATIONS = {"supports_claim": "yes", "contradicts_claim": "no", "does_not_settle": "unknown"}
DIRECTION_PROMPT = """Use relation instead of direction. It refers to the event in the question,
not to whether a document exists or is authentic. Cite the line giving the content of the
observation, rather than the line merely introducing a document. Read both together if needed.
Ask: assuming this source were accurate, would the answer be yes, no, or still unknown?
Supports_claim means yes, contradicts_claim means no, does_not_settle means unknown.
A record that was retrieved and what that same record shows are one source, not a parent
and copy. Missing footage, permission and planned activity do not establish the outcome.
Check usability separately, using the complete passage."""


def decide(url, model, text, *, event_relation=False):
    question, sep, passage = text.partition("?")
    if not sep or not passage.strip():
        raise ValueError("Supply a question and passage")
    lines = re.split(r"(?<=[.!?])\s+(?=[A-Z])|\n+", passage.strip())
    fields = {"line": {"type": "integer", "minimum": 1, "maximum": len(lines)},
              "kind": {"type": "string", "enum": ["original", "copy"]},
              "parent": {"type": "integer", "minimum": 0}, "usable": {"type": "boolean"},
              "direction": {"type": "string", "enum": ["yes", "no", "unknown"]}}
    prompt = PROMPT
    if event_relation:
        del fields["direction"]
        fields["relation"] = {"type": "string", "enum": list(RELATIONS)}
        prompt = PROMPT.replace("direction (yes/no/unknown)", "relation to the event") + "\n" + DIRECTION_PROMPT
    node = dict(type="object", properties=fields, required=list(fields), additionalProperties=False)
    schema = dict(type="object", properties={
                  "sources": {"type": "array", "maxItems": len(lines), "items": node}}, required=["sources"],
                  additionalProperties=False)
    numbered = "\n".join(f"{i}. {s}" for i, s in enumerate(lines, 1))
    graph, tokens = predict(url, model, prompt, question + "?\n" + numbered,
                            max_tokens=768, output_format=schema)
    try:
        if not isinstance(graph.get("sources"), list):
            raise ValueError("Missing source list")
        sources = graph["sources"]
        if event_relation:
            sources = [dict(src, direction=RELATIONS[src["relation"]]) for src in sources]
        verdict = resolve(sources, lines)
    except (KeyError, TypeError, ValueError) as error:
        verdict = dict(answer=None, error=str(error))
    return dict(**verdict, graph=graph, lines=lines, tokens=tokens)
