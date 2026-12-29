"""Replay changed destinations, charges, recovery actions and the trip result editor."""
import shutil
import unittest

import test_memory_goals_ui as goals
from test_memory_actual_ui import COMPLETE, DEFAULTS, EDITOR, MOVE, NEXT, PLAN, PRICED, RECORDS, SETUP, TWO
from test_memory_route_rates_ui import BOTH
from test_memory_routes_ui import ISOLATE


REDIRECT = "I completed the next trip to the green box."
CORRECT = "Trip 1 went to the green box."
RESTORE = "Trip 1 went to the blue box."
SHORT = "I completed the next trip with 1 item to the green box. It cost $1.50 and took 3 minutes."
REVIEW = "Show current progress."
GREEN_RATE = BOTH.replace("blue", "green")
DESTINATIONS = EDITOR + r"""
const destinationMenu = form => group(form.children.find(e=>e.textContent==='Actual destination'),'select');
const optionsOf = form => destinationMenu(form).children.map(textOf);
const chooseTrip = (box, value) => {
  const form = editor(box), menu = tripMenu(form);
  assert.ok(menu.children.some(e=>e.value===value));
  menu.value = value;
  menu.listeners.change();
  return form;
};
async function redirect(box, trip, to, actuals, message) {
  const form = chooseTrip(box,trip), menu = destinationMenu(form);
  assert.ok(menu.children.some(e => e.value===to));
  menu.value = to;
  fieldsOf(form).forEach((input,i)=>input.value=actuals[i] ?? '');
  await draft(form,'Fill draft',message);
}
const currentCounts = box => group(group(box,'table'),'tbody').children.map(row=>textOf(row.children[1]));
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class DestinationUITests(unittest.TestCase):
    run_script = goals.GoalUITests.run_script

    def test_next_trip_wrong_destination_then_correct_back(self):
        self.run_script(DESTINATIONS + r"""
        const initial = await start(2);
        assert.deepEqual(optionsOf(editor(initial)),['Keep blue box','green box']);
        await redirect(initial,'next','green box',[],replies[3][0]);
        const changed = await latest(3);
        assert.deepEqual(currentCounts(changed),['4','0','2']);
        assert.deepEqual(values(changed),[['Trips','1','3','4'],['Item movements','2','6','8']]);
        assert.match(textOf(changed),/Delivered to green box · Planned for blue box/);
        assert.ok(route(changed).includes('Move 2 from the green box to the blue box.'));
        assert.deepEqual(optionsOf(chooseTrip(changed,'1')),['Keep green box','blue box']);
        await redirect(changed,'1','blue box',[],replies[4][0]);
        const restored = await latest(4);
        assert.deepEqual(currentCounts(restored),['4','2','0']);
        assert.deepEqual(values(restored)[0],['Trips','1','2','3']);
        assert.match(textOf(restored),/Delivered to blue box · As planned/);
        await report(restored,'1',['','1.25'],replies[5][0]);
        const billed = await latest(5);
        assert.match(textOf(billed),/Delivered to blue box · As planned.*Reported \$1\.25/);
        const records = await submit(...replies[6]);
        assert.match(textOf(records.querySelector('.body')),/red box has 6 bolts/);
        assert.equal(data.size,0);
        """, *PLAN, REDIRECT, RESTORE, "Trip 1 cost $1.25.", RECORDS)

    def test_combined_drafts_resolve_short_delivery_and_reprice_remaining_trips(self):
        self.run_script(DESTINATIONS + r"""
        const initial = await start(4);
        await redirect(initial,'next','green box',['1','1.50','3'],replies[5][0]);
        const short = await latest(5);
        conflict(short);
        assert.deepEqual(currentCounts(short),['5','0','1']);
        assert.deepEqual(values(short),[['Trips','1'],['Item movements','1'],['Cost','$1.50'],['Time','3m']]);
        assert.match(textOf(short),/Delivered to green box · Planned for blue box.*Reported \$1\.50 · 3m/);
        assert.ok(button(short,'Increase budget by $2.50 · Extend deadline by 5m'));
        await redirect(short,'1','blue box',['2','0','1','20'],replies[6][0]);
        const fixed = await latest(6);
        assert.deepEqual(currentCounts(fixed),['4','2','0']);
        assert.deepEqual(values(fixed).slice(2),[['Cost','$0.00','$2.00','$2.00'],['Time','1m 20s','4m','5m 20s']]);
        assert.match(textOf(fixed),/Delivered to blue box · As planned.*Reported \$0\.00 · 1m 20s/);
        """, *PRICED, SHORT, "Trip 1 delivered 2 items to the blue box. It cost $0 and took 80 seconds.")

    def test_frozen_directional_prices_and_subsequent_explicit_duration(self):
        self.run_script(DESTINATIONS + r"""
        const first = await start(5);
        assert.match(textOf(first),/Estimated \$1\.00 · 2m/);
        const priced = await latest(6);
        await redirect(priced,'1','green box',[],replies[7][0]);
        const wrong = await latest(7);
        assert.match(textOf(wrong),/Delivered to green box · Planned for blue box.*Estimated \$8\.00 · 1m/);
        const later = await latest(8);
        assert.match(textOf(later),/Delivered to green box · Planned for blue box.*Reported 10s.*Estimated \$8\.00/);
        const original = await latest(9);
        assert.match(textOf(original),/Delivered to blue box · As planned.*Reported 10s.*Estimated \$1\.00/);
        """, *PLAN, GREEN_RATE, DEFAULTS, NEXT, "The route from red to green costs $5 and takes 3 minutes per trip.",
                        CORRECT, "Trip 1 took 10 seconds.", RESTORE)

    def test_revise_previous_batch_then_recover_from_the_actual_location(self):
        self.run_script(DESTINATIONS + r"""
        const done = await start(3);
        assert.match(textOf(done),/Delivery complete/);
        await redirect(done,'2','green box',[],replies[4][0]);
        const resumed = await latest(4);
        assert.deepEqual(currentCounts(resumed),['0','4','2']);
        assert.deepEqual(route(resumed),['Move 2 from the green box to the blue box.']);
        assert.deepEqual(values(resumed)[0],['Trips','3','1','4']);
        const fixed = await latest(5);
        assert.match(textOf(fixed),/Delivery complete/);
        assert.deepEqual(values(fixed)[1],['Item movements','8','0','8']);
        assert.deepEqual(optionsOf(chooseTrip(fixed,'4')),['Keep blue box','red box']);
        assert.deepEqual(optionsOf(chooseTrip(fixed,'2')),['Keep green box','blue box']);
        const invalid = await latest(6);
        assert.equal(invalid,undefined);
        assert.deepEqual(currentCounts(await latest(7)),['0','6','0']);
        """, *PLAN, COMPLETE, "Trip 2 went to the green box.", NEXT, "Trip 2 went to the blue box.", REVIEW)

    def test_unreachable_can_still_correct_a_misdirected_delivery(self):
        self.run_script(DESTINATIONS + r"""
        noRoute(await start(4));
        const stranded = await latest(5);
        noRoute(stranded);
        assert.deepEqual(currentCounts(stranded),['0','0','6']);
        assert.deepEqual(tripMenu(editor(stranded)).children.map(textOf),['Correct trip 1 · red box → green box']);
        await redirect(stranded,'1','blue box',[],replies[6][0]);
        const restored = await latest(6);
        assert.match(textOf(restored),/Delivery complete/);
        assert.deepEqual(currentCounts(restored),['0','6','0']);
        """, SETUP, MOVE, REDIRECT, ISOLATE, "Block the route from green to red.", REVIEW, RESTORE)

    def test_empty_trip_and_editor_state_are_bound_to_the_selected_source(self):
        self.run_script(DESTINATIONS + r"""
        const first = await start(2);
        await redirect(first,'next','green box',['0'],replies[3][0]);
        const empty = await latest(3);
        assert.match(textOf(empty),/Empty trip to green box · Planned for blue box/);
        assert.deepEqual(currentCounts(empty),['6','0','0']);
        const f = editor(empty), to = destinationMenu(f);
        to.value = 'green box';
        fieldsOf(f)[0].value = '1';
        chooseTrip(empty,'1');
        assert.equal(to.value,'');
        assert.ok(fieldsOf(f).every(input=>input.value===''));
        const before = calls.length;
        for (const bad of ['red box','unknown box','green box']) {
          to.value=bad;
          await click(f,'Fill draft');
          assert.ok(textOf(f.querySelector('.error')));
          assert.equal(fields.prompt.value,'');
          assert.equal(calls.length,before);
        }
        await redirect(empty,'1','blue box',['1'],replies[4][0]);
        assert.deepEqual(currentCounts(await latest(4)),['5','1','0']);
        await click(f,'Fill draft');
        assert.equal(fields.prompt.value,'');
        """, *PLAN, "I completed the next trip with 0 items to the green box.", "Trip 1 delivered 1 item to the blue box.")

    def test_omitted_swapped_or_mispriced_destination_metadata_suppresses_actions(self):
        self.run_script(DESTINATIONS + r"""
        await load();
        const h = replies[5][1].audit.conversation_memory.hypothetical;
        const [step] = h.steps, paid = step.completed, observed = paid.actual;
        const alter = edit => ({hypothetical:{...h,steps:[{...step,...edit}]}});
        for (const name of ['planned_destination','destination']) {
          for (const value of [null,undefined,{},false,'gold box','red box',
                               name==='planned_destination'?'green box':'blue box'])
            await reject(5,alter({completed:{...paid,actual:{...observed,[name]:value}}}));
        }
        for (const destination of ['blue box', 'red box','other box',false,null])
          await reject(5,alter({destination}));
        await reject(5,alter({place:'green box'}));
        await reject(5,alter({completed:{...paid,actual:undefined}}));
        await reject(5,alter({completed:{...paid,cost:{...paid.cost,per_transfer:100,total:100}}}));
        await reject(5,alter({completed:{...paid,time:{...paid.time,per_transfer:120,total:120}}}));
        const next = replies[6][1].audit.conversation_memory.hypothetical;
        await reject(6,{hypothetical:{...next,steps:[{...step,completed:{...paid,actual:{...observed,turn:9}}}]}});
        """, *PLAN, GREEN_RATE, DEFAULTS, REDIRECT, REVIEW)

    def test_clarify_a_missing_destination_after_all_trips_finished(self):
        self.run_script(DESTINATIONS + r"""
        const finished = await start(3);
        assert.match(textOf(finished),/Delivery complete/);
        const prompt = await submit(...replies[4]);
        assert.equal(plan(prompt),undefined);
        const recovery = await latest(5);
        assert.deepEqual(currentCounts(recovery),['0','4','2']);
        assert.deepEqual(route(recovery),['Move 2 from the green box to the blue box.']);
        assert.match(textOf(recovery),/Delivered to green box · Planned for blue box/);
        assert.deepEqual(optionsOf(chooseTrip(recovery,'next')),['Keep blue box','red box']);
        assert.deepEqual(optionsOf(chooseTrip(recovery,'3')),['Keep green box','blue box']);
        assert.match(textOf(await latest(6)),/Delivery complete/);
        """, *PLAN, COMPLETE, "That trip went to the wrong box.", "green", NEXT)
