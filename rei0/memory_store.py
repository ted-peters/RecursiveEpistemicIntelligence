"""A local, encrypted snapshot of explicitly selected facts per browser key.

The caller keeps the random 32-byte key. Only its lookup digest and a
Fernet token go to SQLite. A snapshot carries no conversation or undo log.
"""
from __future__ import annotations

import base64
from contextlib import closing, contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import stat

from cryptography.fernet import Fernet, InvalidToken


class MemoryStoreError(ValueError):
    """Safe to show to a local client."""


class MemoryConflict(MemoryStoreError):
    """The caller must review a newer snapshot before writing again."""


_SCHEMA = ("CREATE TABLE saved_facts (profile BLOB PRIMARY KEY NOT NULL, "
           "payload BLOB NOT NULL)")
_INVALID = "Saved facts are unavailable. Check the local memory file."
_UNSAFE = "Use a private local file in a directory you control."
# 32 records at up to 304 characters, six-byte JSON escapes, then Fernet.
_MAX_TOKEN = 80 * 1024


def _credentials(key):
    if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{64}", key):
        raise MemoryStoreError("Invalid saved memory key.")
    raw = bytes.fromhex(key)
    return sha256(raw).digest(), Fernet(base64.urlsafe_b64encode(raw))


def _validate(facts):
    limits = {"label": 144, "value": 160}
    if not isinstance(facts, list) or len(facts) > 32:
        raise MemoryStoreError("Saved memory supports up to 32 facts.")
    for fact in facts:
        if (not isinstance(fact, dict) or fact.keys() != limits.keys()
                or any(not isinstance(fact[k], str) or not fact[k].strip() or len(fact[k]) > limit
                       for k, limit in limits.items())):
            raise MemoryStoreError("Invalid saved fact.")


def _version(payload):
    # A fresh Fernet IV makes every rewrite distinct, even for identical facts.
    return sha256(payload).hexdigest()


def _snapshot(db, profile, cipher):
    row = db.execute("SELECT payload FROM saved_facts WHERE profile=?", (profile,)).fetchone()
    if row is None:
        return {"version": "", "facts": []}
    payload = row[0]
    if not isinstance(payload, bytes) or len(payload) > _MAX_TOKEN:
        raise MemoryStoreError(_INVALID)
    try:
        facts = json.loads(cipher.decrypt(payload).decode("utf-8"))
        _validate(facts)
    except (InvalidToken, ValueError, RecursionError):
        raise MemoryStoreError(_INVALID) from None
    return {"version": _version(payload), "facts": facts}


class MemoryStore:
    """A connection per request, with compare-and-replace under one write lock."""

    def __init__(self, path: str | Path):
        try:
            path = Path(path)
            if path.name == ":memory:" or str(path).startswith("file:"):
                raise MemoryStoreError(_UNSAFE)
            self.path = path.absolute()
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            self._check_parent()
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600)
            except FileExistsError:
                created = False
            else:
                os.close(fd)
                created = True
        except MemoryStoreError:
            raise
        except (OSError, TypeError, ValueError):
            raise MemoryStoreError(_UNSAFE) from None
        with self._connection() as db:
            if created:
                db.execute(_SCHEMA)
            else:
                # Never initialize an existing, empty or unrelated database.
                db.execute("SELECT profile, payload FROM saved_facts LIMIT 0")

    def _check_parent(self):
        parent = self.path.parent.lstat()
        if (not stat.S_ISDIR(parent.st_mode) or
                (os.name != "nt" and (parent.st_uid != os.geteuid() or parent.st_mode & 0o022))):
            raise MemoryStoreError(_UNSAFE)

    @contextmanager
    def _connection(self):
        try:
            self._check_parent()
            info = self.path.lstat()
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or
                    (os.name != "nt" and (info.st_uid != os.geteuid() or info.st_mode & 0o077))):
                raise MemoryStoreError(_UNSAFE)
            # Never silently recreate a missing file after startup.
            with closing(sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True)) as db, db:
                yield db
        except (OSError, sqlite3.Error, UnicodeError):
            raise MemoryStoreError(_INVALID) from None

    def read(self, key: str) -> dict:
        profile, cipher = _credentials(key)
        with self._connection() as db:
            return _snapshot(db, profile, cipher)

    def update(self, key: str, version: str, facts: list[dict]) -> dict:
        profile, cipher = _credentials(key)
        _validate(facts)
        with self._connection() as db:
            db.execute("BEGIN IMMEDIATE")
            current = _snapshot(db, profile, cipher)
            if version != current["version"]:
                raise MemoryConflict("Saved facts changed. Refresh them before editing.")
            if not facts:
                db.execute("DELETE FROM saved_facts WHERE profile=?", (profile,))
                return {"version": "", "facts": []}
            plain = json.dumps(facts, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            payload = cipher.encrypt(plain)
            if len(payload) > _MAX_TOKEN:
                raise MemoryStoreError("Saved facts exceed the storage limit.")
            db.execute("INSERT OR REPLACE INTO saved_facts (profile,payload) VALUES (?,?)",
                       (profile, payload))
            return {"version": _version(payload), "facts": facts}
