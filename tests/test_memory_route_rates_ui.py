"""Verify directional trip prices, comparisons and guarded drafts in the chat script."""
import shutil
import unittest

import test_memory_goals_ui as goals
from test_memory_capacity_ui import ONE, THREE, TWO
from test_memory_distribution_ui import RECORDS, UNDO
from test_memory_limits_ui import UI
from test_memory_routes_ui import BLOCK, ISOLATE, MOVE, ROUTES, SETUP


COST = "The route from the red box to the blue box costs $8 per trip."
TIME = "The route from the red box to the blue box takes 2 minutes per trip."
BOTH = COST.replace(" per trip.", " and takes 1 minute per trip.")
CLEAR = "Clear all route rates."
RATES = "$1 per transfer and $0 per item"
BASE = f"Which plan is cheaper at {RATES}?"
CHECK = f"Check a budget of $2 and a deadline of 1 minute at {RATES}, 2 minutes per transfer and 0 seconds per item."
QUOTES = ROUTES + UI + r"""
const rates = box => box.querySelector('.route-rates');
const totals = box => choicesIn(box).map(row=>row.children.slice(1).map(textOf));
const legs = box => box.querySelector('.transfers').children.map(row=>textOf(group(row,'small')));
const costDraft = 'Set route rate', editCost = 'Edit route rate', clearRates = 'Clear route rates';
const timeDraft = 'Set route time', editTime = 'Edit route time';
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class RouteRateUITests(unittest.TestCase):
    run_script = goals.GoalUITests.run_script

    def test_drafts_request_missing_defaults_then_offer_a_cheaper_relay(self):
        self.run_script(QUOTES + r"""
        await load();
        await submit(...replies[0]);
        const original = await latest(1);
        await draft(original,costDraft,replies[2][0]);
        assert.equal(await latest(2),undefined);
        assert.ok(button(original,costDraft).hidden);
        const relay = await latest(3);
        assert.deepEqual(active(relay),[false,true]);
        assert.deepEqual(columns(relay),['Plan','Cost']);
        assert.deepEqual(totals(relay),[['$8.00'],['$2.00']]);
        assert.deepEqual(legs(relay),['$1.00','$1.00']);
        assert.match(textOf(rates(relay)),/red box → blue box\$8\.00 per trip/);
        await draft(relay,editCost,replies[2][0]);
        type('');
        await draft(relay,check,'Check a budget of $11 at $1 per transfer and $0 per item.');
        type('');
        await draft(relay,'Compare outcomes',replies[4][0]);
        const both = await latest(4);
        await draft(both,'Choose route 1',replies[5][0]);
        const direct = await latest(5);
        assert.deepEqual(active(direct),[true,false]);
        assert.deepEqual(legs(direct),['$8.00']);
        await draft(direct,'Choose route 2','Choose route 2.');
        type('');
        await draft(direct,'Cheapest plan',replies[6][0]);
        const cheap = await latest(6);
        assert.deepEqual(legs(cheap),legs(relay));
        await draft(cheap,clearRates,replies[7][0]);
        const restored = await latest(7);
        assert.equal(rates(restored),undefined);
        assert.equal(button(restored,clearRates),undefined);
        assert.equal(route(restored).length,1);
        assert.equal(data.size,0);
        """, SETUP, MOVE, COST, RATES + ".", "Compare all plans.", "Choose route 1.",
                        "Choose the cheapest plan.", CLEAR)

    def test_time_override_zero_fee_preview_undo_and_return_to_recorded_values(self):
        self.run_script(QUOTES + r"""
        await load();
        for (const reply of replies.slice(0,3)) await submit(...reply);
        const quoted = await latest(3);
        await draft(quoted,timeDraft,replies[4][0]);
        assert.equal(await latest(4),undefined);
        const timed = await latest(5);
        await draft(timed,editTime,replies[4][0]);
        type('');
        assert.deepEqual(totals(timed),[['$9.50','2m'],['$5.00','6m']]);
        assert.deepEqual(legs(timed),['$9.50 · 2m']);
        const free = await latest(6);
        assert.deepEqual(totals(free),[['$1.50','2m']]);
        assert.deepEqual(active(free),[true]);
        assert.equal(button(free,'Choose route 2'),undefined);
        await draft(free,editCost,replies[6][0]);
        type('');
        const again = await latest(7);
        assert.deepEqual(legs(again),['$2.50 · 3m','$2.50 · 3m']);
        await draft(again,preview,replies[8][0]);
        const projected = panel(await submit(...replies[8]));
        assert.equal(group(projected,'ol').children.length,2);
        assert.equal(button(projected,clearRates),undefined);
        await draft(projected,'Undo last step',replies[9][0]);
        const back = panel(await submit(...replies[9]));
        assert.match(textOf(group(back,'table')),/green box06/);
        await draft(back,recorded,replies[10][0]);
        const real = await submit(...replies[10]);
        assert.match(textOf(real.querySelector('.body')),/red box has 6 bolts/);
        assert.equal(rows(real).length,0);
        """, SETUP, MOVE, BASE.replace("$0", "$0.25"), COST, TIME, "3 minutes per transfer and 0 seconds per item.",
                        COST.replace("$8", "$0"), COST, goals.PREVIEW, UNDO, RECORDS)

    def test_conflict_offers_only_attainable_repairs_and_preview_after_recheck(self):
        self.run_script(QUOTES + r"""
        await load();
        for (const entry of replies.slice(0,3)) await submit(...entry);
        const rejected = await latest(3);
        conflict(rejected);
        assert.deepEqual(totals(rejected),[['$8.00$6.00 over','1m'],['$2.00','4m3m over']]);
        for (const n of [1,2]) assert.equal(button(rejected,'Choose route '+n),undefined);
        await draft(rejected,'Increase budget by $6.00','Use the limits for route 1.');
        type('');
        await draft(rejected,'Extend deadline by 3m',replies[4][0]);
        const repaired = await latest(4);
        assert.deepEqual(active(repaired),[false,true]);
        assert.equal(button(repaired,'Choose route 1'),undefined);
        assert.deepEqual(legs(repaired),['$1.00 · 2m','$1.00 · 2m']);
        await draft(repaired,preview,replies[5][0]);
        const projection = panel(await submit(...replies[5]));
        assert.equal(group(projection,'ol').children.length,2);
        """, SETUP, MOVE, CHECK, BOTH, "Use the limits for route 2.", goals.PREVIEW)

    def test_only_a_mixture_of_direct_and_relay_trips_is_feasible(self):
        self.run_script(QUOTES + r"""
        await load();
        for (const entry of replies.slice(0,4)) await submit(...entry);
        const mixed = await latest(4);
        assert.deepEqual(active(mixed),[false,true,false]);
        assert.deepEqual(totals(mixed),[['$16.00$6.00 over','2m'],['$10.00','5m'],['$4.00','8m3m over']]);
        assert.deepEqual(legs(mixed).sort(),['$1.00 · 2m','$1.00 · 2m','$8.00 · 1m']);
        for (const n of [1,3]) assert.equal(button(mixed,'Choose route '+n),undefined);
        assert.match(textOf(mixed.querySelector('.capacity')),/3 trips · 9 item movements in total/);
        const blocked = await latest(5);
        conflict(blocked);
        const unreachable = await latest(6);
        noRoute(unreachable);
        assert.match(textOf(rates(unreachable)),/red box → blue box/);
        await draft(unreachable,clearRates,'Clear all route rates.');
        """, SETUP, MOVE, THREE,
                        CHECK.replace("$2", "$10").replace("1 minute", "5 minutes"), BOTH, BLOCK, ISOLATE)

    def test_equally_long_relays_remain_distinct_when_one_is_faster(self):
        self.run_script(QUOTES + r"""
        await load();
        for (const entry of replies.slice(0,5)) await submit(...entry);
        const alternatives = await latest(5);
        assert.deepEqual(totals(alternatives),[['$1.00','6m'],['$3.00','2m']]);
        assert.match(textOf(choicesIn(alternatives)[0]),/Route 1 · 2 trips · 12 item movements/);
        assert.match(textOf(choicesIn(alternatives)[1]),/Route 2 · 2 trips · 12 item movements/);
        await draft(alternatives,'Fastest plan',replies[6][0]);
        const fast = await latest(6);
        assert.deepEqual(active(fast),[false,true]);
        assert.match(route(fast)[0],/gold box/);
        await draft(fast,'Cheapest plan',replies[7][0]);
        const cheap = await latest(7);
        assert.deepEqual(active(cheap),[true,false]);
        assert.match(route(cheap)[0],/green box/);
        """, SETUP + " The gold box has 0 bolts.", MOVE.replace(" and green", ", gold has exactly 0 and green"),
                        CHECK.replace("$2", "$10").replace("1 minute", "10 minutes"), BLOCK,
                        "The route from red to green costs $0 and takes 4 minutes per trip.",
                        "The route from red to gold costs $2 and takes 0 seconds per trip.",
                        "Choose the fastest plan.", "Choose the cheapest plan.")

    def test_search_limit_never_exposes_partial_choices_and_capacity_restores_the_full_list(self):
        self.run_script(QUOTES + r"""
        await load();
        for (const entry of replies.slice(0,4)) await submit(...entry);
        const tooMany = await latest(4);
        assert.match(textOf(tooMany),/Search limit reached/);
        assert.equal(limits(tooMany),undefined);
        assert.equal(button(tooMany,preview),undefined);
        assert.ok(button(tooMany,clearRates));
        const complete = await latest(5);
        assert.deepEqual(active(complete),[false,false,false,false,false,false,true]);
        assert.deepEqual(totals(complete).flat(),['$48.00','$42.00','$36.00','$30.00','$24.00','$18.00','$12.00']);
        await draft(complete,'Choose route 1',replies[6][0]);
        const shortest = await latest(6);
        assert.deepEqual(legs(group(shortest,'details')),Array(6).fill('$8.00'));
        await draft(shortest,'Choose route 7',replies[7][0]);
        assert.deepEqual(legs(group(await latest(7),'details')),Array(12).fill('$1.00'));
        """, SETUP.replace("6", "12"), MOVE.replace("6", "12"), BASE, ONE, COST, TWO,
                        "Choose route 1.", "Choose route 7.")

    def test_time_only_rate_on_an_already_met_goal_does_not_invent_a_price_or_offer_a_preview(self):
        self.run_script(QUOTES + r"""
        await load();
        for (const entry of replies.slice(0,3)) await submit(...entry);
        const met = await latest(3);
        assert.equal(met.dataset.state,'already');
        assert.deepEqual(columns(met),['Plan','Time']);
        assert.deepEqual(totals(met),[['0s']]);
        assert.equal(button(met,preview),undefined);
        assert.equal(button(met,'Cheapest plan'),undefined);
        assert.equal(met.querySelector('.transfers'),undefined);
        await draft(met,check,'Check a deadline of 7 minutes at 1 minute per transfer and 0 seconds per item.');
        """, SETUP, MOVE.replace("red has exactly 0, blue has exactly 6", "red has exactly 6, blue has exactly 0"),
                        TIME, "1 minute per transfer and 0 seconds per item.")

    def test_refuse_forged_costs_legs_selection_and_missing_nondominated_option(self):
        self.run_script(QUOTES + r"""
        await load();
        const m = replies[3][1].audit.conversation_memory;
        const g = m.goal, [r] = g.route_rates, [a,b] = g.options, [x,y] = b.transfers;
        const l = g.limits, fee = l.cost, [one,two] = g.leg_totals;
        for (const edit of [
          ...[null,[],[null],[r,r],[{...r,cost:null}],[{...r,cost:-1}],[{...r,cost:1.5}],
              [{...r,source:'pink box'}],[{...r,source:r.destination}],[{...r,time:0}],
              [{...r,cost:801}]].map(route_rates=>({route_rates})),
          {estimate:{}}, {leg_totals:[one]}, {leg_totals:[one,{...two,cost:101}]},
          {leg_totals:[{...one,cost:99},{...two,cost:101}]}, {leg_totals:[one,{...two,time:0}]},
          {options:[{...a,transfers:[x]},b]}, {options:[a,{...b,transfers:[y,x]}]},
          {limits:{...l,cost:{...fee,totals:[800,199]}}}, {limits:{...l,objective:'transfers'}},
          {limit:11}, {capacity:5}, {blocked_routes:[r]}, {preference:'route_1'},
          // A direct-only offer still meets the minimum movement bound. The
          // independent search must notice the missing, cheaper relay.
          {options:[a],preference:'route_1',transfers:a.transfers,amount:6,leg_totals:[{cost:800,time:null}],
           limits:{...l,fits:[true],cost:{...fee,totals:[800]}}},
          {options:[{...b,preference:'route_1'}],preference:'route_1',
           limits:{...l,fits:[true],cost:{...fee,totals:[200]}}}
        ]) {
          fields.clear.listeners.click();
          for (const entry of replies.slice(0,3)) await submit(...entry);
          const item = await chat(undefined,local,{...m,goal:{...g,...edit}});
          assert.equal(panel(item),undefined,JSON.stringify(edit));
          assert.equal(rows(item).length,0);
        }
        """, SETUP, MOVE, BASE, COST)

    def test_preview_rejects_mixed_rates_across_legs_and_stale_drafts(self):
        self.run_script(QUOTES + r"""
        await load();
        for (const entry of replies.slice(0,2)) await submit(...entry);
        const old = await latest(2);
        const priced = await latest(3);
        await click(old,costDraft);
        assert.equal(fields.prompt.value,'');
        type('Keep my draft');
        await click(priced,clearRates);
        assert.equal(fields.prompt.value,'Keep my draft');
        const m = replies[4][1].audit.conversation_memory, projected = m.hypothetical;
        const [a,b] = projected.steps, [r] = a.route_rates;
        for (const route_rates of [undefined,[],[r,r],[{...r,cost:50}],[{...r,destination:'green box'}]]) {
          fields.clear.listeners.click();
          for (const entry of replies.slice(0,4)) await submit(...entry);
          const item = await chat(undefined,local,{...m,hypothetical:{...projected,steps:[a,{...b,route_rates}]}});
          assert.equal(panel(item),undefined);
        }
        """, SETUP, MOVE, BASE, COST, goals.PREVIEW)
