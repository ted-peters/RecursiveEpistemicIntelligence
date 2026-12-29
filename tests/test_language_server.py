"""Profile-scoped, opt-in language lessons through both Independent APIs."""
import http.client
import json
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from rei0.local_ai import StandaloneREI
from rei0.memory_store import MemoryConflict, MemoryStore
from rei0 import saved_language
from test_independent_server import CHAT, COMPAT, body
import test_saved_memory as saved


LANG = "/api/language"
WORD = [{"phrase": "huddle", "meaning": "meeting"}]
PAIR = [{"phrase": "tally 8 and 5", "meaning": "8 + 5"},
        {"phrase": "tally 3 and 7", "meaning": "3 + 7"}]
TEST = "tally 12 and 6"


class LanguageAPITests(unittest.TestCase):
    start = saved.MemoryAPITests.start
    call = saved.MemoryAPITests.call

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "private" / "saved.sqlite3"
        self.lessons = Path(str(self.path) + ".language.sqlite3")
        self.key = secrets.token_hex(32)
        self.other = {saved.KEY_HEADER: secrets.token_hex(32)}
        self.factory = Mock(side_effect=AssertionError("Unexpected model attempt"))
        self.engine = StandaloneREI(self.factory)
        self.addCleanup(self.factory.assert_not_called)
        self.port = self.start(memory_db=self.path, independent_only=True)

    def save(self, examples, version="", code=200, **options):
        return self.call(dict(action="save", version=version, examples=examples), code, path=LANG, **options)

    def listing(self, code=200, **options):
        return self.call(dict(action="list"), code, path=LANG, **options)

    def ask(self, path, question, *, mode=None, **options):
        data = body(path, question)
        if mode:
            data["mode"] = mode
        reply = self.call(data, path=path, **options)
        if path == CHAT:
            answer, audit = reply["answer"], reply["audit"]
        else:
            answer, audit = reply["choices"][0]["message"]["content"], reply["rei_audit"]
        self.assertEqual((audit["model_calls"], audit["model_reported_tokens"]), (0, 0))
        if mode != "adaptive":
            self.assertEqual(audit["independent"]["model_access"], "disabled")
        return answer, audit

    def test_only_explicit_save_creates_a_language_file(self):
        empty = dict(enabled=True, version="", rules=[])
        self.assertEqual(self.listing(), empty)
        self.assertEqual(self.listing(key=False), empty)
        self.ask(CHAT, 'When I say "huddle", I mean "meeting".')
        self.save(WORD, code=422, key=False)
        self.assertEqual(self.listing(), empty)
        self.assertFalse(self.lessons.exists())
        data = self.save(WORD)
        self.assertTrue(data["version"])
        self.assertEqual(data["rules"][0]["phrase"], "huddle")
        self.assertEqual(data["rules"][0]["meaning"], "meeting")
        self.assertEqual(data["rules"][0]["examples"], WORD)
        self.assertEqual(self.listing(), data)
        self.assertEqual(self.listing(key=False), empty)
        self.assertEqual(self.listing(headers=self.other), empty)
        self.assertEqual(self.call(dict(action="list"))["facts"], [])
        encrypted = self.lessons.read_bytes()
        for value in (self.key, "huddle", "meeting"):
            self.assertNotIn(value.encode(), encrypted)

    def test_pattern_survives_reopening_and_both_chat_interfaces_generalize(self):
        data = self.save(PAIR)
        self.assertEqual(data["rules"][0]["examples"], PAIR)
        self.port = self.start(memory_db=self.path, independent_only=True)
        self.assertEqual(self.listing(), data)
        for path in (CHAT, COMPAT):
            answer, audit = self.ask(path, TEST)
            self.assertEqual(answer, "18")
            self.assertEqual(audit["independent"]["status"], "answered")
            for options in ({"key": False}, {"headers": self.other}):
                self.assertNotEqual(self.ask(path, TEST, **options)[0], "18")
            self.assertNotIn("tally", json.dumps(self.ask(path, "23 + 11")))
        self.assertEqual(self.listing(), data)

    def test_saved_words_and_facts_have_independent_versions_and_deletion(self):
        facts = self.call(dict(action="save", version="", **saved.ROOM))
        word = self.save(WORD)
        both = self.save(PAIR, word["version"])
        self.assertEqual(self.call(dict(action="list")), facts)
        for path in (CHAT, COMPAT):
            answer, audit = self.ask(path, "Where is the huddle?")
            self.assertIn("Cedar", answer)
            self.assertNotIn("tally", json.dumps(audit))
        remaining = self.call(dict(action="delete", version=both["version"],
                                   phrase=both["rules"][1]["phrase"]), path=LANG)
        self.assertEqual(remaining["rules"], word["rules"])
        self.assertNotEqual(self.ask(CHAT, TEST)[0], "18")
        self.assertEqual(self.call(dict(action="clear", version=remaining["version"]), path=LANG)["rules"], [])
        self.assertEqual(self.call(dict(action="list")), facts)
        self.assertIn("Cedar", self.ask(CHAT, "Where is the meeting?")[0])
        self.assertNotIn("Cedar", self.ask(CHAT, "Where is the huddle?")[0])

    def test_profile_isolation_and_fact_clear(self):
        first = self.save(WORD)
        second = self.save(PAIR, headers=self.other)
        facts = self.call(dict(action="save", version="", **saved.ROOM))
        self.call(dict(action="clear", version=facts["version"]))
        self.assertEqual(self.listing(), first)
        self.assertEqual(self.listing(headers=self.other), second)
        self.call(dict(action="clear", version=first["version"]), path=LANG)
        self.assertEqual(self.listing(headers=self.other), second)
        self.assertEqual(self.ask(COMPAT, TEST, headers=self.other)[0], "18")

    def test_regular_preview_uses_lessons_only_in_independent_mode(self):
        self.save(PAIR)
        self.port = self.start(memory_db=self.path)
        for path in (CHAT, COMPAT):
            self.assertEqual(self.ask(path, TEST, mode="independent")[0], "18")
            with patch.object(saved_language.LanguageStore, "read", side_effect=AssertionError) as read:
                self.assertEqual(self.ask(path, "2 + 3", mode="adaptive")[0], "5")
                self.call(body(path, TEST, mode="independent", ideological_understanding=True), path=path)
                read.assert_not_called()

    def test_stale_versions_duplicate_lessons_and_missing_deletes_preserve_other_rules(self):
        first = self.save(WORD)
        second = self.save(PAIR, first["version"])
        self.save(WORD, first["version"], 409)
        self.call(dict(action="delete", version=first["version"], phrase="huddle"), 409, path=LANG)
        self.call(dict(action="clear", version=first["version"]), 409, path=LANG)
        self.call(dict(action="delete", version=second["version"], phrase="missing"), 409, path=LANG)
        self.save(WORD, second["version"], 422)
        self.save(PAIR, second["version"], 422)
        self.assertEqual(self.listing(), second)

    def test_examples_must_compile_and_contain_no_extra_data(self):
        pending = self.save(WORD)
        for invalid in (None, {}, [], [None], ["str"], PAIR[:1], WORD * 3, [dict(WORD[0], extra="private")],
                        [{"phrase": True, "meaning": "meeting"}], [{"phrase": "bad", "meaning": []}],
                        [{"phrase": "a" * 97, "meaning": "meeting"}], [{"phrase": "bad\ninput", "meaning": "meeting"}],
                        [{"phrase": "false", "meaning": "/origin secret"}],
                        [PAIR[0], dict(PAIR[1], meaning="3 - 7")]):
            with self.subTest(invalid=invalid):
                self.save(invalid, pending["version"], 422)
        for invalid in ({"action": []}, {"action": "edit"}, {"action": "list", "key": self.key},
                        {"action": "save", "rule": pending["rules"][0], "version": pending["version"]},
                        {"action": "clear", "version": pending["version"], "extra": 1}):
            self.call(invalid, 422, path=LANG)
        for path in (CHAT, COMPAT):
            self.call(body(path, TEST, language_rules=pending["rules"]), 422, path=path)
        self.assertEqual(self.listing(), pending)

    def test_normalized_question_and_overlapping_terms(self):
        saved_question = self.save([dict(phrase="Where do we gather?", meaning="Where is the meeting?")])
        self.assertEqual(saved_question["rules"][0]["phrase"], "where do we gather?")
        self.save([dict(phrase="gather", meaning="meeting")], saved_question["version"], 422)
        self.assertEqual(self.listing(), saved_question)
        reopened = self.start(memory_db=self.path)
        self.assertEqual(self.listing(port=reopened), saved_question)

    def test_another_writer_cannot_replace_a_newer_snapshot(self):
        self.save(WORD)
        stale_writer = saved_language.LanguageStore(self.path)
        stale = stale_writer.read(self.key)
        latest = self.save(PAIR, stale["version"])
        with self.assertRaises(MemoryConflict):
            stale_writer.update(self.key, stale["version"], [])
        self.assertEqual(self.listing(), latest)

    def test_disabled_invalid_key_and_cross_origin_requests(self):
        port = self.start(independent_only=True)
        self.assertFalse(self.listing(port=port)["enabled"])
        self.save(PAIR, code=422, port=port)
        self.listing(422, headers={saved.KEY_HEADER: "bad"})
        self.save(PAIR, code=422, headers={saved.KEY_HEADER: "bad"})
        for headers in ({"Host": "invalid.example"}, {"Origin": "https://example.org"},
                        {"Origin": f"http://localhost:{self.port}"}):
            self.listing(403, key=False, headers=headers)
            self.save(WORD, code=403, headers=headers)
        self.assertFalse(self.lessons.exists())

    def test_duplicate_profile_keys_are_rejected(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.putrequest("POST", LANG)
            for key in (self.key, self.other[saved.KEY_HEADER]):
                conn.putheader(saved.KEY_HEADER, key)
            conn.putheader("Content-Type", "application/json")
            raw = json.dumps({"action": "list"}).encode()
            conn.putheader("Content-Length", str(len(raw)))
            conn.endheaders(raw)
            response = conn.getresponse()
            self.assertEqual(response.status, 403)
            self.assertNotIn(self.key.encode(), response.read())
        finally:
            conn.close()

    def test_invalid_stored_examples_fail_closed_without_affecting_facts(self):
        facts = self.call(dict(action="save", version="", **saved.ROOM))
        snapshot = self.save(PAIR)
        store = MemoryStore(self.lessons)
        corrupt = store.update(self.key, snapshot["version"], [dict(label="next:invalid", value="meeting")])
        self.listing(422)
        self.save(WORD, corrupt["version"], 422)
        self.call(body(CHAT, TEST), 422, path=CHAT)
        self.assertEqual(self.call(dict(action="list")), facts)
        self.assertEqual(store.read(self.key), corrupt)
        self.assertEqual(self.listing(headers=self.other)["rules"], [])

    def test_saved_examples_are_revalidated_before_an_independent_chat(self):
        store = MemoryStore(self.lessons)
        store.update(self.key, "", [dict(label="start:huddle", value="/origin test")])
        self.listing(422)
        self.call(body(COMPAT, "Where is the huddle?"), 422, path=COMPAT)
        self.assertEqual(self.ask(CHAT, "3 + 2", key=False)[0], "5")

    def test_limit_applies_to_rules_and_preserves_the_last_accepted_snapshot(self):
        version = ""
        for suffix in "abcdefghijklmnop":
            examples = [dict(pair, phrase=pair["phrase"].replace("tally", "tally" + suffix)) for pair in PAIR]
            data = self.save(examples, version)
            version = data["version"]
        self.assertEqual(len(data["rules"]), 16)
        self.assertEqual(len(MemoryStore(self.lessons).read(self.key)["facts"]), 32)
        self.save(WORD, version, 422)
        self.assertEqual(self.listing(), data)


if __name__ == "__main__":
    unittest.main()
