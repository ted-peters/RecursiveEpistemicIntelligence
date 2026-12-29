"""Check reported progress, remaining shipments and frozen charges in the browser."""
import shutil
import unittest

import test_memory_goals_ui as goals
from test_memory_capacity_ui import ONE, TWO, THREE
from test_memory_distribution_ui import RECORDS, UNDO
from test_memory_route_capacities_ui import CAPACITIES, DEFAULTS, DIRECT
from test_memory_route_rates_ui import BASE, BOTH, COST
from test_memory_routes_ui import BLOCK, MOVE, REOPEN, SETUP


NEXT = "I completed the next trip."
PAIR = "I completed the next 2 trips."
MIXED = (SETUP + " " + MOVE, DIRECT.replace("2 items", "3 items"), "Green can hold 3 bolts.", BOTH,
         DEFAULTS, "Check a budget of $10 and a deadline of 5 minutes.")
LIMITED = MOVE[:-1] + " if I can move at most 6 bolts?"
PROGRESS = CAPACITIES + r"""
const nextTrip = 'Complete next trip', bothTrips = 'Complete all 2 trips';
const progress = box => box.querySelector('.progress');
const stages = box => group(group(progress(box),'thead'),'tr').children.map(textOf);
const values = box => group(progress(box),'tbody').children.map(row => row.children.map(textOf));
const noCompletion = box => {
  assert.equal(button(box,nextTrip),undefined);
  assert.equal(button(box,bothTrips),undefined);
  assert.equal(button(box,preview),undefined);
  assert.equal(button(box,'Undo last step'),undefined);
};
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class CheckpointUITests(unittest.TestCase):
    run_script = goals.GoalUITests.run_script

    def test_selected_trip_paid_once_then_finish_both_remaining_trips(self):
        self.run_script(PROGRESS + r"""
        await load();
        for (const entry of replies.slice(0,5)) await submit(...entry);
        const delivery = await latest(5);
        await draft(delivery,nextTrip,replies[6][0]);
        const partial = await latest(6);
        assert.deepEqual(stages(partial),['Measure','Completed','Remaining','Total']);
        assert.deepEqual(values(partial),[['Trips','1','2','3'],['Item movements','3','6','9'],
                                        ['Cost','$8.00','$2.00','$10.00'],['Time','1m','4m','5m']]);
        assert.deepEqual(active(partial),[false,true]);
        assert.deepEqual(legs(partial),['$1.00 · 2m','$1.00 · 2m']);
        assert.match(textOf(limits(partial)),/Total cost.*Total time/);
        assert.match(textOf(limits(partial)),/\$16\.00.*\$6\.00 over/);
        assert.equal(button(partial,'Choose route 1'),undefined);
        assert.ok(button(delivery,nextTrip).hidden);
        await draft(partial,bothTrips,replies[7][0]);
        const done = await latest(7);
        noCompletion(done);
        assert.match(textOf(done),/Delivery complete/);
        assert.deepEqual(values(done),[['Trips','3','0','3'],['Item movements','9','0','9'],
                                     ['Cost','$10.00','$0.00','$10.00'],['Time','5m','0s','5m']]);
        await draft(done,recorded,replies[8][0]);
        const actual = await submit(...replies[8]);
        assert.match(textOf(actual.querySelector('.body')),/red box has 6 bolts/);
        assert.equal(rows(actual).length,0);
        assert.equal(data.size,0);
        """, *MIXED, NEXT, PAIR, RECORDS)

    def test_retry_bad_report_and_keep_unpriced_progress_unpriced(self):
        self.run_script(PROGRESS + r"""
        await load();
        for (const entry of replies.slice(0,2)) await submit(...entry);
        const plan1 = await latest(2);
        await draft(plan1,'Complete all 3 trips','I completed the next 3 trips.');
        type(replies[3][0]);
        const first = await latest(3);
        assert.deepEqual(values(first),[['Trips','1','2','3'],['Item movements','2','4','6']]);
        for (const name of ['Check limits','Set route rate','Set route time','Estimate cost','Estimate time'])
          assert.equal(button(first,name),undefined);
        assert.equal(await latest(4),undefined);
        const second = await latest(5);
        assert.deepEqual(values(second)[0],['Trips','2','1','3']);
        assert.equal(button(second,bothTrips),undefined);
        assert.equal(await latest(6),undefined);
        const done = await latest(7);
        noCompletion(done);
        assert.deepEqual(values(done)[0],['Trips','3','0','3']);
        """, SETUP, MOVE, TWO, NEXT, "I completed the first trip.", NEXT, "I completed the next 3 trips.", NEXT)

    def test_preview_and_undo_stop_at_last_completed_trip(self):
        self.run_script(PROGRESS + r"""
        await load();
        for (const entry of replies.slice(0,3)) await submit(...entry);
        const first = await latest(3);
        await draft(first,preview,replies[4][0]);
        const projected = panel(await submit(...replies[4]));
        const trail = group(projected,'ol').children;
        assert.equal(trail.length,3);
        assert.match(textOf(trail[0]),/Completed/);
        assert.match(textOf(trail[1]),/Projected/);
        assert.match(textOf(trail[2]),/Projected/);
        assert.equal(button(projected,nextTrip),undefined);
        await draft(projected,'Undo last step',replies[5][0]);
        const back = panel(await submit(...replies[5]));
        await draft(back,'Undo last step',replies[6][0]);
        const kept = panel(await submit(...replies[6]));
        noCompletion(kept);
        assert.match(textOf(kept),/Reported progress.*Completed/);
        const h = replies[4][1].audit.conversation_memory.hypothetical;
        const [a,b,c] = h.steps;
        await reject(4,{hypothetical:{...h,steps:[{...a,completed:undefined},b,c]}});
        await reject(4,{hypothetical:{...h,steps:[a,{...b,completed:a.completed},c]}});
        """, SETUP, MOVE, TWO, NEXT, goals.PREVIEW, UNDO, UNDO)

    def test_price_changes_are_prospective_and_budget_repairs_include_prior_cost(self):
        self.run_script(PROGRESS + r"""
        await load();
        for (const entry of replies.slice(0,4)) await submit(...entry);
        const first = await latest(4);
        assert.deepEqual(values(first)[2],['Cost','$1.00','$2.00','$3.00']);
        assert.equal(button(first,timeDraft),undefined);
        assert.ok(button(first,costDraft));
        const conflictBox = await latest(5);
        conflict(conflictBox);
        noCompletion(conflictBox);
        assert.deepEqual(stages(conflictBox),['Measure','Completed']);
        assert.deepEqual(values(conflictBox)[2],['Cost','$1.00']);
        await draft(conflictBox,'Increase budget by $1.00',replies[6][0]);
        const repaired = await latest(6);
        assert.deepEqual(values(repaired),values(first));
        await latest(7);
        const repriced = await latest(8);
        assert.deepEqual(values(repriced)[2],['Cost','$1.00','$4.00','$5.00']);
        assert.deepEqual(totals(repriced),[['$17.00'],['$11.00'],['$5.00']]);
        const second = await latest(9);
        assert.deepEqual(values(second)[2],['Cost','$2.00','$3.00','$5.00']);
        """, SETUP, MOVE, TWO, BASE, NEXT, "Check a budget of $2.", "Use the limits for route 1.",
                        "Check a budget of $20.", COST, NEXT)

    def test_residual_movement_limit_stays_in_effect_after_closure_and_reopen(self):
        self.run_script(PROGRESS + r"""
        await load();
        for (const entry of replies.slice(0,3)) await submit(...entry);
        const partial = await latest(3);
        assert.match(textOf(partial),/4 remaining of 6/);
        const blocked = await latest(4);
        noRoute(blocked);
        noCompletion(blocked);
        assert.match(textOf(blocked),/Movement limit exceeded/);
        assert.deepEqual(values(blocked),[['Trips','1'],['Item movements','2']]);
        await draft(blocked,reopen,replies[5][0]);
        assert.deepEqual(values(await latest(5)),values(partial));
        const g = replies[3][1].audit.conversation_memory.goal;
        await reject(3,{goal:{...g,limit:6}});
        await reject(3,{goal:{...g,limit:6,checkpoint:{...g.checkpoint,limit:8}}});
        """, SETUP, LIMITED, TWO, NEXT, BLOCK, REOPEN)

    def test_cap_of_24_includes_completed_trips_and_can_finish_at_the_boundary(self):
        self.run_script(PROGRESS + r"""
        await load();
        for (const entry of replies.slice(0,4)) await submit(...entry);
        const stopped = await latest(4);
        noCompletion(stopped);
        assert.match(textOf(stopped),/Trip limit exceeded/);
        assert.deepEqual(values(stopped)[0],['Trips','1']);
        const revised = await latest(5);
        assert.deepEqual(values(revised)[0],['Trips','1','12','13']);
        """, SETUP.replace("6", "26"), MOVE.replace("6", "26"), TWO, NEXT, ONE, TWO)
        self.run_script(PROGRESS + r"""
        await load();
        for (const entry of replies.slice(0,4)) await submit(...entry);
        const last = await latest(4);
        await draft(last,'Complete all 23 trips',replies[5][0]);
        const done = await latest(5);
        assert.deepEqual(values(done)[0],['Trips','24','0','24']);
        noCompletion(done);
        """, SETUP.replace("6", "25"), MOVE.replace("6", "25"), TWO, NEXT, ONE,
                        "I completed the next 23 trips.")

    def test_earlier_scenario_is_separate_from_reported_trips(self):
        self.run_script(PROGRESS + r"""
        await load();
        for (const entry of replies.slice(0,6)) await submit(...entry);
        const back = await latest(6);
        assert.deepEqual(values(back)[0],['Trips','1','2','3']);
        assert.match(textOf(back),/Projected.*Projected.*Completed/);
        assert.ok(button(back,nextTrip));
        """, SETUP, MOVE, THREE, goals.PREVIEW,
                        "How many bolts should I move so red has exactly 6, blue has exactly 0 and green has exactly 0?",
                        TWO, NEXT)

    def test_invalid_checkpoint_spend_totals_and_old_route_changes_suppress_controls(self):
        self.run_script(PROGRESS + r"""
        await load();
        const m = replies[6][1].audit.conversation_memory, g = m.goal, h = m.hypothetical;
        const cp = g.checkpoint, [step] = h.steps, paid = step.completed, before = paid.cost;
        const report = g.limits, cost = report.cost;
        for (const goal of [
          ...[null,undefined,{},...['trips','amount','limit','cost','time'].flatMap(k=>
            [false,-1,0,999999,undefined].map(v=>({...cp,[k]:v})))].map(checkpoint=>({...g,checkpoint})),
          {...g,request_turn:3},{...g,scenario_turn:11},
          {...g,limits:{...report,cost:{...cost,totals:[800,200]}}},
          {...g,limits:{...report,cost:{...cost,totals:[1600,200]}}},
          {...g,leg_totals:[{...g.leg_totals[0],cost:900},g.leg_totals[1]]},
        ]) await reject(6,{goal});
        for (const edit of [
          {completed:undefined},{completed:null},{completed:{...paid,cost:null}},
          {completed:{...paid,cost:{...before,total:0}}},{capacity:2},
          {route_capacities:undefined},{route_rates:undefined},{storage_limits:undefined},
          {completed:{...paid,cost:{per_transfer:500,per_item:100,total:800}}}
        ]) await reject(6,{hypothetical:{...h,steps:[{...step,...edit}]}});
        await reject(6,{hypothetical:undefined});
        """, *MIXED, NEXT)

    def test_failed_undo_keeps_the_offer_for_the_next_report(self):
        self.run_script(PROGRESS + r"""
        await load();
        for (const entry of replies.slice(0,4)) await submit(...entry);
        assert.equal(panel(await submit(...replies[4])),undefined);
        const done = await latest(5);
        assert.deepEqual(values(done)[0],['Trips','3','0','3']);
        assert.equal(limits(done),undefined);
        assert.deepEqual(done.children.filter(e=>e.tag==='button').map(textOf),[recorded]);
        """, SETUP, MOVE, TWO, NEXT, UNDO, PAIR)
