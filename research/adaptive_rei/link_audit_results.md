# Does an explicit applicability check beat direct Qwen?

The proposed milestone requires more correctly solved pairs **and** fewer definite errors on inconclusive cases than direct Qwen on fresh evidence-revision scenarios. The new experimental mode met only the first criterion.

| Set and method | Correct passages /24 | Complete pairs /12 | Definite errors on inconclusive cases /8 | Model tokens |
|---|---:|---:|---:|---:|
| PR 80 cases, direct Qwen | 18 | 7 | 3 | 3,294 |
| PR 80 cases, original recursive REI (saved) | 13 | 3 | 7 | 11,249 |
| PR 80 cases, new audit | 19 | 8 | 3 | 8,320 |
| New holdout, direct Qwen | 15 | 3 | 5 | 3,550 |
| New holdout, new audit | 15 | 4 | 5 | 8,619 |

A separate AI author produced 12 fresh pairs without project files, prompts or results. Each version of a pair went to each arm independently. The input contained only the question and prose. Both arms used the same Qwen3 4B Instruct digest, temperature 0 and seed 42. The baseline reused PR 80's direct prompt and structured answer field. The candidate selected a passage line, described the observation, checked its applicability, and supplied a status and direction. A missing or disputed link blocks the directional evidence in the existing evaluator. The selected citation is auditable, but an in-range citation can still support an erroneous conclusion. Both arms returned all 24 fresh verdicts.

On the May Court branch collection case, a dispatcher marked the job complete at assignment and a newsletter copied the entry. Direct Qwen said yes. The audit said no, treating the premature entry as proof that collection never happened. Neither source establishes what happened after dispatch. This illustrates the remaining gap between discrediting a report and establishing the opposite event.

The new mode is optional and the default pipeline was not replaced. Ten focused tests passed. Reproduce the paired runs with link_audit_trial.py and either blind_revision_cases.json or link_audit_holdout.json, then use link_audit_score.py on the saved results. For a single question, the benchmark CLI supports --evidence-link-audit.
