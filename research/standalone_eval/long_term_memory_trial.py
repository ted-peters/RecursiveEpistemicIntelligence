"""Offline test of saved facts across four independent REI server processes.

Run from the repository root with
python -m research.standalone_eval.long_term_memory_trial

Each process opens the same temporary database. No existing profiles, app
servers, Ollama instances or external services are required.
"""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from urllib.error import HTTPError, URLError
from urllib.request import build_opener, ProxyHandler, Request


ROOT = Path(__file__).resolve().parents[2]
HOST = "127.0.0.1"
CHAT = "/api/chat"
COMPAT = "/v1/chat/completions"
COLOR = "What is my favorite color?"
ROOM = "What is the meeting room?"
TOTAL = "How many bolts are in both boxes?"
HTTP = build_opener(ProxyHandler({}))


def check(ok, message):
    if not ok:
        raise AssertionError(message)


@contextmanager
def server(database):
    # Keep the model port reserved, with no listener. An unintended model
    # request will fail immediately without reaching an installed model.
    with socket.socket() as offline:
        offline.bind((HOST, 0))
        with socket.socket() as probe:
            probe.bind((HOST, 0))
            port = probe.getsockname()[1]
        base = f"http://{HOST}:{port}"
        env = dict(os.environ, REI_OLLAMA_URL=f"http://{HOST}:{offline.getsockname()[1]}",
                   REI_MODEL="offline-trial")
        command = [sys.executable, "-B", "-m", "rei0.local_ai_cli", "serve", "--host", HOST,
                   "--port", str(port), "--memory-db", str(database)]
        with subprocess.Popen(command, cwd=ROOT, env=env, stdout=subprocess.DEVNULL) as process:
            try:
                end = time.monotonic() + 12
                while time.monotonic() < end:
                    check(process.poll() is None, "Trial server exited before startup")
                    try:
                        with HTTP.open(base + "/health", timeout=1) as response:
                            check(json.load(response)["model"] == env["REI_MODEL"], "Wrong listener")
                        break
                    except (URLError, TimeoutError):
                        time.sleep(.05)
                else:
                    raise TimeoutError("Trial server failed to become ready")
                yield base
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()


