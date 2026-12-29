"""Limit checks, conflict repairs and verified drafts in the actual browser script."""
import shutil
import unittest

import test_memory_goals_ui as goals
from test_memory_preferences_ui import COMPARE, QUESTION, SETUP


CHECK = ("Check a budget of $11 and a deadline of 7 minutes at $1 per transfer and $2 per item, "
         "2 minutes per transfer and 30 seconds per item.")
BUDGET = "Check a budget of $11 at $1 per transfer and $2 per item."
DEADLINE = "Check a deadline of 7 minutes at 2 minutes per transfer and 30 seconds per item."
MORE_MONEY = "Use the limits for fewer transfers."
MORE_TIME = "Use the limits for fewer items."
UI = r"""
const limits = box => box.querySelector('.limit-options');
const choicesIn = box => group(limits(box),'tbody').children;
const columns = box => group(group(limits(box),'thead'),'tr').children.map(textOf);
const active = box => choicesIn(box).map(row=>row.dataset.selected==='true');
const increase = 'Increase budget by $1.00', extend = 'Extend deadline by 1m';
const repair = 'Edit limits', check = 'Check limits';
function conflict(box) {
  assert.equal(box.dataset.state,'conflict');
  assert.equal(button(box,preview),undefined);
  assert.equal(button(box,'Use suggested limits'),undefined);
  assert.equal(button(box,'Cheapest plan'),undefined);
  assert.equal(box.querySelector('.transfers'),undefined);
  assert.equal(group(group(group(box,'table'),'thead'),'tr').children.length,2);
  assert.match(textOf(limits(box)),/No plan fits/);
  assert.ok(button(box,repair) && button(box,recorded));
  assert.ok(active(box).every(flag=>!flag));
}
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class LimitUITests(unittest.TestCase):
    run_script = goals.GoalUITests.run_script

    def test_budget_repair_rechecks_both_limits_before_offering_a_preview(self):
        self.run_script(UI + r"""
        await load();
        await submit(...replies[0]);
        const original = plan(await submit(...replies[1]));
        await draft(original,check,replies[2][0]);
        const blocked = plan(await submit(fields.prompt.value,replies[2][1]));
        conflict(blocked);
        assert.ok(button(original,check).hidden);
        assert.deepEqual(columns(blocked),['Plan','CostMax $11.00','TimeMax 7m']);
        assert.deepEqual(choicesIn(blocked).map(row=>row.children.map(textOf)),[
          ['2 trips · 5 items','$12.00$1.00 over','6m 30s'],
          ['3 trips · 4 items','$11.00','8m1m over']
        ]);
        assert.match(textOf(blocked),/\$1\.00 per trip · \$2\.00 per item/);
        assert.match(textOf(blocked),/2m per trip · 30s per item/);
        await draft(blocked,repair,replies[2][0]);
        type('');
        await draft(blocked,increase,replies[3][0]);
        const fit = plan(await submit(fields.prompt.value,replies[3][1]));
        assert.ok(button(blocked,extend).hidden);
        assert.deepEqual(active(fit),[true,false]);
        assert.deepEqual(columns(fit),['Plan','CostMax $12.00','TimeMax 7m']);
        assert.equal(fit.querySelector('.transfers').children.length,2);
        assert.equal(button(fit,extend),undefined);
        await draft(fit,preview,replies[4][0]);
        const projected = panel(await submit(fields.prompt.value,replies[4][1]));
        assert.equal(group(projected,'ol').children.length,2);
        assert.equal(limits(projected),undefined);
        assert.equal(data.size,0);
        """, SETUP, QUESTION, CHECK, MORE_MONEY, goals.PREVIEW)

    def test_deadline_repair_and_recorded_counts_stay_separate(self):
        self.run_script(UI + r"""
        await load();
        for (const r of replies.slice(0,2)) await submit(...r);
        const blocked = plan(await submit(...replies[2]));
        conflict(blocked);
        await draft(blocked,extend,replies[3][0]);
        const fit = plan(await submit(fields.prompt.value,replies[3][1]));
        assert.deepEqual(active(fit),[false,true]);
        assert.deepEqual(columns(fit),['Plan','CostMax $11.00','TimeMax 8m']);
        await draft(fit,preview,replies[4][0]);
        const projected = panel(await submit(fields.prompt.value,replies[4][1]));
        assert.deepEqual(group(group(projected,'table'),'tbody').children.map(row=>row.children.map(textOf)),
          [['red box','0','1'],['blue box','5','3'],['green box','2','0'],['gold box','1','4']]);
        await draft(projected,recorded,replies[5][0]);
        const actual = await submit(fields.prompt.value,replies[5][1]);
        assert.equal(panel(actual),undefined);
        assert.match(actual.querySelector('.body').textContent,/blue box has 5 bolts/);
        assert.equal(data.size,0);
        """, SETUP, QUESTION, CHECK, MORE_TIME, goals.PREVIEW, "What are the recorded counts?")

    def test_both_plans_fit_after_edit_and_priorities_keep_caps(self):
        self.run_script(UI + r"""
        await load();
        for (const r of replies.slice(0,2)) await submit(...r);
        const blocked = plan(await submit(...replies[2]));
        await draft(blocked,repair,replies[2][0]);
        type(fields.prompt.value.replace('$11','$12').replace('7 minutes','8 minutes'));
        assert.equal(fields.prompt.value,replies[3][0]);
        let box = plan(await submit(fields.prompt.value,replies[3][1]));
        assert.match(textOf(limits(box)),/Fits/);
        for (const [i,label,chosen] of [[4,'Cheapest plan',1],[5,'Compare outcomes',1],[6,'Fastest plan',0]]) {
          await draft(box,label,replies[i][0]);
          box = plan(await submit(fields.prompt.value,replies[i][1]));
          assert.deepEqual(active(box),[chosen===0,chosen===1]);
          assert.deepEqual(columns(box),['Plan','CostMax $12.00','TimeMax 8m']);
          assert.equal(box.querySelector('.transfers').children.length,chosen===0?2:3);
        }
        """, SETUP, QUESTION, CHECK, CHECK.replace("$11", "$12").replace("7 minutes", "8 minutes"),
                        "Choose the cheapest plan.", COMPARE, "Choose the fastest plan.")

    def test_single_limits_and_existing_rates_make_exact_editable_drafts(self):
        for limit, header, selected in ((BUDGET, "CostMax $11.00", 1), (DEADLINE, "TimeMax 7m", 0)):
            with self.subTest(limit=limit):
                self.run_script(UI + f"const metric='{header}', selected={selected};" + r"""
                await load();
                for (const r of replies.slice(0,2)) await submit(...r);
                const box = plan(await submit(...replies[2]));
                assert.deepEqual(columns(box),['Plan',metric]);
                assert.deepEqual(active(box),[selected===0,selected===1]);
                await draft(box,repair,replies[2][0]);
                """, SETUP, QUESTION, limit)
        self.run_script(UI + r"""
        await load();
        for (const r of replies.slice(0,2)) await submit(...r);
        const price = plan(await submit(...replies[2]));
        await draft(price,check,replies[3][0]);
        const revised = plan(await submit(fields.prompt.value,replies[3][1]));
        await draft(revised,repair,replies[3][0]);
        """, SETUP, QUESTION, "Which plan is cheaper at $1.01 per transfer and $0.25 per item?",
                        CHECK.replace("$1 per transfer and $2 per item", "$1.01 per transfer and $0.25 per item"))

    def test_item_cap_or_zero_movement_keeps_a_single_row(self):
        self.run_script(UI + r"""
        await load();
        for (const r of replies.slice(0,2)) await submit(...r);
        const box = plan(await submit(...replies[2]));
        conflict(box);
        assert.equal(choicesIn(box).length,1);
        assert.equal(button(box,increase),undefined);
        assert.ok(button(box,extend));
        assert.match(textOf(box.querySelector('.requirements')),/Move at most 4/);
        """, SETUP, QUESTION[:-1] + " if I can move at most 4 bolts?", CHECK)
        self.run_script(UI + r"""
        await load();
        for (const r of replies.slice(0,2)) await submit(...r);
        const box = plan(await submit(...replies[2]));
        assert.equal(box.dataset.state,'already');
        assert.deepEqual(active(box),[true]);
        assert.deepEqual(columns(box),['Plan','CostMax $0.00','TimeMax 0s']);
        assert.equal(button(box,preview),undefined);
        assert.equal(button(box,'Cheapest plan'),undefined);
        await draft(box,repair,replies[2][0]);
        """, "Bin A has 1 clip. Bin B has 1 clip. Bin C has 1 clip.", "How can I balance all three bins?",
                        CHECK.replace("$11", "$0").replace("7 minutes", "0 seconds"))

    def test_repairs_never_submit_overwrite_or_reveal_other_saved_counts(self):
        self.run_script(UI + r"""
        await load();
        const previous = plan(await submit(...replies[0]));
        const item = await submit(...replies[1]);
        const box = plan(item);
        conflict(box);
        assert.doesNotMatch(textOf(item),/pink box|7352/);
        assert.equal(rows(item).length,0);
        const count = calls.length;
        await click(previous,check);
        assert.equal(fields.prompt.value,'');
        type('Keep my edits');
        await click(box,increase);
        assert.equal(fields.prompt.value,'Keep my edits');
        type('');
        await draft(box,extend,replies[2][0]);
        fields.mode.value='direct';
        fields.mode.listeners.change();
        assert.equal(fields.prompt.value,'');
        assert.ok(button(box,increase).hidden && button(box,extend).hidden);
        assert.equal(calls.length,count);
        assert.equal(data.size,0);
        """, QUESTION, CHECK, MORE_TIME, saved=[dict(label="bolts in the " + place + " box", value=value)
                                    for place, value in (("red", "0"), ("blue", "5"), ("green", "2"),
                                                         ("gold", "1"), ("pink", "7352"))])

    def test_unverified_caps_totals_and_choices_never_enable_controls_or_saves(self):
        self.run_script(UI + r"""
        await load();
        const memory = replies[0][1].audit.conversation_memory, g = memory.goal;
        const cost = {per_transfer:100,per_item:200,limit:1200,totals:[1200,1100]};
        const time = {per_transfer:120,per_item:30,limit:480,totals:[390,480]};
        const valid = {cost,time,objective:'time',fits:[true,true],adjustments:[]};
        async function render(limits, edit={}) {
          fields.clear.listeners.click();
          return chat(undefined,local,{...memory,goal:{...g,limits,...edit}});
        }
        const normal = await render(valid);
        assert.deepEqual(active(plan(normal)),[true,false]);
        assert.equal(rows(normal).length,4);
        const badCost = [null,undefined,{},false,{...cost,limit:-1},{...cost,limit:'1200'},
          {...cost,limit:2**53},{...cost,limit:1199},{...cost,totals:[1200]},
          {...cost,per_item:200.1},{...cost,totals:[1100,1200]},{...cost,totals:[1200,1099]},
          {...cost,per_transfer:-1,totals:[998,797]},
          {...cost,per_item:1000000000,totals:[5000000200,4000000300],limit:null}];
        for (const value of [null,{},false,[],{...valid,objective:'other'},{...valid,objective:'items'},
          {...valid,objective:'cost'},{...valid,fits:[true,1]},{...valid,fits:[false,true]},
          {...valid,fits:null},{...valid,fits:[true,true,true]},{...valid,adjustments:[{}]},
          {...valid,cost:null,time:{...time,limit:null}},{...valid,time:null},
          ...badCost.map(cost=>({...valid,cost,objective:cost===null?'cost':'time'}))]) {
          const item = await render(value);
          assert.equal(plan(item),undefined,JSON.stringify(value));
          assert.equal(rows(item).length,0);
        }
        assert.equal(plan(await render(valid,{estimate:{}})),undefined);
        assert.equal(plan(await show({limits:valid})),undefined);
        """, SETUP + " " + QUESTION)

    def test_incomplete_or_dominated_repairs_are_never_offered(self):
        self.run_script(UI + r"""
        await load();
        const memory = replies[0][1].audit.conversation_memory;
        const {preference,changes,amount,transfers,...base} = memory.goal;
        const inputs = changes.map(({place,before})=>({place,value:before}));
        const budget = {preference:'transfers',budget:100,deadline:0};
        const deadline = {preference:'items',budget:0,deadline:60};
        const cost = {per_transfer:100,per_item:200,limit:1100,totals:[1200,1100]};
        const time = {per_transfer:120,per_item:30,limit:420,totals:[390,480]};
        const both = {cost,time,objective:'transfers',fits:[false,false],adjustments:[budget,deadline]};
        async function render(limits, edits={}) {
          fields.clear.listeners.click();
          const goal = {...base,status:'conflict',inputs,limits,...edits};
          return chat(undefined,local,{...memory,goal});
        }
        conflict(plan(await render(both)));
        for (const change of [{changes},{transfers},{amount},{preference},{inputs:null},
            {inputs:[{...inputs[0],value:2},...inputs.slice(1)]},
            {inputs:[{...inputs[0],after:1},...inputs.slice(1)]},
            {limit:4},{status:'exact'},{options:undefined},{adjustments:[]},
            {constraints:[...base.constraints,{place:'red box',relation:'at_most',value:0}]}]) {
          assert.equal(plan(await render(both,change)),undefined,JSON.stringify(change));
        }
        for (const adjustments of [null,[],[budget],[deadline],[budget,deadline,deadline],
          [budget,budget],[deadline,budget],[null,deadline],[{...budget,budget:99},deadline],
          [budget,{...deadline,deadline:61}],[budget,{...deadline,budget:1}],[{...budget,preference:'items'},deadline]]) {
          const item = await render({...both,adjustments});
          assert.equal(plan(item),undefined,JSON.stringify(adjustments));
          assert.equal(rows(item).length,0);
        }
        const dominated = {...both,time:null,cost:{...cost,limit:1000},
          adjustments:[{...budget,budget:200},{...deadline,budget:100,deadline:0}]};
        assert.equal(plan(await render(dominated)),undefined);
        const good = plan(await render({...dominated,adjustments:dominated.adjustments.slice(1)}));
        conflict(good);
        await draft(good,increase,'Use the limits for fewer items.');
        """, SETUP + " " + QUESTION)
