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
