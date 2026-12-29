"""Exercise reviewed priority changes through REI's browser script and real local replies."""
import shutil
import unittest

import test_memory_goals_ui as goals


SETUP = ("The red box has 0 bolts. The blue box has 5 bolts. "
         "The green box has 2 bolts. The gold box has 1 bolt.")
QUESTION = ("How many bolts should I move so red has at least 1, blue has at least 2, "
            "green has exactly 0 and gold has at least 4?")
ITEMS = "I prefer moving fewer items."
TRANSFERS = "I prefer fewer transfers."
COMPARE = "Compare both plans."
CHECK = r"""
const byItems = 'Prefer fewer items';
const byTransfers = 'Prefer fewer transfers';
function compare(box, items, original, latest) {
  const links = group(group(box,'table'),'caption').children.filter(n=>n.tag==='a').map(n=>n.href);
  assert.deepEqual(links, (original===latest ? [original] : [original,latest]).map(n=>'#message-'+n));
  const table = box.querySelector('.priority-options');
  assert.equal(table.tag, 'table');
  assert.equal(group(table,'caption').textContent,'Compare priorities');
  const header = group(group(table,'thead'),'tr').children;
  assert.ok(header.every(cell=>cell.scope==='col'));
  assert.deepEqual(header.map(textOf),['Priority','Transfers','Items moved']);
  const choices = group(table,'tbody').children;
  assert.ok(choices.every(row=>row.children[0].scope==='row'));
  assert.deepEqual(choices.map(row=>row.children.map(textOf)),[
    ['Fewer transfers'+(items?'':' · Selected'),'2','5'],
    ['Fewer items moved'+(items?' · Selected':''),'3','4']
  ]);
  assert.equal(choices.filter(row=>row.dataset.selected==='true').length,1);
  assert.equal(choices[items?1:0].dataset.selected,'true');
  assert.equal(box.querySelector('.tradeoff').textContent,items
    ? 'This plan takes 1 extra transfer and moves 1 fewer item.'
    : 'This plan takes 1 fewer transfer and moves 1 extra item.');
  assert.equal(box.querySelector('.transfers').children.length,items?3:2);
  assert.equal(button(box,items?byItems:byTransfers),undefined);
  assert.equal(button(box,items?byTransfers:byItems).type,'button');
  assert.ok(button(box,preview) && button(box,recorded));
}
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class PreferenceUITests(unittest.TestCase):
    run_script = goals.GoalUITests.run_script

    def test_review_choice_compare_and_preview_only_the_selected_route(self):
        page = goals.PAGE.read_text(encoding="utf-8")
        for example in (SETUP, QUESTION):
            self.assertIn(example, page)
        self.run_script(CHECK + r"""
        await load();
        await submit(...replies[0]);
        const original = plan(await submit(...replies[1]));
        compare(original,false,3,3);
        await draft(original,byItems,replies[2][0]);
        const answer = await submit(fields.prompt.value,replies[2][1]);
        const chosen = plan(answer);
        compare(chosen,true,3,5);
        assert.ok(button(original,byItems).hidden);
        assert.equal(rows(answer).length,0);
        await draft(chosen,'Compare outcomes',replies[3][0]);
        const compared = await submit(fields.prompt.value,replies[3][1]);
        const same = plan(compared);
        compare(same,true,3,7);
        assert.equal(button(same,'Compare outcomes'),undefined);
        assert.match(compared.querySelector('.body').textContent,/red box would end with 2 bolts for fewer transfers or 1 bolt/);
        await draft(same,preview,replies[4][0]);
        const projected = panel(await submit(fields.prompt.value,replies[4][1]));
        assert.equal(group(projected,'ol').children.length,3);
        assert.deepEqual(group(group(projected,'table'),'tbody').children.map(row=>row.children.map(textOf)),
          [['red box','0','1'],['blue box','5','3'],['green box','2','0'],['gold box','1','4']]);
        assert.equal(projected.querySelector('.priority-options'),undefined);
        assert.ok(button(same,byTransfers).hidden);
        await draft(projected,recorded,replies[5][0]);
        const records = await submit(...replies[5]);
        assert.equal(panel(records),undefined);
        assert.match(records.querySelector('.body').textContent,/blue box has 5 bolts/);
        assert.equal(data.size,0);
        """, SETUP, QUESTION, ITEMS, COMPARE, goals.PREVIEW, "What are the recorded counts?")

    def test_reversing_priority_keeps_original_goal_and_combined_setup_saves(self):
        self.run_script(CHECK + r"""
        await load();
        const original = await submit(...replies[0]);
        compare(plan(original),false,1,1);
        assert.deepEqual(rows(original).map(row=>row.children[0].children[1].textContent).sort(),['0','1','2','5']);
        const selected = plan(await submit(...replies[1]));
        compare(selected,true,1,3);
        await draft(selected,byTransfers,replies[2][0]);
        const item = await submit(fields.prompt.value,replies[2][1]);
        compare(plan(item),false,1,5);
        assert.equal(rows(item).length,0);
        assert.equal(data.size,0);
        """, SETUP + " " + QUESTION, ITEMS, TRANSFERS)

    def test_equivalent_priorities_show_one_plan_and_no_switch(self):
        self.run_script(CHECK + r"""
        await load();
        await submit(...replies[0]);
        for (const reply of replies.slice(1)) {
          const box = plan(await submit(...reply));
          assert.equal(box.children.filter(n=>n.tag==='table').length,1);
          assert.equal(box.querySelector('.tradeoff'),undefined);
          assert.equal(button(box,byItems),undefined);
          assert.equal(button(box,byTransfers),undefined);
          assert.ok(button(box,preview));
          assert.equal(box.querySelector('.transfers').children.length,3);
          assert.match(textOf(box.querySelector('.requirements')),/Move at most 4/);
        }
        """, SETUP, QUESTION[:-1] + " if I can move at most 4 bolts?", ITEMS, TRANSFERS)

    def test_direct_choice_on_five_containers_does_not_set_a_new_default(self):
        setup = ("The red box has 4 bolts. The blue box has 2 bolts. The green box has 6 bolts. "
                 "The gold box has 2 bolts. The black box has 8 bolts.")
        question = ("How many bolts should I move so red has at most 10, blue has exactly 6, "
                    "green has exactly 0, gold has at least 12 and black has exactly 2")
        self.run_script(CHECK + r"""
        await load();
        await submit(...replies[0]);
        const chosen = plan(await submit(...replies[1]));
        assert.equal(chosen.querySelector('.transfers').children.length,4);
        assert.equal(chosen.querySelector('.tradeoff').textContent,
                     'This plan takes 1 extra transfer and moves 2 fewer items.');
        assert.ok(button(chosen,byTransfers));
        const fresh = plan(await submit(...replies[2]));
        assert.equal(fresh.querySelector('.transfers').children.length,3);
        assert.equal(fresh.querySelector('.tradeoff').textContent,
                     'This plan takes 1 fewer transfer and moves 2 extra items.');
        assert.ok(button(fresh,byItems));
        assert.equal(group(group(group(fresh,'table'),'caption'),'a').href,'#message-5');
        assert.ok(button(chosen,byTransfers).hidden);
        """, setup, question + ", prioritizing fewer items?", question + "?")

    def test_stale_buttons_private_values_and_mode_changes_stay_out_of_drafts(self):
        self.run_script(CHECK + r"""
        await load();
        const first = plan(await submit(...replies[0]));
        const item = await submit(...replies[1]);
        const latest = plan(item);
        assert.doesNotMatch(textOf(item),/pink box|7352/);
        assert.equal(rows(item).length,0);
        const count = calls.length;
        await click(first,byItems);
        assert.equal(fields.prompt.value,'');
        type('Keep my draft');
        await click(latest,byTransfers);
        assert.equal(fields.prompt.value,'Keep my draft');
        type('');
        await draft(latest,byTransfers,'I prefer fewer transfers.');
        fields.mode.value='direct';
        fields.mode.listeners.change();
        assert.equal(fields.prompt.value,'');
        assert.ok(button(latest,byTransfers).hidden);
        assert.equal(calls.length,count);
        assert.equal(data.size,0);
        """, QUESTION, ITEMS, saved=[dict(label="bolts in the " + place + " box", value=value)
                                    for place, value in (("red", "0"), ("blue", "5"), ("green", "2"),
                                                         ("gold", "1"), ("pink", "7352"))])

    def test_replan_after_projection_uses_only_the_current_scenario(self):
        self.run_script(CHECK + r"""
        await load();
        for (const reply of replies.slice(0,3)) await submit(...reply);
        compare(plan(await submit(...replies[3])),false,7,7);
        const updated = plan(await submit(...replies[4]));
        compare(updated,true,7,9);
        const head = group(group(group(updated,'table'),'thead'),'tr');
        assert.equal(head.children[1].textContent,'After step 1');
        const memory = replies[4][1].audit.conversation_memory;
        for (const request_turn of [1,5]) {
          const bad = {...memory.goal,goal_turn:fields.log.children.length+1,request_turn};
          assert.equal(panel(await chat(undefined,local,{...memory,goal:bad})),undefined);
        }
        """, "The red box has 1 bolt. The blue box has 4 bolts. The green box has 2 bolts. The gold box has 1 bolt.",
                        "How many bolts should I move among red, blue, green and gold so red has 0 and blue has 5?",
                        goals.PREVIEW, QUESTION, ITEMS)

    def test_invalid_comparisons_never_enable_previews_or_save_buttons(self):
        self.run_script(CHECK + r"""
        await load();
        const memory = replies[0][1].audit.conversation_memory;
        const g = memory.goal, [a,b] = g.options;
        for (const edit of [
          {preference:undefined},{preference:'items'},{preference:null},{preference:'other'},
          {request_turn:0},{request_turn:2},{request_turn:3},{request_turn:undefined},{request_turn:'1'},
          {options:undefined},{options:null},{options:[]},{options:[a,null]},{options:[b,a]},{options:[a,b,a]},
          {options:[a,a]},{options:[{...a,amount:4},b]},{options:[a,{...b,steps:4}]},
          {options:[a,{...b,amount:'4'}]},{options:[a,{...b,preference:'transfers'}]},
          {options:[{...a,steps:1},b]},{options:[a,{...b,amount:5}]}
        ]) {
          fields.clear.listeners.click();
          const item = await chat(undefined,local,{...memory,goal:{...g,...edit}});
          assert.equal(plan(item),undefined,JSON.stringify(edit));
          assert.equal(rows(item).length,0);
        }
        fields.clear.listeners.click();
        const {preference,options,request_turn,...old} = g;
        const prior = plan(await chat(undefined,local,{...memory,goal:old}));
        assert.ok(button(prior,preview));
        assert.equal(button(prior,byItems),undefined);
        """, SETUP + " " + QUESTION)
