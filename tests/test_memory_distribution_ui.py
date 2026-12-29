"""Exercise multi-container plans, preview history and draft controls in the chat page."""
import shutil
import unittest

import test_memory_goals_ui as goals


THREE = goals.SETUP + " The green box has 5 bolts."
SPLIT = "How can I split the bolts evenly across the red, blue and green boxes?"
LIMITS = "How many bolts should I move so red has at least 6, blue has at most 6 and green has at least 6?"
UNDO = "Undo the last step."
RECORDS = "What are the recorded counts?"


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class DistributionUITests(unittest.TestCase):
    run_script = goals.GoalUITests.run_script

    def test_welcome_example_shows_ordered_transfers_and_separate_undo_steps(self):
        for question in (THREE, SPLIT, LIMITS):
            self.assertIn(question, goals.PAGE.read_text(encoding="utf-8"))
        self.run_script(r"""
        await load();
        await submit(...replies[0]);
        const item = await submit(...replies[1]);
        const box = checkPlan(item,'Exact plan',3,[['blue box','9','6'],['green box','5','6'],['red box','4','6']]);
        const moves = box.querySelector('.transfers');
        assert.equal(moves.tag,'ol');
        assert.equal(moves.ariaLabel,'Planned transfers');
        assert.deepEqual(moves.children.map(textOf),[
          'Move 2 from the blue box to the red box.', 'Move 1 from the blue box to the green box.']);
        assert.equal(rows(item).length,0);
        await draft(box,preview,replies[2][0]);
        const step = panel(await submit(fields.prompt.value,replies[2][1]));
        assert.ok(button(box,preview).hidden);
        const trail = group(step,'ol');
        assert.deepEqual(trail.children.map(e=>group(e,'a').href),['#message-5','#message-5']);
        assert.deepEqual(trail.children.map(e=>group(e,'a').textContent),['Step 1','Step 2']);
        assert.match(textOf(trail.children[0]),/blue box 9 → 7/);
        assert.match(textOf(trail.children[1]),/green box 5 → 6/);
        await draft(step,'Compare with step 1',replies[3][0]);
        const comparison = panel(await submit(...replies[3]));
        await draft(comparison,'Undo last step',replies[4][0]);
        const restored = panel(await submit(...replies[4]));
        const values = group(group(restored,'table'),'tbody').children.map(row=>row.children.map(e=>e.textContent));
        assert.deepEqual(values.sort(),[['blue box','9','7'],['green box','5','5'],['red box','4','6']]);
        assert.equal(button(restored,'Compare with step 1'),undefined);
        assert.ok(button(restored,'Undo last step'));
        await draft(restored,recorded,replies[5][0]);
        const actual = await submit(...replies[5]);
        assert.equal(panel(actual),undefined);
        for (const n of [4,5,9]) assert.ok(actual.querySelector('.body').textContent.includes(n+' bolts'));
        assert.equal(data.size,0);
        """, THREE, SPLIT, goals.PREVIEW, "What changed since step 1?", UNDO, RECORDS)

    def test_constraints_replan_from_latest_step_and_display_only_the_selected_counts(self):
        self.run_script(r"""
        await load();
        await submit(...replies[0]);
        const firstPlan = plan(await submit(...replies[1]));
        const list = firstPlan.querySelector('.requirements');
        assert.deepEqual(list.children.map(textOf),['Move at most 3','red box at least 6',
                                                   'blue box at most 6','green box at least 6']);
        assert.doesNotMatch(textOf(firstPlan),/undefined|yellow/);
        await submit(...replies[2]);
        await submit(...replies[3]);
        const box = checkPlan(await submit(...replies[4]),'Exact plan',9,
          [['blue box','6','7'],['green box','9','7'],['red box','6','7']],'After step 3');
        assert.equal(box.querySelector('.transfers').children.length,2);
        await draft(box,preview,replies[5][0]);
        const result = await submit(...replies[5]);
        const trail = group(group(panel(result),'details'),'ol');
        assert.deepEqual(trail.children.map(e=>group(e,'a').href),
                         ['#message-5','#message-5','#message-7','#message-11','#message-11']);
        assert.equal(rows(result).length,0);
        assert.equal(data.size,0);
        """, THREE + " The yellow box has 12 bolts.", LIMITS[:-1] + " if I can move at most 3 bolts?",
                        goals.PREVIEW, "Then add three bolts to green.", SPLIT, goals.PREVIEW)

    def test_nondivisible_five_way_split_then_satisfied_goal(self):
        question = "How can I split the bolts evenly across all five boxes?"
        self.run_script(r"""
        await load();
        await submit(...replies[0]);
        const box = plan(await submit(...replies[1]));
        assert.equal(box.dataset.state,'closest');
        assert.equal(box.querySelector('.transfers').children.length,4);
        await draft(box,preview,replies[2][0]);
        const next = panel(await submit(...replies[2]));
        assert.equal(group(group(next,'details'),'summary').textContent,'Review all 4 steps');
        const done = plan(await submit(...replies[3]));
        assert.equal(done.dataset.state,'already');
        assert.equal(button(done,preview),undefined);
        assert.equal(done.querySelector('.transfers'),undefined);
        assert.ok(button(done,recorded));
        """, "The red box has 11 bolts. The blue box has 0 bolts. The green box has 0 bolts. "
                        "The yellow box has 0 bolts. The black box has 0 bolts.", question, goals.PREVIEW, question)

    def test_saved_data_drafts_hold_no_counts_and_disappear_on_mode_change(self):
        self.run_script(r"""
        await load();
        const item = await submit(...replies[0]);
        assert.doesNotMatch(textOf(item),/yellow|8657/);
        assert.equal(rows(item).length,0);
        const box = plan(item);
        type('Keep this draft');
        await click(box,preview);
        assert.equal(fields.prompt.value,'Keep this draft');
        type('');
        await draft(box,preview,'Preview this plan.');
        fields.mode.value='direct';
        fields.mode.listeners.change();
        assert.equal(fields.prompt.value,'');
        assert.ok(button(box,preview).hidden);
        assert.equal(data.size,0);
        """, SPLIT, saved=[dict(label="bolts in the " + place + " box", value=value)
                          for place, value in (("red", "4"), ("blue", "9"), ("green", "5"), ("yellow", "8657"))])

    def test_item_cap_can_change_the_shortest_feasible_plan(self):
        question = ("How many bolts should I move so red has at least 1, blue has at least 2, "
                    "green has exactly 0 and gold has at least 4")
        self.run_script(r"""
        await load();
        await submit(...replies[0]);
        const free = plan(await submit(...replies[1]));
        assert.equal(free.querySelector('.transfers').children.length,2);
        assert.equal(replies[1][1].audit.conversation_memory.goal.amount,5);
        const limited = plan(await submit(...replies[2]));
        assert.equal(limited.querySelector('.transfers').children.length,3);
        assert.equal(replies[2][1].audit.conversation_memory.goal.amount,4);
        assert.ok(button(free,preview).hidden);
        assert.match(textOf(limited),/Move at most 4/);
        await draft(limited,preview,replies[3][0]);
        assert.equal(group(panel(await submit(...replies[3])),'ol').children.length,3);
        // A three-transfer plan is needlessly long when we can move five.
        const memory = replies[2][1].audit.conversation_memory;
        for (const limit of [5, null]) {
          const changed = {...memory.goal,limit,goal_turn:fields.log.children.length+1};
          assert.equal(panel(await chat(undefined,local,{...memory,goal:changed})),undefined);
        }
        """, "The red box has 0 bolts. The blue box has 5 bolts. The green box has 2 bolts. "
                        "The gold box has 1 bolt.", question + "?", question + " if I can move at most 4 bolts?",
                        goals.PREVIEW)

    def test_bad_plan_metadata_suppresses_controls_including_saves(self):
        self.run_script(r"""
        await load();
        const memory = replies[0][1].audit.conversation_memory;
        const g = memory.goal, [a,b] = g.transfers;
        const [r,s,t] = g.changes;
        const item = await submit(...replies[0]);
        assert.ok(plan(item));
        assert.equal(rows(item).length,3);
        assert.deepEqual(rows(item).map(row=>row.children[0].children[1].textContent).sort(),['4','5','9']);
        for (const edit of [
          {mode:'other'},{status:'closest'},{status:'already'},{amount:4},{limit:2},
          {constraints:[null]},{mode:'constraints',constraints:[]},{adjustments:[]},{direction:'blue box'},
          {changes:[r,s]},{changes:[s,r,t]},{changes:[null,s,t]},{changes:[r,r,t]},
          {changes:[{...r,after:7},s,t]},{transfers:null},{transfers:[null,b]},{transfers:[a,b,b]},
          {transfers:[a,a]},{transfers:[{...a,destination:a.source},b]},
          {transfers:[{...a,source:'yellow box'},b]},{transfers:[{...a,amount:-2},b]},
          {transfers:[{...a,amount:2.5},b]},{transfers:[{...a,amount:0},b]},
          {mode:'constraints',constraints:[{place:'red box',relation:'at_least',value:7}]},
          {mode:'constraints',constraints:[{place:'red box',relation:'at_least',value:5}]},
          // These transfers obey the minimum and move the least number of items,
          // but one direct transfer would suffice to meet this single maximum.
          {mode:'constraints',constraints:[{place:'blue box',relation:'at_most',value:6}]}
        ]) {
          fields.clear.listeners.click();
          const bad = await chat(undefined,local,{...memory,goal:{...g,...edit}});
          assert.equal(panel(bad),undefined,JSON.stringify(edit));
          assert.equal(rows(bad).length,0);
        }
        """, THREE + " " + SPLIT)

    def test_malformed_shared_turn_trails_never_offer_followups(self):
        self.run_script(r"""
        await load();
        await submit(...replies[0]);
        await submit(...replies[1]);
        const memory = replies[2][1].audit.conversation_memory;
        const p = memory.hypothetical, [a,b] = p.steps;
        for (const steps of [[],null,undefined,[a,null],[{...a,turn:7},b],[{...a,destination:a.place},b],
          [{...a,destination:undefined},b],[{...a,destination:'yellow box'},b],[{...a,amount:0},b],
          [a,{...b,action:'add'}],[a,{...b,destination:a.destination}],[a,{...b,changes:a.changes}]]) {
          const bad = await chat(undefined,local,{...memory,hypothetical:{...p,steps}});
          assert.equal(panel(bad),undefined);
          assert.equal(rows(bad).length,0);
        }
        """, THREE, SPLIT, goals.PREVIEW)
