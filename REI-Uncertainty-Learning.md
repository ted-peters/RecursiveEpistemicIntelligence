# How REI learns from missed calculations

Independent REI now distinguishes three reasons it missed a calculation, generates practice questions for each reason and retrains a separate arithmetic network. You can inspect each lesson and try your own wording. This experiment runs locally without Qwen or Ollama. It uses built-in questions with known answers. Your messages and saved facts never become training examples.

**The practical result is one additional calculation solved on 96 new requests.** All 18 targeted practice questions were recovered. On new requests, the checked candidate solved 30 of 48 calculations and correctly withheld all 48 others. The earlier version solved 29 of those same 48 calculations. Both offered zero wrong calculations on this test. The change is eligible for review and stays opt-in.

## Try it on your Mac

On a Mac, open the folder containing `pyproject.toml` in your REI 1.3.0 checkout or extracted [GitHub source](https://github.com/ted-peters/RecursiveEpistemicIntelligence). Double-click `Independent-REI.command` and leave Terminal open. The first launch needs Python 3.10 or newer and may download dependencies. Open [Independent REI](http://127.0.0.1:7863/) in a new tab. This server runs without Qwen or Ollama.

In the [regular preview on 7862](http://127.0.0.1:7862/) or the [installed Adaptive app on 7861](http://127.0.0.1:7861/), select **Independent (no language model)** before sending. Persistent memory is off by default on 7861.

1. Expand **Train a local neural network**. Choose **Train network** and press **Ask REI**.
2. Choose **Learn from misses** and press **Ask REI** again. Open any group to see the original question, the old prediction, the correct expression and the generated examples.
3. Open **What did retraining change?** to compare the effects of the network and the wording check. **Compare the checks by question type** shows which groups improved.
4. Choose **Try a lesson**. Edit the question or send it as written. REI should show **75 − 12 = 63**.

You can also send these lines one at a time in the same Independent conversation.

```text
/neural train
/neural learn
/neural learn: What number is 12 less than 75?
/neural learn: If 4 boxes hold 36 items equally how many items are in each box?
/neural learn: If a store had 51 items and sold 29 of them how many are left?
/neural learn: Do not subtract 55 and 91.
/neural learn: Subtract 55 and 91.
/neural choose: 2
/neural reset
```

Expect **63**, **9 items per box** and **22 items left**. The negative instruction produces no calculation. The last subtraction asks for the starting number. Choosing option 2 gives **91 − 55 = 36**. Send `/neural choose: cancel` to leave both options uncomputed. A choice is valid only immediately after the matching question. Reset ends the experiment in that conversation.

## How learning works

REI compares the [previous adaptive check](REI-Adaptive-Verification.md) and its underlying prediction with reference expressions for previously missed calculations. A skipped question by itself cannot establish the intended answer. The references supply the operation and which number goes first.

| What happened on a labelled request | Cases | New lessons | How REI practises |
|---|---:|---:|---|
| The network supplied no expression | 9 | 45 | Vary the phrasing, nouns and verbs while preserving the operation |
| The network suggested a different operation | 2 | 12 | Pair easily confused operations, such as a shared total versus an amount in each box |
| The check blocked a correct expression | 7 | 21 | Pair alternate requests with instructions to avoid calculation |
| **Total** | **18** | **78** | **All 18 corrected in practice** |

The generator uses hand-written transformations. It keeps distinct word patterns and excludes exact repeats of prior training and practice questions after replacing numbers with placeholders. The network trains for four passes on 353 earlier examples plus 78 generated ones. Four was the shortest of the tested runs (1, 2, 4, 6, 8, 12 and 16 passes) to reach 303/312 on development questions without losing any previously correct answer.

The resulting classifier has 16,519 parameters. It predicts the operation and number order. A separate wording check must confirm the exact expression before the calculator runs. The check cannot fill in a missing prediction or fix a reversed answer. This is a focused arithmetic experiment. It does not train a general language model or change ordinary chat.

## How much transferred to new questions?

The [review conditions](research/standalone_eval/UNCERTAINTY_PROTOCOL.md) were recorded before scoring. The training procedure, wording checks and weights were frozen before evaluating the 96 new requests. All 192 operands and all normalized sentence patterns differ from training and practice. Related sentence structures can still occur. Only the first response counts. Repeating the test or selecting an option adds no independent evidence.

| Change from the previous version | Correct in practice / 312 | Correct on new requests / 96 | New calculations solved / 48 |
|---|---:|---:|---:|
| Previous version | 279 | 77 | 29 |
| Wording check only | 286 | 77 | 29 |
| Retrained network only | 285 | 77 | 29 |
| **Both changes** | **303** | **78** | **30** |

The extra success asked how many items a store had left after a sale. The candidate solved 10 of 16 subtractions, 10 of 16 divisions and 10 of 16 additions or multiplications. It correctly withheld 16 negations, 16 comparisons and 16 unclear requests, including four clarification questions. It met all five review conditions. A one-question improvement on this small set gives limited evidence of broader progress.

**Why keep checking?** The new network alone proposed 38 correct calculations and made four wrong suggestions, all on requests to avoid calculating. The check stopped all four, but also withheld eight correct proposals. The network made no proposal for another ten solvable requests. Other wording may still produce a wrong answer.

## Reproduce the result

The project contains [the weights](research/standalone_eval/REI-Arithmetic-learning.json), [every lesson and scored response](research/standalone_eval/REI-Learning-Report.json) and [the two-API trial](research/standalone_eval/uncertainty_trial.py). Run these commands in the project directory after setup. The second creates a separate checkpoint and prints the report. Use an unused file name. The interface tests require Node.js.

```sh
.venv/bin/python -m rei0.neural_checkpoint learned research/standalone_eval/REI-Arithmetic-learning.json "What number is 12 less than 75?"
.venv/bin/python -m rei0.neural_checkpoint learn replay.json
.venv/bin/python -m research.standalone_eval.uncertainty_trial
.venv/bin/python -m unittest discover -s tests -p 'test_uncertainty_*.py'
```

Use short English requests with two nonnegative whole numbers of up to six digits each, separated from the words by spaces. The classifier accepts at most 20 words or symbols and 96 characters. It does not handle arbitrary units, rounding, multi-step reasoning or open-ended conversation.
