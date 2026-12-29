"""Exercise the actual browser chat script against an offline, minimal DOM."""
from pathlib import Path
import shutil
import subprocess
import unittest


PAGE = Path(__file__).resolve().parents[1] / "rei0" / "local_ai_ui.html"
HARNESS = r"""
const assert = require('node:assert/strict');
const script = require('node:fs').readFileSync(0, 'utf8').split('<script>')[1].split('</script>')[0];
class Element {
  constructor(tag) {
    this.tag = tag;
    this.children = [];
    this.dataset = {};
    this.textContent = '';
    this.listeners = {};
  }
  set innerHTML(value) { throw Error('Chat content must be rendered as text'); }
  append(...nodes) { this.children.push(...nodes); }
  appendChild(node) { this.append(node); return node; }
  replaceChildren(...nodes) { this.textContent = ''; this.children = nodes; }
  querySelector(selector) {
    return this.children.find(e => (e.className || '').split(' ').includes(selector.slice(1)));
  }
  addEventListener(event, callback) { this.listeners[event] = callback; }
  scrollIntoView() {}
  focus() {}
}
const fields = {};
const document = {
  getElementById: id => fields[id] ||= new Element(id),
  createElement: tag => new Element(tag),
};
let incoming;
const fetch = async () => ({ok: true, json: async () => incoming});
require('node:vm').runInNewContext(script, {document, fetch, localStorage: {length: 0}});

async function render(audit) {
  fields.clear.listeners.click();
  fields.prompt.value = 'Test question';
  incoming = {audit, model: 'configured-only', answer: 'YES', verification_notice: 'Check the sources.'};
  fields.form.listeners.submit({preventDefault() {}});
  await new Promise(resolve => setImmediate(resolve));
  const item = fields.log.children.at(-1);
  assert.equal(item.querySelector('.body').textContent, 'YES');
  assert.equal(item.querySelector('.verification-notice').textContent, 'Check the sources.');
  const header = item.querySelector('.role');
  const record = item.querySelector('.origin-record');
  assert.equal(record.tag, 'details');
  assert.equal(record.children[0].textContent, 'Where did this answer come from?');
  const text = record.children.map(node => node.textContent).join('\n');
  assert.ok(!text.includes('configured-only'));
  if (audit) {
    const raw = item.children.at(-1);
    assert.equal(raw.tag, 'details');
    assert.deepEqual(JSON.parse(raw.children[1].textContent), audit);
  }
  return {label: header.querySelector('.source'), usage: header.querySelector('.usage')?.textContent, text};
}
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class AnswerOriginUITests(unittest.TestCase):
    def check_script(self, instructions):
        program = HARNESS + "\n(async () => {\n" + instructions + "\n})().catch(e => {console.error(e);process.exitCode=1;});"
        proc = subprocess.run(["node", "-e", program], input=PAGE.read_text(encoding="utf-8"),
                              text=True, capture_output=True, timeout=15)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_origins_and_observed_usage(self):
        self.check_script(r"""
        for (const [kind, label, calls, tokens, usage] of [
          ['local', 'REI · group and time', 0, 0, '0 model calls · 0 reported tokens'],
          ['assisted', 'REI with a helper', 1, 24, '1 model call · 24 reported tokens'],
          ['model', 'Model response · writer', 3, 208, '3 model calls · 208 reported tokens'],
          ['fallback', 'REI fallback', 1, 0, '1 model call · 0 reported tokens'],
        ]) {
          const explanation = 'Recorded origin for ' + kind + '.';
          const shown = await render({
            model_calls: calls, model_reported_tokens: tokens, execution_mode: 'direct',
            routing: {reason_code: 'example_route'}, provenance: {kind, label, explanation, model: calls ? 'demo' : null},
          });
          assert.equal(shown.label.textContent, label);
          assert.equal(shown.label.dataset.kind, kind);
          assert.equal(shown.usage, usage);
          assert.ok(shown.text.includes(explanation));
          assert.ok(!shown.text.includes('direct path'));
          if (kind === 'fallback') assert.ok(shown.text.includes('Model attempted · demo'));
        }
        """)

    def test_inquiry_keeps_source_and_steps_as_text(self):
        self.check_script(r"""
        const shown = await render({
          provenance: {kind: 'model', label: 'From <em>writer</em>', explanation: '<b>Checked</b>'},
          observer: {provisional_claim: 'The gate is open', user_message: 'Why?',
                     investigated: [{question: 'Who checked?', target: 'The gate'}]},
          execution_mode: 'rei', routing: {}, stop_reason: 'budget_exhausted',
        });
        assert.equal(shown.label.textContent, 'From <em>writer</em>');
        assert.ok(shown.text.includes('Adaptive ran a bounded inquiry.'));
        for (const part of ['<b>Checked</b>', 'Why?', 'The gate is open', 'Who checked?',
                            'About · The gate', 'budget exhausted']) assert.ok(shown.text.includes(part));
        """)

    def test_legacy_or_missing_metadata_never_credits_the_default_model(self):
        self.check_script(r"""
        for (const provenance of [undefined, {kind:'local'}, {kind:'unrecognized', label:'guess', explanation:'?'},
                                  {kind:'model', label:'incorrect', explanation:'unexpected zero calls'}]) {
          const audit = {observer: {reply_source: 'model', model: 'configured-only'}, model_calls: 0};
          if (provenance) audit.provenance = provenance;
          const shown = await render(audit);
          assert.equal(shown.label.textContent, 'Answer source unavailable');
          assert.equal(shown.usage, '0 model calls');
        }
        const missing = await render(undefined);
        assert.equal(missing.label.dataset.kind, 'unknown');
        assert.equal(missing.usage, undefined);
        """)
