"use strict";

// The preview stays usable while Pyodide downloads. Once connected, the same
// English text shown to the visitor goes through the desktop activity reader.
const ActivityDemo = (() => {
  const modules = ["activity_subgroups", "compound_roles", "event_groups", "event_references",
    "group_knowledge", "linked_knowledge", "local_ai_router", "membership", "quantities", "unequal_groups"];
  const examples = [
    {
      title: "Food bank · Front table", total: 8, subset: 3, known: 6, threshold: 1,
      opening: "Exactly 8 volunteers packed boxes together at a food bank, with exactly 3 working at the front table.",
      target: "volunteers at the front table", topic: "the truck was due at noon"
    },
    {
      title: "Trail walk · Paper maps", total: 11, subset: 4, known: 8, threshold: 2,
      opening: "Exactly 11 people went on a group hike, and exactly 4 of them carried paper maps.",
      target: "hikers carrying paper maps", topic: "the footbridge was closed"
    },
    {
      title: "Choir · Altos", total: 9, subset: 4, known: 2, threshold: 3,
      opening: "Exactly 9 singers rehearsed together, and exactly 4 of them sang alto.",
      target: "altos", topic: "the concert had moved indoors"
    }
  ];
  function prompt(s, known, threshold, mode) {
    const facts = s.opening + ` Of the ${s.total}, exactly ${known} knew that ${s.topic}.`;
    const unaware = mode === "unaware";
    const test = mode === "maximum" ? "at most" : "at least";
    const question = `${unaware ? "Were" : "Did"} ${test} ${threshold} of the ${s.target} ` +
      `${unaware ? "unaware" : "know"} that ${s.topic}?`;
    return {facts, question};
  }
  function preview(s, known, threshold, mode) {
    const count = mode === "unaware" ? s.total - known : known;
    const minimum = Math.max(0, count - (s.total - s.subset));
    const maximum = Math.min(s.subset, count);
    const decision = mode === "maximum"
      ? (maximum <= threshold ? "YES" : minimum > threshold ? "NO" : "UNKNOWN")
      : (minimum >= threshold ? "YES" : maximum < threshold ? "NO" : "UNKNOWN");
    return [decision, {target: {size: s.subset, minimum, maximum}}];
  }
  const byId = id => document.getElementById(id);
  let reader = null;

  function render() {
    const s = examples[Number(byId("scenario").value)];
    const known = Number(byId("known").value);
    const threshold = Number(byId("threshold").value);
    const mode = byId("comparison").value;
    const {facts, question} = prompt(s, known, threshold, mode);
    byId("known-label").textContent = `${known} of ${s.total}`;
    byId("threshold-label").textContent = `${threshold} of ${s.subset}`;
    byId("facts").textContent = facts;
    byId("question").textContent = question;
    let result;
    if (reader) {
      try {
        reader.globals.set("activity_facts", facts);
        reader.globals.set("activity_question", question);
        result = JSON.parse(reader.runPython("json.dumps(solve(activity_facts, activity_question))"));
      } catch (e) {
        console.error("Activity reader unavailable", e);
      }
    }
    byId("calculation-mode").textContent = result
      ? "Adaptive REI · Python reader" : "Browser preview · Count arithmetic only";
    const [decision, proof] = result || preview(s, known, threshold, mode);
    const {minimum, maximum} = proof.target;
    const count = mode === "unaware" ? s.total - known : known;
    const state = mode === "unaware" ? "were unaware" : "knew";
    byId("verdict").textContent = decision;
    byId("verdict").dataset.answer = decision;
    const range = minimum === maximum ? String(minimum) : `${minimum} to ${maximum}`;
    byId("range-label").textContent = `Possible count in this subgroup · ${range}`;
    const cells = [];
    for (let i = 0; i <= s.subset; i++) {
      const cell = document.createElement("span");
      cell.textContent = String(i);
      if (i >= minimum && i <= maximum) cell.className = "possible";
      cells.push(cell);
    }
    byId("possibilities").replaceChildren(...cells);
    const relation = decision === "YES" ? "Every possible count meets the condition."
      : decision === "NO" ? "No possible count meets the condition."
      : "Some possible counts meet the condition and others do not.";
    byId("explanation").textContent =
      `Of the ${s.total} people, ${count} ${state}. Only ${s.total - s.subset} places are outside the subgroup. ` +
      `That leaves ${range} inside. ${relation}`;
    byId("activity-audit").textContent = JSON.stringify(proof, null, 2);
  }
  function reset() {
    const s = examples[Number(byId("scenario").value)];
    byId("known").max = s.total;
    byId("known").value = s.known;
    byId("threshold").max = s.subset;
    byId("threshold").value = s.threshold;
    byId("comparison").value = "minimum";
    render();
  }
  function init() {
    examples.forEach((s, i) => byId("scenario").add(new Option(s.title, String(i))));
    byId("scenario").addEventListener("change", reset);
    byId("reset-counts").addEventListener("click", reset);
    byId("comparison").addEventListener("change", render);
    for (const id of ["known", "threshold"]) byId(id).addEventListener("input", render);
    reset();
  }
  async function connect(runtime) {
    await Promise.all(modules.map(async name => {
      const path = "rei0/" + name + ".py";
      const response = await fetch("./" + path, {cache: "no-store"});
      if (!response.ok) throw Error(`Could not load ${path}`);
      runtime.FS.writeFile("/home/pyodide/" + path, await response.text());
    }));
    runtime.runPython("import json, importlib; importlib.invalidate_caches(); from rei0.linked_knowledge import solve");
    reader = runtime;
    render();
  }
  return {init, connect, examples, prompt, preview, modules};
})();
if (typeof module !== "undefined") module.exports = ActivityDemo;
