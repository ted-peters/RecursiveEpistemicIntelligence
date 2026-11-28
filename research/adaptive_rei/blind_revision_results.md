# Blind evidence revision comparison

Both direct models outscored the frozen recursive REI prose pipeline using the same underlying model. A separate AI author supplied 12 matched scenarios, gold answers and reference evidence graphs without access to the repository or earlier tests. Each pair had two different warranted answers. Eight passages warranted each of yes, no and uncertain. No system was tuned on these cases.

| Method and input | Correct /24 | Complete pairs /12 | Missing verdicts /24 | Definite answers on inconclusive passages /8 | Reported model tokens |
|---|---:|---:|---:|---:|---:|
| Direct Llama 3.2 1B, prose | 13 | 2 | 0 | 8 | 3,689 |
| Recursive REI with Llama, prose | 0 | 0 | 24 | 0 | 26,207 |
| Direct Qwen3 4B Instruct, prose | 18 | 7 | 0 | 3 | 3,294 |
| Recursive REI with Qwen, prose | 13 | 3 | 4 | 7 | 11,249 |
| Recursive evaluator, author-supplied records | 24 | 12 | 0 | 0 | 0 at evaluation |
| Flat evaluator, same supplied records | 16 | 4 | 0 | 8 | 0 at evaluation |

The author encoded evidence direction, strength, prerequisites and source invalidations for the structured diagnostic. This gives substantial interpretive help. Authoring effort is excluded from the token column. The flat evaluator ignores dependencies and source invalidations. The diagnostic measures the value of respecting those relations once supplied.

For example, a camera saw parcel 218 on a scale, but its ownership record was torn. Direct Qwen answered uncertain about Lin's parcel. Qwen's REI extractor encoded the sighting as support without requiring proof of ownership, so the evaluator substantiated yes. Llama returned 23 invalid extractions and one unsuccessful extraction request after a retry. A missing verdict counts as incorrect and is separate from an uncertain verdict. Token totals count reported successful calls and exclude failed attempts.

Both prose arms received the exact same question and passage, temperature zero and seed 42. Direct models used the existing evidence-aware single-pass prompt with a constrained answer field. Recursive REI used its existing graph extraction prompt, validity checks, budgets and evaluator. These are static paired passages, not a persistent multi-turn memory test. Twelve authored scenarios and two local models cannot establish a ranking across AI systems.

Reproduce from research/adaptive_rei using blind_revision_trial.py with llama3.2:1b or qwen3:4b-instruct, then pass the saved JSON files to blind_revision_score.py.
