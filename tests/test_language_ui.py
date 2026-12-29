"""Exercise the Independent teaching panel and its explicit profile writes."""
import json
import shutil
import subprocess
import unittest

from rei0.local_ai import StandaloneREI
from test_independent_ui import BROWSER, PAGE


HUDDLE = 'When I say "huddle", I mean "meeting".'
QUESTION = 'When I say "Where do we gather?", I mean "Where is the meeting?".'
TALLY = ('When I say "tally 8 and 5", I mean "8 + 5".',
         'When I say "tally 3 and 7", I mean "3 + 7".',
         "tally 14 and 9")
LEARNING = BROWSER + r"""
const api = '/api/language';
const baseFetch = fetch;
const saveWording = 'Save wording for future chats';
const wording = item => item.querySelector('.wording-option');
const samples = () => fields['language-samples'];
const words = () => fields['language-list'];
const actionRow = () => fields['language-actions'];
const key = 'X-REI-Memory-Key';
const vocabulary = {enabled:true, rules:[], version:''};
let versionNo = 0;
let race = false;
let deny = false;
let hold = false;
let resume;
fetch = async (url, options) => {
  if (url !== api) return baseFetch(url, options);
  const body = JSON.parse(options.body);
  calls.push({url, body, headers:options.headers});
  assert.equal(options.method,'POST');
  assert.equal(options.redirect,'error');
  assert.ok(!options.body.includes(fixtureKey));
  if (body.action !== 'list') {
    assert.equal(options.headers[key],fixtureKey);
    if (race) {
      race = false;
      vocabulary.version='newer';
      return {ok:false,status:409};
    }
    if (deny) return {ok:false,status:422,json:async()=>({error:'Lesson rejected.'})};
    assert.equal(body.version,vocabulary.version);
    if (body.action==='save') {
      if (hold) await new Promise(resolve=>{resume=resolve;});
      const rule = replies.map(r=>r[1].audit.language).find(l=>
        l?.action==='learned' && JSON.stringify(l.rule.examples) === JSON.stringify(body.examples))?.rule;
      assert.ok(rule);
      vocabulary.rules.push(rule);
    }
    if (body.action==='delete') vocabulary.rules=vocabulary.rules.filter(r=>r.phrase!==body.phrase);
    if (body.action==='clear') vocabulary.rules=[];
    vocabulary.version=vocabulary.rules.length ? String(++versionNo) : '';
  }
  return {ok:true,json:async()=>JSON.parse(JSON.stringify(vocabulary))};
};
async function expandPanel() {
  fields['language-panel'].open=true;
  await fields['language-panel'].listeners.toggle();
  await tick();
}
async function fresh() {
  for (const id of Object.keys(fields)) delete fields[id];
  await openPage(true);
}
function checkNoStorage() {
  assert.equal(data.size,0);
  assert.ok(calls.every(c=>c.url!==api || c.body.action==='list'));
}
"""


