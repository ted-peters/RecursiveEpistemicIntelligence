"""Exercise local arithmetic lessons and their separate test scores through the page."""
import shutil
import unittest

import test_language_ui as teaching
from test_adapt_ui import ACTIONS, FIRST, SECOND, CANCEL
from test_neural_ui import TRAIN, RESET
from test_successor_ui import IMPROVE


LEARN = "/neural learn"
LESSON = "/neural learn: What number is 12 less than 75?"
ORDER = "/neural learn: Subtract 55 and 91."
CONTROLS = ACTIONS + r"""
const learn = 'Learn from misses', lesson = 'Try a lesson';
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class UncertaintyUITests(unittest.TestCase):
    def run_ui(self, case, *messages):
        teaching.LanguageUITests.run_script(self, CONTROLS + case, *messages)

    def test_inspect_all_misses_and_grade_separately(self):
        self.run_ui(r"""
        await fresh();
        for (const label of [learn,lesson]) {
          assert.ok(!visible(label));
          await click(networkButtons(),label);
          assert.equal(fields.prompt.value || '','');
        }
        const missing = await submit(...replies[0]);
        checkNetwork(missing,'Needs input');
        await draft(networkActions(missing),train,replies[1][0]);
        const trained = await submit(...replies[1]);
        assert.ok(visible(learn) && visible(lesson));
        await draft(networkActions(trained),learn,replies[2][0]);
        const result = await submit(...replies[2]);
        checkNetwork(result);
        const {evaluation:e,development:d,decision,training,diagnoses} = detail(2);
        const record = networkRecord(result);
        const [summary,note,...sections] = record.children;
        assert.ok(textOf(summary).includes(d.baseline+'/312 → '+d.candidate+'/312'));
        assert.ok(textOf(note).includes(training.examples+' examples'));
        assert.ok(textOf(note).includes(diagnoses.flatMap(r=>r.examples).length+' new lessons'));
        for (const [kind,count] of [['missing',9],['misread',2],['blocked',7]]) {
          const group = sections.shift();
          assert.equal(group.tag,'details');
          const [title,...items] = group.children;
          const misses = diagnoses.filter(r=>r.kind===kind);
          const recovered = misses.filter(r=>r.expected===r.candidate).length;
          assert.ok(textOf(title).includes(recovered+' of '+count+' recovered'));
          assert.equal(items.length,count);
          for (const [i,item] of items.entries()) {
            assert.equal(item.tag,'details');
            const row = misses[i];
            const [question,earlier,outcome,examples] = item.children;
            assert.ok(textOf(question).includes(row.prompt));
            assert.equal(textOf(question).includes('Recovered'),row.expected===row.candidate);
            assert.ok(textOf(earlier).includes(row.raw || 'declined'));
            assert.ok(textOf(outcome).includes(row.expected));
            assert.ok(textOf(outcome).includes(row.candidate || 'Declined'));
            assert.equal(examples.children.length,row.examples.length);
            row.examples.forEach((x,i)=>assert.ok(textOf(examples.children[i]).includes(x.prompt+' → ')));
          }
        }
        const [intro,table,tallies,review,changes,scores,...blocks] = sections;
        assert.ok(textOf(intro).includes(e.baseline.correct+'/96 → '+e.candidate.correct+'/96'));
        const keys = ['baseline','raw','candidate'];
        const freshRows = cells(table);
        assert.deepEqual(freshRows.map(r=>r[0]),['Adaptive','New (raw)','New (checked)']);
        freshRows.forEach(([,math,other],i)=>{
          const right = e.rows.filter(r=>r.expected===r[keys[i]]);
          assert.equal(math,right.filter(r=>r.expected).length+'/48');
          assert.equal(other,right.filter(r=>!r.expected).length+'/48');
        });
        assert.ok(textOf(tallies).includes(e.candidate.wrong+' wrong suggestions'));
        assert.ok(textOf(tallies).includes(e.clarifications+' requests for clarification'));
        assert.equal(textOf(review).includes('Miss'),decision==='hold');
        assert.match(textOf(review),/original stays in use/);
        assert.equal(review.children[1].children.length,5);
        const comparison = cells(changes.children[2]);
        assert.deepEqual(comparison.map(row=>row[0]),['Neither','Wording check only','Network only','Both']);
        assert.deepEqual(comparison.map(row=>row.slice(1)),
          ['baseline','old_expanded','new_adaptive','candidate'].map(key=>
            [d.ablation[key].correct+'/312',e.rows.filter(r=>r[key]===r.expected).length+'/96']));
        const totals = cells(scores.children[1]);
        assert.deepEqual(totals.pop(),['Total',e.baseline.correct+'/96',e.candidate.correct+'/96']);
        assert.deepEqual(totals.map(([label,a,b])=>[label.toLowerCase(),a,b]),
          e.groups.map(g=>[g.group,g.baseline+'/16',g.candidate+'/16']));
        const rows = blocks.flatMap(b=>b.children[1].children.slice(1));
        assert.deepEqual(rows.map(b=>textOf(b.children[0])).sort(),e.rows.map(r=>r.prompt).sort());
        assert.equal(rows.filter(b=>b.children[1].children[2].textContent==='Asked').length,e.clarifications);
        assert.ok(!visible('Compare versions'));
        await draft(networkActions(result),lesson,replies[3][0]);
        const checked = await submit(...replies[3]);
        checkNetwork(checked);
        assert.match(textOf(networkRecord(checked)),/75 - 12 → 63/);
        await draft(networkActions(checked),learn,replies[2][0]);
        checkNoStorage();
        """, LEARN, TRAIN, LEARN, LESSON)

    def test_editable_draft_and_choices_preserve_candidate(self):
        self.run_ui(r"""
        await fresh();
        await submit(...replies[0]);
        await submit(...replies[1]);
        await draft(networkButtons(),lesson,replies[2][0]);
        type('Keep my edited lesson');
        await click(networkButtons(),learn);
        assert.equal(fields.prompt.value,'Keep my edited lesson');
        type('');
        const result = await submit(...replies[2]);
        assert.ok(visible('Compare versions'));
        await draft(networkActions(result),order,replies[3][0]);
        const pending = choices(await submit(...replies[3]),'55 - 91','91 - 55');
        type('Keep my question');
        await click(pending,'55 - 91');
        assert.equal(fields.prompt.value,'Keep my question');
        type('');
        await draft(pending,'91 - 55',replies[4][0]);
        const done = await submit(...replies[4]);
        checkNetwork(done);
        assert.match(textOf(networkRecord(done)),/91 - 55 → 36/);
        assert.ok(pending.hidden);
        await draft(networkActions(done),order,replies[5][0]);
        const again = choices(await submit(...replies[5]),'55 - 91','91 - 55');
        await draft(again,'Cancel',replies[6][0]);
        const cancelled = await submit(...replies[6]);
        await draft(networkActions(cancelled),lesson,replies[2][0]);
        type('');
        checkNetwork(await submit(...replies[7]),'Needs input');
        assert.ok(visible('Compare versions'));
        await submit(...replies[8]);
        assert.ok(!visible(learn) && !visible(lesson));
        checkNoStorage();
        """, TRAIN, IMPROVE, LESSON, ORDER, SECOND, ORDER, CANCEL, FIRST, RESET)

    def test_ignore_inconsistent_diagnoses_scores_and_choices(self):
        self.run_ui(r"""
        await fresh();
        await submit(...replies[0]);
        const [request,reply] = replies[1], actual = detail(1);
        const {diagnoses,development:d,evaluation:e} = actual;
        const change = patch=>({diagnoses:[{...diagnoses[0],...patch},...diagnoses.slice(1)]});
        const score = patch=>({evaluation:{...e,...patch}});
        const invalid = [
          {decision:actual.decision==='hold'?'eligible':'hold',reasons:actual.decision==='hold'?[]:['Failed']},
          {candidate_ready:true},{action:'adapt'},{development:{...d,total:216}},{training:null},
          {development:{...d,fixed:{...d.fixed,blocked:8}}},score({ablation:{}}),
          {diagnoses:diagnoses.slice(1)},change({kind:'other'}),change({prompt:diagnoses[1].prompt}),
          change({raw:'99 + 88',raw_reason:'unknown_word'}),change({baseline:diagnoses[0].expected}),
          change({examples:[]}),change({examples:[{prompt:'Unknown',label:'run'}]}),
          change({examples:diagnoses[1].examples}),
          change({examples:[{prompt:e.rows[0].prompt,label:'other'}]}),
          score({clarifications:97}),score({groups:[]}),score({total:95}),
          score({candidate:{...e.candidate,wrong:e.candidate.wrong+1}}),
          score({rows:[{...e.rows[0],reason:'bogus'},...e.rows.slice(1)]})
        ];
        for (const [i,patch] of invalid.entries()) {
          if (i===10) {
            fields.clear.listeners.click();
            await submit(...replies[0]);
          }
          reply.audit.neural = {...actual,...patch};
          noExperiment(await submit(request,reply));
        }
        const [query,offer] = replies[2];
        offer.audit.neural.choices = ['55 - 91','/neural reset'];
        noExperiment(await submit(query,offer));
        noExperiment(await submit(...replies[3]));
        checkNoStorage();
        """, TRAIN, LEARN, ORDER, FIRST)
