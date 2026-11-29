"""Identify a report's immediate source among supplied statements."""
import re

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


# Only use a named source when the target explicitly attributes copying to it.
ACTOR = r"(?:she|he|they|[a-z]+|the [a-z]+(?: [a-z]+){0,2}?)"
TITLE = r"(?:the |an? )?(?P<name>[a-z’' -]+?)"
COPY_PATTERNS = [
    rf"{ACTOR} (?:copied|transcribed|quoted|reproduced|relayed|took|drew) [^.!?;,:]+? from {TITLE}(?: directly)?",
    rf"{ACTOR} (?:based|based solely) [^.!?;,:]+? on {TITLE}(?: alone)?",
    rf"{ACTOR} (?:used|consulted) (?:only )?{TITLE} as (?:the |her |his )?(?:sole )?basis (?:of|for) [^.!?;,:]+",
    rf"{ACTOR} (?:quoted|relayed) {TITLE} (?:directly|word for word)",
]
RECORD_INTRO = (r"(.+?) (?:listed|says|recorded|marked|showed|repeated|displayed|"
                r"transferred|reproduced|imported|summarized|took|copied|included|used|"
                r"stated|reported)\b")
INTRO = re.compile(r"^the " + RECORD_INTRO, re.I)
CONSULTED_INTRO = re.compile(r"^(?:at noon )?(?:(?:the|a|an) )?" + RECORD_INTRO, re.I)
SOURCE_REFERENCE = [
    rf"{ACTOR} (?:got|took|quoted|copied|drew|transcribed) [^.!?;,:]+? (?:entirely )?from {TITLE}",
    rf"{ACTOR} (?:based|based solely) [^.!?;,:]+? on {TITLE}",
    rf"{ACTOR} cited {TITLE} as (?:the |his |her )?(?:source|basis) of [^.!?;,:]+",
    rf"{ACTOR} (?:used|consulted only) {TITLE}(?: for [^.!?;,:]+)?",
    rf"{ACTOR} got [^.!?;,:]+? by checking {TITLE}",
]


def consulted_parent(statements, target):
    clause = target.strip().lower().replace("’", "'").removesuffix(".")
    # Split off only an explicit statement of non-use or an incidental mention.
    excluded = re.search(r"(?:; (?:its editor|she|he|they) never (?:saw|consulted)|"
                    r", without (?:opening|consulting|checking)| and never saw) (?P<unused>[^.;!?]+)$", clause)
    if excluded:
        clause = clause[:excluded.start()]
    aside = re.fullmatch(r"(.+?) knew [^,;.!?]+ (?:existed|was available), but (.+)", clause)
    if aside:
        clause = aside[1] + " " + aside[2]
    if re.search(r"\b(?:not|never|might|may|either|or|unless|if|possibly|perhaps)\b", clause):
        return None
    match = next((m for pattern in SOURCE_REFERENCE if (m := re.fullmatch(pattern, clause))), None)
    if not match:
        return None
    name = match["name"]
    if excluded and name in excluded["unused"]:
        return None
    titles = []
    for line in statements:
        intro = CONSULTED_INTRO.match(line.strip().lower().replace("’", "'"))
        if not intro:
            return None
        titles.append(intro[1])
    hits = [i for i, title in enumerate(titles, 1) if title == name]
    if not hits and len(name.split()) >= 2:
        hits = [i for i, title in enumerate(titles, 1) if title.endswith("'s " + name)]
    return str(hits[0]) if len(hits) == 1 else None


def explicit_parent(statements, target):
    clause = target.strip().removesuffix(".").lower()
    if re.search(r"\b(?:not|never|might|either|or|unless|if)\b", clause):
        return None
    match = next((m for pattern in COPY_PATTERNS if (m := re.fullmatch(pattern, clause))), None)
    if not match:
        return None
    name = match["name"].lower().replace("’", "'")
    # Prefer exact titles; a different possessive needs evidence of who maintained the record.
    # Prefer the full name. Accept a shared noun phrase only when it is unique.
    core = name.split("'s ")[-1]
    names = []
    for line in statements:
        intro = INTRO.match(line.strip())
        names.append(intro[1].lower().replace("’", "'") if intro else None)
    matches = [i for i, n in enumerate(names, 1) if n == name]
    owner = name.partition("'s ")[0]
    editor = re.compile(r"\b" + re.escape(owner) + r"\b[^.!?;]{0,70}\b(?:marked|entered|updated|wrote)\b")
    if matches:
        return str(matches[0]) if len(matches) == 1 else None
    known_editor = core != name and any(editor.search(line.lower()) for line in statements)
    ambiguous = any(n is None and core in line.lower() for n, line in zip(names, statements))
    if known_editor and len(core.split()) >= 2 and not ambiguous:
        matches = [i for i, n in enumerate(names, 1) if n and n.split("'s ")[-1] == core]
    return str(matches[0]) if len(matches) == 1 else None


def identify_typed(url, model, statements, target, *, explicit=True):
    """Decide how the report was obtained before offering any candidate records."""
    if not statements or not target.strip() or any(not s.strip() for s in statements):
        raise ValueError("Provide nonempty source statements and a target report")
    if explicit:
        parent = explicit_parent(statements, target)
        if parent is not None:
            return dict(parent=parent, origin={"origin": "record"}, method="explicit_copy", tokens=0)
        parent = consulted_parent(statements, target)
        if parent is not None:
            return dict(parent=parent, origin={"origin": "record"}, method="consulted_record", tokens=0)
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


if __name__ == "__main__":
    import argparse
    import json

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", help="Report whose immediate source is being identified")
    parser.add_argument("--statement", action="append", required=True, help="Candidate source statement; repeat for each source")
    parser.add_argument("--model", default="qwen3:4b-instruct")
    parser.add_argument("--url", default="http://127.0.0.1:11434")
    args = parser.parse_args()
    print(json.dumps(identify_typed(args.url, args.model, args.statement, args.target), indent=2))