class Trial:
    def __init__(self):
        self.primary = secrets.token_hex(32)
        self.other = secrets.token_hex(32)
        self.replies = {CHAT: 0, COMPAT: 0}
        self.changes = dict(save=0, edit=0, delete=0, clear=0)
        self.stale = 0
        self.launches = 0

    def post(self, path, key, body, expected=200):
        headers = {"Content-Type": "application/json", "Origin": self.base}
        if key:
            headers["X-REI-Memory-Key"] = key
        request = Request(self.base + path, json.dumps(body).encode(), headers)
        try:
            response = HTTP.open(request, timeout=5)
        except HTTPError as exc:
            response = exc
        with response:
            raw = response.read()
            check(response.status == expected, f"{path} returned {response.status}, expected {expected}")
            check(all(k.encode() not in raw for k in (self.primary, self.other)), "Key exposed in response")
            return json.loads(raw)

    def profile(self, key, action="list", *, stale=False, **fields):
        result = self.post("/api/memory", key, dict(action=action, **fields), 409 if stale else 200)
        if stale:
            check("error" in result, "Missing stale-write warning")
            self.stale += 1
            return
        check(result["enabled"] is True, "Local memory unavailable")
        if action != "list":
            self.changes[action] += 1
        return result

    def ask(self, key, text, *, path=CHAT, history=None, phrase="", status="current", saved=(), turns=()):
        prior = [] if history is None else history
        user = dict(role="user", content=text)
        if path == CHAT:
            body = dict(message=text, history=prior)
        else:
            body = dict(messages=prior + [user], model="rei-local")
        data = self.post(path, key, dict(mode="adaptive", **body))
        if path == CHAT:
            answer, audit = data["answer"], data["audit"]
        else:
            answer, audit = data["choices"][0]["message"]["content"], data["rei_audit"]
        check(audit["provenance"]["kind"] == "local" and
              audit["model_calls"] == audit["model_reported_tokens"] == 0, "Unexpected model activity")
        memory = audit["conversation_memory"]
        check(memory["status"] == status and answer and phrase.casefold() in answer.casefold(),
              f"Unexpected answer or status for {text}")
        check(sorted(memory.get("saved_sources", [])) == sorted(saved) and
              memory["source_turns"] == list(turns), f"Wrong source attribution for {text}")
        if status == "unknown":
            check(not any(v in json.dumps(data).casefold() for v in ("teal", "violet", "cedar", "plum", "friday")),
                  "A missing fact leaked a stored value")
        prior.extend([user, dict(role="assistant", content=answer)])
        self.replies[path] += 1
        return memory

    def select(self):
        state = self.profile(self.primary)
        check(state["version"] == "" and not state["facts"], "Initial store not empty")
        facts = []
        for statement, value in (("My favorite color is teal.", "teal"), ("The meeting room is Cedar.", "Cedar"),
                                 ("The blue box has 8 bolts.", "8"), ("The red box has 5 bolts.", "5")):
            # The UI creates the browser key on first save, not first chat.
            fact = self.ask(self.primary if facts else None, statement, turns=[1])["save_candidate"]
            check(fact["value"] == value and set(fact) == {"label", "value"}, "Incorrect save candidate")
            check(self.profile(self.primary) == state, "Chat changed persistent data without a save")
            state = self.profile(self.primary, "save", version=state["version"], **fact)
            facts.append(fact)
            check(len(state["facts"]) == len(facts) and all(f in state["facts"] for f in facts),
                  "Unexpected stored facts")
        self.color, self.room, self.blue, self.red = [f["label"] for f in facts]
        self.ask(self.primary, "Remember that the launch date is Friday.", turns=[1])
        self.before = state
        self.sibling = self.profile(self.other, "save", version="", label=self.color, value="plum")

    def recall(self):
        check(self.profile(self.primary) == self.before, "Selection changed after restart")
        check(not self.profile(None)["facts"], "Anonymous request returned facts")
        self.ask(self.primary, "What is the launch date?", status="unknown")
        for path in (CHAT, COMPAT):
            self.ask(None, COLOR, path=path, status="unknown")
            self.ask(self.other, COLOR, path=path, phrase="plum", saved=[self.color])
            memory = self.ask(self.primary, COLOR, path=path, phrase="teal", saved=[self.color])
            check(not memory.get("save_candidate"), "Recall proposed a duplicate fact")
            self.ask(self.primary, TOTAL, path=path, phrase="13 bolts", saved=[self.blue, self.red])
            chat = []
            self.ask(self.primary, "Correction: the blue box has 6 bolts.", path=path, history=chat, turns=[1])
            self.ask(self.primary, TOTAL, path=path, history=chat, phrase="11 bolts", turns=[1], saved=[self.red])
            # Adding to an earlier count depends on the saved operand too.
            chat = []
            self.ask(self.primary, "I added 2 bolts to the blue box.", path=path, history=chat,
                     phrase="10 bolts", turns=[1], saved=[self.blue])
            self.ask(self.primary, TOTAL, path=path, history=chat, phrase="15 bolts", turns=[1],
                     saved=[self.blue, self.red])
            chat = []
            self.ask(self.primary, "Forget the meeting room.", path=path, history=chat, status="withdrawn", turns=[1])
            self.ask(self.primary, ROOM, path=path, history=chat, status="withdrawn", turns=[1])
            self.ask(self.primary, ROOM, path=path, phrase="Cedar", saved=[self.room])
        check(self.profile(self.primary) == self.before, "A chat override modified the saved profile")
        edited = self.profile(self.primary, "edit", version=self.before["version"], label=self.color, value="violet")
        self.profile(self.primary, "delete", version=self.before["version"], label=self.room, stale=True)
        check(self.profile(self.primary) == edited, "Stale mutation changed the profile")
        self.after = self.profile(self.primary, "delete", version=edited["version"], label=self.room)

    def review(self):
        check(self.profile(self.primary) == self.after and len(self.after["facts"]) == 3,
              "Edit or deletion lost on restart")
        for path in (CHAT, COMPAT):
            self.ask(self.primary, COLOR, path=path, phrase="violet", saved=[self.color])
            self.ask(self.primary, ROOM, path=path, status="unknown")
            self.ask(self.primary, TOTAL, path=path, phrase="13 bolts", saved=[self.blue, self.red])
        check(not self.profile(self.primary, "clear", version=self.after["version"])["facts"], "Clear failed")

    def verify_clear(self):
        check(not self.profile(self.primary)["facts"], "Cleared facts restored on restart")
        check(self.profile(self.other) == self.sibling, "Clearing one profile changed another")
        for path in (CHAT, COMPAT):
            self.ask(self.primary, COLOR, path=path, status="unknown")
            self.ask(self.other, COLOR, path=path, phrase="plum", saved=[self.color])

    def run(self):
        with TemporaryDirectory() as root:
            for phase in (self.select, self.recall, self.review, self.verify_clear):
                with server(Path(root) / "memory.sqlite3") as self.base:
                    self.launches += 1
                    phase()
        return dict(launches=self.launches, restarts=self.launches - 1, profiles=2,
                    local_replies=self.replies, checked_replies=sum(self.replies.values()),
                    mutations=self.changes, stale_writes_rejected=self.stale, model_calls=0)


if __name__ == "__main__":
    print(json.dumps(Trial().run(), indent=2, sort_keys=True))
