"""Exercise combined Adaptive answers with the real page and an offline memory store."""
import json
import shutil
import subprocess
import unittest

from rei0.local_ai import StandaloneREI
from test_multi_fact_ui import MULTI, PAGE


COMBINED = MULTI + r"""
const blue = {label:'bolts in the blue box', value:'8'};
const red = {label:'bolts in the red box', value:'5'};
const fact = ({label, value}, turn) => ({label, status:'current',
  entries:[{turn, value, state:'current', ...(turn === null ? {source:'saved'} : {})}]});
const group = (panel, tag) => panel.children.find(n => n.tag === tag);
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class LearnAndReasonUITests(unittest.TestCase):
    def run_script(self, case):
        script = COMBINED + "\n(async () => {\n" + case + "\n})().catch(e => {console.error(e);process.exitCode=1;});"
        p = subprocess.run(["node", "-e", script], input=PAGE.read_text(encoding="utf-8"),
                           text=True, capture_output=True, timeout=15)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_explanation_is_visible_and_only_selected_input_can_be_saved(self):
        example = "The blue box has 8 bolts and the red box has 5 bolts. How many bolts are in the blue and red boxes?"
        result = StandaloneREI(lambda: self.fail("Unexpected model access")).answer(
            [dict(role="user", content=example)], mode="adaptive")
        self.assertIn("13 bolts", result["answer"])
        self.run_script("const [example, reply] = " + json.dumps([example, result]) + ";\n" + r"""
        await load();
        const pair = reply.audit.conversation_memory;
        fields.prompt.value = example;
        answer = reply;
        fields.form.listeners.submit({preventDefault() {}});
        await tick();
        const item = fields.log.children.at(-1);
        assert.equal(item.querySelector('.body').textContent, reply.answer);
        assert.equal(item.querySelector('.memory-explanation').textContent, pair.explanation);
        const panel = item.querySelector('.memory-record');
        assert.deepEqual(panel.children.filter(n => n.tag === 'h3').map(textOf),
                         ['Learned from this message', 'Used for this answer']);
        assert.equal(panel.querySelector('.calculation').textContent, '8 + 5 = 13');
        assert.equal(group(panel, 'p').children[0].href, '#message-1');
        assert.deepEqual(JSON.parse(item.children.at(-1).children[1].textContent).conversation_memory, pair);
        const options = rows(item);
        assert.equal(options.length, 2);
        checkDetail(options[0], blue);
        checkDetail(options[1], red);
        assert.equal(data.size, 0);
        await click(options[1], saveLabel);
        assert.deepEqual(profile.facts, [red]);
        await chat();
        assert.equal(calls.at(-1).body.history[1].content, reply.answer);
        """)

    def test_new_facts_are_separate_from_prior_chat_and_saved_sources(self):
        self.run_script(r"""
        await load();
        await chat(blue);
        const revised = fact(red, 3);
        revised.entries.unshift({turn:1, value:'2', state:'superseded', ended_turn:3});
        const green = {label:'bolts in the green box', value:'9'};
        const item = await chat(undefined, local, {
          learned:[revised, fact(office, 3)], source_turns:[1, 3], saved_sources:[green.label],
          facts:[fact(blue, 1), revised, fact(green, null)], save_candidates:[red, office]
        });
        const panel = item.querySelector('.memory-record');
        assert.deepEqual(group(panel, 'ul').children.map(textOf), ['bolts in the red box · 5', "mira's office · Birch"]);
        const used = textOf(group(panel, 'dl'));
        assert.ok(!used.includes('Birch'));
        assert.ok(used.includes('8 · Message 1 · Current'));
        assert.ok(used.includes('2 · Message 1 · Replaced in message 3'));
        assert.ok(used.includes('9 · Saved memory · Current'));
        assert.deepEqual(group(panel, 'p').children.filter(n => n.tag === 'a').map(n => n.href),
                         ['#message-1', '#message-3']);
        assert.equal(rows(item).length, 2);
        checkDetail(rows(item)[1], office);
        """)

    def test_conflicting_prior_and_computed_values_never_become_save_options(self):
        self.run_script(r"""
        await load();
        await chat(blue);
        const conflict = {label:office.label, status:'conflict', entries:[
          {turn:1, value:'Elm', state:'conflict'}, {turn:3, value:'Birch', state:'conflict'}]};
        const item = await chat(undefined, local, {
          learned:[fact(red, 3), conflict], facts:[fact(red, 3), fact(blue, 1)],
          save_candidates:[red, office, blue, {...red, value:'13'}, {label:'total', value:'13'}]
        });
        assert.match(textOf(group(item.querySelector('.memory-record'), 'ul')), /Birch · Conflicting/);
        assert.equal(rows(item).length, 1);
        checkDetail(rows(item)[0], red);
        assert.equal(data.size, 0);
        """)

    def test_render_as_text_even_without_saved_memory(self):
        self.run_script(r"""
        profile.enabled = false;
        await load();
        const literal = {label:'<i>name</i>', value:'<b>text</b>'};
        const item = await chat(undefined, local, {learned:[fact(literal, 1)], explanation:'<em>local</em>'});
        assert.equal(item.querySelector('.memory-explanation').textContent, '<em>local</em>');
        assert.equal(textOf(group(item.querySelector('.memory-record'), 'ul')), '<i>name</i> · <b>text</b>');
        const other = await chat(undefined, {...local, kind:'model'}, {
          learned:[fact(blue, 3)], save_candidates:[blue], explanation:'Untrusted'
        });
        assert.equal(other.querySelector('.memory-explanation'), undefined);
        assert.equal(rows(other).length, 0);
        """)
