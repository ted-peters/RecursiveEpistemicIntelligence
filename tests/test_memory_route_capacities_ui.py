"""Exercise editable directional load limits and independent browser checks."""
import shutil
import unittest

import test_memory_goals_ui as goals
from test_memory_capacity_ui import ONE, REMOVE, THREE
from test_memory_distribution_ui import RECORDS, UNDO
from test_memory_reserves_ui import GREEN, KEEP, RESERVES, START, TARGET
from test_memory_route_rates_ui import BOTH, CHECK, RATES
from test_memory_routes_ui import BLOCK, MOVE, REOPEN, SETUP


DIRECT = "Set route capacity from the red box to the blue box to 2 items per trip."
FIRST = DIRECT.replace("blue box", "green box")
SECOND = DIRECT.replace("red box", "green box")
BACK = "Set route capacity from the blue box to the red box to 1 item per trip."
FREE = "Clear route capacity from the red box to the blue box."
RESET = "Clear all route capacities."
DEFAULTS = RATES + ", 2 minutes per transfer and 0 seconds per item."
CAPACITIES = RESERVES + r"""
const setLoad = 'Set route capacity', editLoad = 'Edit route capacity', clearLoad = 'Clear route capacity';
const capacities = box => box.querySelector('.route-capacities');
const tripLimits = box => group(capacities(box),'tbody').children.map(row => row.children.map(textOf));
const tripHead = box => group(group(capacities(box),'thead'),'tr').children.map(textOf);
const rb = 'red box → blue box', rg = 'red box → green box', gb = 'green box → blue box';
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class RouteCapacityUITests(unittest.TestCase):
    run_script = goals.GoalUITests.run_script

    def test_split_or_detour_preview_undo_and_recorded_counts(self):
        self.run_script(CAPACITIES + r"""
        await load();
        await submit(...replies[0]);
        const original = await latest(1);
        await draft(original,setLoad,replies[2][0]);
        const detour = await latest(2);
        assert.deepEqual(tripHead(detour),['Direction','Route limit','Allowed','Largest load']);
        assert.deepEqual(tripLimits(detour),[[rb,'2','2','Unused']]);
        assert.deepEqual(route(detour),['Move 6 from the red box to the green box.',
                                       'Move 6 from the green box to the blue box.']);
        assert.deepEqual(active(detour),[true,false]);
        await draft(detour,'Choose route 2',replies[3][0]);
        const split = await latest(3);
        assert.deepEqual(tripLimits(split),[[rb,'2','2','2']]);
        assert.deepEqual(route(split),Array(3).fill('Move 2 from the red box to the blue box.'));
        assert.deepEqual(active(split),[false,true]);
        await draft(split,preview,replies[4][0]);
        const projected = panel(await submit(...replies[4]));
        assert.equal(button(projected,editLoad),undefined);
        const trail = group(projected,'ol').children;
        assert.equal(trail.length,3);
        for (const step of trail) assert.match(textOf(step),/Load 2 of 2/);
        await draft(projected,'Undo last step',replies[5][0]);
        const back = panel(await submit(...replies[5]));
        assert.match(textOf(group(back,'table')),/red box62blue box04/);
        await draft(back,recorded,replies[6][0]);
        const actual = await submit(...replies[6]);
        assert.match(textOf(actual.querySelector('.body')),/red box has 6 bolts/);
        assert.equal(rows(actual).length,0);
        assert.equal(data.size,0);
        """, SETUP, MOVE, DIRECT, "Choose route 2.", goals.PREVIEW, UNDO, RECORDS)

    def test_draft_changes_and_independent_global_limit(self):
        self.run_script(CAPACITIES + r"""
        await load();
        for (const entry of replies.slice(0,2)) await submit(...entry);
        const first = await latest(2);
        await draft(first,editLoad,replies[2][0]);
        type(replies[3][0]);
        const wider = await latest(3);
        assert.deepEqual(tripLimits(wider),[[rb,'4','4','4']]);
        const smaller = await latest(4);
        assert.deepEqual(tripLimits(smaller),[[rb,'4','3','3']]);
        const one = await latest(5);
        assert.deepEqual(tripLimits(one),[[rb,'4','1','1']]);
        assert.equal(route(group(one,'details')).length,6);
        await draft(one,'Remove capacity',replies[6][0]);
        const resumed = await latest(6);
        assert.deepEqual(tripLimits(resumed),tripLimits(wider));
        await draft(resumed,clearLoad,replies[7][0]);
        const restored = await latest(7);
        assert.equal(capacities(restored),undefined);
        assert.equal(route(restored).length,1);
        await click(resumed,editLoad);
        assert.equal(fields.prompt.value,'');
        type('Keep my draft.');
        await click(restored,setLoad);
        assert.equal(fields.prompt.value,'Keep my draft.');
        """, SETUP, MOVE, DIRECT, DIRECT.replace("2 items", "4 items"), THREE, ONE, REMOVE, FREE)

    def test_forward_reverse_closure_reopen_and_clear_all(self):
        self.run_script(CAPACITIES + r"""
        await load();
        for (const entry of replies.slice(0,2)) await submit(...entry);
        const reverse = await latest(2);
        assert.equal(route(reverse).length,1);
        assert.deepEqual(tripLimits(reverse),[['blue box → red box','1','1','Unused']]);
        await draft(reverse,setLoad,replies[3][0]);
        const detour = await latest(3);
        await draft(detour,setLoad,replies[4][0]);
        const split = await latest(4);
        assert.deepEqual(tripLimits(split),[[rb,'2','2','2'],[rg,'2','2','Unused'],...tripLimits(reverse)]);
        await draft(split,block,replies[5][0]);
        const blocked = await latest(5);
        assert.deepEqual(tripLimits(blocked),[[rb,'2','Blocked','Unused'],[rg,'2','2','2'],...tripLimits(reverse)]);
        assert.equal(route(blocked).length,4);
        await draft(blocked,reopen,replies[6][0]);
        const again = await latest(6);
        assert.deepEqual(tripLimits(again),tripLimits(split));
        await draft(again,'Clear all route capacities',replies[7][0]);
        const free = await latest(7);
        assert.equal(capacities(free),undefined);
        assert.equal(route(free).length,1);
        """, SETUP, MOVE, BACK, DIRECT, FIRST, BLOCK, REOPEN, RESET)

    def test_storage_and_reserve_can_reduce_a_specific_load_further(self):
        self.run_script(CAPACITIES + r"""
        await load();
        for (const entry of replies.slice(0,5)) await submit(...entry);
        const tiny = await latest(5);
        assert.deepEqual(minima(tiny),[['green box','2','1','1']]);
        assert.deepEqual(counts(tiny),[['green box','2','2','2']]);
        assert.deepEqual(tripLimits(tiny),[[gb,'2','2','1']]);
        assert.equal(route(group(tiny,'details')).length,8);
        const projected = panel(await submit(...replies[6]));
        const trail = group(group(projected,'details'),'ol').children;
        for (const [i,step] of trail.entries()) assert.equal(textOf(step).includes('Load 1 of 2'),i%2===0);
        """, START, TARGET, KEEP, GREEN, BLOCK, SECOND, goals.PREVIEW)

    def test_price_tradeoffs_and_conflict_repair(self):
        self.run_script(CAPACITIES + r"""
        await load();
        for (const entry of replies.slice(0,4)) await submit(...entry);
        const priced = await latest(4);
        assert.deepEqual(totals(priced),[['$2.00','4m'],['$24.00','3m'],['$10.00','5m'],['$18.00','6m']]);
        const invalid = await latest(5);
        conflict(invalid);
        assert.deepEqual(tripHead(invalid),['Direction','Route limit','Allowed']);
        assert.deepEqual(tripLimits(invalid),[[rb,'2','2']]);
        await draft(invalid,'Extend deadline by 3m',replies[6][0]);
        const fixed = await latest(6);
        assert.deepEqual(tripLimits(fixed),tripLimits(priced));
        assert.deepEqual(active(fixed),[true,false,false,false]);
        """, SETUP, MOVE, DIRECT, BOTH, DEFAULTS, CHECK, "Use the limits for route 1.")

    def test_search_limit_trip_limit_and_recovery(self):
        self.run_script(CAPACITIES + r"""
        await load();
        for (const entry of replies.slice(0,2)) await submit(...entry);
        const tooMany = await latest(2);
        assert.match(textOf(tooMany),/Search limit reached/);
        assert.equal(button(tooMany,preview),undefined);
        const tooSmall = await latest(3);
        noRoute(tooSmall);
        assert.match(textOf(tooSmall),/Trip limit exceeded/);
        assert.deepEqual(tripLimits(tooSmall),[[rb,'1','1']]);
        await draft(tooSmall,editLoad,replies[2][0]);
        type(replies[4][0]);
        const repaired = await latest(4);
        assert.equal(route(group(repaired,'details')).length,13);
        assert.deepEqual(tripLimits(repaired),[[rb,'2','2','2']]);
        """, SETUP.replace("6", "25"), MOVE.replace("6", "25"), DIRECT.replace("2 items", "1 item"),
                        BLOCK.replace("blue box", "green box"), DIRECT)

    def test_only_usable_effective_limits_affect_scaling(self):
        self.run_script(CAPACITIES + r"""
        await load();
        for (const entry of replies.slice(0,2)) await submit(...entry);
        const divided = await latest(2);
        assert.deepEqual(tripLimits(divided),[[rb,'2000','2000','Unused']]);
        assert.match(textOf(await latest(3)),/Search limit reached/);
        const bypassed = await latest(4);
        assert.deepEqual(tripLimits(bypassed),[[rb,'1','Blocked','Unused']]);
        assert.equal(route(bypassed).length,2);
        await latest(5);
        const open = await latest(6);
        assert.equal(route(open).length,1);
        const global = await latest(7);
        assert.deepEqual(tripLimits(global),[[rb,'6001','3000','3000']]);
        """, SETUP.replace("6", "6000"), MOVE.replace("6", "6000"), DIRECT.replace("2", "2000"),
                        DIRECT.replace("2 items", "1 item"), BLOCK, DIRECT.replace("2", "6001"), REOPEN,
                        THREE.replace("3", "3000"))

    def test_invalid_rules_and_tampered_unselected_options_suppress_controls(self):
        self.run_script(CAPACITIES + r"""
        await load();
        const g = replies[2][1].audit.conversation_memory.goal;
        const [rule] = g.route_capacities, [relay,split] = g.options;
        const big = {...split.transfers[0],amount:3}, small = {...big,amount:1};
        const {changes,amount,preference,options,transfers,leg_totals,limits:report,...rest} = g;
        const inputs = changes.map(({place,before:value})=>({place,value}));
        for (const goal of [
          ...[undefined,null,[],[null],[rule,rule],[{...rule,destination:'green box'},rule],
            [{...rule,source:rule.destination}],[{...rule,destination:'pink box'}],
            ...[undefined,null,0,false,-1,1.5,1000000,1,3].map(capacity=>[{...rule,capacity}])
          ].map(route_capacities=>({...g,route_capacities})),
          {...g,options:[relay,{...split,transfers:[big,small,split.transfers[0]]}]},
          {...g,options:[relay],limits:{...report,fits:[true]}},
          {...rest,inputs,status:'unreachable',reason:'trip_limit',minimum_movement:6},
        ]) await reject(2,{goal});
        """, SETUP, MOVE, DIRECT)

    def test_selected_and_preview_legs_reject_overloads_or_inconsistent_limits(self):
        self.run_script(CAPACITIES + r"""
        await load();
        const g = replies[3][1].audit.conversation_memory.goal;
        const [relay,split] = g.options, [a,b,c] = split.transfers;
        const transfers = [{...a,amount:1},b,{...c,amount:3}];
        await reject(3,{goal:{...g,transfers,options:[relay,{...split,transfers}]}});
        const h = replies[4][1].audit.conversation_memory.hypothetical;
        const [first,...tail] = h.steps, [r] = first.route_capacities;
        for (const steps of [
          [{...first,route_capacities:undefined},...tail],
          [{...first,route_capacities:[{...r,capacity:3}]},...tail],
          h.steps.map(s=>({...s,route_capacities:[{...r,capacity:1}]})),
          h.steps.map(s=>({...s,route_capacities:[{...r,destination:'pink box'}]}))
        ]) await reject(4,{hypothetical:{...h,steps}});
        """, SETUP, MOVE, DIRECT, "Choose route 2.", goals.PREVIEW)
