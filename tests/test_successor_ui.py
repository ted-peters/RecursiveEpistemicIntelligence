"""Drive the real browser script with Independent successor responses."""
import shutil
import unittest

import test_language_ui as teaching
from test_neural_ui import NEURAL, PREDICT, RESET, TRAIN


IMPROVE = "/neural improve"
COMPARE = "/neural compare: From 156 subtract 81."
ERROR = "/neural compare: Take 724 out of 1155."
SUCCESSOR = NEURAL + r"""
const improve = 'Improve network', compare = 'Compare versions', inspect = 'Inspect new error';
const visible = label => !button(networkButtons(), label).hidden;
function verifyReport(item, report) {
  checkNetwork(item);
  const record = networkRecord(item);
  assert.equal(record.role, 'group');
  const [review, scores, summary, ...sections] = record.children;
  assert.equal(review.tag, 'details');
  const [title, rules, guidance] = review.children;
  assert.ok(textOf(title).includes(report.decision === 'eligible' ? 'eligible for review' : 'on hold'));
  assert.deepEqual(rules.children.map(r=>r.children[0].textContent), ['Pass','Miss','Pass','Pass']);
  assert.match(textOf(guidance), /original stays in use/);
  for (const reason of report.reasons) assert.ok(textOf(guidance).includes(reason));
  const {total, original, candidate, groups, rows, regressions, fixes} = report.evaluation;
  const [head, body] = scores.children;
  assert.deepEqual(head.children[0].children.map(textOf), ['Fresh questions', 'Original', 'Candidate']);
  const expected = [...groups, {group:'total',total,original:original.correct,candidate:candidate.correct}];
  assert.deepEqual(body.children.map(r => r.children.map(c => textOf(c).toLowerCase())),
    expected.map(g=>[g.group, g.original + '/' + g.total, g.candidate + '/' + g.total]));
  assert.ok(textOf(summary).includes(fixes + ' fixed'));
  assert.ok(textOf(summary).includes(regressions + ' regressions'));
  const practice = sections.pop();
  assert.match(textOf(practice), /Practice only/);
  const generated = report.rounds.flatMap(r=>r.examples);
  assert.ok(textOf(practice).includes(generated.length + ' generated examples'));
  for (const {source,prompt} of generated) {
    assert.ok(textOf(practice).includes(source));
    assert.ok(textOf(practice).includes(prompt));
  }
  for (const r of report.rounds) {
    assert.ok(textOf(practice).includes(r.before+'/'+r.total+' → '+r.after+'/'+r.total));
  }
  const seen = new Set();
  for (const section of sections) {
    assert.equal(section.tag, 'details');
    const [name, table] = section.children;
    const [head, ...items] = table.children;
    assert.deepEqual(head.children[0].children.map(textOf), ['Expected','Original','Candidate']);
    for (const item of items) {
      const [prompt,values] = item.children;
      const key = textOf(prompt);
      assert.ok(!seen.has(key));
      seen.add(key);
      const r = rows.find(r=>r.prompt === key);
      const group = r.original_ok ? (r.candidate_ok ? 'Both correct' : 'Regressions') :
                                   (r.candidate_ok ? 'Fixed' : 'Both missed');
      assert.ok(textOf(name).startsWith(group + ' · '));
      assert.deepEqual(values.children.map(c=>c.textContent),
                       [r.expected || 'Decline',r.original || 'Declined',r.candidate || 'Declined']);
      assert.deepEqual(values.children.slice(1).map(c=>c.children[0].dataset.match),
                       [String(r.original_ok),String(r.candidate_ok)]);
    }
  }
  assert.equal(seen.size, total);
}
function verifyComparison(reply, report) {
  checkNetwork(reply);
  const record = networkRecord(reply);
  assert.equal(textOf(record.children[0]), report.prompt);
  for (const [i,key] of ['original','candidate'].entries()) {
    const msg = textOf(record.children[i+1]);
    assert.ok(msg.toLowerCase().startsWith(key));
    const {expression, value, score} = report[key];
    assert.ok(msg.includes(expression ? expression + ' → ' + value : 'Declined'));
    if (expression) assert.ok(msg.includes(score.toFixed(3)));
  }
  assert.match(textOf(record), /can still be wrong/);
}
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class SuccessorUITests(unittest.TestCase):
    def run_ui(self, case, *prompts):
        teaching.LanguageUITests.run_script(self, SUCCESSOR + case, *prompts)

    def test_improve_and_compare_require_their_own_steps(self):
        self.run_ui(r"""
        await fresh();
        for (const label of [improve,compare]) {
          assert.ok(!visible(label));
          await click(networkButtons(),label);
          assert.equal(fields.prompt.value || '','');
        }
        const first = await submit(...replies[0]);
        checkNetwork(first,'Needs input');
        await draft(networkActions(first),train,replies[1][0]);
        const trained = await submit(...replies[1]);
        assert.ok(visible(improve));
        assert.ok(!visible(compare));
        const pending = await submit(...replies[2]);
        checkNetwork(pending,'Needs input');
        assert.equal(networkRecord(pending),undefined);
        await draft(networkActions(pending),improve,replies[3][0]);
        const improved = await submit(...replies[3]);
        verifyReport(improved,replies[3][1].audit.neural);
        assert.ok(visible(compare));
        await draft(networkActions(improved),compare,replies[4][0]);
        const result = await submit(fields.prompt.value,replies[4][1]);
        verifyComparison(result,replies[4][1].audit.neural);
        assert.ok(networkActions(improved).hidden);
        assert.ok(visible(compare));
        await click(networkButtons(),reset);
        checkNetwork(await submit(fields.prompt.value,replies[5][1]));
        assert.ok(!visible(improve) && !visible(compare));
        checkNoStorage();
        """, IMPROVE, TRAIN, COMPARE, IMPROVE, COMPARE, RESET)

    def test_inspect_fresh_error_and_repeat_original_without_overwriting_drafts(self):
        self.run_ui(r"""
        await fresh();
        const trained = await submit(...replies[0]);
        await draft(networkActions(trained),improve,replies[1][0]);
        const result = await submit(...replies[1]);
        const actions = networkActions(result);
        const detail = replies[1][1].audit.neural;
        assert.equal(detail.decision,'hold');
        assert.ok(detail.evaluation.new_wrong);
        type('My own question');
        for (const label of [compare,inspect]) {
          assert.ok(button(actions,label).disabled);
          await click(actions,label);
          assert.equal(fields.prompt.value,'My own question');
        }
        type('');
        await draft(actions,inspect,replies[2][0]);
        const answer = await submit(fields.prompt.value,replies[2][1]);
        verifyComparison(answer,replies[2][1].audit.neural);
        await draft(networkActions(answer),predict,replies[3][0]);
        const normal = await submit(...replies[3]);
        assert.ok(textOf(networkRecord(normal)).includes('14 + 9 → 23'));
        assert.ok(visible(compare));
        await draft(networkButtons(),train,replies[4][0]);
        await submit(...replies[4]);
        assert.ok(visible(improve) && !visible(compare));
        await click(actions,inspect);
        assert.equal(fields.prompt.value,'');
        checkNoStorage();
        """, TRAIN, IMPROVE, ERROR, PREDICT, TRAIN)

    def test_edit_compare_draft_and_clear(self):
        self.run_ui(r"""
        await fresh();
        await submit(...replies[0]);
        await submit(...replies[1]);
        await draft(networkButtons(),compare,replies[2][0]);
        type(replies[3][0]);
        verifyComparison(await submit(fields.prompt.value,replies[3][1]),replies[3][1].audit.neural);
        verifyComparison(await submit(...replies[4]),replies[4][1].audit.neural);
        verifyComparison(await submit(...replies[5]),replies[5][1].audit.neural);
        fields.clear.listeners.click();
        assert.ok(!visible(compare) && !visible(improve));
        assert.equal(fields.log.children.length,1);
        checkNoStorage();
        """, TRAIN, IMPROVE, COMPARE, "/neural compare: combine 14 with 9",
                    "/neural compare", "/neural compare: malformed")

    def test_malformed_totals_or_eligibility_have_no_successor_controls(self):
        self.run_ui(r"""
        await fresh();
        await submit(...replies[0]);
        const [prompt,reply] = replies[1], actual = reply.audit.neural;
        const {evaluation:e, rounds} = actual;
        const change = patch => ({evaluation:{...e,...patch}});
        const adjust = patch => change({rows:[{...e.rows[0],...patch}, ...e.rows.slice(1)]});
        for (const invalid of [
          {action:'train'}, {candidate_ready:false}, {decision:'eligible'}, {reasons:[{}]},
          {rounds:[]}, {rounds:[{...rounds[0], added:999}]}, {rounds:[{...rounds[0], errors:-1}]},
          change({fixes:-1}), change({regressions:12}), change({new_wrong:0}),
          change({groups:[]}), change({candidate:{...e.candidate, missed:999}}),
          adjust({candidate_ok:!e.rows[0].candidate_ok}), adjust({prompt:e.rows[1].prompt}),
          adjust({candidate:'<b>bogus</b>'})
        ]) {
          reply.audit.neural = {...actual,...invalid};
          const result = await submit(prompt,reply);
          assert.equal(networkRecord(result),undefined);
          assert.equal(networkActions(result),undefined);
          assert.ok(!visible(compare));
        }
        checkNoStorage();
        """, TRAIN, IMPROVE)

    def test_no_profile_key_sent_or_stored_with_candidate(self):
        self.run_ui(r"""
        await fresh();
        await click(rows(await submit(...replies[0]))[0],saveLabel);
        assert.equal(data.get(keyName),fixtureKey);
        const saved = JSON.stringify(profile);
        const count = calls.length;
        checkNetwork(await submit(...replies[1]));
        checkNetwork(await submit(...replies[2]));
        checkNetwork(await submit(...replies[3]));
        assert.equal(calls.length,count+3);
        checkReply(await submit(...replies[4]),'Answered');
        assert.equal(calls.at(-1).headers[keyHeader],fixtureKey);
        assert.equal(JSON.stringify(profile),saved);
        assert.deepEqual([...data],[[keyName,fixtureKey]]);
        """, "The meeting is in Birch.", TRAIN, IMPROVE, COMPARE, "Where is the meeting?")


if __name__ == "__main__":
    unittest.main()
