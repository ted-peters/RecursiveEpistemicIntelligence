"""Exercise the trip editor and independently validate reports, revisions and totals."""
import shutil
import unittest

import test_memory_goals_ui as goals
from test_memory_checkpoint_ui import BLOCK, DEFAULTS, MOVE, NEXT, PAIR, PROGRESS, RECORDS, SETUP, TWO


PLAN = (SETUP, MOVE, TWO)
PRICED = (*PLAN, "Check a budget of $3 and a deadline of 6 minutes.", DEFAULTS)
RESULT = "I completed the next trip with 1 item. It cost $1.50 and took 3 minutes."
EMPTY = "Correct trip 1 to 0 items."
COMPLETE = "I completed all remaining trips."
EDITOR = PROGRESS + r"""
const editor = box => box.querySelector('.trip-result');
const tripMenu = form => group(group(form,'label'),'select');
const fieldsOf = form => form.querySelector('.measures').children.map(label => group(label,'input'));
const report = async (box, trip, fields, message) => {
  const form = editor(box), menu = tripMenu(form);
  assert.ok(menu.children.some(option=>option.value===trip));
  menu.value = trip;
  menu.listeners.change();
  fieldsOf(form).forEach((input, i) => input.value = fields[i] ?? '');
  await draft(form,'Fill draft',message);
};
const start = async i => {
  await load();
  for (const entry of replies.slice(0,i)) await submit(...entry);
  return latest(i);
};
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class ActualUITests(unittest.TestCase):
    run_script = goals.GoalUITests.run_script

    def test_report_and_revise_against_original_budget(self):
        self.run_script(EDITOR + r"""
        const initial = await start(4);
        await report(initial,'next',['1','1.50','3'],replies[5][0]);
        const short = await latest(5);
        assert.ok(editor(initial).hidden);
        conflict(short);
        assert.deepEqual(values(short),[['Trips','1'],['Item movements','1'],['Cost','$1.50'],['Time','3m']]);
        assert.match(textOf(short),/1 moved \(2 planned\).*Reported \$1\.50 · 3m/);
        assert.ok(button(short,'Increase budget by $1.50 · Extend deadline by 3m'));
        await report(short,'1',['2','0','1'],replies[6][0]);
        const fixed = await latest(6);
        assert.deepEqual(values(fixed).slice(2),[['Cost','$0.00','$2.00','$2.00'],['Time','1m','4m','5m']]);
        const second = await latest(7);
        await report(second,'1',['0'],replies[8][0]);
        const empty = await latest(8);
        conflict(empty);
        assert.deepEqual(values(empty),[['Trips','2'],['Item movements','2'],['Cost','$1.00'],['Time','3m']]);
        assert.match(textOf(empty),/0 moved \(2 planned\).*red box 6 → 4/);
        await report(empty,'2',['','0','','0'],replies[9][0]);
        const affordable = await latest(9);
        assert.deepEqual(values(affordable),[['Trips','2','2','4'],['Item movements','2','4','6'],
                                           ['Cost','$0.00','$2.00','$2.00'],['Time','1m','4m','5m']]);
        const records = await submit(...replies[10]);
        assert.match(textOf(records.querySelector('.body')),/red box has 6 bolts/);
        assert.equal(data.size,0);
        """, *PRICED, RESULT, "Correct trip 1 to 2 items. It cost $0 and took 1 minute.", NEXT, EMPTY,
                        "Trip 2 cost $0 and took 0 seconds.", RECORDS)

    def test_completed_overrun_shows_receipt_without_new_limit_actions(self):
        self.run_script(EDITOR + r"""
        const done = await start(5);
        await report(done,'1',['','2','4'],replies[6][0]);
        const over = await latest(6);
        noCompletion(over);
        assert.match(textOf(over),/Delivery complete.*\$1\.00 over budget.*2m past the deadline/);
        assert.equal(limits(over),undefined);
        assert.equal(button(over,repair),undefined);
        assert.deepEqual(values(over).slice(2),[['Cost','$4.00','$0.00','$4.00'],['Time','8m','0s','8m']]);
        const adjusted = await latest(7);
        conflict(adjusted);
        assert.deepEqual(values(adjusted).slice(0,2),[['Trips','3'],['Item movements','5']]);
        const g = replies[6][1].audit.conversation_memory.goal;
        for (const invalid of [{fits:[true]},{adjustments:[{preference:'route_1',budget:100,deadline:120}]}])
          await reject(6,{goal:{...g,limits:{...g.limits,...invalid}}});
        """, *PRICED, COMPLETE, "Trip 1 cost $2 and took 4 minutes.", "Correct trip 2 to 1 item.")

    def test_reported_cost_and_duration_never_become_default_rates(self):
        self.run_script(EDITOR + r"""
        const partial = await start(3);
        assert.deepEqual(values(partial).slice(2),
          [['Cost','$1.50','Unknown','Unknown'],['Time','3m','Unknown','Unknown']]);
        const next = await latest(4);
        assert.equal(values(next).length,2);
        await report(next,'2',['','1.25'],replies[5][0]);
        const cost = await latest(5);
        assert.deepEqual(values(cost).slice(2),[['Cost','$2.75','Unknown','Unknown']]);
        await report(cost,'next',['','','1','25'],replies[6][0]);
        const incomplete = await latest(6);
        assert.match(textOf(incomplete),/Reported 1m 25s/);
        const previewed = panel(await submit(...replies[7]));
        assert.match(textOf(previewed),/Reported \$1\.50.*Reported \$1\.25.*Reported 1m 25s.*Projected/);
        assert.equal(editor(previewed),undefined);
        """, *PLAN, RESULT, NEXT, "Trip 2 cost $1.25.", "I completed the next trip. It took 85 seconds.",
                        goals.PREVIEW)

    def test_invalid_editor_values_stay_local_and_switching_trips_clears_fields(self):
        self.run_script(EDITOR + r"""
        const box = await start(3), form = editor(box), menu = tripMenu(form);
        assert.equal(menu.value,'next');
        assert.deepEqual(menu.children.map(textOf),['Complete trip 2 · red box → blue box',
                                                   'Correct trip 1 · red box → blue box']);
        const before = calls.length;
        for (const values of [[],['-2'],['1.5'],['1000000'],['','1.234'],['','$3'],['','','.5'],['','','','-1']]) {
          fieldsOf(form).forEach((input,i)=>input.value=values[i] ?? '');
          await click(form,'Fill draft');
          assert.ok(textOf(form.querySelector('.error')));
          assert.equal(fields.prompt.value,'');
          assert.equal(calls.length,before);
        }
        menu.value='1';
        menu.listeners.change();
        assert.ok(fieldsOf(form).every(input=>input.value===''));
        type('My draft');
        fieldsOf(form)[0].value='1';
        await click(form,'Fill draft');
        assert.equal(fields.prompt.value,'My draft');
        type('');
        await report(box,'1',['1','.01','','0'],replies[4][0]);
        const changed = await latest(4);
        await click(form,'Fill draft');
        assert.equal(fields.prompt.value,'');
        assert.match(textOf(changed),/Reported \$0\.01 · 0s/);
        """, *PLAN, NEXT, "Correct trip 1 to 1 item. It cost $0.01 and took 0 seconds.")

    def test_invalid_relay_revision_preserves_previous_offer_and_replays_later_trips(self):
        self.run_script(EDITOR + r"""
        const done = await start(3);
        assert.match(textOf(done),/Delivery complete/);
        assert.equal(await latest(4),undefined);
        const first = await latest(5);
        assert.deepEqual(values(first)[1],['Item movements','10','2','12']);
        const next = await latest(6);
        assert.deepEqual(values(next)[1],['Item movements','9','3','12']);
        assert.match(textOf(next),/green box 5 → 1/);
        assert.match(textOf(await latest(7)),/Delivery complete/);
        """, SETUP, MOVE, BLOCK, PAIR, "Correct trip 1 to 5 items.", "Correct trip 2 to 4 items.",
                        "Correct trip 1 to 5 items.", COMPLETE)

    def test_recompute_only_estimates_at_corrected_load(self):
        self.run_script(EDITOR + r"""
        const first = await start(4);
        assert.match(textOf(first),/Estimated \$3\.00/);
        assert.deepEqual(values(first)[2],['Cost','$3.00','$13.00','$16.00']);
        const revised = await latest(5);
        assert.match(textOf(revised),/Reported \$0\.50/);
        const empty = await latest(6);
        assert.deepEqual(values(empty)[2],['Cost','$0.50','$15.00','$15.50']);
        assert.match(textOf(empty),/0 moved \(2 planned\).*Reported \$0\.50/);
        """, *PLAN, "Which plan is cheaper at $1 per transfer and $2 per item?",
                        "I delivered one bolt instead of two.", "Trip 1 cost 50 cents.", EMPTY)

    def test_set_future_rates_only_when_all_past_costs_are_known(self):
        self.run_script(EDITOR + r"""
        const first = await start(3);
        assert.equal(button(first,'Estimate time'),undefined);
        await draft(first,'Estimate cost',replies[4][0]);
        const priced = await latest(4);
        assert.deepEqual(values(priced)[2],['Cost','$3.00','$10.00','$13.00']);
        assert.deepEqual(values(await latest(5))[2],['Cost','$8.00','$5.00','$13.00']);
        assert.equal(await latest(6),undefined);
        const revised = await latest(7);
        assert.match(textOf(revised),/Reported 4m.*Estimated \$5\.00/);
        assert.deepEqual(values(revised)[2],['Cost','$8.00','$5.00','$13.00']);
        """, *PLAN, "I completed the next trip. It cost $3.",
                        "Which plan is cheaper at $1 per transfer and $2 per item?", NEXT,
                        "That trip took longer than expected.", "4 minutes.")

    def test_malformed_or_silently_rewritten_actuals_cannot_back_new_actions(self):
        self.run_script(EDITOR + r"""
        await load();
        const h = replies[5][1].audit.conversation_memory.hypothetical;
        const [step] = h.steps, paid = step.completed, observed = paid.actual;
        for (const actual of [null,undefined,[],{},...Object.entries({
          planned:[null,1,3],amount:[null,0,3,true],cost:[false,null,-1,151],time:[undefined,null,0,180.1],
          turn:[1,10,13]}).flatMap(([k,items])=>items.map(v=>({...observed,[k]:v})))])
          await reject(5,{hypothetical:{...h,steps:[{...step,completed:{...paid,actual}}]}});
        const next = replies[6][1].audit.conversation_memory, trail = next.hypothetical;
        const g = next.goal, cp = g.checkpoint;
        const amended = actual => ({...trail,steps:[{...step,completed:{...paid,actual}}]});
        // Even matching totals must not silently change the accepted report during a review.
        await reject(6,{hypothetical:amended({...observed,cost:151}),goal:{...g,checkpoint:{...cp,cost:151},
          limits:{...g.limits,cost:{...g.limits.cost,totals:[451]},adjustments:[
            {preference:'route_1',budget:151,deadline:180}]}}});
        await reject(6,{hypothetical:amended({...observed,turn:9})});
        """, *PRICED, RESULT, "Show current progress.")
