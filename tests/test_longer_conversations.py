"""Adaptive chats can keep earlier user evidence without discarding the transcript."""
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from rei0.local_ai import LocalAIError, validate_messages
from research.standalone_eval.long_term_memory_trial import CHAT, COMPAT, TOTAL, Trial, server
from test_saved_memory_ui import BROWSER, PAGE


class LongerChatTests(unittest.TestCase):
    def test_adaptive_counts_users_even_in_non_alternating_histories(self):
        user = dict(role="user", content="Hello")
        reply = dict(role="assistant", content="Hi")
        full = [user, reply] * 23 + [user]
        self.assertEqual(validate_messages(full, mode="adaptive"), full)
        for invalid in (full + [reply, user], [user] * 25, [reply] * 47 + [user],
                        full[:-1] + [reply], [dict(role="system", content="Hello")] + full[1:]):
            with self.subTest(history=len(invalid)), self.assertRaises(LocalAIError):
                validate_messages(invalid, mode="adaptive")
        for mode in ("rei", "direct"):
            self.assertEqual(validate_messages(full[:13], mode=mode), full[:13])
            with self.assertRaises(LocalAIError):
                validate_messages(full[:15], mode=mode)

    def test_more_messages_keep_existing_character_limits(self):
        user = dict(role="user", content="🎈" * 3000)
        self.assertEqual(validate_messages([user] * 4, mode="adaptive"), [user] * 4)
        for invalid in ([user] * 4 + [dict(role="user", content="!")],
                        [dict(role="user", content="x" * 3001)]):
            with self.assertRaises(LocalAIError):
                validate_messages(invalid, mode="adaptive")

    def test_both_apis_replay_long_chats_with_saved_and_corrected_counts(self):
        trial = Trial()
        with TemporaryDirectory() as folder, server(Path(folder) / "memory.sqlite3") as trial.base:
            label = "bolts in the red box"
            saved = trial.profile(trial.primary, "save", version="", label=label, value="5")
            for path in (CHAT, COMPAT):
                history = []
                def ask(text, **checks):
                    return trial.ask(trial.primary, text, path=path, history=history, **checks)

                ask("The blue box has 8 bolts.", turns=[1])
                for i in range(1, 21):
                    ask("I added 1 bolt to the blue box.", phrase=f"{8+i} bolts", turns=range(1, 2*i+2, 2))
                ask("Correction: the blue box has 4 bolts.", turns=[43])
                ask("I added 2 bolts to the blue box.", turns=[43, 45])
                memory = ask(TOTAL, phrase="11 bolts", saved=[label], turns=[43, 45])
                self.assertEqual(len(history), 48)
                self.assertIn("= 11", memory["calculation"])
                extra = (dict(history=history, message=TOTAL) if path == CHAT else
                         dict(messages=history + [dict(role="user", content=TOTAL)]))
                trial.post(path, trial.primary, dict(mode="adaptive", **extra), expected=422)
                trial.post(path, trial.primary, dict(mode="adaptive", padding="x" * 25000), expected=413)
            self.assertEqual(trial.profile(trial.primary), saved)


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class LongerChatUITests(unittest.TestCase):
    def run_script(self, case):
        browser = BROWSER.replace("localStorage:storage, crypto", "localStorage:storage, crypto, TextEncoder")
        program = browser + "\n(async () => {\n" + case + "\n})().catch(e => {console.error(e);process.exitCode=1;});"
        p = subprocess.run(["node", "-e", program], input=PAGE.read_text(encoding="utf-8"),
                           text=True, capture_output=True, timeout=15)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_extended_chats_keep_source_links_and_clear_resets_capacity(self):
        self.run_script(r"""
        await load();
        const counter = fields['chat-limit'];
        for (let i = 0; i < 6; ++i) await chat();
        assert.match(counter.textContent, /6 of 24/);
        fields.mode.value = 'direct';
        fields.mode.listeners.change();
        assert.match(counter.textContent, /Switch to Adaptive/);
        const before = calls.length;
        await chat();
        assert.equal(calls.length, before);
        fields.mode.value = 'adaptive';
        fields.mode.listeners.change();
        for (let i = 6; i < 23; ++i) await chat();
        const item = await chat(undefined, local, {source_turns:[1, 45, 47, 49]});
        const links = item.querySelector('.memory-record').children[1].children.filter(n => n.tag === 'a');
        assert.deepEqual(links.map(n => n.href), ['#message-1', '#message-45', '#message-47']);
        assert.ok(links.every(link => fields.log.children.some(node => '#' + node.id === link.href)));
        assert.equal(calls.at(-1).body.history.length, 46);
        const atLimit = calls.length;
        await chat();
        assert.equal(calls.length, atLimit);
        assert.match(counter.textContent, /limit of 24/);
        assert.equal(fields.prompt.value, 'A test question');
        fields.clear.listeners.click();
        assert.match(counter.textContent, /0 of 24/);
        await chat();
        assert.equal(calls.at(-1).body.history.length, 0);
        assert.equal(fields.log.children.at(-2).id, 'message-1');
        """)

    def test_text_and_byte_limits_preserve_unsent_drafts(self):
        self.run_script(r"""
        await load();
        async function send(draft, reply) {
          fields.prompt.value = draft;
          fields.prompt.listeners.input();
          answer = {answer: reply};
          fields.form.listeners.submit({preventDefault() {}});
          await tick();
        }
        await send('a'.repeat(3000), 'b'.repeat(3000));
        await send('c'.repeat(3000), 'd'.repeat(2999));
        const before = calls.length;
        await send('hi', 'ignored');
        assert.equal(calls.length, before);
        assert.equal(fields.prompt.value, 'hi');
        assert.match(fields['chat-limit'].textContent, /Shorten/);
        await send('🎈', 'ok');
        assert.equal(calls.length, before + 1);
        fields.clear.listeners.click();
        await send('山'.repeat(3000), '水'.repeat(3000));
        const draft = '草'.repeat(3000), count = calls.length;
        await send(draft, 'ignored');
        assert.equal(calls.length, count);
        assert.equal(fields.prompt.value, draft);
        assert.match(textOf(fields.log.children.at(-1)), /25,000-byte/);
        """)
