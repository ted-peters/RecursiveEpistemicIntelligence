"""Read the actual chat script and exercise memory disclosures, entirely offline."""
import shutil
import subprocess
import unittest

from test_transparency_ui import HARNESS, PAGE


CHAT = HARNESS + r"""
const textOf = node => node.textContent + node.children.map(textOf).join('');
async function send(message, memory) {
  fields.prompt.value = message;
  incoming = {answer: 'OK', audit: {conversation_memory: memory}};
  fields.form.listeners.submit({preventDefault() {}});
  await new Promise(resolve => setImmediate(resolve));
  return fields.log.children.at(-1);
}
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class MemoryUITests(unittest.TestCase):
    def check_script(self, instructions):
        script = CHAT + "\n(async () => {\n" + instructions + "\n})().catch(e => {console.error(e);process.exitCode=1;});"
        process = subprocess.run(["node", "-e", script], input=PAGE.read_text(encoding="utf-8"),
                                 text=True, capture_output=True, timeout=15)
        self.assertEqual(process.returncode, 0, process.stderr)

    def test_correction_history_calculation_and_message_links(self):
        self.check_script(r"""
        await send('Remember that the blue box has 8 bolts.');
        await send('The red box has 2 bolts.');
        await send('Correction, the blue box has 6 bolts.');
        const memory = {operation: 'sum', status: 'current', source_turns: [3, 5],
                        calculation: '6 + 2 = 8', facts: [
          {label: 'Blue box · bolts', status: 'current', entries: [
            {turn: 1, state: 'superseded', value: '8', ended_turn: 5},
            {turn: 5, state: 'current', value: '6'}
          ]},
          {label: 'Red box · bolts', status: 'current', entries: [
            {turn: 3, state: 'current', value: '2'}
          ]}
        ]};
        const item = await send('How many bolts in total?', memory);
        const panel = item.querySelector('.memory-record');
        assert.equal(panel.tag, 'details');
        assert.equal(panel.children[0].tag, 'summary');
        assert.equal(panel.children[0].textContent, 'Memory for this reply');
        const links = panel.children[1].children.filter(n => n.tag === 'a');
        assert.deepEqual(links.map(n => n.href), ['#message-3', '#message-5']);
        assert.deepEqual(links.map(n => fields.log.children.find(el => '#' + el.id === n.href)
          .querySelector('.body').textContent), ['The red box has 2 bolts.', 'Correction, the blue box has 6 bolts.']);
        for (const phrase of ['Blue box · bolts', '8 · Message 1 · Replaced in message 5',
                              '6 · Message 5 · Current', 'Red box · bolts', '6 + 2 = 8']) {
          assert.ok(textOf(panel).includes(phrase));
        }
        assert.ok(item.querySelector('.origin-record'));
        assert.deepEqual(JSON.parse(item.children.at(-1).children[1].textContent).conversation_memory, memory);
        """)

    def test_conflicts_withdrawals_and_unknowns_are_explicit(self):
        self.check_script(r"""
        await send('The red box has 0 bolts.');
        const conflict = {source_turns: [1, 3], facts: [{label: 'Red box', status: 'conflict', entries: [
          {turn: 1, value: '0', state: 'conflict'}, {turn: 3, value: '2', state: 'conflict'}
        ]}]};
        const item = await send('The red box has 2 bolts.', conflict);
        const text = textOf(item.querySelector('.memory-record'));
        assert.ok(text.includes('0 · Message 1 · Conflicting'));
        assert.ok(text.includes('2 · Message 3 · Conflicting'));
        const changed = await send('Withdraw the counts.', {source_turns: [5], facts: [
          {label: 'Red box', status: 'withdrawn', entries: [
            {turn: 1, value: '0', state: 'withdrawn', ended_turn: 5},
            {turn: 3, value: '2', state: 'withdrawn', ended_turn: 5}
          ]}, {label: 'Green box', status: 'unknown', entries: []}
        ]});
        const latest = textOf(changed.querySelector('.memory-record'));
        assert.ok(latest.includes('Withdrawn in message 5'));
        assert.ok(latest.includes('Unknown'));
        assert.ok(!latest.includes('Current'));
        """)

    def test_memory_is_per_reply_and_clear_restarts_message_numbers(self):
        self.check_script(r"""
        fields.mode.value = 'adaptive';
        const memory = {source_turns: [1], facts: [
          {label: 'Blue box', status: 'current', entries: [{turn: 1, value: '8', state: 'current'}]}
        ]};
        await send('Remember that the blue box has 8 bolts.', memory);
        const next = await send('New question');
        assert.equal(next.querySelector('.memory-record'), undefined);
        assert.equal(fields.log.children.at(-2).id, 'message-3');
        for (let i = 0; i < 22; ++i) await send('Question ' + i);
        assert.ok(textOf(await send('Question 25')).includes('limit of 24'));
        fields.clear.listeners.click();
        assert.ok(!textOf(fields.log).includes('Blue box'));
        const first = await send('What do you remember?', {facts: [], source_turns: []});
        assert.equal(fields.log.children.at(-2).id, 'message-1');
        assert.ok(textOf(first.querySelector('.memory-record')).includes('No facts selected'));
        """)

    def test_plain_text_and_only_valid_user_message_links(self):
        self.check_script(r"""
        const item = await send('An example', {source_turns: [1, 2, 999, 'javascript:alert(1)'], facts: [
          {label: '<i>Label</i>', status: 'current', entries: [
            {turn: 1, state: 'current', value: '<b>value</b>'}
          ]}
        ]});
        const panel = item.querySelector('.memory-record');
        assert.ok(textOf(panel).includes('<i>Label</i>'));
        assert.ok(textOf(panel).includes('<b>value</b>'));
        assert.deepEqual(panel.children[1].children.map(n => n.href), ['#message-1']);
        """)
