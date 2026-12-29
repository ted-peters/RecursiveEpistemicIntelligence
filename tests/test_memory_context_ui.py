"""Check short follow-ups, their original requests and the separate sources of the counts."""
import json
import shutil
import subprocess
import unittest

from rei0.local_ai import StandaloneREI
from test_memory_choices_ui import CHOICES, PAGE


CONTEXT = CHOICES + r"""
const context = item => item.querySelector('.memory-context');
const links = node => node.children.filter(c => c.tag === 'a').map(c => [c.textContent, c.href]);
const pairInfo = {unit:'bolts', places:['red box','blue box'], question_turn:1, selection_turn:3};
const evidence = [fact(red,1), fact(blue,1)];
const continued = {pair_context:pairInfo, operation:'greater', status:'current', facts:evidence};
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class MemoryContextUITests(unittest.TestCase):
    def run_script(self, case):
        program = CONTEXT + "\n(async () => {\n" + case + "\n})().catch(e => {console.error(e);process.exitCode=1;});"
        proc = subprocess.run(["node", "-e", program], input=PAGE.read_text(encoding="utf-8"),
                              text=True, capture_output=True, timeout=15)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def replies(self, *messages):
        engine = StandaloneREI(lambda: self.fail("Unexpected model access"))
        history, transcript = [], []
        for message in messages:
            history.append(dict(role="user", content=message))
            result = engine.answer(history, mode="adaptive")
            self.assertEqual(result["audit"]["model_calls"], 0)
            history.append(dict(role="assistant", content=result["answer"]))
            transcript.append([message, result])
        return "const replies = " + json.dumps(transcript) + ";\n"

    def test_chain_uses_the_original_selection_and_distinct_sources(self):
        prompt = ("The red box has 4 bolts. The blue box has 9 bolts. The green box has 5 bolts. "
                  "How many bolts are in both boxes?")
        page = PAGE.read_text(encoding="utf-8")
        for phrase in (prompt, "Which has more?", "What’s the difference?"):
            self.assertIn(phrase, page)
        self.run_script(self.replies(prompt, "red box and blue box", "Which has more?", "What’s the difference?",
                                     "And together?") + r"""
        await load();
        const question = await submit(...replies[0]);
        assert.equal(context(question), undefined);
        const panel = choices(question);
        await click(panel, 'red box');
        await click(panel, 'blue box');
        assert.equal(fields.prompt.value, replies[1][0]);
        assert.equal(context(await submit(...replies[1])), undefined);
        const expected = ['max(4, 9) = 9', '9 − 4 = 5', '4 + 9 = 13'];
        for (const [i, reply] of replies.slice(2).entries()) {
          const item = await submit(...reply);
          assert.deepEqual(links(context(item)), [['Question in message 1','#message-1'],
                                                 ['Choice in message 3','#message-3']]);
          assert.equal(context(item).textContent, 'Following up on bolts in the red box and the blue box');
          assert.equal(choices(item), undefined);
          assert.equal(followup(item), undefined);
          assert.equal(rows(item).length, 0);
          const record = item.querySelector('.memory-record');
          assert.equal(record.querySelector('.calculation').textContent, expected[i]);
          assert.ok(!textOf(record).includes('green'));
          assert.deepEqual(links(group(record, 'p')), [['Message 1','#message-1']]);
          assert.equal(calls.at(-1).body.history.length, 4 + 2*i);
          assert.equal(calls.at(-1).body.message, reply[0]);
        }
        assert.equal(calls.filter(c => c.url === '/api/chat').length, replies.length);
        assert.equal(fields.prompt.value, '');
        assert.equal(data.size, 0);
        fields.clear.listeners.click();
        assert.ok(!textOf(fields.log).includes('Choice in message'));
        """)

    def test_direct_pair_preserves_order_and_has_only_a_question_link(self):
        self.run_script(self.replies("The red box has 4 bolts. The blue box has 9 bolts.",
                                     "How many bolts are in the blue and red boxes?", "Which has fewer?") + r"""
        await load();
        await submit(...replies[0]);
        await submit(...replies[1]);
        const item = await submit(...replies[2]);
        assert.equal(context(item).textContent, 'Following up on bolts in the blue box and the red box');
        assert.deepEqual(links(context(item)), [['Question in message 3','#message-3']]);
        assert.deepEqual(links(group(item.querySelector('.memory-record'), 'p')), [['Message 1','#message-1']]);
        """)

    def test_correction_changes_evidence_links_while_preserving_the_choice(self):
        self.run_script(self.replies("The red box has 4 bolts. The blue box has 9 bolts. The green box has 5 bolts.",
                                     "How many bolts are in both boxes?", "Red and blue.",
                                     "Correction: the blue box has 18 bolts.", "What's the difference?") + r"""
        await load();
        for (const reply of replies.slice(0,-1)) await submit(...reply);
        const item = await submit(...replies.at(-1));
        const record = item.querySelector('.memory-record');
        assert.deepEqual(links(context(item)), [['Question in message 3','#message-3'],
                                               ['Choice in message 5','#message-5']]);
        assert.deepEqual(links(group(record, 'p')), [['Message 1','#message-1'], ['Message 7','#message-7']]);
        assert.equal(record.querySelector('.calculation').textContent, '18 − 4 = 14');
        assert.equal(rows(item).length, 0);
        """)

    def test_stale_malformed_and_unrelated_references_never_render(self):
        self.run_script(r"""
        await load();
        assert.equal(context(await chat(undefined, local, continued)), undefined);
        assert.equal(context(await chat(undefined, local, continued)), undefined);
        assert.ok(context(await chat(undefined, local, continued)));
        for (const changes of [
            {question_turn:2}, {question_turn:'1'}, {question_turn:3}, {selection_turn:1}, {selection_turn:2},
            {selection_turn:999}, {selection_turn:null}, {selection_turn:'javascript:alert(1)'},
            {places:['red box','red box']}, {places:['blue box','green box']}, {places:['red box']},
            {places:['red box','<b>blue</b>']}, {places:'xx'}, {unit:'nuts'}, {unit:'<b>bolts</b>'}]) {
          const item = await chat(undefined, local, {...continued, pair_context:{...pairInfo,...changes}});
          assert.equal(context(item), undefined);
          assert.equal(item.querySelector('.body').textContent, 'A test response');
        }
        for (const facts of [null, [], [null, null], [...evidence, fact(lead,3)]]) {
          assert.equal(context(await chat(undefined, local, {...continued, facts})), undefined);
        }
        """)

    def test_only_local_adaptive_answers_identify_a_pair(self):
        self.run_script(r"""
        await load();
        await chat();
        await chat();
        for (const kind of ['model','assisted','fallback']) {
          assert.equal(context(await chat(undefined, {...local,kind}, continued)), undefined);
        }
        for (const mode of ['direct','rei','adaptive']) {
          fields.mode.value = mode;
          fields['ideological-understanding'].checked = mode === 'adaptive';
          assert.equal(context(await chat(undefined, local, continued)), undefined);
        }
        """)
