"""User-directed edits to a single local profile, separate from chat requests."""
from __future__ import annotations

from .conversation_memory import saved_key
from .memory_store import MemoryConflict, MemoryStoreError


_FIELDS = {
    "list": {"action"},
    "save": {"action", "version", "label", "value"},
    "edit": {"action", "version", "label", "value"},
    "delete": {"action", "version", "label"},
    "clear": {"action", "version"},
}


def decode(facts):
    """A saved profile contains typed values only. It cannot create chat turns."""
    result = {}
    size = 0
    for fact in facts:
        label, value = fact["label"], fact["value"]
        key = saved_key(label, value)
        if key is None or key in result:
            raise MemoryStoreError("Use a supported, distinct fact and a short, definite value.")
        result[key] = value
        size += len(label) + len(value)
    # Leave space for a readable summary within the chat's message limit.
    if size > 1600:
        raise MemoryStoreError("Saved memory is full. Shorten or delete a fact first.")
    return tuple(result.items())


def manage(store, key, document):
    action = document.get("action")
    if not isinstance(action, str) or action not in _FIELDS or set(document) != _FIELDS[action]:
        raise MemoryStoreError("Invalid saved memory request.")
    if action == "list" and (store is None or key is None):
        return {"enabled": store is not None, "version": "", "facts": []}
    if store is None or key is None:
        raise MemoryStoreError("This request needs a local saved memory profile.")
    current = store.read(key)
    facts = current["facts"]
    if action == "list":
        decode(facts)
        return dict(enabled=True, **current)
    version = document["version"]
    if not isinstance(version, str) or version != current["version"]:
        raise MemoryConflict("Saved facts changed. Review the latest list before trying again.")
    if action == "clear":
        facts = []
    else:
        label = document["label"]
        if not isinstance(label, str):
            raise MemoryStoreError("Invalid fact label.")
        index = next((i for i, fact in enumerate(facts) if fact["label"] == label), None)
        if action == "save":
            if index is not None:
                raise MemoryConflict("This fact is already saved. Use Edit to change its value.")
            facts.append(dict(label=label, value=document["value"]))
        elif index is None:
            raise MemoryConflict("This fact is no longer saved. Review the latest list.")
        elif action == "edit":
            facts[index] = dict(label=label, value=document["value"])
        else:
            facts.pop(index)
    decode(facts)
    # The store checks the version again inside the write transaction.
    return dict(enabled=True, **store.update(key, version, facts))
