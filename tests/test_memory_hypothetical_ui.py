"""The local what-if panel keeps simulated counts separate from saved evidence."""
import json
import shutil
import subprocess
import unittest

from rei0.local_ai import StandaloneREI
from test_memory_choices_ui import CHOICES, PAGE


SCENARIO = CHOICES + r"""
const panel = item => item.querySelector('.memory-scenario');
const recorded = 'Show recorded counts';
const query = 'What are the recorded counts?';
const scenario = {
  status:'projected', scenario_turn:1, action:'transfer', unit:'bolts', amount:2,
  changes:[{place:'blue box',before:8,after:6}, {place:'red box',before:5,after:7}]
};
const saved = [fact(blue,null), fact(red,null)];
const project = (changes={}, facts=saved) =>
  chat(undefined, local, {facts, hypothetical:{...scenario, ...changes}});
function inspect(item, turn, expected, saves=0) {
  const box = panel(item);
  assert.ok(box);
  const table = group(box, 'table');
  const caption = group(table, 'caption');
  assert.equal(caption.textContent, 'What if · bolts · ');
  const link = group(caption,'a');
  assert.equal(link.href, '#message-' + turn);
  assert.equal(link.textContent, 'Scenario in message ' + turn);
  const headers = group(group(table, 'thead'), 'tr').children;
  assert.deepEqual(headers.map(c => c.textContent), ['Container','Recorded','Projected']);
  assert.ok(headers.every(c => c.tag === 'th' && c.scope === 'col'));
  const lines = group(table,'tbody').children;
  assert.ok(lines.every(c => c.children[0].scope === 'row'));
  assert.deepEqual(lines.map(r => r.children.map(c => c.textContent)), expected);
  const text = textOf(item.querySelector('.body')) + textOf(box);
  if (saves) {
    assert.match(text, /I recorded only the facts you stated before the what-if question/);
    assert.doesNotMatch(text, /Recorded counts (?:are )?unchanged/i);
  } else {
    assert.equal(text.match(/Recorded counts (?:are )?unchanged/gi)?.length, 1);
  }
  assert.equal(rows(item).length, saves);
  assert.equal(choices(item), undefined);
  return box;
}
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class HypotheticalUITests(unittest.TestCase):
    def run_script(self, case):
        script = SCENARIO + "\n(async () => {\n" + case + "\n})().catch(e => {console.error(e);process.exitCode=1;});"
        proc = subprocess.run(["node", "-e", script], input=PAGE.read_text(encoding="utf-8"),
                              text=True, capture_output=True, timeout=15)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_real_scenario_followups_and_return_to_recorded_values(self):
        prompt = "What if I moved two bolts from blue to red?"
        self.assertIn(prompt, PAGE.read_text(encoding="utf-8"))
        engine = StandaloneREI(lambda: self.fail("Unexpected model access"))
        history, transcript = [], []
        for question in ("The red box has 4 bolts. The blue box has 9 bolts. The green box has 5 bolts. "
                         "How many bolts are in both boxes?", "Red and blue.", prompt,
                         "Which would have more?", "What’s the difference?", "What are the recorded counts?"):
            history.append(dict(role="user", content=question))
            reply = engine.answer(history, mode="adaptive")
            self.assertEqual(reply["audit"]["model_calls"], 0)
            history.append(dict(role="assistant", content=reply["answer"]))
            transcript.append([question, reply])
        self.run_script("const replies = " + json.dumps(transcript) + ";\n" + r"""
        await load();
        for (const reply of replies.slice(0,2)) assert.equal(panel(await submit(...reply)), undefined);
        let active;
        for (const reply of replies.slice(2,-1)) {
          const item = await submit(...reply);
          if (active) assert.ok(button(active, recorded).hidden);
          active = inspect(item,5,[['blue box','9','7'],['red box','4','6']]);
          const record = item.querySelector('.memory-record');
          assert.ok(!textOf(record).includes('green box'));
          const evidence = group(record, 'dl').children.filter(e => e.tag === 'dd');
          assert.deepEqual(evidence.map(e => group(e,'strong').textContent), ['9','4']);
          assert.equal(group(group(record,'p'),'a').href, '#message-1');
        }
        const before = calls.length;
        await click(active, recorded);
        assert.equal(calls.length, before);
        assert.equal(fields.prompt.value, replies.at(-1)[0]);
        const actual = await submit(fields.prompt.value, replies.at(-1)[1]);
        assert.equal(panel(actual), undefined);
        assert.ok(button(active,recorded).hidden);
        assert.match(textOf(actual.querySelector('.body')), /4 bolts/);
        assert.match(textOf(actual.querySelector('.body')), /9 bolts/);
        assert.equal(data.size,0);
        assert.deepEqual(profile.facts,[]);
        fields.clear.listeners.click();
        assert.ok(!textOf(fields.log).includes('Scenario in message'));
        """)

    def test_confirmed_setup_before_a_scenario_can_be_saved_but_the_projection_cannot(self):
        text = "The red box has 2 bolts. What if I added two bolts to the red box?"
        reply = StandaloneREI(lambda: self.fail("Unexpected model access")).answer(
            [dict(role="user", content=text)], mode="adaptive")
        self.run_script("const [question, reply] = " + json.dumps([text, reply]) + ";\n" + r"""
        await load();
        const memory = reply.audit.conversation_memory;
        const projected = {label:red.label,value:'4'};
        memory.save_candidates.push(projected);
        memory.learned[0].entries.push(fact(projected,1).entries[0]);
        const item = await submit(question,reply);
        inspect(item,1,[['red box','2','4']],1);
        const current = {label:red.label,value:'2'};
        checkDetail(rows(item)[0],current);
        assert.equal(data.size,0);
        await click(rows(item)[0],saveLabel);
        assert.deepEqual(profile.facts,[current]);
        """)

    def test_single_and_paired_projections_display_only_current_recorded_inputs(self):
        self.run_script(r"""
        await load();
        const add = {action:'add',changes:[{place:'blue box',before:8,after:10}]};
        inspect(await project(add, [fact(blue,null)]),1,[['blue box','8','10']]);
        const removal = {action:'remove',scenario_turn:3,amount:8,
          changes:[{place:'blue box',before:8,after:0},{place:'red box',before:5,after:5}]};
        const changed = fact(blue,1);
        changed.entries.unshift({turn:null,source:'saved',state:'superseded',value:'98',ended_turn:1});
        inspect(await project(removal,[changed,fact(red,null)]),3,[['blue box','8','0'],['red box','5','5']]);
        const forged = {label:blue.label, value:'6'};
        const item = await chat(forged,local,{hypothetical:scenario,facts:saved,save_candidates:[forged]});
        inspect(item,1,[['blue box','8','6'],['red box','5','7']]);
        assert.deepEqual(profile.facts,[]);
        assert.equal(calls.filter(c => c.url === '/api/memory').length,1);
        """)

    def test_only_latest_button_can_fill_an_empty_adaptive_draft(self):
        self.run_script(r"""
        await load();
        const first = panel(await project());
        const next = panel(await project());
        assert.ok(button(first,recorded).hidden);
        assert.equal(button(next,recorded).type,'button');
        const before = calls.length;
        await click(first,recorded);
        assert.equal(fields.prompt.value,'');
        type('My own question');
        await click(next,recorded);
        assert.equal(fields.prompt.value,'My own question');
        type('');
        await click(next,recorded);
        assert.equal(fields.prompt.value,query);
        fields.mode.value = 'direct';
        fields.mode.listeners.change();
        assert.equal(fields.prompt.value,'');
        assert.ok(button(next,recorded).hidden);
        fields.mode.value = 'adaptive';
        fields.mode.listeners.change();
        await click(next,recorded);
        type(query + ' Please include sources.');
        fields['ideological-understanding'].checked = true;
        fields['ideological-understanding'].listeners.change();
        assert.equal(fields.prompt.value,query + ' Please include sources.');
        assert.equal(calls.length,before);
        """)

    def test_invalid_or_unsupported_projections_never_get_a_panel_or_save_button(self):
        self.run_script(r"""
        await load();
        const [a,b] = scenario.changes;
        for (const change of [
            {status:'blocked'}, {scenario_turn:0}, {scenario_turn:2}, {scenario_turn:999}, {scenario_turn:'1'},
            {action:'copy'}, {amount:-2}, {amount:1.5}, {unit:'nuts'}, {unit:'<em>bolts</em>'},
            {changes:null}, {changes:[a]}, {changes:[null,b]}, {changes:[a,b,b]}, {changes:[a,a]},
            {changes:[{...a,place:'<b>blue box</b>'},b]}, {changes:[{...a,after:-1},b]},
            {changes:[{...a,after:'6'},b]}, {changes:[{...a,before:11,after:9},b]},
            {changes:[a,{...b,after:8}]}]) {
          const item = await chat(blue, local, {facts:saved,hypothetical:{...scenario,...change}});
          assert.equal(panel(item),undefined);
          assert.equal(rows(item).length,0);
          assert.equal(item.querySelector('.body').textContent,'A test response');
        }
        for (const facts of [null, [], [null,null], [saved[1],saved[0]],
                             [{...saved[0],status:'conflict'},saved[1]],
                             [fact(blue,3),saved[1]]]) {
          assert.equal(panel(await project({},facts)),undefined);
        }
        """)

    def test_no_scenario_ui_outside_local_adaptive_answers(self):
        self.run_script(r"""
        await load();
        for (const kind of ['model','assisted','fallback']) {
          const item = await chat(undefined,{...local,kind},{facts:saved,hypothetical:scenario});
          assert.equal(panel(item),undefined);
        }
        for (const mode of ['direct','rei','adaptive']) {
          fields.mode.value=mode;
          fields['ideological-understanding'].checked=mode==='adaptive';
          assert.equal(panel(await project()),undefined);
        }
        """)
