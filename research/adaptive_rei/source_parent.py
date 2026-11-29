"""Identify a report's immediate source among supplied statements."""
from adaptive_rei_benchmark import predict

DIRECT = ("Identify the immediate source of the target report. Choose a statement number "
          "if the report used that statement, firsthand for a direct observation, or unknown.")
TRACE = ("Identify provenance, regardless of whether the report is true. Explain what the "
         "target's author actually used. Distinguish an immediate parent from an ancestor: "
         "if a notice cites a list copied from a diary, the list is the parent. Agreement "
         "alone supplies no link. Use firsthand only for an explicit personal observation, "
         "unknown for an unstated origin. Then select the immediate source.")


def identify(url, model, statements, target, *, trace=True):
    if not statements or not target.strip() or any(not s.strip() for s in statements):
        raise ValueError("Provide nonempty source statements and a target report")
    choices = [str(i) for i in range(1, len(statements) + 1)] + ["firsthand", "unknown"]
    properties = {"basis": {"type": "string"}} if trace else {}
    properties["parent"] = {"type": "string", "enum": choices}
    schema = {"type": "object", "properties": properties, "required": list(properties),
              "additionalProperties": False}
    numbered = "\n".join(f"{i}. {s}" for i, s in enumerate(statements, 1))
    answer, tokens = predict(url, model, TRACE if trace else DIRECT, numbered + "\nTarget: " + target,
                             max_tokens=128 if trace else 32, output_format=schema)
    parent = answer.get("parent")
    return dict(parent=parent if parent in choices else None, raw=answer, tokens=tokens)


def identify_typed(url, model, statements, target):
    """Decide how the report was obtained before offering any candidate records."""
    if not statements or not target.strip() or any(not s.strip() for s in statements):
        raise ValueError("Provide nonempty source statements and a target report")
    categories = ["record", "firsthand", "unknown"]
    schema = {"type": "object", "properties": {"origin": {"type": "string", "enum": categories}},
              "required": ["origin"], "additionalProperties": False}
    origin, tokens = predict(url, model,
        "How did the author obtain the target information? Choose record for repeating "
        "an identified source, firsthand for personally observing the event, or unknown "
        "if the origin is unstated or forgotten. Judge only this target.", target,
        max_tokens=24, output_format=schema)
    kind = origin.get("origin")
    result = dict(parent=kind if kind in ("firsthand", "unknown") else None,
                  origin=origin, tokens=tokens)
    if kind != "record":
        return result
    options = sorted(set(statements))
    schema = {"type": "object", "properties": {"source": {"type": "string", "enum": options + ["unknown"]}},
              "required": ["source"], "additionalProperties": False}
    selected, extra = predict(url, model,
        "Select the statement introducing the specific record consulted by the target "
        "author. A report based on another record is itself the source when the target "
        "consulted that report. Return unknown if the source cannot be identified.",
        "Candidate records:\n" + "\n".join(options) + "\nTarget: " + target,
        max_tokens=128, output_format=schema)
    source = selected.get("source")
    if source in statements and statements.count(source) == 1:
        result["parent"] = str(statements.index(source) + 1)
    elif source == "unknown" or source in statements:
        result["parent"] = "unknown"
    result.update(selection=selected, tokens=tokens + extra)
    return result
