"""Exercise Independent experiment drafts and results in the real page script."""
import json
import shutil
import unittest

from rei0 import language
from rei0.local_ai import StandaloneREI
import test_language_ui as teaching


TALLY = teaching.TALLY[:2]
PRACTICE = "/practice tally {a} and {b}"
EXPERIMENT = r"""
const entry = () => fields['experiment-entry'];
const controls = item => item.querySelector('.experiment-actions');
const record = item => item.querySelector('.experiment-record');
const run = 'Run experiment', test = 'Test this wording', again = 'Try fresh examples';
function noExperiment(item) {
  assert.equal(record(item), undefined);
  assert.equal(controls(item), undefined);
}
function verifyCases(item, report) {
  checkReply(item, 'Answered');
  const group = record(item);
  assert.equal(group.role, 'group');
  assert.ok(group.ariaLabel.includes(report.phrase));
  assert.ok(textOf(group).includes('Round ' + report.round));
  assert.match(textOf(group), /Made-up examples/);
  const cases = group.children.filter(node => node.tag === 'details');
  assert.ok(cases.length);
  assert.equal(cases.length, report.total);
  for (const [i, row] of cases.entries()) {
    const c = report.checks[i];
    const [summary, values] = row.children;
    assert.equal(summary.tag, 'summary');
    assert.equal(textOf(summary), (c.passed ? 'Passed' : 'Failed') + ' · ' + c.title);
    assert.equal(row.open, c === report.checks.find(check => !check.passed));
    assert.equal(values.tag, 'dl');
    const fields = ['Facts', c.facts.join('\n') || 'None supplied', 'Prompt', c.prompt];
    if (c.interpretation !== c.observed) {
      fields.push('Expected reading', c.interpretation || 'No match', 'REI read', c.observed || 'No match');
    }
    assert.deepEqual(values.children.map(textOf), [...fields, 'Expected', c.expected, 'REI answered', c.actual]);
    if (c.control) {
      assert.equal(row.children[2].textContent, 'Standard wording · ' + (c.control.passed ? 'Passed' : 'Failed'));
      assert.deepEqual(row.children[3].children.map(textOf),
                       ['Prompt', c.control.prompt, 'REI answered', c.control.actual]);
    }
  }
  assert.equal(item.querySelector('.save-option'), undefined);
  assert.equal(item.querySelector('.generation-actions'), undefined);
}
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class ExperimentUITests(unittest.TestCase):
    def run_ui(self, case, *messages):
        teaching.LanguageUITests.run_script(self, EXPERIMENT + case, *messages)

    def test_entry_only_fills_empty_independent_drafts_and_pending_rules_get_no_controls(self):
        self.run_ui(r"""
        await openPage();
        assert.ok(entry().hidden);
        await click(entry(), run);
        assert.equal(fields.prompt.value || '', '');
        choose('independent');
        assert.equal(entry().hidden, false);
        assert.equal(button(entry(), run).type, 'button');
        assert.match(textOf(entry()), /Ask REI/);
        type('Private draft');
        assert.ok(button(entry(), run).disabled);
        await click(entry(), run);
        assert.equal(fields.prompt.value, 'Private draft');
        type('');
        await click(entry(), run);
        assert.equal(fields.prompt.value, '/practice');
        assert.deepEqual(calls.map(c => c.url), ['/api/memory']);
        const empty = await submit(fields.prompt.value, replies[0][1]);
        checkReply(empty, 'Needs input');
        noExperiment(empty);
        noExperiment(await submit(...replies[1]));
        const pending = await submit(...replies[2]);
        checkReply(pending, 'Needs input');
        noExperiment(pending);
        assert.equal(fields.prompt.value, '');
        checkNoStorage();
        """, "/practice", TALLY[0], "/practice tally")

    def test_confirmed_pattern_tests_the_full_phrase_and_retries_with_new_inputs(self):
        self.run_ui(r"""
        await fresh();
        noExperiment(await submit(...replies[0]));
        const lesson = controls(await submit(...replies[1]));
        const before = calls.length;
        await click(lesson, test);
        assert.equal(fields.prompt.value, replies[2][0]);
        assert.equal(calls.length, before);
        assert.match(textOf(lesson), /Ask REI/);
        const result = await submit(fields.prompt.value, replies[2][1]);
        const report = replies[2][1].audit.experiment;
        verifyCases(result, report);
        assert.ok(lesson.hidden);
        await click(lesson, test);
        assert.equal(fields.prompt.value, '');
        const more = controls(result);
        await click(more, again);
        assert.equal(fields.prompt.value, replies[3][0]);
        assert.equal(calls.length, before + 1);
        const second = await submit(fields.prompt.value, replies[3][1]);
        const repeat = replies[3][1].audit.experiment;
        verifyCases(second, repeat);
        assert.equal(repeat.round, 2);
        assert.notEqual(report.checks[0].prompt, repeat.checks[0].prompt);
        assert.ok(more.hidden);
        assert.ok(record(result));
        assert.deepEqual(calls.at(-1).body.history.map(m => m.content),
                         replies.slice(0, 3).flatMap(([q, r]) => [q, r.answer]));
        assert.ok(calls.slice(1).every(call => call.url === '/api/chat'));
        checkNoStorage();
        """, *TALLY, PRACTICE, PRACTICE)

    def test_lookup_facts_are_text_and_first_failure_opens(self):
        self.run_ui(r"""
        await fresh();
        await submit(...replies[0]);
        const good = await submit(...replies[1]);
        const report = replies[1][1].audit.experiment;
        assert.ok(report.checks.some(c => c.facts.length));
        verifyCases(good, report);
        await submit(...replies[2]);
        const [prompt, reply] = replies[3];
        const failed = reply.audit.experiment;
        assert.equal(failed.status, 'failed');
        assert.equal(failed.checks[0].reason, 'reading');
        assert.ok(failed.checks[0].control.passed);
        failed.checks[1].actual = '<b>Unexpected response</b>';
        const item = await submit(prompt, reply);
        verifyCases(item, failed);
        assert.ok(textOf(record(item)).includes(failed.checks[1].actual));
        failed.checks[0].control.prompt = 'different question';
        noExperiment(await submit(prompt, reply));
        checkNoStorage();
        """, teaching.HUDDLE, "Run an experiment.", "/teach " + "a" * 91 + " = meeting", "/practice")

    def test_saved_results_follow_the_profile_pause_and_never_change_memory(self):
        rule = language.compile_rule([dict(phrase="huddle", meaning="meeting")])
        engine = StandaloneREI(lambda: self.fail("Unexpected model access"))
        reply = engine.answer([dict(role="user", content="/practice huddle")],
                              mode="independent", language_rules=(rule,))
        self.run_ui("const savedReply = " + json.dumps(reply) + ";\n" + r"""
        await fresh();
        const command = '/practice huddle';
        noExperiment(await submit(command, savedReply));
        fields.clear.listeners.click();
        await click(wording(await submit(...replies[0])), saveWording);
        fields.clear.listeners.click();
        const before = JSON.stringify(vocabulary);
        const count = calls.length;
        const result = await submit(command, savedReply);
        verifyCases(result, savedReply.audit.experiment);
        assert.match(textOf(record(result)), /Saved wording/);
        const more = controls(result);
        fields['use-saved'].checked = false;
        fields['use-saved'].listeners.change();
        assert.ok(more.hidden);
        await click(more, again);
        assert.equal(fields.prompt.value, '');
        fields['use-saved'].checked = true;
        fields['use-saved'].listeners.change();
        assert.equal(more.hidden, false);
        await click(more, again);
        assert.equal(fields.prompt.value, command);
        fields.clear.listeners.click();
        fields['use-saved'].checked = false;
        fields['use-saved'].listeners.change();
        noExperiment(await submit(command, savedReply));
        assert.equal(calls.at(-1).headers[key], undefined);
        assert.equal(JSON.stringify(vocabulary), before);
        assert.deepEqual(calls.slice(count).map(c => c.url), ['/api/chat', '/api/chat']);
        """, teaching.HUDDLE)

    def test_malformed_unrelated_and_forgotten_reports_have_no_actions(self):
        self.run_ui(r"""
        await fresh();
        await submit(...replies[0]);
        await submit(...replies[1]);
        const [prompt, reply] = replies[2];
        const original = reply.audit.experiment;
        noExperiment(await submit('/practice other', reply));
        noExperiment(await submit('Something unrelated', reply));
        for (const bad of [
          {round: 0}, {round: 99}, {total: 0}, {passed: -1}, {status: 'failed'}, {status: 'choose'},
          {source: 'model'}, {example_turns: [1, 2]}, {example_turns: [1, 5]}, {phrase: 'tally'},
          {recommendation: null}, {checks: []}, {checks: 'yes'},
          ...[null, {title: ''}, {facts: [{}]}, {passed: 'true'}, {actual: null}].map(patch => ({
            checks: [patch && {...original.checks[0], ...patch}, ...original.checks.slice(1)]
          }))
        ]) {
          reply.audit.experiment = {...original, ...bad};
          noExperiment(await submit(prompt, reply));
        }
        reply.audit.experiment = original;
        await submit(...replies[3]);
        noExperiment(await submit(prompt, reply));
        checkNoStorage();
        """, *TALLY, "/practice tally", "/forget tally")

    def test_drafts_while_waiting_and_chat_limits(self):
        self.run_ui(r"""
        await fresh();
        const lesson = controls(await submit(...replies[0]));
        type(replies[1][0]);
        answer = replies[1][1];
        fields.form.listeners.submit({preventDefault() {}});
        assert.ok(button(lesson, test).disabled);
        assert.ok(button(entry(), run).disabled);
        type('My question for later');
        await tick();
        const more = controls(fields.log.children.at(-1));
        assert.ok(button(more, again).disabled);
        await click(more, again);
        assert.equal(fields.prompt.value, 'My question for later');
        fields.clear.listeners.click();
        await click(more, again);
        assert.equal(fields.prompt.value, '');
        assert.ok(more.hidden);
        for (let i = 0; i < 23; i++) await submit(...replies[2]);
        replies[3][1].audit.language.example_turns = [47];
        const last = controls(await submit(...replies[3]));
        assert.ok(last.hidden);
        assert.ok(button(entry(), run).disabled);
        await click(entry(), run);
        assert.equal(fields.prompt.value, '');
        assert.match(fields['chat-limit'].textContent, /limit of 24/);
        checkNoStorage();
        """, teaching.HUDDLE, "/practice", "1 + 2", teaching.QUESTION)


if __name__ == "__main__":
    unittest.main()
