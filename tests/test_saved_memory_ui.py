"""Run the real browser script against a simulated profile and memory endpoint."""
import shutil
import subprocess
import unittest

from test_transparency_ui import HARNESS, PAGE


BROWSER = HARNESS.split("let incoming;")[0] + r"""
const vm = require('node:vm');
const keyName = 'rei.saved-memory.v1.key';
const fixtureKey = 'ab'.repeat(32);
const keyHeader = 'X-REI-Memory-Key';
const data = new Map(), calls = [];
const storage = {
  getItem: k => data.get(k) ?? null,
  setItem: (k, v) => data.set(k, v),
  length: 0
};
const crypto = {getRandomValues(bytes) { assert.equal(bytes.length, 32); return bytes.fill(171); }};
Element.prototype.select = function() {};
const tick = () => new Promise(resolve => setImmediate(resolve));
const button = (node, label) => node.children.find(n => n.tag === 'button' && n.textContent === label);
async function click(node, label) {
  const b = button(node, label);
  assert.ok(b, 'Missing button ' + label);
  b.listeners.click();
  await tick();
}
const local = {kind:'local', label:'REI · chat memory', explanation:'User statement.'};
const first = {label:'the meeting room', value:'Birch'};
let profile = {enabled:true, version:'', facts:[]};
let answer, revision = 0, stale = false, rejected = false;
async function fetch(url, options) {
  const body = JSON.parse(options.body);
  calls.push({url, headers:options.headers, body});
  assert.equal(options.method, 'POST');
  assert.equal(options.redirect, 'error');
  assert.ok(!options.body.includes(fixtureKey) && !url.includes(fixtureKey));
  if (url === '/api/chat') return {ok:true, json:async () => answer};
  assert.equal(url, '/api/memory');
  if (body.action !== 'list') {
    assert.equal(options.headers[keyHeader], fixtureKey);
    if (rejected) return {ok:false, status:422, json:async () => ({error:'The value is invalid.'})};
    if (stale) {
      stale = false;
      profile = {enabled:true, version:'newer', facts:[{...first, value:'Magenta'}]};
      return {ok:false, status:409};
    }
    assert.equal(body.version, profile.version);
    const existing = profile.facts.filter(f => f.label !== body.label);
    let facts = existing;
    if (body.action === 'clear') facts = [];
    if (body.action === 'edit' || body.action === 'save') {
      facts.push({label:body.label, value:body.value});
    }
    profile = {enabled:true, version:String(++revision), facts};
  }
  return {ok:true, json:async () => profile};
}
async function load() {
  for (const id of Object.keys(fields)) delete fields[id];
  vm.runInNewContext(script, {document, fetch, localStorage:storage, crypto});
  fields.mode.value = 'adaptive';
  await tick();
}
async function chat(candidate, provenance=local, memory={}) {
  answer = {answer:'A test response', audit:{provenance, model_calls:provenance.kind === 'local' ? 0 : 1,
            conversation_memory:{facts:[], save_candidate:candidate, ...memory}}};
  fields.prompt.value = 'A test question';
  fields.form.listeners.submit({preventDefault() {}});
  await tick();
  return fields.log.children.at(-1);
}
async function save() {
  const item = await chat(first);
  await click(item.querySelector('.save-option'), 'Save for future chats');
}
const textOf = node => node.textContent + node.children.map(textOf).join('');
const row = () => fields['saved-list'].children[0];
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class SavedMemoryUITests(unittest.TestCase):
    def run_script(self, case):
        program = BROWSER + "\n(async () => {\n" + case + "\n})().catch(e => {console.error(e);process.exitCode=1;});"
        p = subprocess.run(["node", "-e", program], input=PAGE.read_text(encoding="utf-8"),
                           text=True, capture_output=True, timeout=15)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_only_explicit_save_survives_clear_and_reload(self):
        self.run_script(r"""
        await load();
        assert.equal(data.size, 0);
        assert.equal(calls[0].headers[keyHeader], undefined);
        const item = await chat(first);
        assert.equal(data.size, 0);
        assert.equal(calls.length, 2);
        assert.equal(calls.at(-1).headers[keyHeader], undefined);
        await click(item.querySelector('.save-option'), 'Save for future chats');
        assert.deepEqual(calls.at(-1).body, {action:'save', version:'', ...first});
        assert.deepEqual([...data], [[keyName, fixtureKey]]);
        assert.ok(textOf(row()).includes('Birch'));
        fields.clear.listeners.click();
        assert.equal(profile.facts.length, 1);
        assert.ok(!textOf(fields.log).includes('Birch'));
        await load();
        assert.equal(calls.at(-1).headers[keyHeader], fixtureKey);
        assert.equal(calls.at(-1).body.action, 'list');
        assert.ok(textOf(row()).includes('Birch'));
        assert.ok(!textOf(row()).includes(fixtureKey));
        const repeated = await chat(first);
        assert.ok(!button(repeated.querySelector('.save-option'), 'Save for future chats'));
        assert.equal(calls.at(-1).headers[keyHeader], fixtureKey);
        """)

    def test_edit_and_confirm_each_delete(self):
        self.run_script(r"""
        await load(); await save();
        await click(row(), 'Edit');
        row().children[0].children[0].value = 'Maple';
        await click(row(), 'Save changes');
        assert.deepEqual(calls.at(-1).body, {action:'edit', version:'1', label:first.label, value:'Maple'});
        assert.ok(textOf(row()).includes('Maple'));
        const corrected = await chat({...first, value:'Elm'});
        assert.ok(textOf(corrected.querySelector('.save-option')).includes('chat only'));
        await click(corrected.querySelector('.save-option'), 'Review saved value');
        assert.equal(fields['saved-panel'].open, true);
        assert.equal(profile.facts[0].value, 'Maple');
        await click(row(), 'Delete');
        await click(row(), 'Cancel');
        assert.equal(profile.facts.length, 1);
        await click(row(), 'Delete');
        await click(row(), 'Delete fact');
        assert.deepEqual(calls.at(-1).body, {action:'delete', version:'2', label:first.label});
        await save();
        const actions = fields['saved-actions'];
        await click(actions, 'Clear all saved facts');
        await click(actions, 'Cancel');
        assert.equal(profile.facts.length, 1);
        await click(actions, 'Clear all saved facts');
        await click(actions, 'Delete all facts');
        assert.deepEqual(calls.at(-1).body, {action:'clear', version:'4'});
        assert.equal(profile.facts.length, 0);
        """)

    def test_profile_is_optional_and_scoped_to_adaptive(self):
        self.run_script(r"""
        await load(); await save();
        for (const mode of ['rei', 'direct', 'adaptive']) {
          fields.mode.value = mode;
          fields['ideological-understanding'].checked = mode === 'adaptive';
          await chat();
          assert.equal(calls.at(-1).headers[keyHeader], undefined);
        }
        fields['ideological-understanding'].checked = false;
        fields['use-saved'].checked = false;
        fields['use-saved'].listeners.change();
        await load();
        await chat();
        assert.equal(calls.at(-1).headers[keyHeader], undefined);
        assert.match(textOf(fields['saved-count']), /Paused/);
        fields['use-saved'].checked = true;
        fields['use-saved'].listeners.change();
        await chat();
        assert.equal(calls.at(-1).headers[keyHeader], fixtureKey);
        assert.equal(profile.facts.length, 1);
        """)

    def test_stale_delete_reloads_once_without_replaying_action(self):
        self.run_script(r"""
        await load(); await save();
        stale = true;
        await click(row(), 'Delete');
        await click(row(), 'Delete fact');
        assert.deepEqual(calls.slice(-2).map(r => r.body.action), ['delete', 'list']);
        assert.ok(textOf(row()).includes('Magenta'));
        assert.equal(fields['saved-status'].dataset.error, 'true');
        """)

    def test_validation_error_keeps_retry_explicit_and_preserves_profile(self):
        self.run_script(r"""
        await load();
        rejected = true;
        const item = await chat(first);
        const area = item.querySelector('.save-option');
        await click(area, 'Save for future chats');
        assert.match(textOf(area), /The value is invalid/);
        assert.equal(profile.facts.length, 0);
        rejected = false;
        await chat();
        assert.equal(calls.at(-1).headers[keyHeader], fixtureKey);
        await click(area, 'Save for future chats');
        assert.equal(profile.facts.length, 1);
        """)

    def test_unsupported_storage_or_disabled_server_leaves_plain_chat(self):
        self.run_script(r"""
        profile.enabled = false;
        await load();
        assert.equal(fields['saved-panel'].hidden, true);
        const item = await chat(first);
        assert.equal(textOf(item.querySelector('.save-option')), '');
        assert.equal(data.size, 0);
        storage.getItem = () => {throw Error('private browsing');};
        await load();
        const result = await chat(first);
        assert.equal(result.querySelector('.body').textContent, answer.answer);
        assert.equal(calls.at(-1).headers[keyHeader], undefined);
        assert.equal(fields['saved-status'].dataset.error, 'true');
        """)

    def test_saved_source_and_local_only_candidates(self):
        self.run_script(r"""
        await load();
        const nonLocal = await chat(first, {...local, kind:'model'});
        assert.equal(nonLocal.querySelector('.save-option'), undefined);
        const item = await chat(undefined, local, {saved_sources:[first.label], facts:[{label:first.label,
            entries:[{turn:null, source:'saved', value:'<i>Birch</i>', state:'superseded', ended_turn:3}]}]});
        const evidence = textOf(item.querySelector('.memory-record'));
        assert.ok(evidence.includes('From saved memory · the meeting room'));
        assert.ok(evidence.includes('<i>Birch</i> · Saved memory · Replaced in message 3 for this chat only'));
        assert.ok(!evidence.includes('Message null'));
        assert.equal(data.size, 0);
        """)
