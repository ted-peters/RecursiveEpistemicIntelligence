"""Reproducible CI checks for the free browser-hosted REI graph demonstration."""
from pathlib import Path
import json
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "space-static"
GRADIO = ROOT / "space"

class BrowserSpaceTests(unittest.TestCase):
    def test_staged_reader_matches_every_browser_setting(self):
        # Generate exactly the sentences that the browser sends to Pyodide.
        js = """
const demo = require('./activity.js');
const cases = [];
for (const story of demo.examples) {
  for (const mode of ['minimum', 'maximum', 'unaware']) {
    for (let n=0; n<=story.total; n++) {
      for (let t=1; t<=story.subset; t++) {
        const {facts,question} = demo.prompt(story, n, t, mode);
        const [verdict, proof] = demo.preview(story, n, t, mode);
        cases.push([facts,question,verdict,proof.target]);
      }
    }
  }
}
console.log(JSON.stringify({cases, modules:demo.modules}));
"""
        python = """
import json, sys
from pathlib import Path
from rei0.linked_knowledge import solve
data = json.load(sys.stdin)
allowed = {'__init__','models','graph','demo','arithmetic',*data['modules']}
assert {p.stem for p in Path('rei0').iterdir()} == allowed
assert len(data['cases']) >= 300
for facts, question, verdict, target in data['cases']:
    output = solve(facts, question)
    assert output, (facts, question)
    decision, proof = output
    assert decision == verdict and proof['target'] == target, (facts, question, proof)
    assert proof['references']['implicit_exact'] is False
    assert proof['selected'] == proof['references']['resolved']
"""
        with TemporaryDirectory() as temp:
            dest = Path(temp) / "public"
            subprocess.run([sys.executable, str(STATIC / "build.py"), str(dest)], check=True)
            self.assertEqual({p.name for p in dest.iterdir()},
                             {"README.md", "LICENSE", "index.html", "driver.py", "activity.js",
                              "arithmetic_demo.py", "arithmetic.js", "rei0"})
            data = subprocess.run(["node", "-e", js], cwd=dest, check=True,
                                  capture_output=True, text=True).stdout
            result = subprocess.run([sys.executable, "-B", "-S", "-c", python], input=data,
                                    cwd=dest, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_staged_independent_arithmetic(self):
        # No installed package, source tree, language model or checkpoint.
        python = """
from arithmetic_demo import compare
for request, values in (("Divide them", ["4", "0.25"]), ("Subtract them", ["18", "-18"])):
    args = ("19 + 5", "3 × 2", request)
    pending = compare(*args)
    assert "answer" not in pending and pending["response"]["candidate_answer_turns"] == [1, 2]
    assert len(pending["choices"]) == 2
    for index, choice in enumerate(pending["choices"]):
        item = compare(*args, choice)["answer"]
        assert item["value"] == values[index]
        assert item["source_answer_turns"] == ([2, 1] if index else [1, 2])
assert compare("19 + 5", "3 × 2", "Add them")["answer"]["value"] == "30"
assert compare("19 + 5", "3 × 2", "Multiply them")["answer"]["value"] == "144"
assert compare("12 divided by 7", "subtract 3 from 8", "Multiply them")["answer"]["value"] == "60/7"
assert compare("5 - 5", "9 + 2", "Divide them", "second by first")["answer"]["value"].startswith("Undefined")
for text in ("Double that", "print(5)", "8 ÷ 0", "² plus one", "0" * 49, "Do not add 3 and 4"):
    assert "error" in compare("3 × 2", text, "Add them"), text
for verb, order in (("Add them", "first by second"), ("Divide them", "unknown"), ("Reset", "")):
    try:
        compare("1 + 3", "4 + 2", verb, order)
    except ValueError:
        pass
    else:
        raise AssertionError("Unexpected command accepted")
"""
        with TemporaryDirectory() as temp:
            dest = Path(temp) / "public"
            subprocess.run([sys.executable, str(STATIC / "build.py"), str(dest)], check=True)
            for module in ("arithmetic.py", "quantities.py"):
                self.assertEqual((ROOT / "rei0" / module).read_bytes(), (dest / "rei0" / module).read_bytes())
            subprocess.run([sys.executable, "-B", "-S", "-c", python], cwd=dest, check=True)

    def test_browser_arithmetic_uses_real_python_and_clears_stale_choices(self):
        js = r"""
const {execFileSync} = require('node:child_process');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const demo = require('./arithmetic.js');
const html = fs.readFileSync('index.html', 'utf8');
class Element {
  constructor() {this.children = []; this.handlers = {}; this.textContent = '';}
  addEventListener(event, action) {this.handlers[event] = action;}
  fire(event) {this.handlers[event]({preventDefault(){}});}
  append(...elements) {this.children.push(...elements);}
  replaceChildren(...elements) {this.children = elements;}
  get firstChild() {return this.children[0];}
  setAttribute() {}
  focus() {}
}
const elements = new Map();
function get(id) {
  if (!elements.has(id)) {
    assert.ok(html.includes('id="' + id + '"'), id);
    elements.set(id, new Element());
  }
  return elements.get(id);
}
global.document = {getElementById:get, createElement:() => new Element()};
global.fetch = async path => ({ok:true, text:async()=>fs.readFileSync(path,'utf8')});
const field = name => get('math-' + name);
for (const id of ['first','second']) {
  field(id).value = html.split('id="math-' + id + '"')[1].split('value="')[1].split('"')[0];
}
field('request').value = 'Divide them';
const args = {};
const runtime = {
  globals: {set(key, value){args[key] = value;}},
  FS: {writeFile(){}},
  runPython(source) {
    if (source.includes('import compare')) return;
    const code = 'import sys,json;from arithmetic_demo import compare;globals().update(json.load(sys.stdin));print(' + source + ')';
    return execFileSync(process.argv[1], ['-B','-S','-c',code], {input:JSON.stringify(args),encoding:'utf8'});
  }
};
demo.connect(runtime).then(() => {
  assert.equal(field('controls').disabled, false);
  const options = field('choices'), answer = field('answer');
  assert.deepEqual(options.children.map(el=>el.textContent), ['24 ÷ 6', '6 ÷ 24']);
  assert.equal(answer.textContent, '');
  elements.set('math-again', new Element());
  options.children[1].fire('click');
  assert.equal(answer.textContent, '6 ÷ 24 = 0.25');
  options.firstChild.fire('click');
  assert.equal(options.children.length, 2);
  field('first').value = 'subtract 3 from 8';
  field('first').fire('input');
  assert.equal(options.children.length, 0);
  assert.equal(answer.textContent, '');
  assert.equal(field('trace').hidden, true);
  field('request').value = 'Add them';
  field('request').fire('change');
  assert.equal(answer.textContent, '5 + 6 = 11');
  field('first').value = "1 + 5; import sys";
  field('form').fire('submit');
  assert.equal(answer.textContent, '');
  assert.match(field('message').textContent, /row 1/);
}).catch(error => {console.error(error); process.exitCode = 1;});
"""
        with TemporaryDirectory() as temp:
            dest = Path(temp) / "public"
            subprocess.run([sys.executable, str(STATIC / "build.py"), str(dest)], check=True)
            subprocess.run(["node", "-e", js, sys.executable], cwd=dest, check=True)

    def test_original_rei_modules_match_gradio_demo(self):
        for name in ("__init__.py", "demo.py", "graph.py", "models.py"):
            self.assertEqual((STATIC / "rei0" / name).read_bytes(),
                             (GRADIO / "rei0" / name).read_bytes(), name)

    def test_space_manifest_and_browser_runtime(self):
        readme = (STATIC / "README.md").read_text(encoding="utf8")
        html = (STATIC / "index.html").read_text(encoding="utf8")
        self.assertIn("sdk: static", readme)
        self.assertIn("app_file: index.html", readme)
        self.assertIn("cdn.jsdelivr.net/pyodide/v0.29.5/full/pyodide.js", html)
        self.assertIn("./'+path", html)
        self.assertNotIn("HF_TOKEN", html)

    def test_six_stage_actual_graph_and_audit_replay(self):
        code = """import json;from driver import history; print(json.dumps([history(i) for i in range(1, 7)]))"""
        r = subprocess.run([sys.executable, "-c", code],
                           cwd=STATIC, check=True, capture_output=True, text=True)
        stages = json.loads(r.stdout)
        self.assertEqual([x["state"] for x in stages],
                         ["NEITHER", "SUPPORT_ONLY", "BOTH", "ATTACK_ONLY", "BOTH", "SUPPORT_ONLY"])
        self.assertEqual([x["positive_groups"] for x in stages], [0, 1, 1, 0, 1, 1])
        self.assertEqual([x["negative_groups"] for x in stages], [0, 0, 1, 1, 1, 0])
        self.assertTrue(all(x["audit_replays"] and x["fictional"] for x in stages))
        self.assertTrue(all(x["confidence"] is None for x in stages))

    def test_four_state_examples(self):
        code = """import json;from driver import example;print(json.dumps([example(n)[\"state\"] for n in ['unassessed','supported','opposed','disputed','isolated']]))"""
        r = subprocess.run([sys.executable, "-c", code], cwd=STATIC,
                           check=True, capture_output=True, text=True)
        self.assertEqual(json.loads(r.stdout),
                         ["NEITHER", "SUPPORT_ONLY", "ATTACK_ONLY", "BOTH", "NEITHER"])

    def test_javascript_syntax(self):
        html = (STATIC / "index.html").read_text(encoding="utf8")
        inline = html.split("<script>\n", 1)[1].split("</script>", 1)[0]
        with self.subTest("Node.js installed on CI"):
            r = subprocess.run(["node", "--check", "--input-type=commonjs"],
                               input=inline, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)

if __name__ == "__main__":
    unittest.main()
