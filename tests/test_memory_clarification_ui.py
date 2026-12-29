"""Exercise clarification links, history and per-turn saves through the actual page script."""
import json
import shutil
import subprocess
import unittest

from rei0.local_ai import StandaloneREI
from test_learn_and_reason_ui import COMBINED, PAGE


FOLLOWUP = COMBINED + r"""
const waiting = {status:'waiting', question_turn:1, missing:[red.label]};
const resolved = {status:'resolved', question_turn:1, missing:[]};
const followup = item => item.querySelector('.memory-followup');
async function submit(text, reply) {
  fields.prompt.value = text;
  answer = reply;
  fields.form.listeners.submit({preventDefault() {}});
  await tick();
  const item = fields.log.children.at(-1);
  assert.equal(item.querySelector('.body').textContent, reply.answer);
  return item;
}
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class ClarificationUITests(unittest.TestCase):
    def run_script(self, case):
        program = FOLLOWUP + "\n(async () => {\n" + case + "\n})().catch(e => {console.error(e);process.exitCode=1;});"
        proc = subprocess.run(["node", "-e", program], input=PAGE.read_text(encoding="utf-8"),
                              text=True, capture_output=True, timeout=15)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_missing_count_completes_without_repeating_the_question(self):
        prompt = "The blue box has 8 bolts. How many bolts are in the blue and red boxes?"
        detail = "5 bolts."
        engine = StandaloneREI(lambda: self.fail("Unexpected model access"))
        history = [dict(role="user", content=prompt)]
        question = engine.answer(history, mode="adaptive")
        self.assertIn("red box", question["answer"])
        history.extend([dict(role="assistant", content=question["answer"]), dict(role="user", content=detail)])
        result = engine.answer(history, mode="adaptive")
        self.assertIn("13 bolts", result["answer"])
        self.run_script("const [prompt, question, detail, result] = " +
                        json.dumps([prompt, question, detail, result]) + ";\n" + r"""
        await load();
        const firstReply = await submit(prompt, question);
        const original = fields.log.children.at(-2);
        const request = followup(firstReply);
        assert.equal(request.dataset.state, 'waiting');
        assert.equal(group(request, 'a').href, '#' + original.id);
        assert.match(textOf(request), /Reply with the missing detail/);
        assert.equal(rows(firstReply).length, 1);
        checkDetail(rows(firstReply)[0], blue);
        const finalReply = await submit(detail, result);
        const resolvedLink = followup(finalReply);
        assert.equal(request.querySelector('.reply-hint').hidden, true);
        assert.equal(group(request, 'a').href, '#' + original.id);
        assert.equal(firstReply.querySelector('.body').textContent, question.answer);
        assert.equal(resolvedLink.dataset.state, 'resolved');
        assert.equal(group(resolvedLink, 'a').href, '#message-1');
        assert.equal(textOf(resolvedLink), 'Answered your question in message 1');
        assert.equal(finalReply.querySelector('.memory-record').querySelector('.calculation').textContent, '8 + 5 = 13');
        assert.deepEqual(calls.at(-1).body.history, [
          {role:'user',content:prompt}, {role:'assistant',content:question.answer}
        ]);
        assert.equal(calls.at(-1).body.message, detail);
        assert.equal(rows(finalReply).length, 1);
        checkDetail(rows(finalReply)[0], red);
        assert.deepEqual(profile.facts, []);
        assert.equal(data.size, 0);
        await click(rows(finalReply)[0], saveLabel);
        assert.deepEqual(profile.facts, [red]);
        """)

    def test_intermediate_reply_links_to_the_question_after_earlier_turns(self):
        self.run_script(r"""
        profile.enabled = false;
        await load();
        await chat();
        const hints = [];
        for (const state of [waiting, waiting, resolved]) {
          const item = await chat(undefined, local, {clarification:{...state,question_turn:3}});
          const row = followup(item);
          assert.equal(row.dataset.state, state.status);
          assert.equal(group(row, 'a').href, '#message-3');
          assert.ok(textOf(row).includes('your question in message 3'));
          const hint = row.querySelector('.reply-hint');
          if (hint) hints.push(hint);
          assert.equal(hints.filter(h => !h.hidden).length, state.status === 'waiting' ? 1 : 0);
        }
        assert.equal(followup(await chat()), undefined);
        fields.clear.listeners.click();
        assert.ok(!textOf(fields.log).includes('message 3'));
        const next = await chat(undefined, local, {clarification:waiting});
        assert.equal(group(followup(next), 'a').href, '#message-1');
        """)

    def test_only_local_adaptive_replies_with_valid_user_turns_receive_links(self):
        self.run_script(r"""
        await load();
        for (const bad of [resolved, null, {}, {...waiting,status:'<b>waiting</b>'},
                           ...[0, 2, 1.5, 999, '1', 'javascript:alert(1)'].map(question_turn => ({...waiting,question_turn}))]) {
          assert.equal(followup(await chat(undefined, local, {clarification:bad})), undefined);
        }
        const memory = {clarification:{...waiting, missing:['<b>unsafe</b>']}};
        assert.ok(!textOf(followup(await chat(undefined, local, memory))).includes('<b>'));
        for (const kind of ['model', 'assisted', 'fallback']) {
          assert.equal(followup(await chat(undefined, {...local,kind}, memory)), undefined);
        }
        for (const mode of ['direct','rei','adaptive']) {
          fields.mode.value = mode;
          fields['ideological-understanding'].checked = mode === 'adaptive';
          assert.equal(followup(await chat(undefined, local, memory)), undefined);
        }
        """)

    def test_no_save_options_for_old_or_computed_values_on_resumption(self):
        self.run_script(r"""
        await load();
        await chat(undefined, local, {clarification:waiting});
        const invalid = {clarification:resolved, save_candidates:[red, blue, {label:'total',value:'13'}]};
        const item = await chat(undefined, local, {...invalid, facts:[fact(blue,1),fact(red,3)], learned:[fact(red,3)]});
        assert.equal(rows(item).length, 1);
        checkDetail(rows(item)[0], red);
        assert.equal(rows(await chat(undefined, local, invalid)).length, 0);
        assert.equal(data.size, 0);
        """)
