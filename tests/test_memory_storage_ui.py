"""Exercise storage drafts, occupancy tables and independent browser checks."""
import shutil
import unittest

import test_memory_goals_ui as goals
from test_memory_capacity_ui import THREE
from test_memory_distribution_ui import RECORDS, UNDO
from test_memory_route_rates_ui import BASE, BOTH, CHECK, COST, QUOTES
from test_memory_routes_ui import BLOCK, ISOLATE, MOVE, REOPEN, SETUP


GREEN = "Set storage limit for the green box to 2 items."
ZERO = GREEN.replace("2 items", "0 items")
ONE = GREEN.replace("2 items", "1 item")
FREE = "Clear storage limit for the green box."
RESET = "Clear all storage limits."
STORAGE = QUOTES + r"""
const set = 'Set storage limit', edit = 'Edit storage limit', clear = 'Clear storage limit';
const storage = box => box.querySelector('.storage');
const counts = box => group(storage(box),'tbody').children.map(row => row.children.map(textOf));
const heading = box => group(group(storage(box),'thead'),'tr').children.map(textOf);
const blockedStorage = box => {
  assert.equal(box.dataset.state,'unreachable');
  assert.match(textOf(box),/Storage limit prevents this plan/);
  assert.deepEqual(heading(box),['Container','Start','Limit']);
  assert.equal(button(box,preview),undefined);
  assert.equal(limits(box),undefined);
  assert.equal(box.querySelector('.transfers'),undefined);
  assert.ok(button(box,clear) && button(box,edit) && button(box,recorded));
};
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class StorageUITests(unittest.TestCase):
    run_script = goals.GoalUITests.run_script

    def test_limited_relay_drafts_show_peak_then_each_preview_step_and_undo(self):
        self.run_script(STORAGE + r"""
        await load();
        await submit(...replies[0]);
        const direct = await latest(1);
        await draft(direct,block,replies[2][0]);
        const relay = await latest(2);
        await draft(relay,set,replies[3][0]);
        const limited = await latest(3);
        assert.deepEqual(heading(limited),['Container','Start','Peak','Limit']);
        assert.deepEqual(counts(limited),[['green box','0','2','2']]);
        const trips = route(group(limited,'details'));
        assert.equal(trips.length,6);
        assert.deepEqual(trips,Array(3).fill(['Move 2 from the red box to the green box.',
                                              'Move 2 from the green box to the blue box.']).flat());
        assert.match(textOf(limits(limited)),/6 trips · 12 item movements/);
        assert.deepEqual(columns(limited),['Plan']);
        await draft(limited,check,'Check a budget of $11 and a deadline of 7 minutes at $1 per transfer '+
                                  'and $2 per item, 2 minutes per transfer and 30 seconds per item.');
        type('');
        await draft(limited,'Estimate cost','Which plan is cheaper at $1 per transfer and $2 per item?');
        type('');
        await draft(limited,preview,replies[4][0]);
        const projected = panel(await submit(...replies[4]));
        assert.equal(button(projected,edit),undefined);
        const steps = group(group(projected,'details'),'ol').children;
        for (const [i, step] of steps.entries())
          assert.ok(textOf(step).includes('green box '+(i%2 ? '2 → 0' : '0 → 2')+' (limit 2)'));
        await draft(projected,'Undo last step',replies[5][0]);
        const back = panel(await submit(...replies[5]));
        assert.match(textOf(group(back,'table')),/blue box04green box02/);
        await draft(back,recorded,replies[6][0]);
        const actual = await submit(...replies[6]);
        assert.match(textOf(actual.querySelector('.body')),/red box has 6 bolts/);
        assert.equal(rows(actual).length,0);
        assert.equal(data.size,0);
        """, SETUP, MOVE, BLOCK, GREEN, goals.PREVIEW, UNDO, RECORDS)

    def test_zero_limit_prevents_relay_but_keeps_direct_link_and_can_be_cleared(self):
        self.run_script(STORAGE + r"""
        await load();
        for (const entry of replies.slice(0,2)) await submit(...entry);
        const direct = await latest(2);
        assert.deepEqual(counts(direct),[['green box','0','0','0']]);
        await draft(direct,block,replies[3][0]);
        const stopped = await latest(3);
        blockedStorage(stopped);
        assert.deepEqual(counts(stopped),[['green box','0','0']]);
        await draft(stopped,edit,replies[2][0]);
        type(replies[4][0]);
        const restored = await latest(4);
        assert.deepEqual(counts(restored),[['green box','0','2','2']]);
        await draft(restored,clear,replies[5][0]);
        const full = await latest(5);
        assert.equal(storage(full),undefined);
        assert.equal(route(full).length,2);
        assert.ok(button(full,set));
        """, SETUP, MOVE, ZERO, BLOCK, GREEN, FREE)

    def test_start_and_end_conflicts_are_editable_and_multiple_limits_clear_together(self):
        self.run_script(STORAGE + r"""
        await load();
        for (const entry of replies.slice(0,2)) await submit(...entry);
        const start = await latest(2);
        blockedStorage(start);
        assert.match(textOf(storage(start)),/6 · over/);
        const fits = await latest(3);
        assert.deepEqual(counts(fits),[['red box','6','6','6']]);
        const end = await latest(4);
        blockedStorage(end);
        assert.deepEqual(counts(end),[['red box','6','6'],['blue box','0','5']]);
        await draft(end,edit,'Set storage limit for the blue box to 5 items.');
        type(replies[5][0]);
        const both = await latest(5);
        assert.deepEqual(counts(both),[['red box','6','6','6'],['blue box','0','6','6']]);
        await draft(both,'Clear all storage limits',replies[6][0]);
        assert.equal(storage(await latest(6)),undefined);
        """, SETUP, MOVE, "The red box can only hold 5 bolts.", "The red box can hold 6 bolts.",
                        "The blue box can only hold 5 bolts.", "The blue box can hold 6 bolts.", RESET)

    def test_full_intermediate_container_must_send_before_receiving(self):
        self.run_script(STORAGE + r"""
        await load();
        for (const entry of replies.slice(0,2)) await submit(...entry);
        const box = await latest(2);
        assert.deepEqual(counts(box),[['green box','2','2','2']]);
        assert.deepEqual(route(box),Array(2).fill(['Move 2 from the green box to the blue box.',
                                                   'Move 2 from the red box to the green box.']).flat());
        """, SETUP.replace("6", "4").replace("green box has 0", "green box has 2"),
                        MOVE.replace("6", "4").replace("green has exactly 0", "green has exactly 2")[:-1]
                        + " if the green box can hold at most 2 bolts?", BLOCK)

    def test_rate_comparison_tracks_selected_peak_and_recalculates_both_caps(self):
        self.run_script(STORAGE + r"""
        await load();
        for (const entry of replies.slice(0,4)) await submit(...entry);
        const mixed = await latest(4);
        assert.deepEqual(active(mixed),[false,true,false]);
        await draft(mixed,set,replies[5][0]);
        const blocked = await latest(5);
        conflict(blocked);
        assert.deepEqual(counts(blocked),[['green box','0','2']]);
        assert.deepEqual(totals(blocked),[['$16.00$6.00 over','2m'],['$12.00$2.00 over','9m4m over'],
                                          ['$6.00','12m7m over']]);
        await draft(blocked,'Increase budget by $2.00 · Extend deadline by 4m',replies[6][0]);
        const repaired = await latest(6);
        assert.deepEqual(active(repaired),[false,true,false]);
        assert.deepEqual(counts(repaired),[['green box','0','2','2']]);
        assert.match(textOf(repaired.querySelector('.capacity')),/5 trips · 9 item movements/);
        assert.equal(legs(group(repaired,'details')).length,5);
        """, SETUP, MOVE, THREE, CHECK.replace("$2", "$10").replace("1 minute", "5 minutes"),
                        BOTH, GREEN, "Use the limits for route 2.")

    def test_search_bound_and_trip_bound_are_distinct_from_storage_and_disconnection(self):
        self.run_script(STORAGE + r"""
        await load();
        await submit(...replies[0]);
        await latest(1);
        const large = await latest(2);
        assert.equal(route(large).length,1);
        const search = await latest(3);
        noRoute(search);
        assert.match(textOf(search),/Search limit reached/);
        const trips = await latest(4);
        noRoute(trips);
        assert.match(textOf(trips),/Trip limit exceeded/);
        const isolated = await latest(5);
        noRoute(isolated);
        assert.match(textOf(isolated),/No open route/);
        const restored = await latest(6);
        assert.equal(route(restored).length,1);
        """, SETUP.replace("6", "6000"), MOVE.replace("6", "6000"), ONE, BLOCK,
                        GREEN.replace("2", "100"), ISOLATE, REOPEN)

    def test_large_direct_plan_can_trade_extra_movement_for_a_trip_under_the_limit(self):
        setup = ("The red box has 0 bolts. The blue box has 71 bolts. The green box has 2 bolts. "
                 "The gold box has 1 bolt.")
        question = ("How many bolts should I move so red has at least 1, blue has at least 2, "
                    "green has exactly 0 and gold has at least 70 if the red box can hold at most 2 bolts")
        self.run_script(STORAGE + r"""
        await load();
        await submit(...replies[0]);
        const both = await latest(1);
        assert.deepEqual(active(both),[true,false]);
        await draft(both,'Choose route 2',replies[2][0]);
        const lighter = await latest(2);
        assert.deepEqual(active(lighter),[false,true]);
        assert.deepEqual(counts(lighter),[['red box','0','1','2']]);
        const only = await latest(3);
        assert.deepEqual(active(only),[true]);
        assert.match(textOf(limits(only)),/24 trips · 71 item movements/);
        assert.deepEqual(counts(only),[['red box','0','2','2']]);
        assert.ok(button(only,preview));
        await latest(4);
        const stopped = await latest(5);
        assert.match(textOf(stopped),/Trip limit exceeded/);
        assert.equal(button(stopped,preview),undefined);
        assert.ok(button(stopped,edit));
        """, setup, question + "?", "Choose route 2.", THREE, question + " if I can move at most 70 bolts?", THREE)

    def test_reject_malformed_limits_overfull_intermediate_trips_and_false_failures(self):
        self.run_script(STORAGE + r"""
        await load();
        const m = replies[2][1].audit.conversation_memory, g = m.goal;
        const [cap] = g.storage_limits, [a,b] = g.transfers, [o] = g.options;
        const wrong = [a,a,b,b,a,b], redLimit = {place:'red box',limit:6};
        const {changes,amount,preference,options,transfers,leg_totals,limits:report,...rest} = g;
        const inputs = changes.map(({place,before:value})=>({place,value}));
        for (const goal of [
          ...[undefined,null,[],[null],[cap,cap],[cap,redLimit],[{...cap,place:'pink box'}],
            ...[false,null,-1,1.25,1000000,0,1,3].map(limit=>[{...cap,limit}])
          ].map(storage_limits=>({...g,storage_limits})),
          {...g,transfers:wrong,options:[{...o,transfers:wrong}]},
          {...g,storage_limits:[{...redLimit,limit:5},cap]},
          {...rest,inputs,status:'unreachable',reason:'storage_limit'},
          {...rest,inputs,status:'unreachable',reason:'trip_limit',minimum_movement:12}
        ]) {
          fields.clear.listeners.click();
          for (const entry of replies.slice(0,2)) await submit(...entry);
          const item = await chat(undefined,local,{...m,goal});
          assert.equal(panel(item),undefined,JSON.stringify(goal));
          assert.equal(rows(item).length,0);
        }
        """, SETUP + " " + MOVE, BLOCK, GREEN)

    def test_bad_unselected_route_and_missing_cheaper_relay_suppress_controls(self):
        self.run_script(STORAGE + r"""
        await load();
        for (const entry of replies.slice(0,4)) await submit(...entry);
        const cheap = await latest(4);
        assert.deepEqual(active(cheap),[false,true]);
        assert.deepEqual(counts(cheap),[['green box','0','2','2']]);
        await draft(cheap,'Choose route 1',replies[5][0]);
        const direct = await latest(5);
        assert.deepEqual(counts(direct),[['green box','0','0','2']]);
        const m = replies[5][1].audit.conversation_memory, g = m.goal, l = g.limits;
        const [a,b] = g.options, [x,y] = b.transfers;
        for (const edit of [
          {options:[a,{...b,transfers:[x,x,y,y,x,y]}]},
          {options:[a],limits:{...l,fits:[true],cost:{...l.cost,totals:[800]}}}
        ]) {
          fields.clear.listeners.click();
          for (const entry of replies.slice(0,5)) await submit(...entry);
          assert.equal(panel(await chat(undefined,local,{...m,goal:{...g,...edit}})),undefined);
        }
        """, SETUP, MOVE, BASE, COST, GREEN, "Choose route 1.")

    def test_mixed_preview_limits_and_stale_drafts(self):
        self.run_script(STORAGE + r"""
        await load();
        for (const entry of replies.slice(0,2)) await submit(...entry);
        const prior = await latest(2);
        const current = await latest(3);
        await click(prior,set);
        assert.equal(fields.prompt.value,'');
        type('Leave this draft alone.');
        await click(current,clear);
        assert.equal(fields.prompt.value,'Leave this draft alone.');
        const m = replies[4][1].audit.conversation_memory, h = m.hypothetical;
        const [first,...tail] = h.steps;
        const [cap] = first.storage_limits;
        for (const steps of [
          [{...first,storage_limits:undefined},...tail],
          [{...first,storage_limits:[{...cap,limit:3}]},...tail],
          h.steps.map(s=>({...s,storage_limits:[{...cap,limit:1}]})),
          h.steps.map(s=>({...s,storage_limits:[{place:'red box',limit:5}]}))
        ]) {
          fields.clear.listeners.click();
          for (const entry of replies.slice(0,4)) await submit(...entry);
          assert.equal(panel(await chat(undefined,local,{...m,hypothetical:{...h,steps}})),undefined);
        }
        """, SETUP, MOVE, BLOCK, GREEN, goals.PREVIEW)
