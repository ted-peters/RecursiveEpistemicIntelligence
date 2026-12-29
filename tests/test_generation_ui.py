"""Exercise sentence drafts and evidence links in the actual browser script."""
import shutil
import unittest

import test_independent_ui as independent


MATH = "What is 17 + 28?"
SENTENCE = "Put that in a sentence."
EXPLAIN = "Explain that."
MEETING = ("The meeting is Monday at noon.", "The meeting is in Cedar.", "Summarize the meeting.")
TALLY = ('When I say "tally 8 and 5", I mean "8 + 5".',
         'When I say "tally 3 and 7", I mean "3 + 7".', "tally 14 and 9")

CONTROLS = r"""
const actions = item => item.querySelector('.generation-actions');
const trail = item => item.querySelector('.generation-links');
const links = item => trail(item).children.filter(c => c.tag==='a');
const explain = 'Explain answer', sentence = 'Put in a sentence';
function linked(item, expected) {
  assert.equal(trail(item).role,'group');
  assert.match(trail(item).ariaLabel,/Sources/);
  const targets = links(item).map(a => a.href).sort();
  assert.deepEqual(targets, expected.map(turn => '#message-' + turn).sort());
  for (const a of links(item)) {
    const question = fields.log.children.find(q=>'#'+q.id===a.href);
    assert.ok(question);
    assert.match(question.className,/user/);
    assert.equal(question.tabIndex,-1);
  }
}
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class GenerationUITests(unittest.TestCase):
    def run_ui(self, case, *prompts):
        independent.IndependentUITests.run_script(self, CONTROLS + case, *prompts)

    def test_button_fills_editable_draft_and_only_ask_submits(self):
        self.run_ui(r"""
        await openPage(true);
        const result = await submit(...replies[0]);
        const group = actions(result);
        assert.equal(group.role,'group');
        assert.equal(group.hidden,false);
        assert.equal(button(group,sentence).type,'button');
        assert.equal(button(group,explain).type,'button');
        const before = calls.length;
        await click(group,sentence);
        assert.equal(fields.prompt.value,replies[1][0]);
        assert.match(textOf(group), /Ask REI/);
        await click(group,explain);
        assert.equal(fields.prompt.value,'Explain that.');
        type('My own private draft');
        assert.ok(button(group,explain).disabled);
        await click(group,sentence);
        assert.equal(fields.prompt.value,'My own private draft');
        type('');
        await click(group,sentence);
        assert.equal(calls.length,before);
        const composed = await submit(fields.prompt.value,replies[1][1]);
        assert.equal(calls.at(-1).body.message,'Put that in a sentence.');
        assert.equal(calls.length,before+1);
        assert.equal(group.hidden,true);
        linked(composed,[1]);
        checkReply(composed,'Answered');
        await click(group,explain);
        assert.equal(fields.prompt.value,'');
        assert.equal(data.size,0);
        """, MATH, SENTENCE)

    def test_arithmetic_from_a_learned_pattern_links_the_original_examples(self):
        self.run_ui(r"""
        await openPage();
        choose('independent');
        await submit(...replies[0]);
        await submit(...replies[1]);
        const result = await submit(...replies[2]);
        await click(actions(result),explain);
        assert.equal(fields.prompt.value,replies[3][0]);
        const answer = await submit(fields.prompt.value,replies[3][1]);
        checkReply(answer,'Answered');
        linked(answer,[1,3,5]);
        assert.match(textOf(trail(answer)),/Lesson in message 1/);
        assert.match(textOf(trail(answer)),/Lesson in message 3/);
        assert.equal(answer.querySelector('.wording-option'),undefined);
        assert.equal(answer.querySelector('.save-option'),undefined);
        assert.equal(data.size,0);
        """, *TALLY, EXPLAIN)

    def test_summary_links_its_current_request_and_two_fact_messages(self):
        self.run_ui(r"""
        await openPage(true);
        await submit(...replies[0]);
        await submit(...replies[1]);
        const answer = await submit(...replies[2]);
        checkReply(answer,'Answered');
        linked(answer,[1,3,5]);
        assert.match(textOf(trail(answer)),/Question in message 5/);
        assert.match(textOf(trail(answer)),/Source in message 1/);
        assert.match(textOf(trail(answer)),/Source in message 3/);
        assert.ok(answer.querySelector('.body').textContent.includes('Cedar'));
        assert.equal(data.size,0);
        """, *MEETING)

    def test_saved_sources_are_indicated_without_repeating_a_label_or_value(self):
        self.run_ui(r"""
        await openPage(true);
        const [message, reply] = replies[0];
        Object.assign(reply.audit, {execution_mode:'local_generation', generation_options:['explain'],
          generation:{style:'sentence', kind:'schedule', request_turn:1, source_turns:[], example_turns:[],
                      saved_sources:['PRIVATE LABEL'], saved_wording:true}});
        const generated = await submit(message,reply);
        linked(generated,[1]);
        assert.match(textOf(trail(generated)),/Saved facts/);
        assert.match(textOf(trail(generated)),/Saved wording/);
        assert.ok(!textOf(trail(generated)).includes('PRIVATE LABEL'));
        assert.equal(button(actions(generated),sentence),undefined);
        assert.ok(button(actions(generated),explain));
        """, MATH)

    def test_private_draft_during_processing_is_preserved_and_clear_retires_controls(self):
        self.run_ui(r"""
        await openPage(true);
        const [question, reply] = replies[0];
        reply.audit.generation_options=['sentence','explain'];
        const first = actions(await submit(question,reply));
        type('Next question');
        answer=reply;
        fields.form.listeners.submit({preventDefault() {}});
        assert.ok(button(first,explain).disabled);
        type('A draft started while waiting');
        await tick();
        const second = actions(fields.log.children.at(-1));
        assert.ok(first.hidden);
        assert.ok(button(second,sentence).disabled);
        await click(second,sentence);
        assert.equal(fields.prompt.value,'A draft started while waiting');
        type('');
        await click(second,sentence);
        fields.clear.listeners.click();
        assert.equal(fields.prompt.value,'');
        assert.ok(second.hidden);
        await click(second,explain);
        assert.equal(fields.prompt.value,'');
        assert.ok(!textOf(fields.log).includes('Explain answer'));
        """, MATH)

    def test_invalid_trail_and_unsupported_options_are_ignored(self):
        self.run_ui(r"""
        await openPage(true);
        const [question, reply] = replies[0];
        for (const invalid of [true,'explain',[],['sentence','sentence'],['explain','/forget huddle']]) {
          reply.audit.generation_options=invalid;
          assert.equal(actions(await submit(question,reply)),undefined);
        }
        Object.assign(reply.audit, {execution_mode:'local_generation', generation_options:['explain']});
        const valid = {style:'sentence',kind:'arithmetic',request_turn:3,
                       source_turns:[1],example_turns:[],saved_sources:[]};
        for (const bad of [{request_turn:2}, {request_turn:9999}, {source_turns:[0]}, {source_turns:[2]},
                           {source_turns:[5]}, {example_turns:['1']}, {example_turns:[1,1]},
                           {example_turns:[3,1]}, {saved_sources:[{}]}, {saved_wording:'yes'},
                           {style:'unsupported'}, {kind:null}]) {
          reply.audit.generation={...valid,...bad};
          const response = await submit(question,reply);
          assert.equal(trail(response),undefined);
          assert.equal(actions(response),undefined);
        }
        """, MATH)

    def test_only_independent_mode_uses_shortcuts_and_respects_chat_limits(self):
        self.run_ui(r"""
        await openPage();
        const [question, reply] = replies[0];
        reply.audit.generation_options=['sentence','explain'];
        const ordinary = await submit(question,reply);
        assert.equal(actions(ordinary),undefined);
        assert.equal(trail(ordinary),undefined);
        choose('independent');
        for (let n=1;n<23;n++) await submit(question,reply);
        const last = await submit(question,reply);
        assert.ok(actions(last).hidden);
        await click(actions(last),explain);
        assert.equal(fields.prompt.value,'');
        assert.match(fields['chat-limit'].textContent,/limit of 24/);
        """, MATH)

    def test_unsupported_and_model_replies_never_get_shortcuts(self):
        self.run_ui(r"""
        await openPage(true);
        const [question,reply] = replies[0];
        reply.audit.generation_options=['sentence'];
        const unsupported = await submit(question,reply);
        assert.equal(actions(unsupported),undefined);
        answer=reply;
        answer.audit.model_calls=1;
        type(question);
        fields.form.listeners.submit({preventDefault() {}});
        await tick();
        const denied=fields.log.children.at(-1);
        assert.equal(actions(denied),undefined);
        assert.equal(trail(denied),undefined);
        assert.match(textOf(denied),/could not verify/);
        """, "Translate this sentence into French.")


if __name__ == "__main__":
    unittest.main()