@unittest.skipUnless(shutil.which("node"), "Browser script tests require Node.js")
class LanguageUITests(unittest.TestCase):
    def run_script(self, case, *prompts):
        engine = StandaloneREI(lambda: self.fail("Unexpected model access"))
        replies, history = [], []
        for prompt in prompts:
            history.append(dict(role="user", content=prompt))
            reply = engine.answer(history, mode="independent")
            replies.append([prompt, reply])
            history.append(dict(role="assistant", content=reply["answer"]))
        script = (LEARNING + "const replies = " + json.dumps(replies) + ";\n(async () => {\n" +
                  case + "\n})().catch(e => {console.error(e);process.exitCode=1;});")
        proc = subprocess.run(["node", "-e", script], input=PAGE.read_text(encoding="utf-8"),
                              text=True, capture_output=True, timeout=15)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_panel_is_independent_only_and_samples_fill_empty_drafts(self):
        self.run_script(r"""
        await openPage();
        assert.equal(fields['language-panel'].hidden,true);
        choose('independent');
        assert.equal(fields['language-panel'].hidden,false);
        assert.deepEqual(calls.map(c=>c.url),['/api/memory']);
        await expandPanel();
        assert.equal(calls.at(-1).url,api);
        assert.equal(calls.at(-1).headers[key],undefined);
        const before = calls.length;
        const names = ['Teach a word','Teach a question','Tally example 1','Tally example 2',
                       'Try a new sum','Review vocabulary'];
        for (const [i,name] of names.entries()) {
          type('');
          await click(samples(),name);
          assert.equal(fields.prompt.value,replies[i][0]);
          assert.ok(button(samples(),name).disabled);
          type('My own draft');
          await click(samples(),name);
          assert.equal(fields.prompt.value,'My own draft');
        }
        choose('adaptive');
        assert.equal(fields['language-panel'].hidden,true);
        assert.equal(fields['language-panel'].open,false);
        type('');
        await click(samples(),names[0]);
        assert.equal(fields.prompt.value,'');
        assert.equal(calls.length,before);
        checkNoStorage();
        """, HUDDLE, QUESTION, *TALLY, "/vocabulary")

    def test_only_verified_two_example_rule_is_offered_and_persisted(self):
        self.run_script(r"""
        await fresh();
        const pending = await submit(...replies[0]);
        assert.equal(wording(pending),undefined);
        const learned = await submit(...replies[1]);
        const offer = wording(learned);
        assert.match(textOf(offer),/This chat only/);
        assert.match(textOf(offer),/tally 8 and 5/);
        assert.match(textOf(offer),/tally 3 and 7/);
        const applied = await submit(...replies[2]);
        assert.equal(applied.querySelector('.body').textContent,'23');
        assert.match(textOf(applied.querySelector('.interpretation')),/14 \+ 9/);
        assert.equal(wording(applied),undefined);
        checkNoStorage();
        await click(offer,saveWording);
        assert.deepEqual(calls.slice(-2).map(c=>c.body.action),['list','save']);
        assert.deepEqual(calls.at(-1).body,{action:'save',version:'',examples:[
          {phrase:'tally 8 and 5',meaning:'8 + 5'},{phrase:'tally 3 and 7',meaning:'3 + 7'}]});
        assert.equal(vocabulary.rules.length,1);
        assert.match(textOf(offer),/Saved for future chats/);
        assert.deepEqual([...data],[[keyName,fixtureKey]]);
        fields.clear.listeners.click();
        assert.ok(!textOf(fields.log).includes('tally'));
        await fresh();
        await expandPanel();
        assert.equal(calls.at(-1).headers[key],fixtureKey);
        assert.match(textOf(words()),/tally/);
        assert.match(textOf(fields['language-count']),/1 saved/);
        const copy = JSON.parse(JSON.stringify(replies[2][1]));
        copy.audit.language.source='saved';
        const repeated = await submit(replies[2][0],copy);
        assert.match(textOf(repeated.querySelector('.interpretation')),/Saved wording/);
        assert.equal(calls.at(-1).headers[key],fixtureKey);
        assert.deepEqual(calls.at(-1).body.history,[]);
        """, *TALLY)

    def test_delete_is_confirmed_and_latest_version_is_required(self):
        self.run_script(r"""
        await fresh();
        const firstOffer = wording(await submit(...replies[0]));
        const secondOffer = wording(await submit(...replies[1]));
        await click(firstOffer,saveWording);
        await click(secondOffer,saveWording);
        assert.equal(calls.at(-1).body.version,'1');
        assert.equal(vocabulary.rules.length,2);
        await expandPanel();
        await click(words().children[0],'Delete');
        await click(words().children[0],'Cancel');
        assert.equal(vocabulary.rules.length,2);
        await click(words().children[0],'Delete');
        race=true;
        await click(words().children[0],'Delete meaning');
        assert.deepEqual(calls.slice(-2).map(c=>c.body.action),['delete','list']);
        assert.equal(fields['language-status'].dataset.error,'true');
        assert.equal(vocabulary.rules.length,2);
        await click(words().children[0],'Delete');
        await click(words().children[0],'Delete meaning');
        assert.deepEqual(calls.at(-1).body,{action:'delete',version:'newer',phrase:'huddle'});
        assert.equal(vocabulary.rules.length,1);
        assert.ok(button(firstOffer,saveWording));
        await click(actionRow(),'Clear all saved wording');
        await click(actionRow(),'Cancel');
        assert.equal(vocabulary.rules.length,1);
        await click(actionRow(),'Clear all saved wording');
        await click(actionRow(),'Delete all meanings');
        assert.deepEqual(calls.at(-1).body,{action:'clear',version:'3'});
        assert.equal(vocabulary.rules.length,0);
        assert.ok(button(secondOffer,saveWording));
        """, HUDDLE, QUESTION)

    def test_fact_and_wording_profiles_share_key_and_pause_but_keep_separate_versions(self):
        self.run_script(r"""
        await fresh();
        const fact = await submit(...replies[0]);
        const lesson = wording(await submit(...replies[1]));
        await click(rows(fact)[0],saveLabel);
        await click(lesson,saveWording);
        assert.equal(calls.at(-1).headers[key],fixtureKey);
        assert.equal(calls.at(-1).body.version,'');
        assert.equal(profile.facts.length,1);
        assert.equal(vocabulary.rules.length,1);
        fields['use-saved'].checked=false;
        fields['use-saved'].listeners.change();
        assert.match(textOf(fields['language-count']),/Paused/);
        await submit(...replies[0]);
        assert.equal(calls.at(-1).headers[key],undefined);
        fields['use-saved'].checked=true;
        fields['use-saved'].listeners.change();
        await submit(...replies[0]);
        assert.equal(calls.at(-1).headers[key],fixtureKey);
        await click(row(),'Delete');
        await click(row(),'Delete fact');
        assert.equal(profile.facts.length,0);
        assert.equal(vocabulary.rules.length,1);
        """, "The meeting room is Cedar.", HUDDLE)

    def test_forgetting_retires_chat_controls_and_stale_clicks(self):
        self.run_script(r"""
        await fresh();
        const offer = wording(await submit(...replies[0]));
        const staleControl = button(offer,saveWording);
        assert.ok(staleControl);
        await submit(...replies[1]);
        assert.equal(textOf(offer),'');
        staleControl.listeners.click();
        await tick();
        checkNoStorage();
        """, HUDDLE, "/forget huddle")

    def test_rejected_stale_and_concurrent_writes_are_never_replayed(self):
        self.run_script(r"""
        await fresh();
        const a = wording(await submit(...replies[0]));
        const b = wording(await submit(...replies[1]));
        deny=true;
        await click(a,saveWording);
        assert.match(textOf(a),/Lesson rejected/);
        assert.equal(vocabulary.rules.length,0);
        deny=false;
        hold=true;
        await click(a,saveWording);
        assert.ok(button(b,saveWording).disabled);
        const before = calls.length;
        await click(b,saveWording);
        assert.equal(calls.length,before);
        resume();
        await tick();
        assert.equal(vocabulary.rules.length,1);
        data.set(keyName,'cd'.repeat(32));
        await click(b,saveWording);
        assert.equal(calls.length,before);
        assert.equal(vocabulary.rules.length,1);
        assert.match(textOf(b),/Could not confirm/);
        """, HUDDLE, QUESTION)

    def test_malformed_or_unverified_data_never_offers_a_write(self):
        self.run_script(r"""
        await fresh();
        for (const change of [a=>a.language.rule=null, a=>a.language.rule.examples=[],
                              a=>a.language.rule.kind='unknown', a=>a.language.action='pending',
                              a=>a.language.rule.examples[0].meaning='office',
                              a=>a.language.example_turns=[2], a=>a.language.source='saved',
                              a=>a.language.action='rejected', a=>a.independent.status='needs_input']) {
          const copy = JSON.parse(JSON.stringify(replies[0][1]));
          change(copy.audit);
          assert.equal(wording(await submit(replies[0][0],copy)),undefined);
        }
        await fresh();
        assert.equal(wording(await submit('A different message.',replies[0][1])),undefined);
        const unsafe = JSON.parse(JSON.stringify(replies[0][1]));
        unsafe.audit.model_calls=1;
        fields.prompt.value=replies[0][0];
        answer=unsafe;
        fields.form.listeners.submit({preventDefault() {}});
        await tick();
        assert.equal(wording(fields.log.children.at(-1)),undefined);
        checkNoStorage();
        profile.enabled=false;
        await fresh();
        const item = await submit(...replies[0]);
        assert.ok(!button(wording(item),saveWording));
        assert.match(textOf(wording(item)),/Saving is unavailable/);
        checkNoStorage();
        """, HUDDLE)

    def test_short_form_and_typographic_quotes_keep_original_examples(self):
        self.run_script(r"""
        await fresh();
        const a = wording(await submit(...replies[0]));
        const b = wording(await submit(...replies[1]));
        assert.ok(button(a,saveWording));
        assert.ok(button(b,saveWording));
        await click(a,saveWording);
        assert.deepEqual(calls.at(-1).body.examples,[{phrase:'huddle',meaning:'meeting'}]);
        await click(b,saveWording);
        assert.deepEqual(calls.at(-1).body.examples,[
          {phrase:'where do we gather?',meaning:'where is the meeting?'}]);
        """, '“Huddle” means “meeting”.', "/teach Where do we gather? = Where is the meeting?")
