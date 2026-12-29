"""Check rate drafts and the browser's independent verification of planning estimates."""
import shutil
import unittest

import test_memory_goals_ui as goals
from test_memory_preferences_ui import COMPARE, ITEMS, QUESTION, SETUP


TIME = "Which plan is faster at 2 minutes per transfer and 30 seconds per item?"
COST = "Which plan is cheaper at $1 per transfer and $2 per item?"
CHECK = r"""
const time = 'Estimate time', cost = 'Estimate cost';
const summary = box => box.querySelector('.estimate');
function check(box, metric, totals, selected) {
  const table = box.querySelector('.priority-options');
  const head = group(group(table,'thead'),'tr').children;
  assert.deepEqual(head.map(textOf),['Priority','Trips','Items',metric]);
  const body = group(table,'tbody').children;
  assert.deepEqual(body.map(row=>row.children.slice(1).map(textOf)),[['2','5',totals[0]],['3','4',totals[1]]]);
  assert.deepEqual(body.map(row=>row.dataset.selected==='true'),[selected===0,selected===1]);
  assert.equal(box.querySelector('.transfers').children.length,selected===0?2:3);
}
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class RateUITests(unittest.TestCase):
    run_script = goals.GoalUITests.run_script

    def test_compare_time_then_cost_and_preview_only_the_cheaper_plan(self):
        self.run_script(CHECK + r"""
        await load();
        await submit(...replies[0]);
        const plain = plan(await submit(...replies[1]));
        assert.equal(summary(plain),undefined);
        await draft(plain,time,replies[2][0]);
        const quick = plan(await submit(fields.prompt.value,replies[2][1]));
        check(quick,'Time',['6m 30s','8m'],0);
        assert.match(textOf(summary(quick)),/saves 1m 30s\./);
        assert.match(textOf(summary(quick)),/2m per transfer · 30s per item/);
        await draft(quick,cost,replies[3][0]);
        const cheap = plan(await submit(fields.prompt.value,replies[3][1]));
        check(cheap,'Cost',['$12.00','$11.00'],1);
        assert.match(textOf(summary(cheap)),/saves \$1\.00\./);
        assert.match(textOf(summary(cheap)),/\$1\.00 per transfer · \$2\.00 per item/);
        await draft(cheap,'Compare outcomes',replies[4][0]);
        const compared = plan(await submit(fields.prompt.value,replies[4][1]));
        check(compared,'Cost',['$12.00','$11.00'],1);
        await draft(compared,preview,replies[5][0]);
        const scenario = panel(await submit(fields.prompt.value,replies[5][1]));
        assert.deepEqual(group(group(scenario,'table'),'tbody').children.map(row=>row.children.map(textOf)),
          [['red box','0','1'],['blue box','5','3'],['green box','2','0'],['gold box','1','4']]);
        assert.equal(button(scenario,cost),undefined);
        assert.equal(summary(scenario),undefined);
        assert.equal(data.size,0);
        """, SETUP, QUESTION, TIME, COST, COMPARE, goals.PREVIEW)

    def test_reuse_exact_rates_change_winner_and_restore_priority_controls(self):
        self.run_script(CHECK + r"""
        await load();
        for (const r of replies.slice(0,2)) await submit(...r);
        const tied = plan(await submit(...replies[2]));
        check(tied,'Cost',['$8.75','$8.75'],0);
        assert.match(textOf(summary(tied)),/tie.*fewer transfers/);
        await draft(tied,cost,replies[2][0]);
        type(fields.prompt.value.replace('$1.25 per item','$1.26 per item'));
        assert.equal(fields.prompt.value,replies[3][0]);
        const lighter = plan(await submit(fields.prompt.value,replies[3][1]));
        check(lighter,'Cost',['$8.80','$8.79'],1);
        assert.match(textOf(summary(lighter)),/saves \$0\.01/);
        const faster = plan(await submit(...replies[4]));
        check(faster,'Time',['2m 5s','3m 4s'],0);
        await draft(faster,time,replies[4][0]);
        type('');
        await draft(faster,'Prefer fewer items',replies[5][0]);
        const plain = plan(await submit(fields.prompt.value,replies[5][1]));
        assert.equal(summary(plain),undefined);
        assert.ok(button(plain,'Prefer fewer transfers'));
        await draft(plain,cost,replies[6][0]);
        """, SETUP, QUESTION, "Which plan is cheaper at $1.25 per transfer and $1.25 per item?",
                        "Which plan is cheaper at $1.25 per transfer and $1.26 per item?",
                        "Which plan is faster at 1 minute per transfer and 1 second per item?", ITEMS, COST)

    def test_item_cap_leaves_one_estimate_without_a_duplicate_or_savings(self):
        self.run_script(CHECK + r"""
        await load();
        await submit(...replies[0]);
        const box = plan(await submit(...replies[1]));
        await draft(box,time,replies[2][0]);
        const one = plan(await submit(fields.prompt.value,replies[2][1]));
        assert.equal(one.querySelector('.priority-options'),undefined);
        assert.match(textOf(summary(one)),/Total time 8m/);
        assert.doesNotMatch(textOf(summary(one)),/saves|tie/);
        assert.match(textOf(one.querySelector('.requirements')),/Move at most 4/);
        assert.equal(one.querySelector('.transfers').children.length,3);
        await draft(one,cost,replies[3][0]);
        const price = plan(await submit(fields.prompt.value,replies[3][1]));
        assert.match(textOf(summary(price)),/Total cost \$11\.00/);
        assert.ok(button(price,preview));
        """, SETUP, QUESTION[:-1] + " if I can move at most 4 bolts?", TIME, COST)

    def test_satisfied_plan_accepts_zero_rates_without_inventing_a_move(self):
        self.run_script(CHECK + r"""
        await load();
        for (const r of replies.slice(0,2)) await submit(...r);
        for (const [i,label,total] of [[2,time,'Total time 0s'],[3,cost,'Total cost $0.00']]) {
          const box = plan(await submit(...replies[i]));
          assert.equal(box.dataset.state,'already');
          assert.equal(group(summary(box),'strong').textContent,total);
          assert.equal(button(box,preview),undefined);
          assert.equal(box.querySelector('.transfers'),undefined);
          await draft(box,label,replies[i][0]);
          type('');
        }
        """, "The red box has 1 bolt. The green box has 1 bolt. The blue box has 1 bolt.",
                        "How can I split the bolts evenly across the red, blue and green boxes?",
                        "Which plan is faster at 0 seconds per transfer and 0 seconds per item?",
                        "Which plan is cheaper at $0 per transfer and $0 per item?")

    def test_large_amounts_keep_exact_cents_and_copy_plain_rates(self):
        self.run_script(CHECK + r"""
        await load();
        await submit(...replies[0]);
        await submit(...replies[1]);
        const item = await submit(...replies[2]);
        const box = plan(item);
        assert.match(textOf(summary(box)),/Total cost \$6,666,679,993,333\.32/);
        assert.equal(rows(item).length,0);
        await draft(box,cost,replies[2][0]);
        """, "Bin A has 999999 clips. Bin B has 0 clips. Bin C has 0 clips.",
                        "How can I split the clips evenly across bins A, B and C?",
                        "Which plan is cheaper at $9999999.99 per transfer and $9999999.99 per item?")

    def test_drafts_never_submit_overwrite_or_expose_saved_counts(self):
        self.run_script(CHECK + r"""
        await load();
        const old = plan(await submit(...replies[0]));
        const item = await submit(...replies[1]);
        const box = plan(item);
        assert.doesNotMatch(textOf(item),/pink box|7352/);
        const count = calls.length;
        await click(old,time);
        assert.equal(fields.prompt.value,'');
        type('Keep my edits');
        await click(box,cost);
        assert.equal(fields.prompt.value,'Keep my edits');
        type('');
        await draft(box,cost,replies[1][0]);
        fields.mode.value='direct';
        fields.mode.listeners.change();
        assert.equal(fields.prompt.value,'');
        assert.ok(button(box,cost).hidden && button(box,time).hidden);
        assert.equal(calls.length,count);
        assert.equal(data.size,0);
        """, QUESTION, COST, saved=[dict(label="bolts in the " + place + " box", value=value)
                                    for place, value in (("red", "0"), ("blue", "5"), ("green", "2"),
                                                         ("gold", "1"), ("pink", "7352"))])

    def test_bad_estimates_suppress_plans_controls_and_saves(self):
        self.run_script(CHECK + r"""
        await load();
        const memory = replies[0][1].audit.conversation_memory, g = memory.goal;
        const e = {unit:'seconds',per_transfer:120,per_item:30,totals:[390,480],best:'transfers',savings:90};
        const sample = await chat(undefined,local,{...memory,goal:{...g,estimate:e}});
        check(plan(sample),'Time',['6m 30s','8m'],0);
        assert.equal(rows(sample).length,4);
        for (const estimate of [
          null,{},false,[],{...e,unit:'minutes'},{...e,unit:undefined},{...e,per_item:undefined},
          {...e,per_transfer:null},{...e,per_item:'30'},{...e,per_item:-1,totals:[235,356],savings:121},
          {...e,per_transfer:1000000000,totals:[2000000150,3000000120],savings:999999970},
          {...e,per_transfer:120.5},{...e,totals:null},{...e,totals:[390,480,480]},
          {...e,totals:['390',480]},{...e,totals:[480,390]},{...e,totals:[391,481]},
          {...e,best:'items'},{...e,best:'tie'},{...e,savings:-90},{...e,savings:0},
          {...e,per_transfer:30,per_item:120,totals:[660,570],best:'items'},
          {...e,per_transfer:30,totals:[210,210],savings:0}
        ]) {
          fields.clear.listeners.click();
          const item = await chat(undefined,local,{...memory,goal:{...g,estimate}});
          assert.equal(plan(item),undefined,JSON.stringify(estimate));
          assert.equal(rows(item).length,0);
        }
        fields.clear.listeners.click();
        const {preference,options,request_turn,...old} = g;
        assert.equal(plan(await chat(undefined,local,{...memory,goal:{...old,estimate:e}})),undefined);
        assert.equal(plan(await show({estimate:e})),undefined);
        """, SETUP + " " + QUESTION)
