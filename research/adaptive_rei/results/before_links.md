# Which two actions does “before” connect?

Four new groups each have an event-first sentence, its reverse, and a sentence that uses “before” for a different relationship. The background is fixed within each group. Both methods receive the entire passage and use one call to the same pinned local Qwen3 4B Instruct. Direct Qwen answers the order question. The experimental REI reader asks Qwen to identify the earlier and later participants, then maps their labels to an order. Other pairings yield unknown. The prompt, cases and keys were frozen before inference.

| Measure | Direct Qwen | Role-based REI |
|---|---:|---:|
| Correct established orders | 7/8 | 2/8 |
| Correct unknowns | 1/4 | 3/4 |
| All three variants correct | 1/4 | 0/4 |

The role reader labeled the earlier participant “event” in every response. This prevented it from returning repair-first even once. Its unknown on the pilot removing his coat before the ferry docked came from labeling both actions “event,” so a correct final unknown can mask a wrong interpretation. In the batch group direct Qwen answered both reversals correctly and recognized that a slow dial before repair did not date the release.

These are four project-authored scenarios testing one construction. This trial measures order only and does not update Qwen or the deployed chat app. Run python3 research/adaptive_rei/before_links_trial.py with the pinned Ollama model to reproduce the paired responses. Token counts and the extracted roles are in the adjacent JSON.
