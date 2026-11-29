"""Attach an explicit origin statement to the preceding report by the same reporter."""
import re

from source_parent import CONSULTED_INTRO, consulted_parent, explicit_parent

ACTOR = r"the [a-z]+(?: [a-z]+){0,2}?"
REPORT = re.compile(rf"^({ACTOR})(?:'s (?:note|message|report|account))? (?:said|reported|wrote|stated)\b")

ATTRIBUTION_VERB = re.compile(r"^(?:copied|transcribed|quoted|reproduced|relayed|took|drew|based|used|consulted|got|cited)\b")
REPORT_USE = re.compile(r" as (?:the |her |his |their )?(?:sole )?basis | for (?:the |her |his |their )(?:note|message|report|account)\.?$")


def bind_origins(sources, lines):
    updated = [dict(node) for node in sources]
    changes = []
    by_line = {}
    for index, node in enumerate(updated, 1):
        by_line.setdefault(node["line"], []).append(index)
    for offset in range(1, len(lines)):
        report = REPORT.match(lines[offset - 1].lower().replace("’", "'"))
        statement = lines[offset].lower().replace("’", "'")
        if not report or not statement.startswith(report[1] + " "):
            continue
        action = statement[len(report[1]) + 1:]
        if not ATTRIBUTION_VERB.match(action):
            continue
        if action.startswith(("used ", "consulted ")) and not REPORT_USE.search(action):
            continue
        candidates = [(i, line) for i, line in enumerate(lines[:offset-1], 1)
                      if CONSULTED_INTRO.match(line.strip())]
        if not candidates:
            continue
        titles = [line for _, line in candidates]
        parent = explicit_parent(titles, statement) or consulted_parent(titles, statement)
        if not parent:
            continue
        parent_line = candidates[int(parent)-1][0]
        parents = by_line.get(parent_line, [])
        reporters = by_line.get(offset, []) + by_line.get(offset + 1, [])
        if len(parents) != 1 or not reporters or parents[0] >= min(reporters):
            continue
        for index in reporters:
            node = updated[index - 1]
            if (node["kind"], node["parent"]) != ("copy", parents[0]):
                node.update(kind="copy", parent=parents[0])
                changes.append(dict(node=index, parent=parents[0], attribution_line=offset+1))
    return updated, changes
