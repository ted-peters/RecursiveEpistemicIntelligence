"""Follow explicit reports in the current conversation, without changing ruling status."""

from . import result_sources, source_versions


def versioned(rows):
    return next((n for n in rows if "version" in n and not n["denied"]), None)


def identify(channel, value, notes):
    """Two different upstream sources are a conflict, even if both were copied."""
    rows = [n for n in notes if n["channel"] == channel and value in n["values"]]
    if not rows:
        return [], "unknown"
    def edge(row):
        return row["method"], row["origin"], row["via"]

    choices = {edge(n) for n in rows if not n["denied"]}
    if not choices:
        return [], "unknown"
    relevant = [n for n in rows if edge(n) in choices and (
        not n["denied"] or any(not other["denied"] and edge(other) == edge(n)
                              and source_versions.applies(n.get("version"), other) for other in rows))]
    versions = {n["version"]["support_turn"] for n in relevant if "version" in n and not n["denied"]}
    if len(choices) > 1 or len(versions) > 1 or any(n["denied"] for n in relevant):
        return relevant, "conflicting"
    return relevant, relevant[0]["method"]


def explain(claim, first, notes, history, data):
    """Follow each named copy once. Only a terminal observation can add a calculation."""
    channel = claim["source"]
    value = result_sources.reading(claim["value"])
    trace = dict(path=[channel], origin=None, method="unknown", evidence=[], separate_calculations=None)
    text = [f"According to your account, the {channel} copied its reading from the {first}."]
    source = first
    while True:
        if source in trace["path"]:
            trace["method"] = "circular"
            trace["path"].append(source)
            text.append("Those reports refer back to each other. The original source is unknown.")
            break
        trace["path"].append(source)
        rows, method = identify(source, value, notes)
        trace["evidence"].extend(n["evidence"] for n in rows)
        if method == "unknown":
            text.append(f"How the {source} obtained its reading is unknown.")
            break
        if method == "conflicting":
            if versioned(rows):
                data.update(record=None, issuer=None)
            trace["method"] = method
            text.append(f"The descriptions of how the {source} obtained its reading conflict.")
            break
        if method == "independent":
            verb = "calculated the score" if "point" in claim["value"].lower() else "measured the result"
            trace.update(method=method, origin=source, separate_calculations=1)
            text.append(f"The {source} independently {verb}.")
            break
        origin = rows[0]["origin"]
        if not rows[0]["via"]:
            if edition := versioned(rows):
                text.append(source_versions.describe(edition, claim, history, data))
                if data["record"] is None:
                    break
            else:
                text.append(f"The {source} copied the {origin}’s correction.")
            trace["path"].append(origin)
            trace.update(method="copied", origin=origin, separate_calculations=0)
            break
        text.append(f"The {source} copied its reading from the {origin}.")
        source = origin
    text.append(f"The {channel} adds no independent check.")
    return trace, " ".join(text)
