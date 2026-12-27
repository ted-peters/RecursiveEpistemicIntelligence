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
allowed = {'__init__','models','graph','demo',*data['modules']}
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
                             {"README.md", "LICENSE", "index.html", "driver.py", "activity.js", "rei0"})
            data = subprocess.run(["node", "-e", js], cwd=dest, check=True,
                                  capture_output=True, text=True).stdout
            result = subprocess.run([sys.executable, "-B", "-S", "-c", python], input=data,
                                    cwd=dest, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)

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
