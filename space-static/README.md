---
title: REI 1.3.0 — Arithmetic and Evidence
emoji: 🧠
colorFrom: green
colorTo: blue
sdk: static
app_file: index.html
license: mit
tags:
  - explainable-ai
  - reasoning
  - epistemology
  - interactive
---

# Recursive Epistemic Intelligence 1.3.0

**Which result comes first?** Try 19 + 5 and 3 × 2, then ask REI to divide the results. REI asks which order you mean. Choose 24 ÷ 6 for **4** or 6 ÷ 24 for **0.25**. Change the follow-up to “Add them” and REI can answer immediately. You can edit either calculation or inspect the steps. Independent mode’s Python arithmetic rules run in your browser.

**Who knew?** Eight volunteers packed boxes. Three worked at the front table. If six knew when a truck was due, at least one of those three must have known. Move the slider from six to five and see why the answer changes to UNKNOWN. Try the hiking and choir examples to explore other descriptions of a subgroup.

**How does a claim change?** Follow six stages of a fictional investigation as supporting and opposing reports arrive and approvals change. Inspect the evidence graph and its audit at each stage.

## How it runs

The subgroup preview works immediately. Once [Pyodide](https://pyodide.org/) loads from the public CDN, REI’s Python code runs all three activities. The demo uses fictional evidence, keeps calculations in the current page and makes no language model calls. It does not run the full desktop chat or train a network.

The [GitHub project](https://github.com/ted-peters/RecursiveEpistemicIntelligence) includes [Independent mode](https://github.com/ted-peters/RecursiveEpistemicIntelligence/blob/main/REI-Independent-Mode.md) for local tasks without Qwen, [optional arithmetic training](https://github.com/ted-peters/RecursiveEpistemicIntelligence/blob/main/REI-Uncertainty-Learning.md) and [desktop chat with Qwen](https://github.com/ted-peters/RecursiveEpistemicIntelligence/blob/main/STANDALONE_AI.md).
