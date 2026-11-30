"""Answer complementary contents questions from a single time-specific finding."""
import argparse
import json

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


def read_contents(url, model, container, time, passage):
    if not all(value.strip() for value in (container, time, passage)):
        raise ValueError("Supply a container, time and passage")
    target = f"Container: {container}\nTime: {time}\nPassage: {passage}"
    extraction, tokens = predict(url, model, PROMPT, target, output_format=SCHEMA, max_tokens=256)
    state, quote = extraction.get("state"), extraction.get("quote")
    error = None
    if not isinstance(state, str) or state not in ANSWERS or not isinstance(quote, str):
        error = "Invalid extraction"
    elif state != "unknown" and (not quote.strip() or quote.strip() not in passage):
        error = "Missing exact observation"
    if error:
        return dict(state=None, empty=None, contains_anything=None, error=error, extraction=extraction, tokens=tokens)
    empty, contains_anything = ANSWERS[state]
    return dict(state=state, empty=empty, contains_anything=contains_anything, extraction=extraction, tokens=tokens)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("container", "time", "passage"):
        parser.add_argument("--" + field, required=True)
    parser.add_argument("--url", default="http://127.0.0.1:11434")
    parser.add_argument("--model", default="qwen3:4b-instruct")
    print(json.dumps(read_contents(**vars(parser.parse_args())), indent=2))
