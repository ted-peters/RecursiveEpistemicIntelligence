"""Exercise both previews with real Independent responses through the page script."""
import json
import shutil
import subprocess
import unittest

from rei0.local_ai import StandaloneREI
from test_memory_goals_ui import BALANCE, GOALS, PAGE, PREVIEW, SETUP


EXAMPLE = "How many minutes are in 3 hours?"
BROWSER = GOALS + r"""
async function openPage(locked=false) {
  // Start with the first HTML option, then let the page apply the server flag.
  document.documentElement = {dataset: locked ? {independentOnly:'true'} : {}};
  document.getElementById('mode').value = 'adaptive';
  vm.runInNewContext(script, {document, fetch, localStorage:storage, crypto, TextEncoder});
  await tick();
}
function choose(mode) {
  fields.mode.value = mode;
  fields.mode.listeners.change();
}
function checkIndependent(locked=true) {
  assert.equal(fields.mode.value,'independent');
  assert.equal(fields.mode.disabled,locked);
  assert.equal(fields['ideological-understanding'].disabled,true);
  assert.equal(fields['ideological-understanding'].checked,false);
  assert.equal(fields.compare.hidden,true);
  assert.equal(fields['model-intro'].hidden,true);
  assert.equal(fields['independent-intro'].hidden,false);
  assert.match(fields['independent-note'].textContent,/Language model access is off/);
}
function checkReply(item, result) {
  const header = item.querySelector('.role');
  assert.equal(header.querySelector('.source').dataset.kind,'local');
  assert.equal(header.querySelector('.usage').textContent,'0 model calls · 0 reported tokens');
  assert.equal(header.querySelector('.independent-status').textContent,'Independent · ' + result);
  assert.equal(calls.at(-1).body.mode,'independent');
  assert.equal(calls.at(-1).body.ideological_understanding,false);
  checkIndependent();
}
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class IndependentUITests(unittest.TestCase):
    def run_script(self, case, *messages, start_adaptive=False):
        engine = StandaloneREI(lambda: self.fail("Unexpected model request"))
        history, transcript = [], []
        for message in messages:
            mode = "adaptive" if start_adaptive and not history else "independent"
            history.append(dict(role="user", content=message))
            reply = engine.answer(history, mode=mode)
            history.append(dict(role="assistant", content=reply["answer"]))
            transcript.append([message, reply])
        script = (BROWSER + "const replies = " + json.dumps(transcript) + ";\n(async () => {\n" +
                  case + "\n})().catch(e => {console.error(e);process.exitCode=1;});")
        proc = subprocess.run(["node", "-e", script], input=PAGE.read_text(encoding="utf-8"),
                              text=True, capture_output=True, timeout=15)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_locked_preview_stays_independent_after_success_unsupported_help_and_clear(self):
        page = PAGE.read_text(encoding="utf-8")
        self.assertIn('<html lang="en">', page)
        self.assertIn(EXAMPLE, page)
        self.assertIn('<option value="independent">Independent (no language model)</option>', page)
        self.assertRegex(page, r'<select id="mode"[^>]*>\s*<option value="adaptive">')
        self.run_script(r"""
        await openPage(true);
        checkIndependent();
        assert.equal(fields['model-memory'].hidden,true);
        assert.match(fields['independent-note'].textContent,/entire preview/);
        fields.mode.value = 'direct';
        fields['ideological-understanding'].checked = true;
        checkReply(await submit(...replies[0]),'Answered');
        checkReply(await submit(...replies[1]),'Unsupported request');
        checkReply(await submit(...replies[2]),'Answered');
        checkReply(await submit(...replies[3]),'Answered');
        fields.clear.listeners.click();
        choose('rei');
        checkIndependent();
        checkReply(await submit(...replies[0]),'Answered');
        assert.deepEqual(calls.at(-1).body.history,[]);
        """, EXAMPLE, "Write a tale about a cat.", "/origin minutes", "/help")

    def test_enter_from_adaptive_use_planning_controls_and_clear_before_return(self):
        self.run_script(r"""
        await openPage();
        assert.equal(fields.mode.value,'adaptive');
        assert.equal(fields['independent-intro'].hidden,true);
        const initial = await submit(...replies[0]);
        assert.equal(calls.at(-1).body.mode,'adaptive');
        assert.equal(initial.querySelector('.role').querySelector('.independent-status'),undefined);
        fields['ideological-understanding'].checked = true;
        choose('independent');
        checkIndependent(false);
        const request = await submit(...replies[1]);
        checkReply(request,'Needs input');
        assert.equal(calls.at(-1).body.history.length,2);
        assert.match(fields['independent-note'].textContent,/Clear conversation/);
        await click(choices(request),'red box');
        await click(choices(request),'blue box');
        assert.equal(fields.prompt.value,replies[2][0]);
        choose('adaptive');
        checkIndependent();
        checkReply(await submit(...replies[2]),'Answered');
        const goalReply = await submit(...replies[3]);
        checkReply(goalReply,'Answered');
        await draft(plan(goalReply),preview,replies[4][0]);
        assert.ok(panel(await submit(...replies[4])));
        type('A private draft');
        fields.clear.listeners.click();
        assert.equal(fields.prompt.value,'');
        assert.equal(fields.mode.disabled,false);
        choose('direct');
        assert.equal(fields['ideological-understanding'].disabled,false);
        assert.equal(fields.compare.hidden,false);
        assert.equal(fields['model-intro'].hidden,false);
        await chat();
        assert.equal(calls.at(-1).body.mode,'direct');
        assert.deepEqual(calls.at(-1).body.history,[]);
        """, SETUP + " The green box has 5 bolts.", "How many bolts are in both boxes?",
                        "red box and blue box", BALANCE, PREVIEW, start_adaptive=True)

    def test_saved_facts_require_explicit_save_and_respect_pause(self):
        self.run_script(r"""
        await openPage(true);
        const item = await submit(...replies[0]);
        assert.equal(data.size,0);
        assert.equal(calls.at(-1).headers[keyHeader],undefined);
        await click(rows(item)[0],saveLabel);
        assert.equal(profile.facts.length,1);
        fields.clear.listeners.click();
        await submit(...replies[0]);
        assert.equal(calls.at(-1).headers[keyHeader],fixtureKey);
        fields['use-saved'].checked = false;
        fields['use-saved'].listeners.change();
        await submit(...replies[0]);
        assert.equal(calls.at(-1).headers[keyHeader],undefined);
        """, SETUP)

    def test_independent_limit_matches_long_adaptive_chats(self):
        self.run_script(r"""
        await openPage();
        choose('independent');
        for (let n = 0; n < 24; ++n) await submit(...replies[0]);
        assert.equal(calls.at(-1).body.history.length,46);
        const before = calls.length;
        await chat();
        assert.equal(calls.length,before);
        assert.match(fields['chat-limit'].textContent,/limit of 24/);
        fields.clear.listeners.click();
        assert.match(fields['chat-limit'].textContent,/0 of 24/);
        """, EXAMPLE)

    def test_unverified_replies_are_excluded_and_failures_do_not_unlock(self):
        self.run_script(r"""
        await openPage();
        choose('independent');
        for (const change of [
          r=>delete r.audit, r=>r.model='configured', r=>r.audit.mode='adaptive',
          r=>delete r.audit.independent, r=>r.audit.independent.model_access='enabled',
          r=>r.audit.independent.status='unsupported', r=>r.audit.execution_mode='rei',
          r=>r.audit.model_calls=1, r=>r.audit.model_reported_tokens=1,
          r=>r.audit.provenance.kind='model', r=>r.audit.provenance.failed_attempts=1
        ]) {
          answer = JSON.parse(JSON.stringify(replies[0][1]));
          change(answer);
          fields.prompt.value = replies[0][0];
          fields.form.listeners.submit({preventDefault() {}});
          assert.equal(fields.mode.disabled,true);
          await tick();
          const item = fields.log.children.at(-1);
          assert.match(item.querySelector('.body').textContent,/could not verify/);
          assert.equal(item.querySelector('.role').querySelector('.usage'),undefined);
          assert.equal(item.querySelector('.origin-record'),undefined);
          checkIndependent();
        }
        checkReply(await submit(...replies[0]),'Answered');
        assert.deepEqual(calls.at(-1).body.history,[]);
        """, EXAMPLE)
