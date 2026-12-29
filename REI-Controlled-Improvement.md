# Let REI train a second network and check its work

**Version 1 stays in use.** The candidate got seven more questions right on a separate test, but introduced a new subtraction error. You can inspect both versions side by side in Independent mode. The experiment runs on your Mac without Qwen or Ollama.

## Try it in a fresh chat

On a Mac, open the folder containing `pyproject.toml` in your REI 1.3.0 checkout or extracted [GitHub source](https://github.com/ted-peters/RecursiveEpistemicIntelligence). Double-click `Independent-REI.command` and leave Terminal open. The first launch needs Python 3.10 or newer and may download dependencies. Open [Independent REI](http://127.0.0.1:7863/) in a new tab. This server runs without Qwen or Ollama.

In the [regular preview on 7862](http://127.0.0.1:7862/) or the [installed Adaptive app on 7861](http://127.0.0.1:7861/), select **Independent (no language model)** before sending. Persistent memory is off by default on 7861.

1. Open **Train a local neural network** and choose **Train network**. Press **Ask REI** to send the draft.
2. Choose **Improve network** and press **Ask REI** again. Open **Why this candidate is on hold** to see which check failed.
3. Expand **Practice only · 15 generated examples** to trace each new lesson back to an earlier mistake. **Fixed · 9** and **Regressions · 2** show changes on the separate test.
4. Choose **Compare versions** to see a corrected subtraction or **Inspect new error** to reproduce the mistake that blocked promotion. Each button fills in an editable draft. Press **Ask REI** to run it.

You can also send these lines one at a time in the same chat.

```text
/neural train
/neural improve
/neural compare: From 156 subtract 81.
/neural compare: Take 724 out of 1155.
/neural test
/neural reset
```

Use `/neural compare` alone for the first example. Include the colon when supplying your own wording. Regular `/neural` predictions still use version 1. The test command repeats its original check, where it scored 38/48 and the arithmetic rules scored 24/48. Reset switches both networks off in this chat. Training again starts over.

## What changed

| Request | Version 1 | Candidate | Expected |
|---|---|---|---|
| From 156 subtract 81. | 81 − 156 = −75 | 156 − 81 = 75 | 75 |
| Starting from 571 subtract 1423. | 1423 − 571 = 852 | 571 − 1423 = −852 | −852 |
| Take 724 out of 1155. | Declined | 724 − 1155 = −431 | 1155 − 724 = 431 |

The first request was part of practice. The next two came from the separate test. The network chooses an expression and a calculator evaluates it. Even a correct calculation can answer the wrong question.

| Separate test | Version 1 | Candidate |
|---|---:|---:|
| Standard requests | 7/12 | 11/12 |
| Other ways to ask | 17/36 | 19/36 |
| Correctly declined requests outside scope | 22/24 | 23/24 |
| **Total** | **46/72 (63.9%)** | **53/72 (73.6%)** |

On the 48 solvable questions, correct expressions rose from 24 to 30 and skipped calculations fell from 22 to 17. Across all 72 requests, wrong suggestions fell from four to two. The two regressions were previously correct answers that the candidate skipped. The reversed subtraction was a separate issue. Version 1 had already missed that question by declining. Both networks also proposed a calculation for “Please do not subtract 1088 from 1578.”

## How the learning cycle works

REI starts with 152 labelled examples. The 48 questions from the [first network experiment](REI-Native-Neural.md) now serve as practice. For each mistake, REI takes the correct operation and order, or the instruction to decline, from the answer key. It uses simple wording templates and different numbers to generate a lesson. For example, “From 156 subtract 81” led to “from 6 subtract 2 please”.

Each round copies the previous weights by feature name, trains on all accumulated lessons and checks all 48 practice questions again. The next round targets the mistakes that remain or have just appeared. The limits are three rounds and 32 additions per round.

| Round | Added lessons | Training passes | Practice before | Practice after |
|---|---:|---:|---:|---:|
| 1 | 10 | 2 | 38/48 | 43/48 |
| 2 | 5 | 4 | 43/48 | 48/48 |

Practice stopped after two rounds with 167 lessons. The candidate and [decision rules](research/standalone_eval/SUCCESSOR_PROTOCOL.md) were fixed before scoring the separate questions. Those questions used 144 distinct new numbers and different wording, even after removing number values, capitalization and final punctuation.

Eligibility requires a higher overall score, no increase in wrong suggestions and no new wrong suggestion, no drop in any test group, and no loss of previously correct practice answers. The candidate passed three of four checks. Even a passing result only qualifies a model for review.

Repeating the command reproduces this experiment. It provides no new independent evidence. Training uses built-in material only. REI reads earlier user commands to track what you enabled, excludes chat and saved facts from training, and never trains in the background, rewrites its code or installs a candidate. Ordinary chat remains unchanged.

## Reproduce the result

After setup, run these commands from the project root. Use a new filename for the candidate. The first command refuses to overwrite a file and prints the comparison report.

```sh
.venv/bin/python -m rei0.neural_checkpoint improve my-candidate.json
.venv/bin/python -m research.standalone_eval.successor_trial
.venv/bin/python -m unittest discover -s tests -p 'test_successor_*.py'
```

The project includes [version 1](research/standalone_eval/REI-Arithmetic-v1.json), the [candidate](research/standalone_eval/REI-Arithmetic-candidate.json) and the [full comparison](research/standalone_eval/REI-Successor-Report.json). The comparison records every generated example and every test result. The 25 focused tests passed, including browser interface tests that require Node.js.

[Check intent and number order](REI-Intent-Verification.md) to see how a separate wording check handles opposite directions and negated requests.
