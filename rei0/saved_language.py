"""Versioned, opt-in Independent language lessons for each local browser profile.

Store only examples, in a sibling database encrypted by MemoryStore. Rebuild
and validate each rule on read so a stored template is never executable input.
"""
from __future__ import annotations

import re

from .language import check_rules, compile_rule
from .memory_store import MemoryConflict, MemoryStore, MemoryStoreError


_FIELDS = {
    "list": {"action"},
    "save": {"action", "version", "examples"},
    "delete": {"action", "version", "phrase"},
    "clear": {"action", "version"},
}
_INVALID = "Saved language examples are unavailable. Check the local language file."
_CONFLICT = "Saved wording changed. Review the latest list before trying again."


def _encode(rules):
    # One row per example, with a start marker for each rule. At most
    # 16 rules x 2 examples fit in the 32-row encrypted snapshot.
    return [dict(label=("start:" if i == 0 else "next:") + pair["phrase"], value=pair["meaning"])
            for rule in rules for i, pair in enumerate(rule["examples"])]


def _decode(rows):
    groups = []
    for row in rows:
        marker, _, phrase = row["label"].partition(":")
        if marker == "start":
            groups.append([])
        elif marker != "next" or not groups:
            raise MemoryStoreError(_INVALID)
        groups[-1].append(dict(phrase=phrase, meaning=row["value"]))
    try:
        rules = [compile_rule(group) for group in groups]
        check_rules(rules)
        return rules
    except ValueError:
        raise MemoryStoreError(_INVALID) from None


class LanguageStore:
    """Open on demand. Reading chat history must never create a lesson file."""

    def __init__(self, memory_path):
        self.path = memory_path.with_name(memory_path.name + ".language.sqlite3")
        self._store = None

    def read(self, key):
        if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{64}", key):
            raise MemoryStoreError("Invalid saved memory key.")
        if self._store is None:
            try:
                self.path.lstat()
            except FileNotFoundError:
                return dict(version="", rules=[])
            except OSError:
                raise MemoryStoreError(_INVALID) from None
            self._store = MemoryStore(self.path)
        data = self._store.read(key)
        return dict(version=data["version"], rules=_decode(data["facts"]))

    def update(self, key, version, rules):
        if self._store is None:
            if not rules:
                return dict(version="", rules=[])
            self._store = MemoryStore(self.path)
        try:
            data = self._store.update(key, version, _encode(rules))
        except MemoryConflict:
            raise MemoryConflict(_CONFLICT) from None
        return dict(version=data["version"], rules=rules)


def manage(store, key, document):
    action = document.get("action")
    if not isinstance(action, str) or action not in _FIELDS or set(document) != _FIELDS[action]:
        raise MemoryStoreError("Invalid saved language request.")
    if action == "list" and (store is None or key is None):
        return dict(enabled=store is not None, version="", rules=[])
    if store is None or key is None:
        raise MemoryStoreError("This request needs a local saved memory profile.")
    current = store.read(key)
    if action == "list":
        return dict(enabled=True, **current)
    version = document["version"]
    if not isinstance(version, str) or version != current["version"]:
        raise MemoryConflict(_CONFLICT)
    rules = current["rules"]
    if action == "save":
        rules.append(compile_rule(document["examples"]))
        check_rules(rules)
    elif action == "delete":
        phrase = document["phrase"]
        if not isinstance(phrase, str) or not phrase.strip():
            raise MemoryStoreError("Select a saved phrase to delete.")
        index = next((i for i, rule in enumerate(rules) if rule["phrase"] == phrase), None)
        if index is None:
            raise MemoryConflict(_CONFLICT)
        rules.pop(index)
    else:
        rules = []
    return dict(enabled=True, **store.update(key, version, rules))
