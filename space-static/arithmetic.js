"use strict";

const ArithmeticDemo = (() => {
  const byId = id => document.getElementById("math-" + id);
  const readable = {"+": "+", "-": "−", "*": "×", "/": "÷"};
  const operand = text => /^-|\//.test(text) ? "(" + text + ")" : text;
  const equation = step => [operand(step.left), readable[step.operator], operand(step.right), "=", step.value].join(" ");
  let engine;

  function render(order = "") {
    const fields = ["first", "second", "request"];
    const output = byId("answer");
    const options = byId("choices");
    const trace = byId("trace");
    const message = byId("message");
    options.replaceChildren();
    output.textContent = "";
    trace.hidden = true;
    byId("steps").replaceChildren();
    if (!engine) return;
    try {
      for (const name of fields) engine.globals.set("rei_" + name, byId(name).value);
      engine.globals.set("rei_order", order);
      const report = JSON.parse(engine.runPython(
        "json.dumps(compare(rei_first, rei_second, rei_request, rei_order))"));
      if (report.error) {
        message.textContent = report.error;
        return;
      }
      report.steps.forEach((step, index) => {
        const tile = document.createElement("div");
        const name = document.createElement("span");
        name.textContent = index ? "Second result" : "First result";
        const text = document.createElement("strong");
        text.textContent = equation(step);
        tile.append(name, text);
        byId("steps").append(tile);
      });
      byId("audit").textContent = JSON.stringify(report, null, 2);
      trace.hidden = false;
      if (report.choices) {
        message.textContent = report.response.value;
        const values = report.steps.map(step => operand(step.value));
        report.choices.forEach((choice, i) => {
          const button = document.createElement("button");
          button.type = "button";
          button.textContent = [values[i], readable[report.response.operator], values[1 - i]].join(" ");
          button.setAttribute("aria-label", button.textContent + " (" + choice + ")");
          button.addEventListener("click", () => {render(choice); byId("again")?.focus();});
          options.append(button);
        });
      } else {
        message.textContent = report.selection
          ? "You chose " + report.selection + "."
          : "The order makes no difference for this operation.";
        output.textContent = equation(report.answer);
        if (report.selection) {
          const button = document.createElement("button");
          button.type = "button";
          button.id = "math-again";
          button.textContent = "Choose again";
          button.addEventListener("click", () => {render(); options.firstChild?.focus();});
          options.append(button);
        }
      }
    } catch (error) {
      message.textContent = "The calculation could not run. Check the inputs or reload this page.";
      console.error("Arithmetic demo failed", error);
    }
  }

  async function connect(runtime) {
    await Promise.all(["rei0/arithmetic.py", "rei0/quantities.py", "arithmetic_demo.py"].map(async path => {
      const response = await fetch("./" + path, {cache: "no-store"});
      if (!response.ok) throw Error("Could not load " + path);
      runtime.FS.writeFile("/home/pyodide/" + path, await response.text());
    }));
    runtime.runPython("import json, importlib; importlib.invalidate_caches(); from arithmetic_demo import compare");
    engine = runtime;
    byId("form").addEventListener("submit", event => {event.preventDefault(); render();});
    byId("request").addEventListener("change", () => render());
    byId("reset").addEventListener("click", () => {
      byId("form").reset();
      render();
    });
    for (const name of ["first", "second"]) {
      byId(name).addEventListener("input", () => {
        byId("choices").replaceChildren();
        byId("steps").replaceChildren();
        byId("answer").textContent = "";
        byId("message").textContent = "Choose Run example to recalculate both results.";
        byId("trace").hidden = true;
      });
    }
    byId("controls").disabled = false;
    render();
  }
  return {connect};
})();
if (typeof module !== "undefined") module.exports = ArithmeticDemo;
