# Adaptive REI 1.3.0

**Run REI without a language model.** Independent mode can calculate, reason about supplied facts, clarify a request and replan a delivery when a load or destination changes. It explains what it could establish and can decline unsupported tasks. For more open-ended writing and inquiry, Adaptive mode can still use a local model through Ollama.

[Try the browser demo](https://huggingface.co/spaces/tedpeters/RecursiveEpistemicIntelligence) · [Run REI on your computer](STANDALONE_AI.md) · [Release notes](RELEASE_NOTES.md)

## Choose how to run REI

| Goal | Start here | What to try |
|---|---|---|
| Try arithmetic and evidence in the browser | [Hugging Face Space](https://huggingface.co/spaces/tedpeters/RecursiveEpistemicIntelligence) | Calculate 19 + 5 and 3 × 2. Ask to divide the results and choose their order. |
| Use the full Independent app on a Mac | Open [Independent-REI.command](Independent-REI.command) in the project folder, then [open port 7863](http://127.0.0.1:7863/) | Send `/help`. No Ollama or Qwen required. |
| Run Independent in Docker | `docker compose -f compose.independent.yaml up --build` | Open [port 7863](http://127.0.0.1:7863/). No model download. |
| Use Adaptive with optional local generation | Open [scripts/Start-REI.command](scripts/Start-REI.command) on Mac or use `docker compose up --build` | Open [port 7861](http://127.0.0.1:7861/). The default language model is Qwen3 4B Instruct. |

For an existing Mac installation, see [updating REI](STANDALONE_AI.md#updating-rei-on-a-mac). The public browser demo runs selected Python features locally. Full chat and saved memory run on your own computer.

## Explore the new features

- [Work without Qwen](REI-Independent-Mode.md). Give REI two inventory counts, ask about their total, then change one count and ask again.
- [Teach REI wording](REI-Language-Learning.md), [put answers into sentences](REI-Language-Generation.md) and [test a lesson](REI-Self-Experiments.md) against synthetic examples.
- [Train a small arithmetic classifier](REI-Native-Neural.md) with `/neural train`. Send `/neural learn` to [inspect the mistakes and generated lessons](REI-Uncertainty-Learning.md). Try `/neural learn: What number is 12 less than 75?` for **63**.
- Compare [two networks](REI-Controlled-Improvement.md), [check operation and order](REI-Intent-Verification.md) and [clarify ambiguous requests](REI-Adaptive-Verification.md).

The experimental classifier uses fixed, labelled arithmetic examples and runs only on request. On 96 fresh requests the new checked candidate improved from 77 to 78 correct first replies, including 48 correct decisions to withhold a calculation. It solved 30 of 48 calculations and skipped the remaining 18. These results are specific to this test. The classifier is separate from ordinary answers and general language generation.

## About the project

REI is a Python research project for reasoning with evidence. Its starting question is philosophical: when one reason depends on another, how far should an inquiry go? The REI-1.0 engine represents claims, sources, and reasons in a graph. It can ask bounded follow-up questions, track which evidence supports or challenges a claim, and revise an assessment when evidence changes.

## Try the graph

From the repository root, run these commands in a Python environment. The package supports Python 3.10 and later. Use Python 3.13 to reproduce the archived report checks used by CI.

```sh
python -m pip install .
python -m examples.quick_example
```

The example asks whether a lamp is lit. Initially the graph reports `NEITHER`. After a scripted reviewer accepts the sensor reading and its connection to the claim, the graph reports `SUPPORT_ONLY`. This example runs locally without a model download or API key. [Example source](examples/quick_example.py)

| Evidence state | What the graph has recorded for the claim |
|---|---|
| `NEITHER` | No admissible evidence on either side |
| `SUPPORT_ONLY` | Admissible evidence for the claim only |
| `ATTACK_ONLY` | Admissible evidence against the claim only |
| `BOTH` | Admissible evidence on both sides |

These states describe the reviewed record. The quality of an assessment depends on the sources and the review. For the interactive examples with fictional evidence and simulated approvals, see the [Gradio demo](space/) or the [static demo](space-static/).

## What has been tested?

**Challenge 5** provides public tasks, a study protocol, and evaluation code. Its synthetic runs exercise the evaluation pipeline. The tasks have circulated publicly, which limits their use as a blind holdout. [Challenge 5 materials](research/challenge5/)

**Challenge 6** ran four methods on the same six hand-authored questions using a pinned Qwen3 4B model through llama.cpp. Failures count in the scores.

| Method | Correct | Reported tokens |
|---|---:|---:|
| Single pass | 2/6 | 1,545 |
| Self-critique | 4/6 | 7,568 |
| Fixed-depth inquiry | 1/6 | 5,222 |
| REI graph-guided inquiry | 3/6 | 7,972 |

Self-critique led this pilot. The small public sample and differing token use limit what it can establish about general model performance. [Challenge 6 results, failures, and reproduction details](research/challenge6/ACTUAL_RESULTS.md)

**Adaptive REI experiments** explore when a second review or a deterministic rule improves an answer. In one Qwen3 4B comparison on 240 BoolQ questions, budgeted review scored 189/240 using 43,392 tokens. The single-pass prompt scored 159/240 using 50,246 tokens. On 18 targeted controls in that same run, single pass scored 18/18 and budgeted review scored 17/18. These scores apply to those prompts, questions, and model. Later work tests whether REI can identify the relevant observation and preserve its timing when extracting evidence from prose. [Paired benchmark report](research/adaptive_rei/review_overlap_results.md)

An earlier clock-reading experiment compared two ways of citing evidence. Both readers got 7 of 21 exact answers. The sentence-citation reader covered all required evidence on 12 of 14 determinate passages, but correctly returned unknown on 0 of 7 ambiguous passages. It remains optional. [Scores and reproduction instructions](research/adaptive_rei/results/action_citation_trial.md)

## Development and research materials

- Explore the [engine](rei0/), [original REI-1.0 guide](docs/REI_1.0_ORIGINAL_README.md), and [design blueprint](docs/REI_Master_Blueprint_v1.md).
- Run the regression suite from the repository root with `python -m unittest discover -s tests -v`. The [research status notes](docs/RESEARCH_STATUS.md) explain the Python-version sensitivity of the archived checks.
- See the [contribution guide](CONTRIBUTING.md), [publishing guide](PUBLISHING_GUIDE.md), and [MIT license](LICENSE).
