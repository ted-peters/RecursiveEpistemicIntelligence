"""Answer complementary contents questions from a single time-specific finding."""
import argparse
import json
import re

from adaptive_rei_benchmark import predict

ANSWERS = {"empty": ("yes", "no"), "occupied": ("no", "yes"), "unknown": ("uncertain", "uncertain")}
PROMPT = """Determine the physical contents of the specified container at the requested time.
Identify the observation that establishes its contents. Quote its words exactly from the passage.
Use occupied for evidence of at least one item inside and empty for evidence of no items inside.
Use unknown if there is only a plan or an unsupported copy, the observation concerns another
container or time, or equally credible observations conflict. For unknown, the quote may be blank.
Read later corrections before deciding whether the observation applies."""
SCHEMA = {"type": "object", "properties": {"quote": {"type": "string"},
          "state": {"type": "string", "enum": list(ANSWERS)}},
          "required": ["quote", "state"], "additionalProperties": False}


VERIFY = """Independently determine what the evidence establishes for this exact container and time.
Read every sentence, including corrections. Pick the number of a sentence giving reliable
evidence for your classification. Objects outside the container give no evidence about its
interior. Disregard retracted observations, guesses, and observations of another container.
If the evidence is missing, contradicted by equally reliable evidence, or otherwise inconclusive, you may select 0."""


def check_evidence(url, model, container, time, passage, state):
    lines = re.split(r"(?<=[.!?])\s+|\n+", passage.strip())
    numbered = "\n".join(f"{i}. {line}" for i, line in enumerate(lines, 1))
    # Each proposal has its own affirmative evidence requirement.
    support = "nothing_inside" if state == "empty" else "inside_item"
    relations = [support, "contrary_observation", "outside_only", "unreliable_or_wrong_target", "conflict_or_unknown"]
    schema = {
        "type": "object",
        "properties": {
            "relation": {"type": "string", "enum": relations},
            "line": {"type": "integer", "enum": list(range(len(lines) + 1))},
        },
        "required": ["relation", "line"],
        "additionalProperties": False,
    }
    criterion = ("an inspection found nothing inside" if state == "empty"
                 else "an observation established at least one item inside")
    target = (f"To select {support}, require evidence that {criterion}.\nContainer: {container}\nTime: {time}\n{numbered}\n"
              "First classify what the whole record establishes about this container's interior. "
              "Then select the sentence for that classification. For only an exterior object, "
              "use outside_only. A withdrawn observation is unreliable_or_wrong_target.")
    reply, tokens = predict(url, model, VERIFY, target, output_format=schema)
    line = reply.get("line")
    if type(line) is not int or not 0 <= line <= len(lines):
        return dict(error="Invalid evidence selection", reply=reply), tokens
    relation = reply.get("relation")
    if relation not in relations:
        return dict(error="Invalid evidence classification", reply=reply), tokens
    supported = line > 0 and relation == support
    return dict(line=line, relation=relation, supported=supported, quote=lines[line - 1] if line else ""), tokens


def read_contents(url, model, container, time, passage, *, verify=False):
    if not all(value.strip() for value in (container, time, passage)):
        raise ValueError("Supply a container, time and passage")
    target = f"Container: {container}\nTime: {time}\nPassage: {passage}"
    extraction, tokens = predict(url, model, PROMPT, target, output_format=SCHEMA, max_tokens=256)
    state, quote = extraction.get("state"), extraction.get("quote")
    error = None
    trace = {}
    if not isinstance(state, str) or state not in ANSWERS or not isinstance(quote, str):
        error = "Invalid extraction"
    elif verify and state != "unknown":
        review, extra = check_evidence(url, model, container, time, passage, state)
        tokens += extra
        trace["verification"] = review
        if "error" in review:
            error = review["error"]
        elif not review["supported"]:
            state = "unknown"
    elif state != "unknown" and (not quote.strip() or quote.strip() not in passage):
        error = "Missing exact observation"
    if error:
        return dict(state=None, empty=None, contains_anything=None, error=error, extraction=extraction, tokens=tokens, **trace)
    empty, contains_anything = ANSWERS[state]
    return dict(state=state, empty=empty, contains_anything=contains_anything, extraction=extraction, tokens=tokens, **trace)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("container", "time", "passage"):
        parser.add_argument("--" + field, required=True)
    parser.add_argument("--verify", action="store_true", help="Require a supporting sentence for definite states")
    parser.add_argument("--url", default="http://127.0.0.1:11434")
    parser.add_argument("--model", default="qwen3:4b-instruct")
    print(json.dumps(read_contents(**vars(parser.parse_args())), indent=2))
