"""Describe the work that produced a reply, independently of intent routing.

An execution mode describes a route. A model can select a value on that route,
write the answer, or never be called. Only the runtime supplies these labels.
"""
from __future__ import annotations


_LOCAL_TASKS = {
    "transcript_lookup": "conversation lookup",
    "local_count": "local count",
    "local_arithmetic": "arithmetic",
    "local_timer": "timer calculation",
    "local_timer_deadline": "timer deadline",
    "local_schedule_context": "conversation schedule",
    "local_record_comparison": "record comparison",
    "local_evidence": "group and time",
    "local_lookup": "record lookup",
    "local_memory": "chat memory",
}

_LOCAL_SOURCES = {
    "understanding": "task interpretation",
    "device_evidence": "device evidence",
    "rule_deduction": "rule check",
    "elapsed_time_update": "time update",
    "clarification": "clarification",
    "group_recount": "revised count",
}


def _local(audit, observer):
    """Preserve specific source codes used by earlier clients and replays."""
    reading = audit.get("evidence_reading")
    mode = audit.get("execution_mode")
    if reading:
        observer.setdefault("reply_source", "evidence_reading")
        if "timeline" in reading:
            task = "timeline"
        elif "group" in reading:
            task = "group and time" if mode == "local_evidence" else "group count"
        else:
            task = "evidence check"
    else:
        source = observer.setdefault("reply_source", "clarification" if "clarification" in audit else "local")
        task = _LOCAL_SOURCES.get(source, _LOCAL_TASKS.get(mode, "local reasoning"))
    memory = audit.get("conversation_memory", {})
    if memory.get("clarification", {}).get("choice"):
        return f"REI · {task}", "REI found more than one possible interpretation. No model was called for this reply."
    if memory.get("saved_sources"):
        task = "saved and chat memory" if memory["source_turns"] else "saved memory"
    method = {
        "group count": "REI used the stated counts to work out what was possible.",
        "group and time": "REI checked membership and knowledge at the time in question.",
        "timeline": "REI compared the stated times of events.",
        "conversation lookup": "REI searched earlier messages in this conversation.",
        "chat memory": "REI checked your statements and corrections in this conversation.",
        "saved memory": "REI used facts you selected for future chats.",
        "saved and chat memory": "REI combined saved facts with statements in this conversation.",
        "record lookup": "REI read the supplied record.",
        "record comparison": "REI compared the supplied statements.",
        "clarification": "REI checked what information was missing from the conversation.",
    }.get(task, "REI used the supplied information and its own rules.")
    return f"REI · {task}", method + " No model was called for this reply."


def _assistance(audit, role):
    reading = audit.get("evidence_reading", {})
    if role == "decision":
        if reading.get("gap"):
            return "The model proposed a verdict. REI found a gap in the evidence and returned an uncertain answer."
        if "event_decision" in reading:
            return "The model assessed the underlying event. REI converted that assessment to the question you asked."
        return "The model proposed a verdict. REI checked the response format and applied its rules to present the answer."
    if role == "draft":
        return "The model supplied a draft. REI checked the timing evidence and changed the final reply."
    if role == "composition":
        return "The model wrote part of the reply. REI added information from the conversation."
    if reading.get("strategy") == "group_mapping":
        if reading["lookup"]["status"] == "matched":
            return "The model matched a group to a count. REI used the count to calculate the answer."
        return "The model proposed a group match. REI could not establish a consistent count."
    if "compact_followup" in audit and audit["compact_followup"]["status"] == "calculated":
        return "The model selected the relevant times. REI checked them and calculated the duration."
    if "self_check" in audit:
        return "The model interpreted the update. REI checked the proposed change against the conversation."
    if "clarification" in audit:
        return "REI used model output to interpret the request and decide what it could answer or needed to ask."
    return "The model interpreted the supplied information. REI used that interpretation to produce the reply."


def attach(response, role, attempts=()):
    """Record the final answer path. Never take attribution from model text.

    Calls include failed attempts. A failed optional step does not remove
    credit for a retained model draft, or imply help with a local answer.
    """
    audit = response["audit"]
    observer = audit["observer"]
    failed = sum(str(a.get("status", "")).startswith("failed") for a in attempts)
    model = response["model"] if attempts else None
    if not attempts:
        kind, role = "local", "none"
        label, explanation = _local(audit, observer)
    elif role in {"local", "attempt"} or failed == len(attempts):
        kind, role = "fallback", "attempt"
        label = "REI · fallback"
        explanation = "REI supplied a fallback reply because the model attempt did not resolve the request."
        observer["reply_source"] = "fallback"
    elif role in {"generation", "synthesis"}:
        kind = "model"
        label = "Model response · " + model
        if role == "synthesis":
            explanation = "REI ran a bounded inquiry. The model wrote the final response."
        elif "conversation_memory" in audit:
            explanation = "REI supplied the current state of your chat facts. The model wrote the reply."
        elif "clarification" in audit or "compact_followup" in audit:
            explanation = "The model wrote the follow-up question."
        elif audit.get("self_check", {}).get("action") == "retained":
            explanation = "The model wrote the answer. REI kept the draft after a timing check."
        else:
            explanation = "The model supplied the answer. REI may have shortened or formatted it for display."
        observer["reply_source"] = "model"
    elif role in {"decision", "interpretation", "draft", "composition"}:
        kind = "assisted"
        label = "REI with " + model
        explanation = _assistance(audit, role)
        observer["reply_source"] = "model_assisted"
    else:
        raise ValueError("Unrecognized answer source")
    if model is not None:
        observer["model"] = model
    if failed:
        explanation += f" The call count includes {failed} failed {'attempt' if failed == 1 else 'attempts'}."
    audit["provenance"] = dict(kind=kind, label=label, explanation=explanation,
                               model=model, model_role=role, failed_attempts=failed)
    return response
