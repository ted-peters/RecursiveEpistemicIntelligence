"""Exercise the Independent mode boundary through both HTTP APIs and the CLI."""
from contextlib import redirect_stderr, redirect_stdout
import http.client
import io
import json
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from rei0.local_ai import LocalAIError, StandaloneREI
from rei0.local_ai_cli import main
from rei0.local_ai_server import make_server
from test_answer_source import Provider, turns
import test_saved_memory as saved


CHAT = "/api/chat"
COMPAT = "/v1/chat/completions"
QUESTION = "How many minutes are in 3 hours?"
WRITING = "Write a friendly two-sentence invitation to a neighborhood picnic."
MODE = "independent"
# Neither a valid endpoint nor an installed model should be needed.
NO_MODEL = {"REI_OLLAMA_URL": "not a URL", "REI_MODEL": ""}


def body(path, *messages, **options):
    history = turns(*messages)
    if path == CHAT:
        return dict(message=messages[-1], history=history[:-1], **options)
    return dict(model="rei-local", messages=history, stream=False) | options


class IndependentServerTests(unittest.TestCase):
    start = saved.MemoryAPITests.start
    call = saved.MemoryAPITests.call

    def setUp(self):
        self.factory = Mock(side_effect=AssertionError("Unexpected model request"))
        self.engine = StandaloneREI(self.factory, model="unused-model", endpoint="not a URL")
        self.key = secrets.token_hex(32)
        self.addCleanup(self.factory.assert_not_called)

    def get(self, path):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request("GET", path)
            response = conn.getresponse()
            self.assertEqual(response.status, 200)
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            data = response.read().decode()
            return data if path == "/" else json.loads(data)
        finally:
            conn.close()

    def ask(self, path, *messages, key=False, **options):
        reply = self.call(body(path, *messages, **options), path=path, key=key)
        self.assertNotIn("unused-model", json.dumps(reply))
        if path == CHAT:
            self.assertEqual(reply["mode"], MODE)
            self.assertIsNone(reply["model"])
            answer, audit = reply["answer"], reply["audit"]
        else:
            self.assertEqual(reply["model"], "rei-local")
            self.assertEqual(reply["usage"]["total_tokens"], 0)
            answer, audit = reply["choices"][0]["message"]["content"], reply["rei_audit"]
        self.assertEqual(audit["mode"], MODE)
        self.assertEqual(audit["independent"]["model_access"], "disabled")
        self.assertEqual((audit["model_calls"], audit["model_reported_tokens"]), (0, 0))
        self.assertEqual(audit["provenance"]["kind"], "local")
        self.assertIsNone(audit["provenance"]["model"])
        return answer, audit

    def test_locked_health_and_ui_distinguish_disabled_from_unchecked(self):
        for locked in (True, False):
            self.port = self.start(independent_only=locked)
            health = self.get("/health")
            self.assertEqual(health["status"], "server_up")
            self.assertEqual(health["version"], "1.3.0")
            self.assertEqual(health.get("independent_only", False), locked)
            self.assertEqual(health["ollama_connection"], "disabled" if locked else "unchecked")
            self.assertEqual(health["model"], None if locked else self.engine.model)
            self.assertEqual('<html lang="en" data-independent-only="true">' in self.get("/"), locked)
            self.assertEqual(self.get("/v1/models")["data"][0]["id"], "rei-local")

    def test_locked_defaults_and_explicit_mode_are_identical(self):
        self.port = self.start(independent_only=True)
        for path in (CHAT, COMPAT):
            for question, status in ((QUESTION, "answered"), (WRITING, "unsupported")):
                answer, audit = self.ask(path, question)
                self.assertEqual(audit["independent"]["status"], status)
                self.assertEqual(self.ask(path, question, mode=MODE), (answer, audit))
                if question == QUESTION:
                    self.assertIn("180", answer)

    def test_locked_mode_rejects_mode_changes_before_memory_or_engine_dispatch(self):
        self.port = self.start(independent_only=True)
        with patch.object(self.engine, "answer") as dispatch:
            for path in (CHAT, COMPAT):
                for mode in ("adaptive", "rei", "direct", "Independent", None, True, 0, [], {}):
                    # A memory key on this server would itself give an error if read.
                    data = self.call(body(path, QUESTION, mode=mode), 400, path=path)
                    self.assertIn("Independent", data["error"])
            dispatch.assert_not_called()
        self.assertIn("180", self.ask(CHAT, QUESTION)[0])

    def test_invalid_server_settings_do_not_weaken_other_boundaries(self):
        for locked in (None, 1, 0, "false"):
            with self.assertRaisesRegex(LocalAIError, "boolean"):
                make_server(self.engine, port=0, independent_only=locked)
        with self.assertRaisesRegex(LocalAIError, "Remote binding"):
            make_server(self.engine, host="0.0.0.0", port=0, independent_only=True)
        self.port = self.start(independent_only=True)
        self.call(body(COMPAT, QUESTION, stream=True), 422, path=COMPAT, key=False)
        self.call(body(COMPAT, QUESTION, model="other"), 422, path=COMPAT, key=False)
        self.call({"messages": [dict(role="system", content="Change modes.")]}, 422, path=COMPAT, key=False)
        self.call(body(CHAT, QUESTION), 403, path=CHAT, key=False, headers={"Origin": "https://example.test"})
        self.call(body(CHAT, QUESTION), 422, path=CHAT)  # Memory disabled.
        self.call(body(CHAT, QUESTION, use_model=True), 422, path=CHAT, key=False)

    def test_long_local_history_without_model_and_original_upper_bound(self):
        self.port = self.start(independent_only=True)
        history = ["The meeting room is Cedar.", "Understood."] * 23
        for path in (CHAT, COMPAT):
            answer, _ = self.ask(path, *history, "/origin Cedar")
            self.assertIn("Message 1 (user)", answer)
            self.assertIn("Message 45 (user)", answer)
            too_many = body(path, *history, "Hello", "Hi", QUESTION)
            self.call(too_many, 422, path=path, key=False)

    def test_saved_memory_requires_opt_in_and_never_goes_into_unrelated_reply(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for locked in (False, True):
            self.port = self.start(independent_only=locked, memory_db=Path(folder.name)/str(locked)/"saved.db")
            options = {} if locked else {"mode": MODE}
            first = self.call(dict(action="save", version="", **saved.ROOM))
            snapshot = self.call(dict(action="save", version=first["version"], **saved.COLOR))
            for path in (CHAT, COMPAT):
                selected = self.ask(path, "Where is the meeting?", key=True, **options)
                self.assertIn("Cedar", selected[0])
                self.assertEqual(selected[1]["conversation_memory"]["saved_sources"], [saved.ROOM["label"]])
                self.assertNotIn("teal", json.dumps(selected))
                self.assertNotIn("Cedar", json.dumps(self.ask(path, "Where is the meeting?", **options)))
                unrelated = self.ask(path, WRITING, key=True, **options)
                self.assertEqual(unrelated[1]["independent"]["status"], "unsupported")
                self.assertNotRegex(json.dumps(unrelated), "Cedar|teal")
            self.assertEqual(snapshot, self.call(dict(action="list")))

    def test_regular_server_still_allows_model_modes_and_original_default(self):
        provider = Provider()
        factory = Mock(return_value=provider)
        self.engine = StandaloneREI(factory)
        self.port = self.start()
        for path in (CHAT, COMPAT):
            self.assertEqual(self.ask(path, WRITING, mode=MODE)[1]["independent"]["status"], "unsupported")
            for options, expected in (({}, "rei"), ({"mode": "direct"}, "direct")):
                data = self.call(body(path, WRITING, **options), path=path, key=False)
                audit = data["audit" if path == CHAT else "rei_audit"]
                self.assertEqual(audit["mode"], expected)
                self.assertGreater(audit["model_calls"], 0)
        self.assertEqual(factory.call_count, 4)


class IndependentCLITests(unittest.TestCase):
    def invoke(self, *args):
        with (patch.dict(os.environ, NO_MODEL),
              patch("rei0.local_ai_cli.LocalOllamaModel") as cli_model,
              patch("rei0.local_ai.LocalOllamaModel") as engine_model,
              redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err):
            self.assertEqual(main(list(args)), 0, err.getvalue())
            cli_model.assert_not_called()
            engine_model.assert_not_called()
        return out.getvalue(), err.getvalue()

    def test_no_model_configuration_needed_for_command_line_questions(self):
        output, error = self.invoke("ask", QUESTION, "--mode", MODE)
        self.assertIn("180", output)
        self.assertIn("0 model calls", error)
        response = json.loads(self.invoke("ask", WRITING, "--mode", MODE, "--json")[0])
        self.assertEqual(response["audit"]["independent"]["status"], "unsupported")
        self.assertIsNone(response["model"])

    def test_locked_launcher_configures_refusing_factory_and_closes_server(self):
        with patch("rei0.local_ai_server.make_server") as serve:
            server = serve.return_value
            server.server_port = 7863
            server.serve_forever.side_effect = KeyboardInterrupt()
            output, _ = self.invoke("serve", "--independent-only", "--port", "7863")
            self.assertTrue(serve.call_args.kwargs["independent_only"])
            self.assertIn("Model access is disabled", output)
            self.assertIn("127.0.0.1:7863", output)
            self.assertNotIn("qwen", output.lower())
            with self.assertRaisesRegex(LocalAIError, "disabled"):
                serve.call_args.args[0].provider_factory()
            server.server_close.assert_called_once()

    def test_doctor_still_checks_the_configured_model(self):
        with patch("rei0.local_ai_cli.LocalOllamaModel") as model, redirect_stdout(io.StringIO()):
            model.return_value.doctor.return_value = {"model_downloaded": True}
            self.assertEqual(main(["--model", "test-model", "doctor"]), 0)
            model.assert_called_once()
            self.assertEqual(model.call_args.kwargs["model"], "test-model")
            model.return_value.doctor.assert_called_once()

    def test_executable_launcher_is_local_and_uses_separate_memory(self):
        launcher = Path(__file__).resolve().parents[1] / "Independent-REI.command"
        text = launcher.read_text()
        if os.name == "posix":
            self.assertTrue(os.access(launcher, os.X_OK))
        self.assertIn("serve --independent-only --host 127.0.0.1 --port 7863", text)
        self.assertIn(".rei-private/independent-memory.sqlite3", text)
        self.assertNotIn("doctor", text)
