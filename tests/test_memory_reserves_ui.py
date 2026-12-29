"""Exercise reserve drafts and independently replay published plans in the browser script."""
import shutil
import unittest

import test_memory_goals_ui as goals
from test_memory_capacity_ui import THREE
from test_memory_distribution_ui import RECORDS, UNDO
from test_memory_route_rates_ui import BASE, COST
from test_memory_routes_ui import BLOCK, ISOLATE, MOVE, SETUP
from test_memory_storage_ui import GREEN, ONE, STORAGE


START = SETUP.replace("6", "4").replace("green box has 0", "green box has 2")
TARGET = MOVE.replace("6", "4").replace("green has exactly 0", "green has exactly 2")
KEEP = "Set reserve for the green box to 1 item."
LOCK = KEEP.replace("1 item", "2 items")
CLEAR = "Clear reserve for the green box."
RESERVES = STORAGE + r"""
const keep = 'Set reserve', change = 'Edit reserve', release = 'Clear reserve';
const reserves = box => box.querySelector('.reserves');
const minima = box => group(reserves(box),'tbody').children.map(row => row.children.map(textOf));
const labels = box => group(group(reserves(box),'thead'),'tr').children.map(textOf);
const blockedReserve = box => {
  assert.equal(box.dataset.state,'unreachable');
  assert.match(textOf(box),/Reserve prevents this plan/);
  assert.deepEqual(labels(box),['Container','Start','Reserve']);
  assert.equal(button(box,preview),undefined);
  assert.equal(limits(box),undefined);
  assert.equal(box.querySelector('.transfers'),undefined);
  assert.ok(button(box,release) && button(box,change) && button(box,recorded));
};
async function reject(index, edit) {
  fields.clear.listeners.click();
  for (const entry of replies.slice(0,index)) await submit(...entry);
  const m = replies[index][1].audit.conversation_memory;
  const item = await chat(undefined,local,{...m,...edit});
  assert.equal(panel(item),undefined,JSON.stringify(edit));
  assert.equal(rows(item).length,0);
}
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class ReserveUITests(unittest.TestCase):
    run_script = goals.GoalUITests.run_script

    def test_full_relay_shows_lowest_and_peak_then_preview_and_undo(self):
        self.run_script(RESERVES + r"""
        await load();
        for (const entry of replies.slice(0,3)) await submit(...entry);
        const relay = await latest(3);
        await draft(relay,keep,replies[4][0]);
        const limited = await latest(4);
        assert.deepEqual(labels(limited),['Container','Start','Lowest','Reserve']);
        assert.deepEqual(minima(limited),[['green box','2','1','1']]);
        assert.deepEqual(counts(limited),[['green box','2','2','2']]);
        const trips = route(group(limited,'details'));
        assert.deepEqual(trips,Array(4).fill(['Move 1 from the green box to the blue box.',
                                              'Move 1 from the red box to the green box.']).flat());
        assert.match(textOf(limits(limited)),/8 trips · 8 item movements/);
        await draft(limited,preview,replies[5][0]);
        const projected = panel(await submit(...replies[5]));
        assert.equal(button(projected,change),undefined);
        const steps = group(group(projected,'details'),'ol').children;
        assert.equal(steps.length,8);
        for (const [i, step] of steps.entries())
          assert.ok(textOf(step).includes('green box '+(i%2 ? '1 → 2' : '2 → 1')+' (limit 2) (reserve 1)'));
        await draft(projected,'Undo last step',replies[6][0]);
        const back = panel(await submit(...replies[6]));
        assert.match(textOf(group(back,'table')),/blue box04green box21/);
        await draft(back,recorded,replies[7][0]);
        const actual = await submit(...replies[7]);
        assert.match(textOf(actual.querySelector('.body')),/green box has 2 bolts/);
        assert.equal(rows(actual).length,0);
        assert.equal(data.size,0);
        """, START, TARGET, BLOCK, GREEN, KEEP, goals.PREVIEW, UNDO, RECORDS)

    def test_locked_relay_can_be_edited_or_cleared_without_removing_storage(self):
        self.run_script(RESERVES + r"""
        await load();
        for (const entry of replies.slice(0,4)) await submit(...entry);
        const open = await latest(4);
        await draft(open,change,replies[4][0]);
        type(replies[5][0]);
        const locked = await latest(5);
        blockedReserve(locked);
        assert.deepEqual(minima(locked),[['green box','2','2']]);
        await draft(locked,release,replies[6][0]);
        const restored = await latest(6);
        assert.equal(reserves(restored),undefined);
        assert.deepEqual(counts(restored),[['green box','2','2','2']]);
        assert.equal(route(restored).length,4);
        await click(locked,change);
        assert.equal(fields.prompt.value,'');
        type('Keep this draft.');
        await click(restored,keep);
        assert.equal(fields.prompt.value,'Keep this draft.');
        """, START, TARGET, BLOCK, GREEN, KEEP, LOCK, CLEAR)

    def test_single_transfer_preview_identifies_a_reserve_that_never_moves(self):
        self.run_script(RESERVES + r"""
        await load();
        for (const entry of replies.slice(0,2)) await submit(...entry);
        const direct = await latest(2);
        assert.equal(storage(direct),undefined);
        assert.deepEqual(minima(direct),[['green box','2','2','1']]);
        await draft(direct,preview,replies[3][0]);
        const projected = panel(await submit(...replies[3]));
        assert.match(textOf(group(projected,'ol')),/green box 2 \(reserve 1\)/);
        """, START, TARGET, KEEP, goals.PREVIEW)

    def test_reserves_and_storage_on_different_boxes_zero_and_clear_all(self):
        self.run_script(RESERVES + r"""
        await load();
        for (const entry of replies.slice(0,2)) await submit(...entry);
        const capped = await latest(2);
        await draft(capped,keep,replies[3][0]);
        const first = await latest(3);
        assert.deepEqual(minima(first),[['green box','2','2','1']]);
        assert.deepEqual(counts(first),[['blue box','0','4','4']]);
        await draft(first,keep,replies[4][0]);
        const blocked = await latest(4);
        blockedReserve(blocked);
        await draft(blocked,change,replies[4][0]);
        type(replies[5][0]);
        const both = await latest(5);
        assert.deepEqual(minima(both),[['red box','4','0','0'],['green box','2','2','1']]);
        const cappedTrips = await latest(6);
        assert.equal(route(cappedTrips).length,2);
        assert.deepEqual(minima(cappedTrips),minima(both));
        await draft(cappedTrips,'Clear all reserves',replies[7][0]);
        const restored = await latest(7);
        assert.equal(reserves(restored),undefined);
        assert.deepEqual(counts(restored),counts(first));
        """, START, TARGET, "Set storage limit for the blue box to 4 items.", KEEP,
                        KEEP.replace("green", "red"), "Set reserve for the red box to 0 items.", THREE,
                        "Clear all reserves.")

    def test_reserve_start_conflict_and_other_reasons_are_distinct(self):
        self.run_script(RESERVES + r"""
        await load();
        for (const entry of replies.slice(0,2)) await submit(...entry);
        const below = await latest(2);
        blockedReserve(below);
        assert.match(textOf(reserves(below)),/0 · below/);
        await latest(3);
        await latest(4);
        blockedReserve(await latest(5));
        blockedStorage(await latest(6));
        await latest(7);
        await latest(8);
        const isolated = await latest(9);
        noRoute(isolated);
        assert.match(textOf(isolated),/No open route/);
        """, START, TARGET, KEEP.replace("green", "blue"), CLEAR.replace("green", "blue"),
                        LOCK, ONE, KEEP, GREEN, BLOCK, ISOLATE)

    def test_search_uses_only_available_items_and_can_leave_all_items_reserved(self):
        self.run_script(RESERVES + r"""
        await load();
        await submit(...replies[0]);
        await latest(1);
        assert.match(textOf(await latest(2)),/Search limit reached/);
        const relay = await latest(3);
        assert.equal(route(relay).length,2);
        assert.deepEqual(minima(relay),[['green box','999999','999999','999999']]);
        await latest(4);
        await latest(5);
        const met = await latest(6);
        assert.equal(met.dataset.state,'already');
        assert.deepEqual(minima(met),[['red box','6000','6000','6000'],['green box','999999','999999','999999']]);
        """, START.replace("4", "6000").replace("2", "999999"), TARGET.replace("4", "6000").replace("2", "999999"),
                        BLOCK, LOCK.replace("2", "999999"),
                        "How many bolts should I move so red has exactly 6000, blue has exactly 0 and green has exactly 999999?",
                        "Set reserve for the red box to 6000 items.", LOCK.replace("2", "999999"))

    def test_reject_invalid_reserves_bad_intermediate_stock_and_false_failure(self):
        self.run_script(RESERVES + r"""
        await load();
        const g = replies[4][1].audit.conversation_memory.goal;
        const [r] = g.reserves, [a,b] = g.transfers, [o] = g.options;
        const wrong = [a,a,b,b,a,b,a,b], red = {place:'red box',minimum:0};
        const {changes,amount,preference,options,transfers,leg_totals,limits:report,...rest} = g;
        const inputs = changes.map(({place,before:value})=>({place,value}));
        for (const goal of [
          ...[undefined,null,[],[null],[r,r],[r,red],[{...r,place:'pink box'}],
            ...[false,null,-1,1.25,1000000,0,2,3].map(minimum=>[{...r,minimum}])
          ].map(reserves=>({...g,reserves})),
          {...g,transfers:wrong,options:[{...o,transfers:wrong}]},
          {...rest,inputs,status:'unreachable',reason:'reserve_limit'},
          {...rest,inputs,status:'unreachable',reason:'storage_limit'},
          {...rest,inputs,status:'unreachable',reason:'trip_limit',minimum_movement:8}
        ]) await reject(4,{goal});
        """, START, TARGET, BLOCK, GREEN, KEEP)

    def test_unselected_reserve_breach_or_missing_cheaper_plan_suppresses_controls(self):
        self.run_script(RESERVES + r"""
        await load();
        for (const entry of replies.slice(0,5)) await submit(...entry);
        const cheap = await latest(5);
        assert.deepEqual(active(cheap),[false,true]);
        assert.deepEqual(minima(cheap),[['green box','2','1','1']]);
        assert.deepEqual(totals(cheap),[['$10.00'],['$8.00']]);
        await draft(cheap,'Choose route 1',replies[6][0]);
        const direct = await latest(6);
        assert.deepEqual(minima(direct),[['green box','2','2','1']]);
        const blocked = await latest(7);
        conflict(blocked);
        assert.deepEqual(minima(blocked),[['green box','2','1']]);
        const g = replies[6][1].audit.conversation_memory.goal, l = g.limits;
        const [a,b] = g.options, [x,y] = b.transfers;
        for (const edit of [
          {options:[a,{...b,transfers:[x,x,y,y,x,y,x,y]}]},
          {options:[a],limits:{...l,fits:[true],cost:{...l.cost,totals:[1000]}}}
        ]) await reject(6,{goal:{...g,...edit}});
        """, START, TARGET, BASE, COST.replace("$8", "$10"), GREEN, KEEP, "Choose route 1.",
                        "Check a budget of $6 at $1 per transfer and $0 per item.")

    def test_reject_inconsistent_preview_rules_or_breaches_at_start_and_after_a_trip(self):
        self.run_script(RESERVES + r"""
        await load();
        const h = replies[5][1].audit.conversation_memory.hypothetical;
        const [first,...tail] = h.steps, [r] = first.reserves;
        for (const steps of [
          [{...first,reserves:undefined},...tail],
          [{...first,reserves:[{...r,minimum:0}]},...tail],
          h.steps.map(s=>({...s,reserves:[{...r,minimum:2}]})),
          h.steps.map(s=>({...s,reserves:[{place:'blue box',minimum:1}]}))
        ]) await reject(5,{hypothetical:{...h,steps}});
        """, START, TARGET, BLOCK, GREEN, KEEP, goals.PREVIEW)
