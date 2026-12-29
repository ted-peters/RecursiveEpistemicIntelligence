"""Scope and result reporting for requests with language-model access disabled.

Only local readers and static instructions are available here. A capability
gap is different from a supported question whose evidence is inconclusive.
"""
from __future__ import annotations

import re


_HELP = re.compile(r"(?:/help|help|what can you do(?: independently| in independent mode| without qwen)?|"
                   r"can (?:you|rei) (?:work|run|handle tasks) without (?:qwen|ollama|a model)|"
                   r"how (?:do i use|does) independent mode(?: work)?|"
                   r"(?:are you|do you) (?:using|use) (?:a model|qwen|ollama)|"
                   r"hello|hi|hey|good (?:morning|afternoon|evening))[.!?]*", re.I)
_INSTRUCTIONS = (
    "Independent mode uses REI’s local rules and calculations. Model access is off for Qwen and other language models.\n"
    "Try one of these messages in a fresh conversation.\n"
    "• What is 17 + 28?\n"
    "• The meeting is on Wednesday. It starts at 3 PM. When is the meeting?\n"
    "• The red box has 6 bolts. The blue box has 0 bolts. The green box has 0 bolts. "
    "How many bolts should I move so red has exactly 0, blue has exactly 6 and green has exactly 0?\n"
    'You can teach a word by typing “When I say "huddle", I mean "meeting".” Send /vocabulary to review lessons.\n'
    "Send /practice to test learned wording on made-up examples.\n"
    "Try /neural train to test a local arithmetic classifier on built-in examples.\n"
    'After a supported answer, ask “Put that in a sentence.” or “Explain that.” '
    'For a schedule, give the facts and ask “Summarize the meeting.”\n'
    "I can also check some records and compare evidence you provide. "
    "Free-form writing and general knowledge questions may be outside this mode."
)

# These patterns choose guidance only after the local readers have declined.
# Never quote private context or turn an unsupported request into a guess.
_GAPS = (
    ("translation", r"translate\b", "I can’t translate free-form text"),
    ("writing", r"(?:write|compose|draft|rewrite|rephrase|proofread|summari[sz]e|tell me a story)\b",
     "I can’t write or edit free-form text"),
    ("external_action", r"(?:search the web|browse|send an? (?:email|message)|book a flight)\b",
     "I can’t browse or perform that external action"),
    ("general_explanation", r"(?:explain|describe|tell me about)\b", "I can’t produce that explanation"),
)
_PREFIX = re.compile(r"^(?:(?:can|could|would) you )?(?:please )?", re.I)


def help_text(text):
    if _HELP.fullmatch(text):
        return _INSTRUCTIONS


def help_prefix(messages):
    """Count only complete introductory help exchanges, never arbitrary instructions."""
    offset = 0
    while offset + 2 < len(messages):
        user, reply = messages[offset:offset + 2]
        if (user["role"] != "user" or reply["role"] != "assistant"
                or help_text(user["content"]) != reply["content"]):
            break
        offset += 2
    return offset


def unsupported(text, *, viewpoints=False):
    """Return a stable reason for measuring gaps and a safe next step."""
    if viewpoints:
        return ("viewpoints", "Independent mode can’t generate a comparison of viewpoints. "
                "Turn off viewpoint comparison and ask a specific question about the supplied facts.")
    request = _PREFIX.sub("", text.strip())
    for code, pattern, message in _GAPS:
        if re.match(pattern, request, re.I):
            return code, f"{message} in Independent mode. Send /help for examples or clear the conversation to start a new task."
    return ("unsupported_request", "I couldn’t match this request to a task I can handle in Independent mode. "
            "Try giving the facts and asking one specific question, or send /help for examples.")


def _needs_input(audit):
    memory = audit.get("conversation_memory", {})
    operation = memory.get("operation")
    if operation in ("reset", "cancel"):
        return False
    calculation = audit.get("calculation") or {}
    return (memory.get("status") in ("conflict", "unknown")
            or (memory.get("status") == "withdrawn" and operation != "withdraw")
            or memory.get("clarification", {}).get("status") == "waiting"
            or memory.get("goal", {}).get("status") in ("blocked", "conflict", "unreachable")
            or memory.get("hypothetical", {}).get("status") == "blocked"
            or audit.get("clarification", {}).get("status") in ("ask", "unresolved", "unclear", "ambiguous", "waiting")
            or audit.get("compact_followup", {}).get("status") == "unclear"
            or "missing_quantity" in calculation
            or "candidate_answer_turns" in calculation)


def annotate(response):
    """Keep the original solver audit, with no configured language model attributed."""
    audit = response["audit"]
    source = audit["provenance"]
    if (audit["model_calls"] != 0 or audit["model_reported_tokens"] != 0 or source["kind"] != "local"
            or source["model"] is not None or source["model_role"] != "none" or source["failed_attempts"]):
        raise RuntimeError("Independent mode requires a local result")
    execution = audit["execution_mode"]
    reason = audit.get("stop_reason", execution)
    if execution == "local_unsupported":
        status = "unsupported"
        source.update(label="REI · outside scope",
                      explanation="No local answer was produced. Model access was disabled for this request.")
    elif execution == "local_neural":
        outcome = audit["neural"]["status"]
        status = "needs_input" if outcome in ("needs_training", "needs_improvement", "abstained", "clarify", "no_choice") else "answered"
        source.update(label="REI · neural experiment",
                      explanation="The optional arithmetic classifier runs locally on built-in examples. "
                                  "No language model was called.")
    elif execution == "local_experiment":
        status = "answered" if audit["experiment"]["total"] else "needs_input"
        explanation = ("REI checked the lesson locally using synthetic examples." if status == "answered"
                       else "REI needs a supported, confirmed lesson before it can run this test.")
        source.update(label="REI · local experiment", explanation=explanation)
    elif execution == "local_generation_gap":
        status = reason.removeprefix("generation_")
        source.update(label="REI · wording request", explanation="No supported result was available to explain.")
    elif execution == "local_generation":
        status = audit["generation_status"]
        source.update(label="REI · local composition",
                      explanation="REI composed this reply from selected facts or a checked calculation. No model was called.")
    elif execution == "local_language":
        status = "needs_input" if audit["language"]["action"] in ("pending", "rejected", "clarify") else "answered"
        source.update(label="REI · wording",
                      explanation="REI checked the wording using local rules. No model was called.")
    elif execution == "local_help":
        status = "answered"
        source.update(label="REI · Independent mode",
                      explanation="REI displayed built-in help. No model was called.")
    else:
        status = "needs_input" if _needs_input(audit) else "answered"
    response.update(mode="independent", model=None)
    audit.update(mode="independent", independent=dict(status=status, reason=reason, model_access="disabled"))
    if "routing" in audit:
        audit["routing"]["requested_mode"] = "independent"
    return response
