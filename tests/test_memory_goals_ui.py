"""Exercise goal plans through the browser script, including draft and evidence boundaries."""
import json
import shutil
import subprocess
import unittest

from rei0.local_ai import StandaloneREI
from rei0.saved_memory import decode
from test_memory_hypothetical_ui import PAGE, SCENARIO


BALANCE = "How many bolts should I move to make them equal?"
SETUP = "The red box has 4 bolts. The blue box has 9 bolts."
PREVIEW = "Preview this plan."
GOALS = SCENARIO + r"""
const preview = 'Preview this plan';
const plan = item => item.querySelector('.memory-goal');
const goal = {
  status:'closest',kind:'equal',unit:'bolts',amount:1,source:'blue box',destination:'red box',
  target:0,place:null,limit:null,scenario_turn:null,
  changes:[{place:'blue box',before:8,after:7},{place:'red box',before:5,after:6}]
};
const show = (edit={}, memory={}) =>
  chat(blue,local,{facts:saved,goal:{...goal,goal_turn:fields.log.children.length+1,...edit},...memory});
function checkPlan(item, label, turn, expected, start='Recorded') {
  const box = plan(item);
  assert.ok(box);
  const table = group(box,'table');
  const caption = group(table,'caption');
  assert.equal(caption.textContent,label+' · bolts · ');
  assert.equal(group(caption,'a').href,'#message-'+turn);
  const headers = group(group(table,'thead'),'tr').children;
  assert.deepEqual(headers.map(e=>e.textContent),['Container',start,'Planned']);
  assert.ok(headers.every(e=>e.scope==='col'));
  const cells = group(table,'tbody').children.map(r=>r.children.map(c=>c.textContent));
  assert.deepEqual(cells.sort(),expected);
  assert.ok(button(box,recorded));
  return box;
}
async function draft(box, label, message) {
  const before = calls.length;
  await click(box,label);
  assert.equal(calls.length,before);
  assert.equal(fields.prompt.value,message);
}
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class GoalUITests(unittest.TestCase):
    def run_script(self, case, *messages, saved=()):
        engine = StandaloneREI(lambda: self.fail("Unexpected model request"))
        history, transcript = [], []
        for message in messages:
            history.append(dict(role="user", content=message))
            reply = engine.answer(history, mode="adaptive", saved_facts=decode(saved))
            self.assertEqual(reply["audit"]["model_calls"], 0)
            history.append(dict(role="assistant", content=reply["answer"]))
            transcript.append([message, reply])
        script = (GOALS + "const replies = " + json.dumps(transcript) + ";\n(async () => {\n" +
                  case + "\n})().catch(e => {console.error(e);process.exitCode=1;});")
        proc = subprocess.run(["node", "-e", script], input=PAGE.read_text(encoding="utf-8"),
                              text=True, capture_output=True, timeout=15)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_welcome_pair_offers_a_preview_and_a_return_to_the_records(self):
        self.assertIn(BALANCE, PAGE.read_text(encoding="utf-8"))
        self.run_script(r"""
        await load();
        await submit(...replies[0]);
        await submit(...replies[1]);
        const item = await submit(...replies[2]);
        const box = checkPlan(item,'Closest result',5,[['blue box','9','7'],['red box','4','6']]);
        assert.equal(rows(item).length,0);
        assert.ok(!textOf(box).includes('green box'));
        assert.equal(button(box,preview).type,'button');
        await draft(box,preview,replies[3][0]);
        const projected = await submit(fields.prompt.value,replies[3][1]);
        assert.ok(button(box,preview).hidden);
        assert.equal(plan(projected),undefined);
        assert.ok(panel(projected));
        await draft(panel(projected),recorded,replies[4][0]);
        const actual = await submit(fields.prompt.value,replies[4][1]);
        assert.equal(panel(actual),undefined);
        assert.match(actual.querySelector('.body').textContent,/9 bolts/);
        assert.match(actual.querySelector('.body').textContent,/4 bolts/);
        assert.equal(data.size,0);
        """, SETUP + " The green box has 5 bolts. How many bolts are in both boxes?", "Red and blue.",
                        BALANCE, PREVIEW, "What are the recorded counts?")

    def test_plan_from_step_two_shows_step_inputs_and_only_one_set_of_controls(self):
        self.run_script(r"""
        await load();
        for (const reply of replies.slice(0,3)) await submit(...reply);
        const item = await submit(...replies[3]);
        const box = checkPlan(item,'Exact plan',7,[['blue box','8','5'],['red box','5','8']],'After step 2');
        assert.deepEqual(group(box,'ol').children.map(e=>group(e,'a').href),['#message-3','#message-5']);
        assert.deepEqual(box.children.filter(e=>e.tag==='button').map(e=>e.textContent),[preview,recorded]);
        assert.equal(rows(item).length,0);
        const record = item.querySelector('.memory-record');
        assert.deepEqual(group(record,'dl').children.filter(e=>e.tag==='dd').map(e=>group(e,'strong').textContent),
                         ['9','4']);
        await draft(box,preview,replies[4][0]);
        const next = panel(await submit(fields.prompt.value,replies[4][1]));
        assert.equal(group(next,'ol').children.length,3);
        assert.ok(button(next,'Undo last step'));
        assert.equal(data.size,0);
        """, SETUP, "What if I moved two bolts from blue to red?", "Then move one back.",
                        "How many bolts should I move so red has 8?", PREVIEW)

    def test_combined_question_only_offers_confirmed_starting_values(self):
        self.run_script(r"""
        await load();
        const [message,reply] = replies[0];
        const memory = reply.audit.conversation_memory;
        const proposed = {label:red.label,value:'6'};
        memory.save_candidates.push(proposed);
        memory.learned.find(f=>f.label===red.label).entries.push(fact(proposed,1).entries[0]);
        const item = await submit(message,reply);
        checkPlan(item,'Exact plan',1,[['blue box','8','6'],['red box','4','6']]);
        const options = rows(item);
        assert.equal(options.length,2);
        checkDetail(options[0],blue);
        checkDetail(options[1],{label:red.label,value:'4'});
        await click(options[1],saveLabel);
        assert.deepEqual(profile.facts,[{label:red.label,value:'4'}]);
        """, "The blue box has 8 bolts. The red box has 4 bolts. " + BALANCE)

    def test_profile_based_plan_does_not_copy_saved_values_into_drafts(self):
        self.run_script(r"""
        await load();
        const item = await submit(...replies[0]);
        const box = checkPlan(item,'Exact plan',1,[['blue box','9931','6526'],['red box','3121','6526']]);
        assert.equal(rows(item).length,0);
        assert.match(textOf(item.querySelector('.memory-record')), /From saved memory/);
        assert.doesNotMatch(textOf(item), /green box|8507/);
        await draft(box,preview,'Preview this plan.');
        assert.equal(data.size,0);
        """, "How many bolts should I move from the blue box to the red box to make them equal?",
                        saved=[dict(label="bolts in the blue box", value="9931"),
                               dict(label="bolts in the red box", value="3121"),
                               dict(label="bolts in the green box", value="8507")])

    def test_no_move_and_blocked_results_have_no_preview_button(self):
        self.run_script(r"""
        await load();
        const unchanged = {amount:0,source:null,destination:null,
                           changes:goal.changes.map(row=>({...row,after:row.before}))};
        const cells = [['blue box','8','8'],['red box','5','5']];
        const already = await show({...unchanged,status:'already',kind:'lead',place:'blue box',target:3});
        assert.equal(button(checkPlan(already,'Goal already met',1,cells),preview),undefined);
        const limited = await show({...unchanged,limit:0});
        const box = checkPlan(limited,'Closest result',3,cells);
        assert.equal(button(box,preview),undefined);
        await draft(box,recorded,query);
        const blocked = await show({status:'blocked'});
        assert.equal(panel(blocked),undefined);
        assert.equal(rows(blocked).length,0);
        """)

    def test_invalid_plans_and_mismatched_projections_have_no_controls_or_saves(self):
        self.run_script(r"""
        await load();
        const [a,b] = goal.changes;
        for (const edit of [
          {goal_turn:0},{goal_turn:1},{goal_turn:2},{goal_turn:999},{goal_turn:'1'},
          {amount:0},{amount:-1},{amount:1.5},{limit:0},{limit:-1},{target:2},{kind:'copy'},
          {status:'already'},{status:'exact'},{status:'error'},{kind:'target',place:'green box'},
          {source:'green box'},{source:'red box'},{destination:'blue box'},{destination:null},
          {unit:'<em>bolts</em>'},{unit:'nuts'},{scenario_turn:1},{changes:null},{changes:[a,a]},
          {amount:2,changes:[{...a,after:6},{...b,after:7}]},{kind:'target',place:'red box',target:8},
          {changes:[a]},{changes:[b,a]},{changes:[null,b]},{changes:[{...a,before:9,after:8},b]},
          {changes:[a,{...b,after:9}]},{changes:[{...a,after:7.1},b]}]) {
          if (fields.log.children.length >= 40) fields.clear.listeners.click();
          const item = await show(edit);
          assert.equal(panel(item),undefined);
          assert.equal(rows(item).length,0);
          assert.equal(item.querySelector('.body').textContent,'A test response');
        }
        for (const facts of [null,[],[null,null],[{...saved[0],status:'conflict'},saved[1]]]) {
          assert.equal(panel(await show({},{facts})),undefined);
        }
        assert.equal(panel(await show({scenario_turn:1},{hypothetical:scenario})),undefined);
        assert.equal(panel(await show({},{hypothetical:scenario})),undefined);
        assert.equal(panel(await show({scenario_turn:1},{hypothetical:{...scenario,amount:4}})),undefined);
        """)

    def test_only_local_adaptive_plans_fill_empty_drafts_and_old_controls_retire(self):
        self.run_script(r"""
        await load();
        const old = plan(await show()), current = plan(await show());
        const before = calls.length;
        await click(old,preview);
        assert.equal(fields.prompt.value,'');
        type('Keep my draft');
        await click(current,preview);
        assert.equal(fields.prompt.value,'Keep my draft');
        type('');
        await draft(current,preview,'Preview this plan.');
        fields.mode.value = 'direct';
        fields.mode.listeners.change();
        assert.equal(fields.prompt.value,'');
        assert.ok(button(current,preview).hidden);
        fields.mode.value = 'adaptive';
        fields.mode.listeners.change();
        await click(current,preview);
        type('Preview this plan. Include the total.');
        fields.clear.listeners.click();
        assert.equal(fields.prompt.value,'Preview this plan. Include the total.');
        assert.equal(calls.length,before);
        for (const kind of ['model','assisted','fallback']) {
          fields.clear.listeners.click();
          const item = await chat(undefined,{...local,kind},{facts:saved,goal:{...goal,goal_turn:1}});
          assert.equal(plan(item),undefined);
        }
        for (const mode of ['direct','rei','adaptive']) {
          fields.clear.listeners.click();
          fields.mode.value=mode;
          fields['ideological-understanding'].checked=mode==='adaptive';
          assert.equal(plan(await show()),undefined);
        }
        """)
