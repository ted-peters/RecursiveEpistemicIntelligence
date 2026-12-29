"""Exercise route drafts and verify relay plans in the actual chat script."""
import shutil
import unittest

import test_memory_goals_ui as goals
from test_memory_capacity_ui import ONE, TWO
from test_memory_distribution_ui import RECORDS, UNDO
from test_memory_limits_ui import CHECK, UI
from test_memory_rates_ui import COST


SETUP = "The red box has 6 bolts. The blue box has 0 bolts. The green box has 0 bolts."
MOVE = "How many bolts should I move so red has exactly 0, blue has exactly 6 and green has exactly 0?"
BLOCK = "Block the route from the red box to the blue box."
REOPEN = BLOCK.replace("Block", "Reopen")
ISOLATE = BLOCK.replace("red box", "green box")
RESET = "Reopen all routes."
FIVE = ("The red box has 3 bolts. The blue box has 2 bolts. The green box has 4 bolts. "
        "The gold box has 2 bolts. The black box has 4 bolts.")
TRADE = ("How many bolts should I move so red has exactly 6, blue has exactly 3, green has at most 2, "
         "gold has at least 1 and black has at least 3?")
DETOUR = "Block the route from the green box to the red box."
ROUTES = r"""
const block = 'Block route', reopen = 'Reopen route', reset = 'Reopen all routes';
const closed = box => box.querySelector('.route-closures');
const route = box => box.querySelector('.transfers').children.map(textOf);
const latest = i => submit(...replies[i]).then(plan);
const noRoute = box => {
  assert.equal(box.dataset.state, 'unreachable');
  assert.equal(box.querySelector('.transfers'),undefined);
  assert.equal(box.querySelector('.priority-options'),undefined);
  for (const label of [preview,'Use suggested limits','Estimate cost','Check limits'])
    assert.equal(button(box,label),undefined);
  assert.ok(button(box,reopen) && button(box,recorded));
  assert.equal(group(group(group(box,'table'),'thead'),'tr').children.length,2);
};
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class RouteUITests(unittest.TestCase):
    run_script = goals.GoalUITests.run_script

    def test_block_relay_isolate_and_reopen_drafts(self):
        self.assertIn("Block route", goals.PAGE.read_text(encoding="utf-8"))
        self.run_script(ROUTES + r"""
        await load();
        await submit(...replies[0]);
        const original = await latest(1);
        assert.equal(button(original,reopen),undefined);
        await draft(original,block,replies[2][0]);
        const via = await latest(2);
        assert.ok(button(original,block).hidden);
        assert.match(textOf(closed(via)),/red box → blue box/);
        assert.deepEqual(route(via),['Move 6 from the red box to the green box.',
                                     'Move 6 from the green box to the blue box.']);
        await draft(via,block,'Block the route from the red box to the green box.');
        type(replies[3][0]);
        const isolated = await latest(3);
        noRoute(isolated);
        assert.match(textOf(isolated),/No open route/);
        assert.match(textOf(closed(isolated)),/green box → blue box/);
        await draft(isolated,reopen,replies[4][0]);
        const reopened = await latest(4);
        assert.deepEqual(route(reopened),route(via));
        assert.doesNotMatch(textOf(closed(reopened)),/green box → blue box/);
        const isolatedAgain = await latest(5);
        await draft(isolatedAgain,reset,replies[6][0]);
        const direct = await latest(6);
        assert.equal(closed(direct),undefined);
        assert.deepEqual(route(direct),route(original));
        assert.equal(data.size,0);
        """, SETUP, MOVE, BLOCK, ISOLATE, ISOLATE.replace("Block", "Reopen"), ISOLATE, RESET)

    def test_capacity_on_both_legs_preview_and_undo(self):
        self.run_script(ROUTES + r"""
        await load();
        for (const entry of replies.slice(0,3)) await submit(...entry);
        const limited = await latest(3);
        assert.match(textOf(limited.querySelector('.capacity')),/6 trips · 12 item movements in total/);
        assert.equal(route(group(limited,'details')).length,6);
        const priced = await latest(4);
        assert.match(textOf(priced.querySelector('.estimate')),/Total cost \$30\.00/);
        await draft(priced,preview,replies[5][0]);
        const projection = panel(await submit(...replies[5]));
        assert.equal(button(projection,block),undefined);
        const steps = group(group(projection,'details'),'ol').children;
        assert.equal(steps.length,6);
        assert.match(textOf(steps[0]),/green box 0 → 2/);
        assert.match(textOf(steps[5]),/blue box 4 → 6/);
        await draft(projection,'Undo last step',replies[6][0]);
        const back = panel(await submit(...replies[6]));
        assert.match(textOf(group(back,'table')),/blue box04green box02/);
        await draft(back,recorded,replies[7][0]);
        const actual = await submit(...replies[7]);
        assert.match(textOf(actual.querySelector('.body')),/red box has 6 bolts/);
        assert.equal(rows(actual).length,0);
        """, SETUP, MOVE, BLOCK, TWO, COST, goals.PREVIEW, UNDO, RECORDS)

    def test_three_nondominated_choices_and_only_middle_one_fits(self):
        self.run_script(ROUTES + UI + r"""
        await load();
        await submit(...replies[0]);
        await latest(1);
        const three = await latest(2);
        const choices = group(three.querySelector('.priority-options'),'tbody').children;
        assert.deepEqual(choices.map(r=>r.children.slice(1).map(textOf)),[['2','7'],['3','6'],['4','5']]);
        assert.equal(textOf(choices[1].children[0]),'Route 2');
        const cheapest = await latest(3);
        assert.match(textOf(cheapest.querySelector('.estimate')),/saves \$1\.00/);
        assert.equal(route(cheapest).length,4);
        const conflictPlan = await latest(4);
        conflict(conflictPlan);
        assert.equal(button(conflictPlan,'Choose route 2'),undefined);
        await draft(conflictPlan,'Increase budget by $1.00 · Extend deadline by 2m',replies[5][0]);
        const fit = await latest(5);
        assert.deepEqual(active(fit),[false,true,false]);
        assert.deepEqual(choicesIn(fit).map(r=>r.children.slice(1).map(textOf)),[
          ['$16.00$1.00 over','7m 30s'],['$15.00','9m'],['$14.00','10m 30s1m 30s over']
        ]);
        assert.equal(route(fit).length,3);
        await draft(fit,preview,replies[6][0]);
        assert.equal(group(panel(await submit(...replies[6])),'ol').children.length,3);
        """, FIVE, TRADE, DETOUR, COST, CHECK.replace("$11", "$14"), "Use the limits for route 2.", goals.PREVIEW)

    def test_choose_a_middle_route_and_keep_the_users_limits(self):
        self.run_script(ROUTES + UI + r"""
        await load();
        await submit(...replies[0]);
        await latest(1);
        const three = await latest(2);
        await draft(three,'Compare outcomes',replies[3][0]);
        const compared = await latest(3);
        await draft(compared,'Choose route 2',replies[4][0]);
        const picked = await latest(4);
        assert.equal(route(picked).length,3);
        assert.match(textOf(picked.querySelector('.tradeoff')),/1 more trip than route 1 and requires 1 more item movement than route 3/);
        assert.equal(button(picked,'Choose route 2'),undefined);
        assert.ok(button(picked,'Prefer fewer items') && button(picked,'Prefer fewer transfers'));
        await draft(picked,'Prefer fewer transfers',replies[5][0]);
        assert.equal(route(await latest(5)).length,2);
        const allFit = await latest(6);
        assert.deepEqual(active(allFit),[true,false,false]);
        await draft(allFit,'Choose route 2',replies[7][0]);
        const middle = await latest(7);
        assert.deepEqual(active(middle),[false,true,false]);
        assert.equal(route(middle).length,3);
        const tighter = await latest(8);
        assert.deepEqual(active(tighter),[true,false,false]);
        assert.equal(button(tighter,'Choose route 2'),undefined);
        """, FIVE, TRADE, DETOUR, "Compare all plans.", "Choose route 2.", "I prefer fewer transfers.",
                        CHECK.replace("$11", "$16").replace("7 minutes", "11 minutes"),
                        "Choose route 2.", "Set the deadline to 8 minutes.")

    def test_movement_limit_withholds_preview_and_reopens_only_the_named_link(self):
        self.run_script(ROUTES + r"""
        await load();
        await submit(...replies[0]);
        await latest(1);
        const stopped = await latest(2);
        noRoute(stopped);
        assert.match(textOf(stopped),/Movement limit exceeded/);
        assert.match(textOf(stopped),/Move at most 11 in total/);
        await draft(stopped,reopen,replies[3][0]);
        const original = await latest(3);
        assert.deepEqual(route(original),['Move 6 from the red box to the blue box.']);
        assert.match(textOf(original),/Move at most 11/);
        """, SETUP, MOVE[:-1] + " if I can move at most 11 bolts?", BLOCK, REOPEN)

    def test_middle_route_wins_and_ties_are_broken_by_fewer_trips(self):
        setup = ("The red box has 0 bolts. The blue box has 0 bolts. The green box has 5 bolts. "
                 "The gold box has 2 bolts. The black box has 3 bolts.")
        question = ("How many bolts should I move so red has exactly 4, blue has exactly 1, green has at most 3, "
                    "gold has at least 1 and black has at least 1?")
        self.run_script(ROUTES + r"""
        await load();
        for (const entry of replies.slice(0,3)) await submit(...entry);
        const winner = await latest(3);
        assert.equal(route(winner).length,3);
        assert.match(textOf(winner.querySelector('.estimate')),/saves \$1\.00/);
        const selected = group(winner.querySelector('.priority-options'),'tbody').children[1];
        assert.equal(selected.dataset.selected,'true');
        assert.deepEqual(selected.children.slice(1).map(textOf),['3','7','$23.00']);
        const tied = await latest(4);
        assert.match(textOf(tied.querySelector('.estimate')),/tie/);
        assert.equal(route(tied).length,3);
        const memory = replies[3][1].audit.conversation_memory;
        const {goal:g} = memory, [a,b,c] = g.options;
        for (const edit of [
          {options:[a,c]}, {options:[a,{...b,steps:4},c]}, {options:[a,{...b,preference:'items'},c]},
          {estimate:{...g.estimate,totals:[2400,2200,2400]}}, {estimate:{...g.estimate,savings:0}},
          {estimate:{...g.estimate,best:'items'}}
        ]) {
          fields.clear.listeners.click();
          for (const entry of replies.slice(0,3)) await submit(...entry);
          const item = await chat(undefined,local,{...memory,goal:{...g,...edit}});
          assert.equal(panel(item),undefined);
        }
        """, setup, question, DETOUR, COST.replace("$1", "$3"), COST.replace("$2", "$1"))

    def test_search_boundary_is_distinct_from_disconnection(self):
        self.run_script(ROUTES + r"""
        await load();
        await submit(...replies[0]);
        await latest(1);
        const oversized = await latest(2);
        noRoute(oversized);
        assert.match(textOf(oversized),/Search limit reached/);
        assert.doesNotMatch(textOf(oversized),/No open route/);
        await draft(oversized,reopen,replies[3][0]);
        const clear = await latest(3);
        assert.deepEqual(route(clear),['Move 61 from the red box to the blue box.']);
        const unaffected = await latest(4);
        assert.deepEqual(route(unaffected),route(clear));
        assert.match(textOf(closed(unaffected)),/blue box → red box/);
        """, SETUP.replace("6 bolts", "61 bolts").replace("green box has 0", "green box has 1"),
                        MOVE.replace("exactly 6", "exactly 61").replace("green has exactly 0", "green has exactly 1"),
                        BLOCK, REOPEN, "Block the route from blue to red.")

    def test_scaled_stock_and_trip_limit_are_separate(self):
        self.run_script(ROUTES + r"""
        await load();
        await submit(...replies[0]);
        await latest(1);
        const scaled = await latest(2);
        assert.equal(route(scaled).length,2);
        const far = await latest(3);
        noRoute(far);
        assert.match(textOf(far),/Trip limit exceeded/);
        await draft(far,'Edit capacity',replies[3][0]);
        type(replies[4][0]);
        const restored = await latest(4);
        assert.equal(route(group(restored,'details')).length,24);
        """, SETUP.replace("6 bolts", "600 bolts"), MOVE.replace("exactly 6", "exactly 600"),
                        BLOCK, ONE, "Set capacity to 50 items per trip.")

    def test_bad_direction_bad_cost_and_missing_route_suppress_controls_and_saves(self):
        self.run_script(ROUTES + r"""
        await load();
        const memory = replies[0][1].audit.conversation_memory, g = memory.goal;
        const good = await submit(...replies[0]);
        assert.equal(rows(good).length,3);
        assert.equal(route(plan(good)).length,2);
        const [a,b] = g.transfers, [link] = g.blocked_routes;
        for (const edit of [
          ...[undefined, null, [], [null], [link,link], [{...link,destination:'red box'}],
              [{...link,source:'pink box'}],[{...link,destination:'green box'}],
              [{...link,source:'green box'}],[{source:'blue box',destination:'red box'}]
            ].map(blocked_routes=>({blocked_routes})),
          {amount:6},{limit:11},{transfers:[b,a]},{capacity:5},
          {options:g.options.map(o=>({...o,steps:3}))},{status:'unreachable'}
        ]) {
          fields.clear.listeners.click();
          const item = await chat(undefined,local,{...memory,goal:{...g,...edit}});
          assert.equal(panel(item),undefined,JSON.stringify(edit));
          assert.equal(rows(item).length,0);
        }
        assert.equal(panel(await show({blocked_routes:[link]})),undefined);
        """, SETUP + " " + MOVE[:-1] + " if the route from red to blue is blocked?")

    def test_forged_disconnections_and_mixed_preview_rules_have_no_controls(self):
        self.run_script(ROUTES + r"""
        await load();
        for (const entry of replies.slice(0,2)) await submit(...entry);
        const audit = replies[2][1].audit.conversation_memory, scenario = audit.hypothetical;
        const [a,b] = scenario.steps, forbidden = [{source:'red box',destination:'green box'}];
        for (const steps of [[a,{...b,blocked_routes:undefined}],
            [a,b].map(s=>({...s,blocked_routes:forbidden})), [a,{...b,blocked_routes:forbidden}]]) {
          fields.clear.listeners.click();
          for (const entry of replies.slice(0,2)) await submit(...entry);
          const item = await chat(undefined,local,{...audit,hypothetical:{...scenario,steps}});
          assert.equal(panel(item),undefined);
        }
        const m = replies[1][1].audit.conversation_memory, good = m.goal;
        const {changes,amount,preference,options,transfers,...rest} = good;
        const inputs = changes.map(({place,before:value})=>({place,value}));
        for (const reason of ['disconnected','trip_limit','movement_limit','search_limit']) {
          fields.clear.listeners.click();
          await submit(...replies[0]);
          const goal = {...rest,inputs,status:'unreachable',reason};
          if (reason !== 'disconnected') goal.minimum_movement = 12;
          assert.equal(panel(await chat(undefined,local,{...m,goal})),undefined);
        }
        """, SETUP + " " + MOVE, BLOCK, goals.PREVIEW)

    def test_saved_values_do_not_leak_into_drafts_and_controls_expire(self):
        self.run_script(ROUTES + r"""
        await load();
        const firstPlan = await latest(0);
        await draft(firstPlan,block,replies[1][0]);
        const restricted = await latest(1);
        assert.doesNotMatch(textOf(restricted),/pink box|8234/);
        await click(firstPlan,block);
        assert.equal(fields.prompt.value,'');
        type('My own draft');
        await click(restricted,reopen);
        assert.equal(fields.prompt.value,'My own draft');
        type('');
        await draft(restricted,reopen,replies[2][0]);
        fields.mode.value='direct';
        fields.mode.listeners.change();
        assert.equal(fields.prompt.value,'');
        assert.ok(button(restricted,reopen).hidden);
        assert.equal(data.size,0);
        """, MOVE.replace("so red", "so the red box").replace("blue has", "the blue box has")
                        .replace("green has", "the green box has"), BLOCK, REOPEN,
                        saved=[dict(label="bolts in the " + name + " box", value=v)
                               for name, v in (("red", "6"), ("blue", "0"), ("green", "0"), ("pink", "8234"))])
