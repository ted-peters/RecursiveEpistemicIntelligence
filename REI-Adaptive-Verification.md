# When REI needs to ask which calculation you mean

**“Subtract 55 and 91”** leaves the starting number unclear. In the new experiment, REI asks which number to start with. Choose `55 - 91` for **−36** or `91 - 55` for **36**. It waits for your choice before calculating.

The adaptive check is **eligible for review**. It uses the same arithmetic network as the [previous intent experiment](REI-Intent-Verification.md) and recognizes more ways to express a request. Ordinary answers and the default neural network are unchanged.

## Start on your Mac

On a Mac, open the folder containing `pyproject.toml` in your REI 1.3.0 checkout or extracted [GitHub source](https://github.com/ted-peters/RecursiveEpistemicIntelligence). Double-click `Independent-REI.command` and leave Terminal open. The first launch needs Python 3.10 or newer and may download dependencies.

Open [Independent REI](http://127.0.0.1:7863/) in a new tab. This server runs without Qwen or Ollama. In the [regular preview on 7862](http://127.0.0.1:7862/) or the [installed Adaptive app on 7861](http://127.0.0.1:7861/), select **Independent (no language model)** before sending. Persistent memory is off by default on 7861.

1. Expand **Train a local neural network**. Choose **Train network**, then press **Ask REI**. Every button fills an editable draft. Press **Ask REI** each time to send it.
2. Choose **Ask about order**. Select **91 - 55** and send the selection. REI shows **36**. Choose **Cancel** instead to leave both alternatives uncomputed.
3. Use **Try new wording** to edit a request. Use **Adaptive check** to see the evaluation, including **Inspect the 12 earlier blocked calculations** and **Compare the checks by question type**.

You can also send these commands one at a time in the same conversation.

```text
/neural train
/neural adapt: Subtract 55 and 91.
/neural choose: 2
/neural adapt: What do you get for 37905 minus 62950?
/neural adapt: Add or multiply 8 and 5.
/neural choose: 1
/neural adapt: Divide 8 and 24.
/neural choose: cancel
/neural adapt: Do not subtract 55 and 91.
/neural adapt
/neural reset
```

The first choice gives **36**. The longer subtraction gives **−25,045**. The addition choice gives **13**. Cancellation and the negative instruction give no calculated answer.

A selection is valid only as the next reply to a matching question. A different message, invalid choice, reset or cancellation closes it. Send the original request again if you change your mind. For an order choice, the first expression follows the number order in the request. For addition versus multiplication, the expressions follow the named operations. A selection is explicit user input and never counts as a correct model prediction.

## What improved

The earlier strict check could miss a calculation inside phrases like “What do I get for …?” The adaptive check examines that wording and the roles of both numbers. It can accept a suggestion only if the network and a complete recognized sentence agree. It never supplies a missing prediction or reverses an expression on its own.

On the 216 earlier practice questions, correct responses rose from 189 to 201. The adaptive check recovered all 12 previously blocked correct expressions without losing a previously correct response. Those examples helped shape the change, so they are excluded from the fresh test.

### First replies to 96 independent requests

| Method | Right calculations / 48 | Correctly withheld / 48 | Total right / 96 | Wrong suggestions | Skipped solvable |
|---|---:|---:|---:|---:|---:|
| Network alone | 37 | 47 | 84 | 3 | 9 |
| Strict check | 20 | 48 | 68 | 0 | 28 |
| Adaptive check | **30** | **48** | **78** | **0** | **18** |

The adaptive check accepted five more subtractions, three more divisions and two more additions or multiplications than the strict check. It blocked all three wrong network suggestions and seven correct ones. Three of the 48 appropriate decisions to withhold a calculation were clarification questions. Follow-up answers did not affect the scores.

**The main limitation is coverage.** The network skipped nine solvable requests and misread two. The adaptive check also withheld seven correct proposals. That leaves 18 of 48 calculations unanswered. Zero wrong suggestions on this small test cannot establish correctness on other wording. Use short English requests with two nonnegative whole numbers of up to six digits, separated from the words by spaces. The limits are 20 words or symbols and 96 characters. Clarification currently covers selected subtraction or division order questions and choices between addition and multiplication.

## Reproduce the evaluation

The [decision rules](research/standalone_eval/ADAPT_PROTOCOL.md) and checker were fixed before scoring the 96 new questions. Their wording differs from all 353 training and 216 practice examples after normalizing numbers, spaces, case and terminal punctuation. All 192 test operands are new. The test checks exact expressions, including direction. Repeating it uses the same data.

The candidate passed all five review criteria. It improved the total, gave no wrong suggestions, maintained or improved every group, preserved prior correct practice responses and recovered earlier blocked answers. Eligibility leaves adoption as a separate decision. Training excludes your chat text and saved data. The program uses the current conversation to determine whether you enabled the experiment and which choices are pending.

From the project root after setup, run the following commands. The first uses the existing [network weights](research/standalone_eval/REI-Arithmetic-intent.json). The second reproduces the [complete report](research/standalone_eval/REI-Adaptive-Report.json). The third checks both HTTP interfaces. The final command runs the 21 focused tests, including five interface tests that require Node.js.

```sh
.venv/bin/python -m rei0.neural_checkpoint adapt research/standalone_eval/REI-Arithmetic-intent.json "Take 724 out of 1155."
.venv/bin/python -m rei0.neural_checkpoint adapt-report
.venv/bin/python -m research.standalone_eval.adapt_trial
.venv/bin/python -m unittest discover -s tests -p 'test_adapt_*.py'
```

[Learn from missed calculations](REI-Uncertainty-Learning.md) to see the separate lessons for missing, misread and blocked expressions.
