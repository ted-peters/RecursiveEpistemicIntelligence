"""Opt-in saved facts through the same HTTP and local reasoning paths as the UI."""
import http.client
import json
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
import threading
import unittest

from rei0.local_ai import LocalAIError, StandaloneREI
from rei0.local_ai_server import make_server
from rei0.saved_memory import decode
from test_answer_source import Provider, turns


KEY_HEADER = "X-REI-Memory-Key"
ROOM = {"label": "the meeting room", "value": "Cedar"}
BLUE = {"label": "bolts in the blue box", "value": "8"}
COLOR = {"label": "your favorite color", "value": "teal"}


class MemoryAPITests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "private" / "saved.sqlite3"
        self.key = secrets.token_hex(32)
        self.engine = StandaloneREI(lambda: self.fail("Unexpected inference"))
        self.port = self.start(memory_db=self.path)

    def start(self, **kwargs):
        srv = make_server(self.engine, port=0, **kwargs)
        worker = threading.Thread(target=srv.serve_forever, args=(.02,), daemon=True)
        worker.start()
        self.addCleanup(srv.server_close)
        self.addCleanup(worker.join, 5)
        self.addCleanup(srv.shutdown)
        return srv.server_port

    def call(self, body, code=200, *, path="/api/memory", key=True, port=None, headers=None):
        port = port or self.port
        extra = {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{port}"}
        if key:
            extra[KEY_HEADER] = self.key
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn.request("POST", path, json.dumps(body), extra | (headers or {}))
            response = conn.getresponse()
            raw = response.read().decode()
            self.assertEqual(response.status, code)
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            self.assertNotIn(self.key, raw)
            return json.loads(raw)
        finally:
            conn.close()

    def test_save_needs_explicit_action_and_key(self):
        data = self.call({"message": "Remember that the meeting room is Cedar.", "mode": "adaptive"},
                         key=False, path="/api/chat")
        self.assertEqual(data["audit"]["conversation_memory"]["save_candidate"], ROOM)
        self.assertEqual(self.call({"action": "list"})["facts"], [])
        action = dict(action="save", version="", **ROOM)
        self.call(action, 422, key=False)
        snapshot = self.call(action)
        self.assertEqual(snapshot["facts"], [ROOM])
        self.assertEqual(self.call({"action": "list"}, key=False)["facts"], [])
        self.assertEqual(self.call({"action": "list"}, headers={KEY_HEADER: secrets.token_hex(32)})["facts"], [])
        self.call(dict(action, value="Maple", version=snapshot["version"]), 409)
        self.assertEqual(self.call({"action": "list"}), snapshot)

    def test_only_the_selected_field_is_returned_and_no_fake_turn(self):
        old = self.call(dict(action="save", version="", **COLOR))
        self.call(dict(action="save", version=old["version"], **ROOM))
        data = self.call({"mode": "adaptive", "message": "Where is the meeting?"}, path="/api/chat")
        self.assertIn("Cedar", data["answer"])
        self.assertNotIn("teal", json.dumps(data))
        audit = data["audit"]
        self.assertEqual(audit["provenance"]["label"], "REI · saved memory")
        record = audit["conversation_memory"]
        self.assertEqual((record["source_turns"], record["saved_sources"]), ([], [ROOM["label"]]))
        self.assertEqual(record["facts"][0]["entries"],
                         [dict(source="saved", turn=None, value="Cedar", state="current")])
        data = self.call({"mode": "adaptive", "message": "/origin Cedar"}, path="/api/chat")
        self.assertEqual(data["audit"]["observer"]["matches"], [])
        self.assertNotIn("conversation_memory", data["audit"])

    def test_mutations_require_the_latest_version_and_separate_request(self):
        first = self.call(dict(action="save", version="", **ROOM))
        second = self.call(dict(action="edit", label=ROOM["label"], value="Pine", version=first["version"]))
        for action in ("clear", "delete", "edit"):
            fields = {} if action == "clear" else dict(label=ROOM["label"])
            if action == "edit":
                fields.update(value="Beech")
            self.call(dict(action=action, version=first["version"], **fields), 409)
        self.call({"mode": "adaptive", "message": "Forget everything."}, path="/api/chat")
        self.call({"mode": "adaptive", "message": "Correct this", "action": "clear"}, 422, path="/api/chat")
        self.assertEqual(self.call({"action": "list"}), second)
        self.assertEqual(self.call(dict(action="clear", version=second["version"]))["facts"], [])

    def test_reject_malformed_or_unsupported_data(self):
        for body in ({"action": "list", "key": self.key}, {"action": []}, {"action": "edit"},
                     {"action": "save", "version": "", **ROOM, "history": []},
                     {"action": "save", "version": "", "label": "my password", "value": "private"},
                     {"action": "save", "version": "", **BLUE, "value": "three"},
                     {"action": "save", "version": "", **BLUE, "value": "-5"},
                     {"action": "save", "version": "", **ROOM, "value": False},
                     {"action": "save", "version": "", **ROOM, "value": "a\nsecond\nline"},
                     {"action": "save", "version": "", **ROOM, "value": "maybe Cedar"}):
            self.call(body, 422)
        self.call({"action": "list"}, 422, headers={KEY_HEADER: "bad"})
        self.assertEqual(self.call({"action": "list"})["facts"], [])

    def test_disabled_and_nonlocal_requests_cannot_enable_it(self):
        port = self.start()
        self.assertFalse(self.call({"action": "list"}, port=port)["enabled"])
        self.call(dict(action="save", version="", **ROOM), 422, port=port)
        with self.assertRaises(LocalAIError):
            make_server(self.engine, host="0.0.0.0", allow_remote_bind=True, port=0, memory_db=self.path)
        for headers in ({"Origin": "https://example.test"}, {"Origin": f"http://localhost:{self.port}"},
                        {"Host": "example.test"}):
            self.call(dict(action="save", version="", **ROOM), 403, headers=headers)
        self.assertEqual(self.call({"action": "list"})["facts"], [])


class SavedReasoningTests(unittest.TestCase):
    def local(self, saved, *messages):
        return StandaloneREI(lambda: self.fail("Unexpected inference")).answer(
            turns(*messages), mode="adaptive", saved_facts=decode(saved))

    def test_a_current_chat_can_override_then_conflict_without_changing_the_default(self):
        first = self.local([ROOM], "The meeting room is Birch.", "OK", "Where is the meeting?")
        self.assertEqual(first["answer"], "The meeting room is Birch.")
        self.assertEqual(first["audit"]["conversation_memory"]["saved_sources"], [])
        self.assertEqual(first["audit"]["conversation_memory"]["source_turns"], [1])
        later = self.local([ROOM], "The meeting room is Birch.", "OK", "The meeting room is Pine.")
        self.assertEqual(later["audit"]["conversation_memory"]["status"], "conflict")
        self.assertNotIn("Cedar", later["answer"])
        self.assertNotIn("save_candidate", later["audit"]["conversation_memory"])
        self.assertIn("Cedar", self.local([ROOM], "Where is the meeting?")["answer"])

    def test_dependent_counts_show_both_sources(self):
        data = self.local([BLUE], "I added 2 bolts to the blue box.", "OK", "The red box has 5 bolts.",
                          "OK", "How many bolts are in both boxes?")
        self.assertIn("15 bolts", data["answer"])
        memory = data["audit"]["conversation_memory"]
        self.assertEqual(memory["source_turns"], [1, 3])
        self.assertEqual(memory["saved_sources"], [BLUE["label"]])
        self.assertEqual(data["audit"]["provenance"]["label"], "REI · saved and chat memory")
        corrected = self.local([BLUE], "I added 2 bolts to the blue box.", "OK",
                               "Correction: the blue box has 1 bolt.", "OK", "How many bolts in the blue box?")
        self.assertEqual(corrected["audit"]["conversation_memory"]["saved_sources"], [])
        self.assertEqual(corrected["audit"]["conversation_memory"]["source_turns"], [3])

    def test_saved_other_units_are_not_extra_containers_in_this_chat(self):
        data = self.local([BLUE], "The red box has 7 nuts.", "OK", "The green box has 2 nuts.",
                          "OK", "How many nuts are in both boxes?")
        self.assertIn("9 nuts", data["answer"])
        self.assertNotIn("bolts", json.dumps(data))

    def test_unsupported_values_do_not_get_a_save_button(self):
        for text in ("Remember that my password is Sunshine.", "The blue box has some bolts.",
                     "Remember that the meeting room is uncertain."):
            memory = self.local([], text)["audit"]["conversation_memory"]
            self.assertNotIn("save_candidate", memory)

    def test_only_chat_facts_are_passed_to_the_writer(self):
        class Spy(Provider):
            def initial(self, question, **kwargs):
                self.prompts.append(question)
                return super().initial(question, **kwargs)

            def complete(self, **kwargs):
                self.prompts.append(kwargs["user"])
                return super().complete(**kwargs)

        for question in ("Write a note about our meeting.", "Analyze the plan."):
            spy = Spy("Text.")
            spy.prompts = []
            inputs = turns("What is my favorite color?", "Your favorite color is teal.",
                           "The meeting room is Pine.", "OK", question)
            result = StandaloneREI(lambda: spy).answer(inputs, mode="adaptive", saved_facts=decode([ROOM, COLOR]))
            self.assertTrue(spy.prompts)
            for prompt in spy.prompts:
                self.assertIn("Pine", prompt)
                self.assertNotRegex(prompt, "Cedar|teal|favorite color")
            self.assertNotRegex(json.dumps(result["audit"]), "teal|Cedar")
            self.assertEqual(result["audit"]["provenance"]["kind"], "model")

    def test_stored_values_are_not_prompts_or_facts_in_explicit_modes(self):
        for mode, option in (("direct", False), ("rei", False), ("adaptive", True)):
            spy = Provider()
            data = StandaloneREI(lambda: spy).answer(turns("What is my favorite color?"),
                                                      mode=mode, ideological_understanding=option,
                                                      saved_facts=decode([COLOR]))
            self.assertNotIn("conversation_memory", data["audit"])
            self.assertNotIn("teal", json.dumps(data))
