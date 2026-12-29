"""Verify that only a reviewed, feasible set of count limits can offer a preview."""
import shutil
import unittest

import test_memory_goals_ui as goals


QUESTION = "How many bolts should I move so red has at least 7 and blue has at least 5?"
CONFLICT = "How many bolts should I move so red has at least 8 and blue has at least 6?"
ACCEPT = "Use the suggested limits."
FIXTURE = r"""
const use = 'Use suggested limits';
const r = {place:'red box',relation:'at_least',value:8};
const b = {place:'blue box',relation:'at_least',value:6};
const failed = {
  kind:'constraints',status:'conflict',unit:'bolts',scenario_turn:null,direction:null,limit:null,
  inputs:[{place:'blue box',value:8},{place:'red box',value:5}],
  constraints:[r,b],adjustments:[{index:0,value:7}]
};
const conflict = (edit={},memory={}) =>
  chat(blue,local,{facts:saved,goal:{...failed,goal_turn:fields.log.children.length+1,...edit},...memory});
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class ConstraintUITests(unittest.TestCase):
    run_script = goals.GoalUITests.run_script

    def test_welcome_example_with_selection_and_preview(self):
        self.assertIn(QUESTION, goals.PAGE.read_text(encoding="utf-8"))
        self.run_script(r"""
        await load();
        await submit(...replies[0]);
        await submit(...replies[1]);
        const item = await submit(...replies[2]);
        const box = checkPlan(item,'Exact plan',5,[['blue box','9','6'],['red box','4','7']]);
        const list = box.querySelector('.requirements');
        assert.equal(list.tag,'ul');
        assert.deepEqual(list.children.map(textOf),['red box at least 7','blue box at least 5']);
        assert.doesNotMatch(textOf(item),/green box/);
        assert.equal(button(box,'Use suggested limits'),undefined);
        await draft(box,preview,replies[3][0]);
        const projected = await submit(fields.prompt.value,replies[3][1]);
        assert.ok(panel(projected));
        assert.ok(button(box,preview).hidden);
        assert.equal(rows(projected).length,0);
        assert.equal(data.size,0);
        """, goals.SETUP + " The green box has 5 bolts. How many bolts are in both boxes?",
                        "Red and blue.", QUESTION, goals.PREVIEW)

    def test_conflict_requires_separate_revision_and_preview(self):
        self.run_script(FIXTURE + r"""
        await load();
        await submit(...replies[0]);
        const item = await submit(...replies[1]);
        const box = plan(item);
        const table = group(box,'table');
        const caption = group(table,'caption');
        assert.equal(caption.textContent,'Conflicting limits · bolts · ');
        assert.equal(group(caption,'a').href,'#message-3');
        assert.deepEqual(group(group(table,'thead'),'tr').children.map(n=>n.textContent),['Container','Recorded']);
        assert.equal(button(box,preview),undefined);
        assert.ok(button(box,recorded));
        assert.equal(rows(item).length,0);
        const list = box.querySelector('.requirements');
        assert.match(textOf(list),/red box at least 8/);
        assert.match(textOf(list),/Suggested at least 7/);
        assert.match(textOf(list),/blue box at least 6/);
        await draft(box,use,replies[2][0]);
        const revised = await submit(fields.prompt.value,replies[2][1]);
        assert.ok(button(box,use).hidden);
        const approved = checkPlan(revised,'Exact plan',5,[['blue box','9','6'],['red box','4','7']]);
        assert.doesNotMatch(textOf(approved),/Suggested/);
        await draft(approved,preview,replies[3][0]);
        const step = panel(await submit(fields.prompt.value,replies[3][1]));
        assert.match(textOf(step),/Scenario in message 7/);
        assert.equal(data.size,0);
        """, goals.SETUP, CONFLICT, ACCEPT, goals.PREVIEW)

    def test_conflict_preserves_projection_and_only_shows_its_actual_inputs(self):
        self.run_script(FIXTURE + r"""
        await load();
        await submit(...replies[0]);
        await submit(...replies[1]);
        const box = plan(await submit(...replies[2]));
        const table = group(box,'table');
        assert.deepEqual(group(group(table,'thead'),'tr').children.map(n=>n.textContent),['Container','After step 1']);
        assert.deepEqual(group(table,'tbody').children.map(row=>row.children.map(n=>n.textContent)),
                         [['blue box','7'],['red box','6']]);
        assert.equal(group(group(box,'ol').children[0],'a').href,'#message-3');
        assert.equal(button(box,preview),undefined);
        await draft(box,use,replies[3][0]);
        const revised = await submit(fields.prompt.value,replies[3][1]);
        const ready = checkPlan(revised,'Exact plan',7,[['blue box','7','6'],['red box','6','7']],'After step 1');
        await draft(ready,preview,replies[4][0]);
        const next = panel(await submit(fields.prompt.value,replies[4][1]));
        assert.equal(group(next,'ol').children.length,2);
        """, goals.SETUP, "What if I moved two bolts from blue to red?", CONFLICT, ACCEPT, goals.PREVIEW)

    def test_unsupported_or_forged_adjustments_never_offer_a_button(self):
        self.run_script(FIXTURE + r"""
        await load();
        const edits = [
          {goal_turn:0}, {changes:goal.changes}, {amount:0}, {source:'red box'}, {kind:'lead'},
          {inputs:null}, {inputs:[null,failed.inputs[1]]}, {inputs:failed.inputs.slice().reverse()},
          {constraints:[]}, {constraints:[null,b]}, {constraints:Array(7).fill(r)}, {constraints:[r]},
          {constraints:[{...r,place:'green box'},b]}, {constraints:[{...r,relation:'around'},b]},
          {adjustments:[]}, {adjustments:[null]}, {adjustments:[{index:'0',value:7}]},
          {adjustments:[{index:2,value:7}]}, {adjustments:[{index:0,value:8}]},
          {adjustments:[{index:0,value:7},{index:0,value:6}]},
          {adjustments:[{index:0,value:7.5}]}, {adjustments:[{index:0,value:-1}]},
          {direction:'green box'}, {direction:'red box'}, {limit:1}, {scenario_turn:1}
        ];
        for (const edit of edits) {
          if (fields.log.children.length>=40) fields.clear.listeners.click();
          const item = await conflict(edit);
          assert.equal(panel(item),undefined,JSON.stringify(edit));
          assert.equal(rows(item).length,0);
          assert.equal(item.querySelector('.body').textContent,'A test response');
        }
        """)

    def test_requirements_check_minimality_direction_capacity_and_zero_move(self):
        self.run_script(FIXTURE + r"""
        await load();
        const min = {...r,value:6}, max = {...b,relation:'at_most',value:7};
        const ok = {kind:'constraints',status:'exact',constraints:[min,max],direction:'blue box',limit:1};
        const panelText = textOf(plan(await show(ok)));
        assert.match(panelText,/Move only from the blue box/);
        assert.match(panelText,/Move at most 1/);
        assert.match(panelText,/blue box at most 7/);
        for (const edit of [{direction:'red box'},{limit:0},{constraints:[r,b]},
                            {constraints:[{...min,value:5},b]},{constraints:[{...min,relation:'exactly',value:5}]},
                            {adjustments:failed.adjustments},{status:'closest'}]) {
          assert.equal(plan(await show({...ok,...edit})),undefined);
        }
        const satisfied = {...ok,status:'already',amount:0,source:null,destination:null,limit:0,
          changes:goal.changes.map(row=>({...row,after:row.before})),constraints:[{...r,relation:'exactly',value:5},b]};
        const box = plan(await show(satisfied));
        assert.ok(button(box,recorded));
        assert.equal(button(box,preview),undefined);
        assert.equal(button(box,use),undefined);
        """)

    def test_adjustment_draft_is_private_and_cannot_overwrite_edits(self):
        self.run_script(FIXTURE + r"""
        await load();
        const old = plan(await conflict()), current = plan(await conflict());
        await click(old,use);
        assert.equal(fields.prompt.value,'');
        type('My own question');
        await click(current,use);
        assert.equal(fields.prompt.value,'My own question');
        type('');
        await draft(current,use,'Use the suggested limits.');
        fields.mode.value='direct';
        fields.mode.listeners.change();
        assert.equal(fields.prompt.value,'');
        assert.ok(button(current,use).hidden);
        fields.mode.value='adaptive';
        fields.mode.listeners.change();
        await draft(current,use,'Use the suggested limits.');
        type(fields.prompt.value+' Show your math.');
        fields.clear.listeners.click();
        assert.equal(fields.prompt.value,'Use the suggested limits. Show your math.');
        assert.equal(data.size,0);
        """)
