# Train REI’s first native neural network

[Open Independent REI](http://127.0.0.1:7863/) and send `/neural train`. REI builds a small neural network on your Mac using 152 built-in examples. It then compares the network with its existing arithmetic rules on 48 separate questions.

**What it learns** — The network suggests a calculation from the words in a question. For “take 14 from 90” it needs to recognize subtraction and put 90 first. REI’s calculator then evaluates the expression. Training and prediction work without Qwen or Ollama.

## Try it in Independent mode

Open **Train a local neural network**, choose **Train network**, then press **Ask REI**. Open **New wording**, **Standard wording** or **Outside scope** to compare the expected expression with each method’s prediction. **Training details** shows the network size, the number of passes through the examples and how closely the network fit them.

Choose **Try a prediction** under the result. Review the draft and press **Ask REI**. You can also start a fresh chat and send the following lines separately.

```text
/neural train
/neural combine 14 with 9
/neural take 14 from 90
/neural combine 14 and 9
/neural test
/neural reset
```

| Request | Expected result |
|---|---|
| Train | The network and rules score 38/48 and 24/48 respectively. |
| Combine 14 **with** 9 | REI suggests `14 + 9` and calculates **23**. The ordinary arithmetic rules find no match. |
| Take 14 from 90 | REI suggests `90 - 14` and calculates **76**. |
| Combine 14 **and** 9 | The network declines. Its strongest score is about 0.67, below the 0.70 cutoff. |
| Test | REI repeats the same evaluation. Repeating the test gives no new training examples. |
| Reset | REI switches off predictions in this chat until you train again. |

Use short English questions containing exactly two nonnegative whole numbers of up to six digits each. Separate the numbers and words with spaces. The limit is 96 characters and 20 words or symbols. Unknown words, a low score or an out-of-scope classification can cause a decline. **Always check which expression the network chose.** A high score can accompany an incorrect prediction.

## What the comparison showed

| Test group | Neural network | Arithmetic rules |
|---|---:|---:|
| Unfamiliar ways of asking for calculations | 19/24 | 0/24 |
| Wording the rules already support | 8/12 | 12/12 |
| Questions that should be declined | 11/12 | 12/12 |
| **Total including correct declines** | **38/48** | **24/48** |

For the 36 arithmetic prompts, the network chose the correct operation and order **27 times**, chose the wrong order once and skipped eight. The rules matched 12 and skipped 24. The test deliberately includes many phrases outside the existing grammar. These scores describe this small test set and cannot estimate general conversational ability.

Two mistakes explain why the experiment stays separate from ordinary answers.

- **“From 156 subtract 81.”** The network scored its reading at 0.927 but suggested `81 - 156`. The correct expression is `156 - 81`.
- **“Is 88 less than 112?”** The network suggested `112 - 88` for a comparison. It should have declined to choose an arithmetic operation.

The network’s score measures its preference among seven choices. A score of 0.927 does not establish a 92.7% chance of being right. A calculator can compute the wrong expression perfectly.

## What happens on your Mac

- **Training** uses a fixed set of hand-labelled examples. The program replaces the two numbers with position markers, then extracts individual words and neighboring pairs. Its 620 input features feed 16 hidden units and seven outputs, for 10,055 trainable parameters. The seven choices are addition, multiplication, subtraction in either order, division in either order, and other.
- **Learning** uses 36 passes of stochastic gradient descent and backpropagation with a fixed random seed. The best-scoring training labels improved from 19/152 to 152/152. Average cross-entropy loss fell from 1.963869 to 0.007534. These figures measure training fit. The separate table above measures performance on unseen requests.
- **Evaluation** uses 48 fixed prompts with 96 distinct numbers that never occur in training. Six duplicate training phrasings were removed before fitting. Tests verify that no training wording matches a test wording after normalizing the numbers, capitalization and final punctuation. The comparison uses the same prompts for both methods and checks the operation and operand order. The first results are preserved, including mistakes.
- **Privacy** — Only `/neural` requests use this experiment. Training excludes chat text, saved wording and saved facts. The server reads prior user commands to tell whether you activated the experiment in this chat. The trained parameters are cached in memory and can be rebuilt from the same built-in examples. Ordinary chat, saved records and lessons stay unchanged.
- **Scope** — This is a small supervised arithmetic classifier. It cannot generate open-ended text, modify its own code or learn from corrections automatically. It does not replace the language model used by other modes.

## Launch and reuse

On a Mac, open the folder containing `pyproject.toml` in your REI 1.3.0 checkout or extracted [GitHub source](https://github.com/ted-peters/RecursiveEpistemicIntelligence). Double-click `Independent-REI.command` and leave Terminal open. The first launch needs Python 3.10 or newer and may download dependencies. The neural code uses the Python standard library.

The dedicated [Independent server on 7863](http://127.0.0.1:7863/) keeps language providers disabled. In the [regular preview on 7862](http://127.0.0.1:7862/) or the [installed Adaptive app on 7861](http://127.0.0.1:7861/), select **Independent (no language model)** before sending. Persistent memory is off by default on 7861.

The project includes [REI-Arithmetic-v1.json](research/standalone_eval/REI-Arithmetic-v1.json), a trained copy of the network with its feature list, layer weights, biases, labels and threshold. The local REI server trains a separate copy on request. To use the supplied weights without training or running the server, run these commands in the project root after setup.

```sh
.venv/bin/python -m rei0.neural_checkpoint predict research/standalone_eval/REI-Arithmetic-v1.json "combine 14 with 9"
.venv/bin/python -m rei0.neural_checkpoint test research/standalone_eval/REI-Arithmetic-v1.json
```

To create a new checkpoint, choose an unused filename. The command leaves existing files intact.

```sh
.venv/bin/python -m rei0.neural_checkpoint train my-REI-model.json
```

## Reproduce the checks

```sh
.venv/bin/python -m unittest discover -s tests -p 'test_neural_*.py'
.venv/bin/python -m research.standalone_eval.neural_trial
```

The 24 focused tests include a numerical gradient check, changing training labels to verify that predictions actually change, reloading the checkpoint, and exercising browser controls. The browser script tests require Node.js.

The evaluation recorded 122 replies on each chat API, including 11 separate controls. The two APIs gave identical results. No language provider was constructed or called. The audit records classifier activity under `audit.neural` or `rei_audit.neural`. The standard model-call counter tracks language providers.
