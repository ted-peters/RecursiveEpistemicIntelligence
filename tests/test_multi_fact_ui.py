"""Exercise the page's per-fact controls for a single message with several facts."""
import shutil
import subprocess
import unittest

from test_saved_memory_ui import BROWSER, PAGE


MULTI = BROWSER + r"""
const lead = {label:'the project lead', value:'Mira'};
const office = {label:"mira's office", value:'Birch'};
const list = {save_candidates:[lead, office]};
const rows = item => item.children.filter(node => node.className === 'save-option');
const saveLabel = 'Save for future chats';
const reviewLabel = 'Review saved value';
function checkDetail(area, candidate) {
  const [name, value] = area.children[0].children;
  assert.equal(name.textContent, candidate.label);
  assert.equal(value.textContent, candidate.value);
}
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class MultiFactUITests(unittest.TestCase):
    def run_script(self, case):
        program = MULTI + "\n(async () => {\n" + case + "\n})().catch(e => {console.error(e);process.exitCode=1;});"
        result = subprocess.run(["node", "-e", program], input=PAGE.read_text(encoding="utf-8"),
                                text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_only_selected_fact_survives_clear_and_reload(self):
        self.run_script(r"""
        await load();
        const item = await chat(undefined, local, {...list, source_turns:[1]});
        assert.equal(data.size, 0);
        assert.deepEqual(calls.map(c => c.url), ['/api/memory', '/api/chat']);
        const options = rows(item);
        assert.equal(options.length, 2);
        for (const [index, candidate] of list.save_candidates.entries()) {
          checkDetail(options[index], candidate);
          const control = button(options[index], saveLabel);
          assert.ok(control.ariaLabel.includes(candidate.label));
          assert.ok(control.ariaLabel.includes(candidate.value));
        }
        await click(options[1], saveLabel);
        assert.deepEqual(calls.at(-1).body, {action:'save',version:'',...office});
        assert.deepEqual(profile.facts, [office]);
        checkDetail(options[1], office);
        assert.match(textOf(options[1]), /Saved for future chats/);
        assert.ok(!button(options[1], saveLabel));
        assert.ok(button(options[0], saveLabel));
        fields.clear.listeners.click();
        await load();
        assert.deepEqual(profile.facts, [office]);
        checkDetail(row(), office);
        assert.deepEqual([...data], [[keyName, fixtureKey]]);
        """)

    def test_saving_second_fact_uses_latest_version_and_refreshes_status(self):
        self.run_script(r"""
        await load();
        const [a,b] = rows(await chat(undefined, local, list));
        button(a, saveLabel).listeners.click();
        assert.ok(button(b, saveLabel).disabled);
        await tick();
        assert.equal(button(b, saveLabel).disabled, false);
        await click(b, saveLabel);
        assert.deepEqual(calls.slice(-2).map(c => c.body), [
          {action:'save', version:'', ...lead}, {action:'save', version:'1', ...office}
        ]);
        assert.equal(textOf(fields['saved-count']), '2 facts');
        await click(row(), 'Edit');
        row().children[0].children[0].value = 'Faye';
        await click(row(), 'Save changes');
        checkDetail(a, lead);
        assert.match(textOf(a), /saved value differs/);
        assert.ok(!button(a, saveLabel));
        checkDetail(b, office);
        assert.match(textOf(b), /Saved for future chats/);
        const before = calls.length;
        await click(a, reviewLabel);
        assert.equal(fields['saved-panel'].open, true);
        assert.equal(calls.length, before);
        assert.equal(profile.facts.find(f => f.label === lead.label).value, 'Faye');
        """)

    def test_malformed_duplicate_or_unresolved_candidates_are_never_offered(self):
        self.run_script(r"""
        await load();
        for (const value of [null, [], 'bad', {}]) {
          assert.equal(rows(await chat(first, local, {save_candidates:value})).length, 0);
        }
        const options = rows(await chat(first, local, {
          save_candidates:[null, {}, {label:'',value:'F'}, {label:'x',value:5}, lead, office, lead,
                           {...office,value:'Ash'}, office, first],
          facts:[{label:first.label, status:'conflict', entries:[]}]
        }));
        assert.equal(options.length, 1);
        checkDetail(options[0], lead);
        assert.equal(data.size, 0);
        """)

    def test_only_local_adaptive_replies_can_offer_profile_writes(self):
        self.run_script(r"""
        await load();
        for (const kind of ['model','assisted','fallback']) {
          assert.equal(rows(await chat(first, {...local,kind}, list)).length, 0);
        }
        for (const mode of ['direct','rei','adaptive']) {
          fields.mode.value = mode;
          fields['ideological-understanding'].checked = mode === 'adaptive';
          assert.equal(rows(await chat(first, local, list)).length, 0);
        }
        fields['ideological-understanding'].checked = false;
        profile.enabled = false;
        await load();
        const item = await chat(undefined, local, list);
        assert.ok(rows(item).every(area => !textOf(area)));
        assert.equal(data.size, 0);
        """)

    def test_failed_write_preserves_identity_and_never_saves_siblings(self):
        self.run_script(r"""
        await load();
        const [a,b] = rows(await chat(undefined, local, list));
        rejected = true;
        await click(b, saveLabel);
        checkDetail(b, office);
        assert.match(textOf(b), /The value is invalid/);
        assert.ok(!textOf(a).includes('invalid'));
        assert.deepEqual(profile.facts, []);
        rejected = false;
        await click(a, saveLabel);
        assert.deepEqual(profile.facts, [lead]);
        stale = true;
        await click(b, saveLabel);
        assert.deepEqual(calls.slice(-2).map(c => c.body.action), ['save','list']);
        assert.ok(button(a, saveLabel) && button(b, saveLabel));
        assert.deepEqual(profile.facts, [{...first,value:'Magenta'}]);
        """)

    def test_candidate_labels_and_values_are_rendered_as_text(self):
        self.run_script(r"""
        await load();
        const literal = {label:'<i>name</i>', value:'<b>text</b>'};
        const [a,b] = rows(await chat(undefined, local, {save_candidates:[literal, office]}));
        checkDetail(a, literal);
        checkDetail(b, office);
        assert.equal(data.size, 0);
        """)
