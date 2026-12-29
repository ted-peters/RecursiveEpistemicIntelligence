"""Run the real chat page against projected counts, their history and draft controls."""
import json
import shutil
import subprocess
import unittest

from rei0.local_ai import StandaloneREI
from test_memory_hypothetical_ui import PAGE, SCENARIO


STEPS = SCENARIO + r"""
const reverse = 'Move one back', compare = 'Compare with step 1', undo = 'Undo last step';
const start = {turn:1, action:'transfer', amount:2, place:'blue box', changes:scenario.changes};
const back = {turn:3, action:'transfer', amount:1, place:'red box',
              changes:[{place:'blue box',before:6,after:7},{place:'red box',before:7,after:6}]};
const chain = {...scenario, scenario_turn:3, amount:1, steps:[start,back],
               changes:[{place:'blue box',before:8,after:7},{place:'red box',before:5,after:6}]};
function checkTrail(item, turns, expected) {
  assert.equal(rows(item).length,0);
  const box = panel(item);
  const table = group(box,'table');
  assert.deepEqual(group(table,'tbody').children.map(r => r.children.map(c => c.textContent)), expected);
  const trail = group(group(box,'details') || box,'ol');
  assert.deepEqual(trail.children.map(entry => group(entry,'a').href), turns.map(turn => '#message-' + turn));
  assert.deepEqual(trail.children.map(entry => group(entry,'a').textContent), turns.map((_,i) => 'Step ' + (i+1)));
  return box;
}
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class ScenarioStepsUITests(unittest.TestCase):
    def run_script(self, case, *messages):
        engine = StandaloneREI(lambda: self.fail("Unexpected model request"))
        history, transcript = [], []
        for question in messages:
            history.append(dict(role="user", content=question))
            reply = engine.answer(history, mode="adaptive")
            self.assertEqual(reply["audit"]["model_calls"], 0)
            history.append(dict(role="assistant", content=reply["answer"]))
            transcript.append([question, reply])
        script = (STEPS + "const replies = " + json.dumps(transcript) + ";\n(async () => {\n" +
                  case + "\n})().catch(e => {console.error(e);process.exitCode=1;});")
        proc = subprocess.run(["node", "-e", script], input=PAGE.read_text(encoding="utf-8"),
                              text=True, capture_output=True, timeout=15)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_reverse_compare_and_undo_keep_evidence_and_step_links_distinct(self):
        self.assertIn("Then move one bolt back.", PAGE.read_text(encoding="utf-8"))
        self.run_script(r"""
        await load();
        await submit(...replies[0]);
        const first = inspect(await submit(...replies[1]),3,[['blue box','9','7'],['red box','4','6']]);
        const reviewed = async (box,label,index) => {
          const before = calls.length;
          await click(box,label);
          assert.equal(calls.length,before);
          assert.equal(fields.prompt.value,replies[index][0]);
          return submit(...replies[index]);
        };
        const second = await reviewed(first, reverse, 2);
        const two = [['blue box','9','8'],['red box','4','5']];
        const trail = checkTrail(second,[3,5],two);
        assert.match(textOf(trail),/blue box 7 → 8/);
        assert.match(textOf(trail),/red box 6 → 5/);
        const three = [['blue box','9','8'],['red box','4','8']];
        const latest = checkTrail(await submit(...replies[3]),[3,5,7],three);
        const comparison = await reviewed(latest, compare, 4);
        const evidence = comparison.querySelector('.memory-record');
        assert.equal(group(group(evidence,'p'),'a').href,'#message-1');
        const same = checkTrail(comparison,[3,5,7],three);
        const previous = checkTrail(await reviewed(same,undo,5),[3,5],two);
        const restored = inspect(await reviewed(previous,undo,6),3,[['blue box','9','7'],['red box','4','6']]);
        assert.equal(group(restored,'ol'),undefined);
        assert.equal(button(restored,undo),undefined);
        assert.equal(panel(await reviewed(restored,recorded,7)),undefined);
        assert.equal(data.size,0);
        assert.deepEqual(profile.facts,[]);
        """, "The red box has 4 bolts. The blue box has 9 bolts.", "What if I moved two bolts from blue to red?",
                        "Then move one back.", "Then add three bolts to red.", "What changed since step 1?",
                        "Undo the last step.", "Undo the last step.", "What are the recorded counts?")

    def test_long_single_container_trail_excludes_questions_and_rejected_steps(self):
        self.run_script(r"""
        await load();
        for (const [i,reply] of replies.entries()) {
          const item = await submit(...reply);
          if (i === 3) assert.equal(panel(item),undefined);
          if (i === 6) {
            const box = checkTrail(item,[1,5,9,11],[['blue box','8','5']]);
            assert.equal(group(group(box,'details'),'summary').textContent,'Review all 4 steps');
            assert.equal(button(box,reverse),undefined);
          }
        }
        """, "The blue box has 8 bolts. What if I added one bolt to the blue box?",
                        "How many would be left?", "Then remove two bolts from blue.", "Then remove 10 bolts from blue.",
                        "Then add three bolts to blue.", "Then remove five bolts from blue.", "What's the total?")

    def test_buttons_cannot_send_or_overwrite_a_draft(self):
        self.run_script(r"""
        await load();
        const old = panel(await project());
        const box = panel(await project(chain));
        const before = calls.length;
        await click(old,reverse);
        assert.equal(fields.prompt.value,'');
        for (const label of [compare,undo,recorded]) {
          type('My draft');
          assert.ok(button(box,label).hidden);
          await click(box,label);
          assert.equal(fields.prompt.value,'My draft');
          type('');
          await click(box,label);
          assert.ok(fields.prompt.value);
          fields.mode.value = 'direct';
          fields.mode.listeners.change();
          assert.equal(fields.prompt.value,'');
          fields.mode.value = 'adaptive';
          fields.mode.listeners.change();
        }
        await click(box,undo);
        type(fields.prompt.value + ' What about the total?');
        fields.clear.listeners.click();
        assert.equal(fields.prompt.value,'Undo the last step. What about the total?');
        assert.equal(calls.length,before);
        """)

    def test_inconsistent_trails_do_not_create_controls_or_save_options(self):
        self.run_script(r"""
        await load();
        await project();
        const [a,b] = back.changes;
        const bad = changes => [start,{...back,changes}];
        for (const steps of [null, [], [null,back], [start,null], [start,back,back],
                            [{...start,turn:3},back], [{...start,turn:2},back], [{...start,turn:'1'},back],
                            [{...start,amount:-2},back], [{...start,action:'copy'},back], [start,{...back,turn:99}],
                            [start,{...back,place:'blue box'}], [start,{...back,place:'green box'}],
                            bad([b,a]), bad([a]), bad([null,b]), bad([{...a,before:7,after:8},b]),
                            bad([{...a,after:8},b]), bad([a,{...b,after:-1}])]) {
          const item = await project({...chain,steps});
          assert.equal(panel(item),undefined);
          assert.equal(rows(item).length,0);
          assert.equal(item.querySelector('.body').textContent,'A test response');
        }
        """)

    def test_summary_must_match_the_whole_trail_and_original_evidence(self):
        self.run_script(r"""
        await load();
        await project();
        const item = await chat(blue,local,{facts:saved,hypothetical:chain,
                                learned:[fact(blue,3)],save_candidates:[blue]});
        checkTrail(item,[1,3],[['blue box','8','7'],['red box','5','6']]);
        assert.equal(panel(await project(chain,[fact(blue,3),fact(red,1)])),undefined);
        for (const edit of [{action:'remove'},{amount:2},{scenario_turn:5},{changes:scenario.changes}]) {
          assert.equal(panel(await project({...chain,...edit})),undefined);
        }
        """)
