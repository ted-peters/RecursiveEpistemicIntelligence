"""Exercise intent checking and its evaluation with the actual browser code."""
import shutil
import unittest

import test_language_ui as teaching
from test_neural_ui import NEURAL, RESET, TRAIN
from test_successor_ui import IMPROVE


VERIFY = "/neural verify"
CHECK = "/neural verify: Take 724 out of 1155."
NEGATE = "/neural verify: Please do not subtract 1088 from 1578."

INTENT = NEURAL + r"""
const verify = 'Verify intent', check = 'Check a request', negate = 'Try a negation';
const visible = label => !button(networkButtons(), label).hidden;
function checkResults(item, report) {
  checkNetwork(item);
  const record = networkRecord(item);
  assert.equal(record.role, 'group');
  const [summary, changes, review, scores, earlier, ...blocks] = record.children;
  const {rows, groups, verified, raw, total} = report.evaluation;
  const solved = rows.filter(r => r.expected && r.verified === r.expected).length;
  assert.ok(textOf(summary).includes(solved + '/48 calculations right'));
  assert.ok(textOf(summary).includes((verified.correct - solved) + '/48 correct declines'));
  assert.ok(textOf(changes).includes(raw.wrong + ' → ' + verified.wrong));
  assert.ok(textOf(changes).includes(raw.missed + ' → ' + verified.missed));
  assert.match(textOf(review), /original stays in use/);
  assert.equal(review.children[1].children.length, 4);
  assert.equal(textOf(review).includes('Miss'), report.decision === 'hold');
  for (const reason of report.reasons) assert.ok(textOf(review).includes(reason));
  const cells = table => table.children[1].children.map(row => row.children.map(textOf));
  const groupsByName = name => groups.find(g => g.group === name.toLowerCase());
  const list = cells(scores);
  assert.deepEqual(list.pop(), ['Total',raw.correct + '/' + total,verified.correct + '/' + total]);
  assert.equal(new Set(list.map(r=>r[0])).size, groups.length);
  for (const [name, first, second] of list) {
    const g = groupsByName(name);
    assert.equal(first, g.raw + '/' + g.total);
    assert.equal(second, g.verified + '/' + g.total);
  }
  const methods = ['original','previous','raw','verified'];
  assert.deepEqual(cells(earlier.children[1]), methods.map((k,i) => [
    ['Original v1','Previous (held)','New (raw)','New (checked)'][i], report.development[k] + '/120',
    report.evaluation[k].correct + '/' + total
  ]));
  for (const [name, original, previous] of cells(earlier.children[3])) {
    const g = groupsByName(name);
    assert.equal(original, g.original + '/' + g.total);
    assert.equal(previous, g.previous + '/' + g.total);
  }
  const seen = new Set();
  for (const block of blocks) {
    const [name, table] = block.children;
    const [head, ...bodies] = table.children;
    assert.deepEqual(head.children[0].children.map(textOf), ['Expected','Raw','Checked']);
    for (const body of bodies) {
      const [prompt, answers] = body.children;
      const key = textOf(prompt);
      assert.ok(!seen.has(key));
      seen.add(key);
      const r = rows.find(r => r.prompt === key);
      const title = r.verified ? (r.verified === r.expected ? 'Correct calculations' : 'Wrong suggestions') :
                                 (r.expected ? 'Skipped calculations' : 'Correct declines');
      assert.equal(textOf(name), title + ' · ' + bodies.length);
      assert.deepEqual(answers.children.map(c=>c.textContent),
                       [r.expected || 'Decline', r.raw || 'Declined', r.verified || 'Declined']);
      assert.deepEqual(answers.children.slice(1).map(c=>c.children[0].dataset.match),
                       [String(r.raw === r.expected), String(r.verified === r.expected)]);
    }
  }
  assert.equal(seen.size, total);
}
function checkRequest(item, report) {
  checkNetwork(item);
  const output = textOf(networkRecord(item));
  assert.ok(output.includes(report.explanation));
  if (report.expression) {
    assert.ok(output.includes(report.expression + ' → ' + report.value));
  } else {
    assert.match(output, /Why REI declined/);
    assert.ok(!output.includes('→'));
  }
}
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class IntentUITests(unittest.TestCase):
    def run_ui(self, case, *prompts):
        teaching.LanguageUITests.run_script(self, INTENT + case, *prompts)

    def test_train_verify_and_try_both_examples(self):
        self.run_ui(r"""
        await fresh();
        for (const label of [verify, check]) {
          assert.ok(!visible(label));
          await click(networkButtons(), label);
          assert.equal(fields.prompt.value || '','');
        }
        const first = await submit(...replies[0]);
        checkNetwork(first, 'Needs input');
        await draft(networkActions(first), train, replies[1][0]);
        const trained = await submit(...replies[1]);
        assert.ok(visible(verify) && visible(check));
        await draft(networkActions(trained), verify, replies[2][0]);
        const result = await submit(...replies[2]);
        checkResults(result, replies[2][1].audit.neural);
        assert.ok(!visible('Compare versions'));
        const choices = networkActions(result);
        type('Keep my draft');
        for (const label of [check,negate]) {
          assert.ok(button(choices,label).disabled);
          await click(choices,label);
          assert.equal(fields.prompt.value, 'Keep my draft');
        }
        type('');
        await draft(choices, check, replies[3][0]);
        const sample = await submit(...replies[3]);
        checkRequest(sample, replies[3][1].audit.neural);
        assert.ok(choices.hidden);
        await draft(networkActions(sample), negate, replies[4][0]);
        const declined = await submit(...replies[4]);
        checkRequest(declined, replies[4][1].audit.neural);
        assert.equal(replies[4][1].audit.neural.expression, '');
        await draft(networkActions(declined), verify, replies[2][0]);
        type('');
        await draft(networkButtons(),reset,replies[5][0]);
        checkNetwork(await submit(...replies[5]));
        assert.ok(!visible(verify) && !visible(check));
        await click(choices,check);
        assert.equal(fields.prompt.value,'');
        checkNoStorage();
        """, VERIFY, TRAIN, VERIFY, CHECK, NEGATE, RESET)

    def test_check_directly_and_preserve_earlier_comparison(self):
        self.run_ui(r"""
        await fresh();
        checkNetwork(await submit(...replies[0]),'Needs input');
        await submit(...replies[1]);
        await draft(networkButtons(),check,replies[2][0]);
        type(replies[3][0]);
        checkRequest(await submit(...replies[3]),replies[3][1].audit.neural);
        assert.ok(!visible('Compare versions'));
        await submit(...replies[4]);
        assert.ok(visible('Compare versions'));
        checkRequest(await submit(...replies[5]),replies[5][1].audit.neural);
        assert.ok(visible('Compare versions'));
        checkResults(await submit(...replies[6]),replies[6][1].audit.neural);
        assert.ok(visible('Compare versions'));
        fields.clear.listeners.click();
        assert.ok(!visible('Compare versions') && !visible(verify) && !visible(check));
        checkNoStorage();
        """, CHECK, TRAIN, CHECK, "/neural verify:", IMPROVE, CHECK, VERIFY)

    def test_reject_inconsistent_decisions_results_and_totals(self):
        self.run_ui(r"""
        await fresh();
        await submit(...replies[0]);
        const [prompt, reply] = replies[1], actual = reply.audit.neural;
        const {evaluation:e, training, development} = actual;
        const change = patch => ({evaluation:{...e,...patch}});
        const row = patch => change({rows:[{...e.rows[0],...patch},...e.rows.slice(1)]});
        for (const invalid of [
          {action:'train'}, {candidate_ready:true}, {status:'checked'},
          actual.decision === 'hold' ? {decision:'eligible', reasons:[]} : {decision:'hold', reasons:['No']},
          {training:{...training, epochs:0}}, {development:{...development, verified:121}},
          change({total:95}), change({groups:[]}), change({verified:{...e.verified, missed:999}}),
          change({vetoes:{...e.vetoes, lost:999}}), change({vetoes:{...e.vetoes, prevented:999}}),
          change({previous:{...e.previous, correct:-1}}), row({verified:'<b>invalid</b>'}),
          row({prompt:e.rows[1].prompt}), row({reason:'unrecognized'})
        ]) {
          reply.audit.neural = {...actual,...invalid};
          const result = await submit(prompt,reply);
          assert.equal(networkRecord(result),undefined);
          assert.equal(networkActions(result),undefined);
          assert.ok(!visible('Compare versions'));
        }
        checkNoStorage();
        """, TRAIN, VERIFY)

    def test_reject_mismatched_or_inconsistent_check(self):
        self.run_ui(r"""
        await fresh();
        await submit(...replies[0]);
        const [prompt, reply] = replies[1], actual = reply.audit.neural;
        for (const invalid of [
          {action:'compare'}, {status:'verified'}, {prompt:'something else'}, {reason:'confirmed'},
          {value:'490'}, {expression:'1578 - 1088', value:'490'}, {explanation:''}
        ]) {
          reply.audit.neural = {...actual,...invalid};
          const result = await submit(prompt,reply);
          assert.equal(networkRecord(result),undefined);
          assert.equal(networkActions(result),undefined);
        }
        checkNoStorage();
        """, TRAIN, NEGATE)

    def test_saved_profile_stays_private(self):
        self.run_ui(r"""
        await fresh();
        await click(rows(await submit(...replies[0]))[0],saveLabel);
        assert.equal(data.get(keyName),fixtureKey);
        const saved = JSON.stringify(profile);
        for (const reply of replies.slice(1,-1)) checkNetwork(await submit(...reply));
        checkReply(await submit(...replies.at(-1)),'Answered');
        assert.equal(calls.at(-1).headers[keyHeader],fixtureKey);
        assert.equal(JSON.stringify(profile),saved);
        assert.deepEqual([...data],[[keyName,fixtureKey]]);
        """, "The meeting is in Birch.", TRAIN, VERIFY, CHECK, NEGATE, "Where is the meeting?")


if __name__ == "__main__":
    unittest.main()
