"""Check the local network controls and comparisons through the real page script."""
import shutil
import unittest

import test_language_ui as teaching


TRAIN = "/neural train"
PREDICT = "/neural combine 14 with 9"
TEST = "/neural test"
RESET = "/neural reset"

NEURAL = r"""
const networkPanel = () => fields['neural-panel'];
const networkButtons = () => fields['neural-samples'];
const networkActions = item => item.querySelector('.neural-actions');
const networkRecord = item => item.querySelector('.neural-record');
const train = 'Train network', test = 'Compare with rules', predict = 'Try a prediction', reset = 'Reset network';
function checkNetwork(item, state='Answered') {
  const header = item.querySelector('.role');
  assert.equal(header.querySelector('.source').dataset.kind,'local');
  assert.equal(header.querySelector('.usage').textContent,'0 language model calls · 0 reported tokens');
  assert.equal(header.querySelector('.independent-status').textContent,'Independent · ' + state);
  for (const name of ['save-option', 'generation-actions', 'experiment-actions', 'memory-record']) {
    assert.equal(item.querySelector('.'+name), undefined);
  }
  assert.equal(calls.at(-1).url,'/api/chat');
  assert.equal(calls.at(-1).headers[keyHeader],undefined);
  assert.deepEqual(calls.at(-1).body.timer_wording,{});
  assert.equal(calls.at(-1).body.mode,'independent');
  assert.equal(networkPanel().open,false);
  checkIndependent();
}
function checkTable(item, report) {
  checkNetwork(item);
  const record = networkRecord(item);
  assert.equal(record.role, 'group');
  const {training, evaluation} = report;
  const {rows, total} = evaluation;
  const arithmetic = rows.filter(r=>r.expected);
  const [title, note, ...blocks] = record.children;
  assert.ok(textOf(title).includes('Network ' + arithmetic.filter(r=>r.neural_ok).length + '/' + arithmetic.length));
  assert.ok(textOf(title).includes('Rules ' + arithmetic.filter(r=>r.rules_ok).length + '/' + arithmetic.length));
  assert.match(textOf(note), /correct decline/);
  const wrong = rows.find(r=>r.neural && !r.neural_ok);
  if (wrong) {
    const example = textOf(blocks.shift());
    assert.ok(example.includes('mistake'));
    for (const term of [wrong.prompt, wrong.neural, wrong.expected || 'declined']) assert.ok(example.includes(term));
  }
  const details = blocks.pop();
  assert.ok(textOf(details).includes(training.epochs + ' passes'));
  assert.ok(textOf(details).includes(training.initial_loss.toFixed(4)));
  assert.ok(textOf(details).includes(training.final_loss.toFixed(4)));
  assert.equal(blocks.length, 3);
  const seen = new Set();
  for (const section of blocks) {
    assert.equal(section.tag,'details');
    const [summary, table] = section.children;
    assert.equal(summary.tag,'summary');
    const [head, ...items] = table.children;
    assert.deepEqual(head.children[0].children.map(textOf), ['Expected', 'Network', 'Rules']);
    for (const item of items) {
      const [question, values] = item.children;
      const prompt = textOf(question);
      assert.ok(!seen.has(prompt));
      seen.add(prompt);
      const row = rows.find(r=>r.prompt === prompt);
      assert.ok(textOf(summary).toLowerCase().includes(row.group));
      assert.deepEqual(values.children.map(c=>c.textContent),
                       [row.expected || 'Decline', row.neural || 'Declined', row.rules || 'Declined']);
      const decisions = values.children.slice(1).map(c=>c.children[0]);
      assert.deepEqual(decisions.map(d=>d.dataset.match), [String(row.neural_ok), String(row.rules_ok)]);
      assert.deepEqual(decisions.map(textOf), [row.neural_ok, row.rules_ok].map(ok=>ok ? 'Match' : 'Miss'));
    }
  }
  assert.equal(seen.size,total);
}
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class NeuralUITests(unittest.TestCase):
    def run_ui(self, case, *messages):
        teaching.LanguageUITests.run_script(self, NEURAL + case, *messages)

    def test_independent_panel_only_fills_reviewable_drafts(self):
        page = teaching.PAGE.read_text(encoding="utf-8")
        self.assertIn("<summary>Train a local neural network</summary>", page)
        self.assertIn("Training excludes your chat, lessons and saved facts.", page)
        self.run_ui(r"""
        await openPage();
        assert.ok(networkPanel().hidden);
        await click(networkButtons(),train);
        assert.equal(fields.prompt.value || '', '');
        choose('independent');
        assert.equal(networkPanel().hidden,false);
        assert.equal(button(networkButtons(),train).type, 'button');
        for (const label of [test,predict,reset]) {
          assert.ok(button(networkButtons(),label).hidden);
          await click(networkButtons(),label);
          assert.equal(fields.prompt.value || '', '');
        }
        type('Private draft');
        await click(networkButtons(),train);
        assert.equal(fields.prompt.value, 'Private draft');
        type('');
        await click(networkButtons(),train);
        assert.equal(fields.prompt.value,'/neural train');
        type('');
        networkPanel().open = true;
        choose('direct');
        assert.ok(networkPanel().hidden);
        assert.equal(networkPanel().open,false);
        assert.deepEqual(calls.map(c=>c.url),['/api/memory']);
        checkNoStorage();
        """)

    def test_train_test_predict_reset_and_clear(self):
        self.run_ui(r"""
        await fresh();
        const before = calls.length;
        networkPanel().open = true;
        await click(networkButtons(),train);
        assert.equal(calls.length,before);
        const trained = await submit(fields.prompt.value,replies[0][1]);
        checkTable(trained,replies[0][1].audit.neural);
        assert.match(textOf(fields['neural-hint']),/Ready in this chat/);
        for (const label of [test,predict,reset]) assert.equal(button(networkButtons(),label).hidden,false);
        const more = networkActions(trained);
        await click(more,test);
        assert.equal(fields.prompt.value,replies[1][0]);
        assert.equal(calls.length,before + 1);
        const tested = await submit(fields.prompt.value,replies[1][1]);
        checkTable(tested,replies[1][1].audit.neural);
        assert.ok(more.hidden);
        assert.ok(networkRecord(trained));
        await click(networkActions(tested),predict);
        assert.equal(fields.prompt.value,replies[2][0]);
        const result = await submit(fields.prompt.value,replies[2][1]);
        checkNetwork(result);
        const suggestion = replies[2][1].audit.neural;
        assert.equal(suggestion.status,'suggested');
        assert.ok(textOf(networkRecord(result)).includes(suggestion.expression + ' → ' + suggestion.value));
        assert.ok(textOf(networkRecord(result)).includes(suggestion.score.toFixed(3)));
        assert.match(textOf(networkRecord(result)), /can still be wrong/);
        assert.match(textOf(networkRecord(result)), /Rules/);
        await click(networkButtons(),reset);
        assert.equal(fields.prompt.value,replies[3][0]);
        const ended = await submit(fields.prompt.value,replies[3][1]);
        checkNetwork(ended);
        assert.equal(networkRecord(ended),undefined);
        assert.ok(button(networkButtons(),predict).hidden);
        await click(networkActions(ended),train);
        assert.equal(fields.prompt.value,replies[0][0]);
        checkTable(await submit(...replies[0]),replies[0][1].audit.neural);
        fields.clear.listeners.click();
        assert.ok(button(networkButtons(),predict).hidden);
        assert.equal(fields.prompt.value,'');
        assert.equal(fields.log.children.length,1);
        checkNoStorage();
        """, TRAIN, TEST, PREDICT, RESET)

    def test_requires_training_declines_and_ordinary_replies_stay_separate(self):
        self.run_ui(r"""
        await fresh();
        const inactive = await submit(...replies[0]);
        checkNetwork(inactive,'Needs input');
        assert.equal(networkRecord(inactive),undefined);
        await click(networkActions(inactive),train);
        assert.equal(fields.prompt.value,replies[1][0]);
        await submit(...replies[1]);
        const declined = await submit(...replies[2]);
        checkNetwork(declined,'Needs input');
        assert.equal(networkRecord(declined),undefined);
        await click(networkActions(declined),predict);
        assert.equal(fields.prompt.value,'/neural combine 14 with 9');
        type(replies[3][0]);
        const reply = await submit(fields.prompt.value,replies[3][1]);
        const record = textOf(networkRecord(reply));
        assert.ok(record.includes("Rules · 14 + 9 → 23"));
        const normal = await submit(...replies[4]);
        checkReply(normal, 'Answered');
        assert.equal(networkRecord(normal),undefined);
        assert.equal(networkActions(normal),undefined);
        assert.ok(networkActions(reply).hidden);
        assert.ok(normal.querySelector('.generation-actions'));
        checkNoStorage();
        """, TEST, TRAIN, "/neural add 17", "/neural Add 14 and 9", "14 + 9")

    def test_private_profile_key_is_omitted_without_changing_ordinary_memory(self):
        self.run_ui(r"""
        await fresh();
        await click(rows(await submit(...replies[0]))[0],saveLabel);
        assert.equal(data.get(keyName),fixtureKey);
        const saved = JSON.stringify(profile);
        const count = calls.length;
        checkNetwork(await submit(...replies[1]));
        checkNetwork(await submit(...replies[2]));
        assert.equal(calls.length,count+2);
        checkReply(await submit(...replies[3]),'Answered');
        assert.equal(calls.at(-1).headers[keyHeader],fixtureKey);
        assert.equal(JSON.stringify(profile),saved);
        assert.deepEqual([...data],[[keyName,fixtureKey]]);
        """, "The meeting is in Birch.", TRAIN, PREDICT, "Where is the meeting?")

    def test_invalid_comparisons_and_unrelated_commands_have_no_controls(self):
        self.run_ui(r"""
        await fresh();
        const [prompt,reply] = replies[0], report = reply.audit.neural;
        const {training,evaluation} = report;
        const firstCase = evaluation.rows[0];
        const badRow = patch => ({evaluation:{...evaluation, rows:[{...firstCase,...patch},...evaluation.rows.slice(1)]}});
        for (const invalid of [
          {active:false},{action:'test'},{status:'tested'},
          {training:{...training,epochs:0}}, {training:{...training,initial_loss:Infinity}},
          {evaluation:{...evaluation,neural_correct:-1}},{evaluation:{...evaluation,rows:[]}},
          {evaluation:{...evaluation,neural_abstained:999}},
          badRow({prompt:''}),badRow({group:'unknown'}),badRow({neural_ok:!firstCase.neural_ok}),
          badRow({rules:'<strong>bogus</strong>'})
        ]) {
          reply.audit.neural = {...report,...invalid};
          const result = await submit(prompt, reply);
          assert.equal(networkRecord(result),undefined);
          assert.equal(networkActions(result),undefined);
          assert.ok(button(networkButtons(),predict).hidden);
        }
        reply.audit.neural = report;
        const unrelated = await submit('An ordinary question', reply);
        assert.equal(networkRecord(unrelated),undefined);
        assert.equal(networkActions(unrelated),undefined);
        firstCase.prompt = '<b>Practice wording</b>';
        checkTable(await submit(prompt,reply),report);
        checkNoStorage();
        """, TRAIN)

    def test_busy_draft_and_chat_limit(self):
        self.run_ui(r"""
        await fresh();
        const [prompt,reply] = replies[0];
        type(prompt);
        answer = reply;
        fields.form.listeners.submit({preventDefault() {}});
        assert.ok(button(networkButtons(),train).disabled);
        type('Save this draft');
        await tick();
        const buttons = networkActions(fields.log.children.at(-1));
        assert.ok(button(buttons,predict).disabled);
        await click(buttons,predict);
        assert.equal(fields.prompt.value,'Save this draft');
        fields.clear.listeners.click();
        await click(buttons,predict);
        assert.equal(fields.prompt.value,'');
        for(let i = 0; i < 23; ++i) await submit(...replies[1]);
        const final = await submit(prompt,reply);
        assert.ok(networkActions(final).hidden);
        for (const label of [train,predict,test,reset]) assert.ok(button(networkButtons(),label).disabled);
        await click(networkButtons(),train);
        assert.equal(fields.prompt.value,'');
        checkNoStorage();
        """, TRAIN, "1 + 1")


if __name__ == "__main__":
    unittest.main()
