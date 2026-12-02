"""Test whether a definite audit verdict survives a challenge to its source."""

from adaptive_rei_benchmark import predict
from evidence_link_audit import decide

REVIEW = """Reconstruct the source history. Which report or inference, if any, was
invalidated for this exact question? A copied claim is not an independent check.
Mentally remove the invalid report and every statement based on it. Is there still
positive evidence establishing that the event occurred, or positive evidence
establishing that it did not? A scheduling entry, an unrelated observation or an
explanation of a mistake alone establishes neither. Absence from a demonstrably
complete record can establish no. If the challenge was resolved or irrelevant,
keep the usable original evidence. Do not require two sources for an undisputed fact.
Name the challenged premise and the surviving evidence briefly. Cite the exact
words establishing the answer from the passage (empty string if none). Classify
the source situation and give the surviving verdict independently."""


def review(url, model, text, original):
    if original.get("answer") not in ("yes", "no"):
        return dict(original)
    schema = {"type": "object", "properties": {
        "challenged_premise": {"type": "string"}, "surviving_evidence": {"type": "string"},
        "quote": {"type": "string"}, "situation": {"type": "string", "enum": [
            "usable_original", "independent_evidence", "unresolved"]},
        "verdict": {"type": "string", "enum": ["yes", "no", "uncertain"]}},
        "required": ["challenged_premise", "surviving_evidence", "quote", "situation", "verdict"],
        "additionalProperties": False}
    audit, tokens = predict(url, model, REVIEW, text, max_tokens=240, output_format=schema)
    passage = text.partition("?")[2]
    quote = audit.get("quote")
    grounded = isinstance(quote, str) and bool(quote.strip()) and quote.strip() in passage
    outcome = audit.get("verdict")
    # A second reader can veto a definite conclusion. Reversing polarity requires
    # a separate adjudication, so disagreement here leaves the event unresolved.
    confirmed = (audit.get("situation") in ("usable_original", "independent_evidence")
                 and grounded and outcome == original["answer"])
    return dict(original, answer=original["answer"] if confirmed else "uncertain",
                state=original["state"] if confirmed else "unsupported",
                initial_answer=original["answer"], review=audit, grounded_quote=grounded,
                review_tokens=tokens, tokens=original["tokens"] + tokens)


def decide_reviewed(url, model, text):
    return review(url, model, text, decide(url, model, text))
