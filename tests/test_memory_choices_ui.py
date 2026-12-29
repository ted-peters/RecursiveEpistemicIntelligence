"""Selections fill a reviewable chat draft. Only Ask REI sends it."""
import json
import shutil
import subprocess
import unittest

from rei0.local_ai import StandaloneREI
from test_memory_clarification_ui import FOLLOWUP, PAGE


CHOICES = FOLLOWUP + r"""
const pair = {kind:'pair', options:['red box', 'blue box', 'green box'], required:2};
const itemChoice = {kind:'item', options:['bolts', 'nuts'], required:1};
const meeting = {kind:'meeting', options:['the meeting', 'our meeting'], required:1};
const makeMemory = (choice, state=waiting) => ({clarification:{...state, choice}});
const choices = item => item.querySelector('.memory-choices');
const selection = item => item.querySelector('.memory-record').querySelector('.memory-selection');
const present = async choice => choices(await chat(undefined, local, makeMemory(choice)));
function type(value) {
  fields.prompt.value = value;
  fields.prompt.listeners.input();
}
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class MemoryChoiceUITests(unittest.TestCase):
    def run_script(self, case):
        program = CHOICES + "\n(async () => {\n" + case + "\n})().catch(e => {console.error(e);process.exitCode=1;});"
        proc = subprocess.run(["node", "-e", program], input=PAGE.read_text(encoding="utf-8"),
                              text=True, capture_output=True, timeout=15)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_welcome_example_selects_and_answers_with_the_real_runtime(self):
        prompt = ("The red box has 4 bolts. The blue box has 9 bolts. The green box has 5 bolts. "
                  "How many bolts are in both boxes?")
        page = PAGE.read_text(encoding="utf-8")
        self.assertIn(prompt, page)
        self.assertIn("“Red and blue.”", page)
        engine = StandaloneREI(lambda: self.fail("Unexpected model access"))
        history = [dict(role="user", content=prompt)]
        question = engine.answer(history, mode="adaptive")
        history.append(dict(role="assistant", content=question["answer"]))
        for reply in ("Red and blue.", "red box and blue box"):
            result = engine.answer([*history, dict(role="user", content=reply)], mode="adaptive")
            self.assertIn("13 bolts", result["answer"])
        self.run_script("const [prompt, question, result] = " + json.dumps([prompt, question, result]) + ";\n" + r"""
        await load();
        const firstReply = await submit(prompt, question);
        const panel = choices(firstReply);
        assert.equal(panel.tag, 'fieldset');
        assert.match(group(panel, 'legend').textContent, /Select two/);
        const before = calls.length;
        for (const label of pair.options) {
          assert.equal(button(panel, label).type, 'button');
          assert.equal(button(panel, label).ariaPressed, 'false');
        }
        await click(panel, 'red box');
        assert.equal(fields.prompt.value, '');
        assert.equal(button(panel, 'red box').ariaPressed, 'true');
        assert.match(textOf(panel), /one more/);
        await click(panel, 'blue box');
        assert.equal(button(panel, 'green box').disabled, true);
        assert.equal(fields.prompt.value, 'red box and blue box');
        assert.equal(calls.length, before);
        assert.match(textOf(panel), /Ask REI/);
        const finalReply = await submit(fields.prompt.value, result);
        assert.equal(calls.at(-1).body.message, 'red box and blue box');
        assert.equal(panel.hidden, true);
        assert.equal(choices(finalReply), undefined);
        assert.equal(followup(finalReply).dataset.state, 'resolved');
        assert.equal(group(followup(finalReply), 'a').href, '#message-1');
        const record = finalReply.querySelector('.memory-record');
        assert.equal(record.querySelector('.calculation').textContent, '4 + 9 = 13');
        assert.equal(textOf(selection(finalReply)), 'You chose red box and blue box in message 3');
        assert.equal(group(selection(finalReply), 'a').href, '#message-3');
        const sources = record.children.find(n => n.textContent.startsWith('From your chat'));
        assert.equal(group(sources, 'a').href, '#message-1');
        assert.equal(rows(finalReply).length, 0);
        assert.equal(data.size, 0);
        """)

    def test_real_selection_links_survive_a_second_request_for_information(self):
        def replies(*messages):
            engine = StandaloneREI(lambda: self.fail("Unexpected model access"))
            history, transcript = [], []
            for message in messages:
                history.append(dict(role="user", content=message))
                response = engine.answer(history, mode="adaptive")
                history.append(dict(role="assistant", content=response["answer"]))
                transcript.append([message, response])
            return transcript

        meetings = replies("The meeting is Monday in Room Elm. Our meeting is Tuesday.",
                           "When and where are we meeting?", "our meeting", "Room Birch.")
        counts = replies("The red box has 4 bolts. The red box has 2 nuts. What's the total?", "nuts")
        self.run_script("const [meetings, counts] = " + json.dumps([meetings, counts]) + ";\n" + r"""
        await load();
        await submit(...meetings[0]);
        const panel = choices(await submit(...meetings[1]));
        await click(panel, 'our meeting');
        assert.equal(fields.prompt.value, meetings[2][0]);
        for (const i of [2, 3]) {
          const reply = await submit(...meetings[i]);
          assert.equal(panel.hidden, true);
          assert.equal(choices(reply), undefined);
          assert.equal(followup(reply).dataset.state, i === 2 ? 'waiting' : 'resolved');
          assert.equal(textOf(selection(reply)), 'You chose our meeting in message 5');
          assert.equal(group(selection(reply), 'a').href, '#message-5');
        }
        fields.clear.listeners.click();
        const other = choices(await submit(...counts[0]));
        await click(other, 'nuts');
        assert.equal(fields.prompt.value, counts[1][0]);
        const result = await submit(...counts[1]);
        assert.match(result.querySelector('.body').textContent, /2 nuts/);
        assert.equal(group(selection(result), 'a').href, '#message-3');
        """)

    def test_choosing_revising_and_clearing_do_not_send_messages(self):
        self.run_script(r"""
        await load();
        const panel = await present(pair);
        const before = calls.length;
        const limit = fields['chat-limit'].textContent;
        await click(panel, 'blue box');
        await click(panel, 'red box');
        assert.equal(fields.prompt.value, 'blue box and red box');
        assert.notEqual(fields['chat-limit'].textContent, limit);
        await click(panel, 'blue box');
        assert.equal(fields.prompt.value, '');
        assert.equal(fields['chat-limit'].textContent, limit);
        assert.equal(button(panel, 'green box').disabled, false);
        await click(panel, 'green box');
        assert.equal(fields.prompt.value, 'red box and green box');
        fields.clear.listeners.click();
        assert.equal(fields.prompt.value, '');
        assert.ok(!textOf(fields.log).includes('green box'));
        await click(panel, 'red box');
        await click(panel, 'blue box');
        assert.equal(fields.prompt.value, '');
        assert.equal(calls.length, before);
        """)

    def test_single_choices_and_handwritten_drafts(self):
        self.run_script(r"""
        profile.enabled = false;
        await load();
        for (const choice of [itemChoice, meeting]) {
          const panel = await present(choice);
          const before = calls.length;
          const [a,b] = choice.options;
          await click(panel, a);
          assert.equal(fields.prompt.value, a);
          await click(panel, b);
          assert.equal(fields.prompt.value, b);
          assert.equal(button(panel, a).ariaPressed, 'false');
          assert.equal(button(panel, b).ariaPressed, 'true');
          type('My own reply');
          assert.equal(button(panel, a).disabled, true);
          await click(panel, a);
          assert.equal(fields.prompt.value, 'My own reply');
          type('');
          await click(panel, a);
          assert.equal(fields.prompt.value, a);
          type('New draft');
          fields.clear.listeners.click();
          assert.equal(fields.prompt.value, 'New draft');
          assert.equal(calls.length, before);
        }
        """)

    def test_stale_failed_and_non_adaptive_interactions(self):
        self.run_script(r"""
        await load();
        const old = await present(pair);
        // Simulate a broken response. A failed request must leave the active choices usable.
        answer = null;
        type('red and green');
        fields.form.listeners.submit({preventDefault() {}});
        await tick();
        assert.match(textOf(fields.log.children.at(-1)), /Local generation error/);
        await click(old, 'red box');
        await click(old, 'blue box');
        assert.equal(fields.prompt.value, 'red box and blue box');
        const active = await present(meeting);
        assert.equal(old.hidden, true);
        await click(old, 'green box');
        await click(old, 'blue box');
        assert.equal(fields.prompt.value, '');
        await click(active, 'our meeting');
        fields.mode.value = 'direct';
        fields.mode.listeners.change();
        assert.equal(active.hidden, true);
        assert.equal(fields.prompt.value, '');
        fields.mode.value = 'adaptive';
        fields.mode.listeners.change();
        assert.ok(!active.hidden);
        fields['ideological-understanding'].checked = true;
        fields['ideological-understanding'].listeners.change();
        assert.equal(active.hidden, true);
        await click(active, 'the meeting');
        assert.equal(fields.prompt.value, '');
        """)

    def test_malformed_or_forged_choices_leave_plain_chat_available(self):
        self.run_script(r"""
        await load();
        for (const bad of [null, {}, {...pair, required:1}, {...itemChoice, required:'1'},
                {...pair, kind:'other'}, {...pair, options:['red box','green box']},
                {...pair, options:['red box','red box','blue box']},
                {...pair, options:Array.from({length:9}, (_,i) => 'bin ' + i)},
                {...pair, options:[1, null, {}]}, {...meeting, options:['the meeting', 'delete']},
                {...itemChoice, options:['bolts','<b>nuts</b>']}, {...itemChoice, options:['bolts','/origin test']}]) {
          const item = await chat(undefined, local, makeMemory(bad));
          assert.equal(choices(item), undefined);
          assert.match(textOf(followup(item)), /Reply with the missing detail/);
          assert.equal(fields.prompt.value, '');
        }
        for (const state of [resolved, {...waiting,question_turn:2}]) {
          assert.equal(choices(await chat(undefined, local, makeMemory(pair,state))), undefined);
        }
        for (const kind of ['model','assisted','fallback']) {
          assert.equal(choices(await chat(undefined, {...local,kind}, makeMemory(pair))), undefined);
        }
        fields.clear.listeners.click();
        await chat();
        const selected = {...resolved, selected:['nuts'], selection_turn:3};
        for (const changes of [{selection_turn:1}, {selection_turn:2}, {selection_turn:999},
                               {selected:['<b>nuts</b>']}, {selected:['nuts','nuts']}, {choice:itemChoice}]) {
          const reply = await chat(undefined, local, {clarification:{...selected,...changes}});
          assert.equal(selection(reply), undefined);
        }
        """)
