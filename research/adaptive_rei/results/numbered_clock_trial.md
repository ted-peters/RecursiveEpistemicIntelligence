# Can a sentence number fix timeline citations?

The reviewer asks local Qwen about each of two timelines. In the experimental mode Qwen returns a sentence number and REI copies the sentence from the passage. The previous mode requests an exact quote. Both start from the same citation-reader output for each case. Nine new passages in three matched groups and their answer and evidence keys were committed locally before inference. Twelve prior passages provide a separate replay. These are project-authored examples.

| Measure | Fresh quote | Fresh numbered | Prior quote | Prior numbered |
|---|---:|---:|---:|---:|
| Correct known minute | 2/6 | 1/6 | 1/8 | 0/8 |
| Correct unknown | 3/3 | 2/3 | 4/4 | 4/4 |
| Both timeline judgments correct before citation validation | 3/9 | 4/9 | 1/12 | 0/12 |
| Used the keyed evidence sentence to exclude the impossible timeline | 1/6 | 1/6 | 0/8 | 4/8 |
| Correct known minute with correct judgments and keyed evidence | 1/6 | 1/6 | 0/8 | 0/8 |
| Additional review tokens | 2,641 | 2,720 | 3,647 | 3,766 |

For the earlier bell question, Qwen selected the correct sentence for both timelines but called both impossible. For the fresh lamp question it selected the corresponding sentence and correctly distinguished the two timelines. In the ambiguous gate case the numbered reader used the displayed minute alone to exclude an order, turning a correct unknown into an incorrect definite time. Evidence scoring checks the annotated sentence (or a quote within it), which measures location and can overcredit a short fragment. This trial changes prompt and output format together and does not isolate the effect of copying text.

Keep the numbered reader experimental. To regenerate the traces with the pinned Ollama model, run python3 numbered_clock_trial.py from research/adaptive_rei. The research tests cover invalid numbers, zero references, exact sentence lookup and contradictory exclusions.
