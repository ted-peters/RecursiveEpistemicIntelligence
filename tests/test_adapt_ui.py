"""Adaptive calculation drafts use the current verified reply only."""
import shutil
import unittest

import test_language_ui as teaching
from test_neural_ui import NEURAL, TRAIN, RESET
from test_successor_ui import IMPROVE

ADAPT = "/neural adapt"
ORDER = "/neural adapt: Subtract 55 and 91."
WORDING = "/neural adapt: What do you get for 37905 minus 62950."
FIRST = "/neural choose: 1"
SECOND = "/neural choose: 2"
CANCEL = "/neural choose: cancel"
OPERATION = "/neural adapt: Add or multiply 8 and 5."

ACTIONS = NEURAL + r"""
const adapt = 'Adaptive check', order = 'Ask about order', wording = 'Try new wording';
const visible = label => !button(networkButtons(), label).hidden;
const cells = table => table.children[1].children.map(row => row.children.map(textOf));
const detail = index => replies[index][1].audit.neural;
function noExperiment(item) {
  assert.equal(networkActions(item),undefined);
  assert.equal(networkRecord(item),undefined);
}
function choices(item, first, second) {
  checkNetwork(item, 'Needs input');
  const actions = networkActions(item);
  for (const label of [first,second,'Cancel']) assert.equal(button(actions,label).type,'button');
  return actions;
}
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class AdaptiveCheckUITests(unittest.TestCase):
    def run_ui(self, case, *messages):
        teaching.LanguageUITests.run_script(self, ACTIONS + case, *messages)

    def test_compare_first_replies_and_recover_wording(self):
        self.run_ui(r"""
        await fresh();
        for (const label of [adapt, order, wording]) {
          assert.ok(!visible(label));
          await click(networkButtons(),label);
          assert.equal(fields.prompt.value || '','');
        }
        const first = await submit(...replies[0]);
        checkNetwork(first,'Needs input');
        await draft(networkActions(first),train,replies[1][0]);
        const trained = await submit(...replies[1]);
        await draft(networkActions(trained),adapt,replies[2][0]);
        const result = await submit(...replies[2]);
        checkNetwork(result);
        const {evaluation:e, development:d, decision} = detail(2);
        const record = networkRecord(result);
        const [summary, practice, intro, freshScores, note, review, scores, ...blocks] = record.children;
        assert.ok(textOf(summary).includes(d.recovered+' of '+d.blocked));
        assert.ok(textOf(practice).includes(d.strict+' to '+d.adaptive));
        assert.equal(practice.children[2].children.length,13);
        for (const r of d.earlier_blocked) assert.ok(textOf(practice).includes(r.prompt));
        assert.ok(textOf(intro).includes('first reply'));
        assert.ok(textOf(note).includes(e.adaptive.wrong+' wrong suggestions'));
        assert.ok(textOf(note).includes(e.clarifications+' requests for clarification'));
        assert.equal(textOf(review).includes('Miss'),decision==='hold');
        assert.match(textOf(review),/original stays in use/);
        assert.equal(review.children[1].children.length,5);
        for (const [label,math,other] of cells(freshScores)) {
          const key = label.toLowerCase(), right = e.rows.filter(r=>r.expected===r[key]);
          assert.equal(math,right.filter(r=>r.expected).length+'/48');
          assert.equal(other,right.filter(r=>!r.expected).length+'/48');
        }
        const totals = cells(scores.children[1]);
        assert.deepEqual(totals.pop(),['Total',e.strict.correct+'/96',e.adaptive.correct+'/96']);
        assert.equal(totals.length,6);
        const questions = blocks.flatMap(b => b.children[1].children.slice(1).map(body=>textOf(body.children[0])));
        assert.deepEqual(questions.sort(),e.rows.map(r=>r.prompt).sort());
        await draft(networkActions(result),wording,replies[3][0]);
        const accepted = await submit(...replies[3]);
        assert.equal(detail(3).reason,'recovered');
        assert.match(textOf(networkRecord(accepted)),/37905 - 62950 → -25045/);
        await draft(networkActions(accepted),order,replies[4][0]);
        choices(await submit(...replies[4]),'55 - 91','91 - 55');
        assert.ok(!visible('Compare versions'));
        checkNoStorage();
        """, ADAPT, TRAIN, ADAPT, WORDING, ORDER)

    def test_explicit_choice_preserves_drafts_and_expires(self):
        self.run_ui(r"""
        await fresh();
        const trained = await submit(...replies[0]);
        await draft(networkActions(trained),order,replies[1][0]);
        const pending = choices(await submit(...replies[1]),'55 - 91','91 - 55');
        type('Keep my question');
        for (const label of ['55 - 91','91 - 55','Cancel']) {
          assert.ok(button(pending,label).disabled);
          await click(pending,label);
          assert.equal(fields.prompt.value,'Keep my question');
        }
        type('');
        await draft(pending,'55 - 91','/neural choose: 1');
        await draft(pending,'91 - 55',replies[2][0]);
        const done = await submit(...replies[2]);
        checkNetwork(done);
        assert.match(textOf(networkRecord(done)),/91 - 55 → 36/);
        assert.ok(pending.hidden);
        await click(pending,'55 - 91');
        assert.equal(fields.prompt.value,'');
        checkNetwork(await submit(...replies[3]),'Needs input');
        const again = choices(await submit(...replies[4]),'8 + 5','8 * 5');
        await draft(again,'8 + 5',replies[5][0]);
        assert.match(textOf(networkRecord(await submit(...replies[5]))),/8 \+ 5 → 13/);
        checkNoStorage();
        """, TRAIN, ORDER, SECOND, FIRST, OPERATION, FIRST)

    def test_cancel_reset_clear_and_other_network_state(self):
        self.run_ui(r"""
        await fresh();
        await submit(...replies[0]);
        await submit(...replies[1]);
        const actions = choices(await submit(...replies[2]),'8 / 24','24 / 8');
        await draft(actions,'Cancel',replies[3][0]);
        checkNetwork(await submit(...replies[3]));
        assert.ok(visible('Compare versions'));
        checkNetwork(await submit(...replies[4]),'Needs input');
        const pending = choices(await submit(...replies[5]),'55 - 91','91 - 55');
        await submit(...replies[6]);
        await click(pending,'91 - 55');
        assert.ok(!visible(adapt) && !visible(order));
        await submit(...replies[7]);
        const next = choices(await submit(...replies[8]),'55 - 91','91 - 55');
        fields.clear.listeners.click();
        await click(next,'91 - 55');
        assert.equal(fields.prompt.value,'');
        assert.ok(!visible(adapt) && !visible(order));
        checkNoStorage();
        """, TRAIN, IMPROVE, "/neural adapt: Divide 8 and 24.", CANCEL, FIRST, ORDER, RESET, TRAIN, ORDER)

    def test_reject_malformed_offers_and_detached_resolutions(self):
        self.run_ui(r"""
        await fresh();
        await submit(...replies[0]);
        const [request, reply] = replies[1], valid = detail(1);
        for (const change of [
           {choices:['55 - 91']}, {choices:['55 - 91','55 - 91']}, {choices:['55 / 91','91 - 55']},
           {choices:['91 - 55','55 - 91']}, {choices:['55 / 91','91 / 55']},
           {choices:['3 - 9','9 - 3']}, {choices:['55 - 91','/neural reset']}, {choices:null},
           {expression:'91 - 55',value:'36'}, {prompt:'Subtract 3 and 9.'}, {reason:'other'}
        ]) {
          reply.audit.neural = {...valid,...change};
          noExperiment(await submit(request,reply));
        }
        reply.audit.neural = valid;
        const pending = choices(await submit(request,reply),'55 - 91','91 - 55');
        const [selection, done] = replies[2];
        noExperiment(await submit('/neural choose: 2',done));
        noExperiment(await submit(selection,done));
        assert.ok(pending.hidden);
        await submit(request,reply);
        await submit(...replies[3]);
        noExperiment(await submit(selection,done));
        checkNoStorage();
        """, TRAIN, ORDER, FIRST, WORDING)

    def test_invalid_report_cannot_offer_followups(self):
        self.run_ui(r"""
        await fresh();
        await submit(...replies[0]);
        const [question,reply] = replies[1], actual = detail(1);
        const {evaluation:e, development:d} = actual;
        const change = patch => ({evaluation:{...e,...patch}});
        for (const invalid of [
          {decision:actual.decision==='hold' ? 'eligible':'hold', reasons:actual.decision==='hold'?[]:['Failed']},
          {development:{...d,recovered:13}}, {development:{...d,total:120}}, {candidate_ready:true},
          {development:{...d,earlier_blocked:[]}}, change({clarifications:97}),
          change({groups:[]}), change({total:95}), change({adaptive:{...e.adaptive,correct:97}}),
          change({rows:[e.rows[1],...e.rows.slice(1)]}),
          change({rows:[{...e.rows[0],reason:'bogus'},...e.rows.slice(1)]})
        ]) {
          reply.audit.neural = {...actual,...invalid};
          noExperiment(await submit(question,reply));
        }
        checkNoStorage();
        """, TRAIN, ADAPT)
