"""Isolated local storage checks. No live profiles or model requests."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import os
import secrets
import sqlite3
import stat
import tempfile
import unittest

from rei0.memory_store import MemoryConflict, MemoryStore, MemoryStoreError


class SavedFactsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root / "private data" / "facts.sqlite3"
        self.store = MemoryStore(self.path)
        self.key = secrets.token_hex(32)
        self.facts = [{"label": "the meeting room", "value": "Cedar"},
                      {"label": "your project", "value": "Saison d’été"}]

    def test_persists_without_plaintext_or_key(self):
        self.assertEqual(self.store.read(self.key), {"version": "", "facts": []})
        first = self.store.update(self.key, "", self.facts)
        self.assertTrue(first["version"])
        self.assertEqual(first["facts"], self.facts)
        self.assertEqual(MemoryStore(self.path).read(self.key), first)
        raw = self.path.read_bytes()
        for text in [self.key, *(v for f in self.facts for v in f.values())]:
            self.assertNotIn(text.encode(), raw)
        self.assertNotIn(bytes.fromhex(self.key), raw)
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(self.path.parent.stat().st_mode), 0o700)

    def test_isolated_profiles_and_clear_removes_row(self):
        other = secrets.token_hex(32)
        first = self.store.update(self.key, "", self.facts)
        self.assertEqual(self.store.read(other)["facts"], [])
        second = self.store.update(other, "", self.facts[1:])
        with self.assertRaises(MemoryConflict):
            self.store.update(other, first["version"], [])
        empty = self.store.update(self.key, first["version"], [])
        self.assertEqual(empty, {"version": "", "facts": []})
        self.assertEqual(MemoryStore(self.path).read(self.key), empty)
        self.assertEqual(self.store.read(other), second)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM saved_facts").fetchone()[0], 1)
        with self.assertRaises(MemoryConflict):
            self.store.update(self.key, first["version"], self.facts)

    def test_stale_writer_cannot_revert_an_edit(self):
        first = self.store.update(self.key, "", self.facts)
        editor = MemoryStore(self.path)
        newer = editor.update(self.key, first["version"], self.facts)
        self.assertNotEqual(first["version"], newer["version"])
        for version in ("", first["version"]):
            with self.assertRaises(MemoryConflict):
                self.store.update(self.key, version, [])
        edited = self.store.update(self.key, newer["version"], self.facts[:1])
        self.assertEqual(editor.read(self.key), edited)

    def test_concurrent_writers_do_not_lose_updates(self):
        def write(fact):
            try:
                return self.store.update(self.key, "", [fact])
            except MemoryConflict:
                return None

        with ThreadPoolExecutor(max_workers=2) as executor:
            writes = list(executor.map(write, self.facts))
        self.assertEqual([w for w in writes if w], [self.store.read(self.key)])

    def test_rejects_missing_malformed_or_oversized_values(self):
        for key in ("", None, "f" * 63, "G" * 64, self.key + "\n", "<tag>"):
            with self.assertRaises(MemoryStoreError):
                self.store.read(key)
            with self.assertRaises(MemoryStoreError):
                self.store.update(key, "", self.facts)
        for facts in (None, {}, [None], self.facts[:1] * 33, [{"label": "name"}],
                      [{"label": "name", "value": "a", "history": "b"}],
                      [{"label": "name", "value": " "}], [{"label": 1, "value": "x"}],
                      [{"label": "x" * 145, "value": "y"}], [{"label": "x", "value": "y" * 161}],
                      [{"label": "name", "value": "\udfff"}]):
            with self.assertRaises(MemoryStoreError):
                self.store.update(self.key, "", facts)
        self.assertEqual(self.store.read(self.key)["facts"], [])
        version = ""
        for char in ("🍊", "\x00"):
            largest = [{"label": char * 144, "value": char * 160}] * 32
            version = self.store.update(self.key, version, largest)["version"]
            self.assertEqual(self.store.read(self.key)["facts"], largest)

    def test_corrupt_snapshot_cannot_be_overwritten(self):
        record = self.store.update(self.key, "", self.facts)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE saved_facts SET payload=?", (b"not a Fernet token",))
        with self.assertRaises(MemoryStoreError) as error:
            self.store.read(self.key)
        self.assertNotIn(self.key, str(error.exception))
        self.assertNotIn(str(self.path), str(error.exception))
        with self.assertRaises(MemoryStoreError):
            self.store.update(self.key, record["version"], [])
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT payload FROM saved_facts").fetchone()[0],
                             b"not a Fernet token")

    def test_missing_and_foreign_databases_fail_closed(self):
        self.path.unlink()
        with self.assertRaises(MemoryStoreError):
            self.store.read(self.key)
        self.assertFalse(self.path.exists())
        self.path.write_bytes(b"unrelated local data")
        self.path.chmod(0o600)
        for candidate in (self.path, self.path.parent, ":memory:", "file:memory?mode=memory"):
            with self.assertRaises(MemoryStoreError):
                MemoryStore(candidate)
        self.assertEqual(self.path.read_bytes(), b"unrelated local data")

    @unittest.skipIf(os.name == "nt", "POSIX file permissions and links")
    def test_rejects_links_and_unsafe_permissions_each_time(self):
        alias = self.root / "alias"
        alias.symlink_to(self.path)
        with self.assertRaises(MemoryStoreError):
            MemoryStore(alias)
        alias.unlink()
        alias.symlink_to(self.path.parent, target_is_directory=True)
        with self.assertRaises(MemoryStoreError):
            MemoryStore(alias / "new.db")
        self.assertFalse((self.path.parent / "new.db").exists())
        alias.unlink()
        os.link(self.path, alias)
        with self.assertRaises(MemoryStoreError):
            self.store.read(self.key)
        alias.unlink()
        self.path.chmod(0o644)
        with self.assertRaises(MemoryStoreError):
            self.store.update(self.key, "", self.facts)
        self.path.chmod(0o600)
        self.path.parent.chmod(0o777)
        with self.assertRaises(MemoryStoreError):
            self.store.read(self.key)
