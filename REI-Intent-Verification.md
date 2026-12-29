# Check what a calculation request means

The new network recognized more requests than either earlier version. A separate wording check stopped both of its wrong suggestions on 96 fresh questions. It also stopped 12 correct calculations. **The candidate is on hold.** You can try it in Independent mode while version 1 remains the default for neural predictions.

## Try it in a new conversation

On a Mac, open the folder containing `pyproject.toml` in your REI 1.3.0 checkout or extracted [GitHub source](https://github.com/ted-peters/RecursiveEpistemicIntelligence). Double-click `Independent-REI.command` and leave Terminal open. The first launch needs Python 3.10 or newer and may download dependencies. Open [Independent REI](http://127.0.0.1:7863/) in a new tab. This server runs without Qwen or Ollama.

In the [regular preview on 7862](http://127.0.0.1:7862/) or the [installed Adaptive app on 7861](http://127.0.0.1:7861/), select **Independent (no language model)** before sending. Persistent memory is off by default on 7861.

1. Expand **Train a local neural network** and choose **Train network**. Press **Ask REI** to send the draft.
2. Choose **Verify intent** and press **Ask REI**. Open **Why this candidate is on hold** and **Compare with both earlier networks**. Expand **Skipped calculations** for the wording the check could not confirm.
3. Choose **Check a request** to try a subtraction. Edit the text after the colon if you like. Press **Ask REI**, then choose **Try a negation** and send that draft.

You can also send these commands one at a time in the same chat.

```text
/neural train
/neural verify
/neural verify: Take 724 out of 1155.
/neural verify: Please do not subtract 1088 from 1578.
/neural verify: Divide 9 by 54.
/neural verify: Divide 9 into 54.
/neural verify: Subtract 55 and 91.
/neural reset
```

| Wording | What to expect |
|---|---|
| Take 724 out of 1155. | The second number is the starting amount. REI gives **1155 − 724 = 431**. |
| Please do not subtract 1088 from 1578. | REI declines and leaves the numbers uncomputed. |
| Divide 9 **by** 54. | The first number is the dividend. REI gives **9 / 54 = 1/6**. |
| Divide 9 **into** 54. | The second number is the dividend. REI gives **54 / 9 = 6**. |
| Subtract 55 and 91. | The order is unclear. REI asks for the operation in an explicit order. |

After training, you can go straight to `/neural verify: your request`. A single check needs no test answers. Without the colon, `/neural verify` reproduces the comparison. Both commands build the candidate on demand. The earlier `/neural improve` and `/neural compare` experiment remains available separately. Reset ends neural access in this conversation.

## What the check does

The network proposes an operation and assigns the two numbers to their roles. It can decline if the wording is unfamiliar or its highest score falls below 0.70. The score measures the network’s preference among seven possible labels.

A separate set of rules checks the full wording. It can reject a negation, a comparison, an unclear order, a zero divisor or a disagreement with the network. A checked request goes to the calculator only when both readings agree. The check can never invent an answer, fill in a missing prediction or swap the numbers to rescue a mistake.

Use short English requests with two nonnegative whole numbers of up to six digits each. Separate words and numbers with spaces. The limit is 20 words or symbols and 96 characters. The experiment has limited vocabulary and grammar. A decline can mean that the system did not recognize a clear question.

## Results on 96 new questions

| Reading | Right calculations / 48 | Right declines / 48 | Total right / 96 | Wrong suggestions | Skipped calculations |
|---|---:|---:|---:|---:|---:|
| Version 1 | 26 | 43 | 69 | 6 | 21 |
| Previous candidate | 28 | 45 | 73 | 4 | 19 |
| New network alone | 36 | 46 | 82 | 2 | 12 |
| **New network with check** | **24** | **48** | **72** | **0** | **24** |

The checked system answered half of the solvable questions. Every calculation it returned on this test was correct. The test is too small and specialized to guarantee correct answers on other requests.

- **Error prevented.** “Can you tell me if 58210 is more than 60385?” asks for a comparison. The network proposed adding the two numbers. The check declined.
- **Correct answer lost.** “What do you get for 37905 minus 62950?” produced the right subtraction. The check could not recognize the sentence and blocked it.
- **Where coverage fell.** Checking reduced correct subtraction responses from 12 to 7, division from 11 to 7 and addition or multiplication from 13 to 10. Each group had 16 questions.

The [review rules](research/standalone_eval/INTENT_PROTOCOL.md) required a higher total than both earlier networks, no wrong suggestions, no lower group scores and no loss of previously correct practice answers. The candidate passed the error and practice checks. It missed the overall and group targets. Neither an eligible result nor a hold automatically installs weights.

## How to reproduce the experiment

The previous candidate kept 167 lessons. This experiment added 186 labelled examples, including 34 pairs that differ only by “do not”. Training started with the previous weights and ran 18 passes over all 353 lessons. The two earlier tests became 120 practice questions. The checked candidate got 117 right on those, including every answer previously correct under either earlier network.

Training and wording checks were fixed before scoring the 96 independently written questions. All 192 numbers were new, and no wording repeated after normalizing numbers, case, whitespace and final punctuation. Replaying the experiment gives the same evidence. Training excludes private chat, saved facts and user lessons. The experiment runs without Qwen or Ollama. This experiment leaves ordinary chat responses unchanged.

From the project root after setup, run the following commands. Choose a new filename for the first command. It refuses to overwrite an existing file.

```sh
.venv/bin/python -m rei0.neural_checkpoint verify my-intent.json
.venv/bin/python -m rei0.neural_checkpoint check my-intent.json "Divide 9 into 54."
.venv/bin/python -m research.standalone_eval.intent_trial
.venv/bin/python -m unittest discover -s tests -p 'test_intent_*.py'
```

The [weights](research/standalone_eval/REI-Arithmetic-intent.json) contain the neural network alone. Use `check` to apply the separate wording rules as well. The [report](research/standalone_eval/REI-Intent-Report.json) includes all four readings for each question. The trial independently replays training and checks both chat interfaces. All 21 focused tests passed, including the interface tests that require Node.js.

[Try adaptive verification](REI-Adaptive-Verification.md) to see how REI checks more sentence forms and asks which calculation you mean.
