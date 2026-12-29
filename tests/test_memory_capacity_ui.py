"""Exercise capacity drafts, trip verification and projected loads in the browser script."""
import shutil
import unittest

import test_memory_goals_ui as goals
from test_memory_distribution_ui import RECORDS, SPLIT, UNDO
from test_memory_limits_ui import CHECK, UI
from test_memory_preferences_ui import QUESTION, SETUP
from test_memory_rates_ui import TIME


ONE = "Set capacity to 1 item per trip."
TWO = "Set capacity to 2 items per trip."
THREE = "Set capacity to 3 items per trip."
REMOVE = "Remove the trip limit."
TWELVE = "The red box has 12 bolts. The blue box has 0 bolts. The green box has 0 bolts."
CONTROLS = r"""
const setCap = 'Set capacity', editCap = 'Edit capacity', removeCap = 'Remove capacity';
const label = box => textOf(box.querySelector('.capacity'));
const moves = box => box.querySelector('.transfers').children;
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class CapacityUITests(unittest.TestCase):
    run_script = goals.GoalUITests.run_script

    def test_editing_capacity_rechecks_both_limits_including_a_conflict(self):
        self.assertIn("Set capacity", goals.PAGE.read_text(encoding="utf-8"))
        self.run_script(CONTROLS + UI + r"""
        await load();
        await submit(...replies[0]);
        const initial = plan(await submit(...replies[1]));
        await draft(initial,check,replies[2][0]);
        const blocked = plan(await submit(fields.prompt.value,replies[2][1]));
        conflict(blocked);
        await draft(blocked,setCap,replies[3][0]);
        const two = plan(await submit(fields.prompt.value,replies[3][1]));
        conflict(two);
        assert.equal(label(two),'Up to 2 items per trip');
        assert.deepEqual(choicesIn(two).map(row=>row.children.map(textOf)),[
          ['3 trips · 4 items','$11.00','8m1m over']
        ]);
        assert.equal(button(two,increase),undefined);
        assert.ok(button(two,extend));
        await draft(two,editCap,replies[3][0]);
        type(fields.prompt.value.replace('2 items','3 items'));
        assert.equal(fields.prompt.value,replies[4][0]);
        const three = plan(await submit(fields.prompt.value,replies[4][1]));
        conflict(three);
        assert.equal(label(three),'Up to 3 items per trip');
        assert.equal(choicesIn(three).length,2);
        assert.ok(button(three,increase) && button(three,extend));
        await draft(three,increase,replies[5][0]);
        const fit = plan(await submit(fields.prompt.value,replies[5][1]));
        assert.deepEqual(active(fit),[true,false]);
        assert.equal(label(fit),'Up to 3 items per trip · 2 trips · 5 items in total');
        await draft(fit,removeCap,replies[6][0]);
        const free = plan(await submit(fields.prompt.value,replies[6][1]));
        assert.equal(free.querySelector('.capacity'),undefined);
        assert.equal(button(free,removeCap),undefined);
        assert.deepEqual(columns(free),['Plan','CostMax $12.00','TimeMax 7m']);
        assert.ok(button(free,setCap) && button(free,preview));
        """, SETUP, QUESTION, CHECK, TWO, THREE, "Use the limits for fewer transfers.", REMOVE)

    def test_total_item_limit_and_time_estimate_survive_edit_and_removal(self):
        self.run_script(CONTROLS + r"""
        await load();
        for (const r of replies.slice(0,2)) await submit(...r);
        const priced = plan(await submit(...replies[2]));
        await draft(priced,setCap,replies[3][0]);
        const two = plan(await submit(fields.prompt.value,replies[3][1]));
        assert.match(textOf(two.querySelector('.requirements')),/Move at most 4 in total/);
        assert.equal(label(two),'Up to 2 items per trip · 3 trips · 4 items in total');
        assert.match(textOf(two.querySelector('.estimate')),/Total time 8m/);
        const one = plan(await submit(...replies[4]));
        assert.equal(label(one),'Up to 1 item per trip · 4 trips · 4 items in total');
        assert.match(textOf(one.querySelector('.estimate')),/Total time 10m/);
        await draft(one,editCap,replies[4][0]);
        type('');
        await draft(one,removeCap,replies[5][0]);
        const free = plan(await submit(fields.prompt.value,replies[5][1]));
        assert.equal(moves(free).length,3);
        assert.match(textOf(free.querySelector('.requirements')),/Move at most 4/);
        assert.match(textOf(free.querySelector('.estimate')),/Total time 8m/);
        """, SETUP, QUESTION[:-1] + " if I can move at most 4 bolts?", TIME, TWO, ONE, REMOVE)

    def test_repeated_trips_preview_and_undo_one_load_at_a_time(self):
        self.run_script(CONTROLS + r"""
        await load();
        await submit(...replies[0]);
        const initial = plan(await submit(...replies[1]));
        await draft(initial,setCap,replies[2][0]);
        const two = plan(await submit(fields.prompt.value,replies[2][1]));
        assert.equal(label(two),'Up to 2 items per trip · 4 trips · 8 items in total');
        const trips = moves(two).map(textOf);
        for (const name of ['blue','green']) {
          assert.equal(trips.filter(t=>t==='Move 2 from the red box to the '+name+' box.').length,2);
        }
        await draft(two,preview,replies[3][0]);
        const scenario = panel(await submit(fields.prompt.value,replies[3][1]));
        assert.equal(button(scenario,editCap),undefined);
        const trail = group(group(scenario,'details'),'ol').children;
        assert.deepEqual(trail.map(e=>group(e,'a').href),Array(4).fill('#message-7'));
        assert.match(textOf(trail[3]),/red box 6 → 4/);
        await draft(scenario,'Undo last step',replies[4][0]);
        const undone = panel(await submit(fields.prompt.value,replies[4][1]));
        assert.equal(group(undone,'ol').children.length,3);
        assert.match(textOf(group(undone,'table')),/red box126/);
        await draft(undone,recorded,replies[5][0]);
        const actual = await submit(fields.prompt.value,replies[5][1]);
        assert.equal(panel(actual),undefined);
        assert.match(actual.querySelector('.body').textContent,/red box has 12 bolts/);
        assert.equal(data.size,0);
        """, TWELVE, SPLIT, TWO, goals.PREVIEW, UNDO, RECORDS)

    def test_maximum_itinerary_is_collapsible_and_previews_without_truncation(self):
        self.run_script(CONTROLS + r"""
        await load();
        await submit(...replies[0]);
        const box = plan(await submit(...replies[1]));
        assert.equal(moves(group(box,'details')).length,24);
        assert.equal(group(group(box,'details'),'summary').textContent,'Review all 24 trips');
        await draft(box,preview,replies[2][0]);
        const projected = panel(await submit(fields.prompt.value,replies[2][1]));
        const trail = group(group(projected,'details'),'ol').children;
        assert.equal(trail.length,24);
        assert.match(textOf(trail[23]),/red box 13 → 12/);
        """, TWELVE.replace("12 bolts", "36 bolts"), SPLIT[:-1] + " with a capacity of 1 item per trip?",
                        goals.PREVIEW)

    def test_saved_facts_do_not_leak_into_drafts_or_submit_on_click(self):
        self.run_script(CONTROLS + r"""
        await load();
        const original = plan(await submit(...replies[0]));
        await draft(original,setCap,replies[1][0]);
        const item = await submit(fields.prompt.value,replies[1][1]);
        const box = plan(item);
        assert.doesNotMatch(textOf(item),/pink box|7352/);
        assert.equal(rows(item).length,0);
        const before = calls.length;
        await click(original,setCap);
        assert.equal(fields.prompt.value,'');
        type('Keep my edits');
        await click(box,removeCap);
        assert.equal(fields.prompt.value,'Keep my edits');
        type('');
        await draft(box,editCap,replies[1][0]);
        fields.mode.value='direct';
        fields.mode.listeners.change();
        assert.equal(fields.prompt.value,'');
        assert.ok(button(box,editCap).hidden && button(box,removeCap).hidden);
        assert.equal(calls.length,before);
        assert.equal(data.size,0);
        """, QUESTION, TWO, saved=[dict(label="bolts in the " + place + " box", value=value)
                                   for place, value in (("red", "0"), ("blue", "5"), ("green", "2"),
                                                        ("gold", "1"), ("pink", "7352"))])

    def test_invalid_loads_wrong_optima_and_missing_choices_suppress_all_controls(self):
        self.run_script(CONTROLS + r"""
        await load();
        const memory = replies[0][1].audit.conversation_memory, g = memory.goal;
        const good = await submit(...replies[0]);
        assert.equal(rows(good).length,4);
        assert.equal(moves(plan(good)).length,3);
        const [a,b] = g.options;
        // Raising capacity to three leaves this route feasible, but a shorter
        // two-trip route now exists. Both endpoints must be recomputed.
        for (const edit of [
          ...[0,-1,1,1.5,'2',true,null,undefined,3,1000000].map(capacity=>({capacity})),
          {options:[a,{...b,amount:5}]},{options:[{...a,steps:2},b]},
          {options:undefined,preference:undefined,request_turn:undefined},
          {transfers:Array(25).fill(g.transfers[0])},{limit:3}
        ]) {
          fields.clear.listeners.click();
          const item = await chat(undefined,local,{...memory,goal:{...g,...edit}});
          assert.equal(panel(item),undefined,JSON.stringify(edit));
          assert.equal(rows(item).length,0);
        }
        assert.equal(panel(await show({capacity:2})),undefined);
        """, SETUP + " " + QUESTION[:-1] + " if I can carry at most 2 bolts per trip?")

    def test_mixed_or_overloaded_preview_steps_are_rejected(self):
        self.run_script(CONTROLS + r"""
        await load();
        for (const r of replies.slice(0,2)) await submit(...r);
        const memory = replies[2][1].audit.conversation_memory, p = memory.hypothetical;
        const changed = size => p.steps.map(s=>({...s,capacity:size}));
        for (const steps of [changed(1),changed(0),changed(4),changed(1000000),changed(undefined),
            [{...p.steps[0],capacity:3},...p.steps.slice(1)],
            [{...p.steps[0],capacity:undefined},...p.steps.slice(1)]]) {
          const item = await chat(undefined,local,{...memory,hypothetical:{...p,steps}});
          assert.equal(panel(item),undefined);
          assert.equal(rows(item).length,0);
        }
        """, TWELVE, SPLIT[:-1] + " with a capacity of 2 items per trip?", goals.PREVIEW)
