# Does the clock context change an order judgment?

The pinned local Qwen3 4B Instruct model answered the same order-only question with the decisive sentence alone and with the preceding clock context added. Four previous matched triplets supplied eight stated orders and four deletions. Requests were separate. Both conditions used the same prompt, schema, seed, and model settings.

| Measure | Sentence alone | Full passage |
|---|---:|---:|
| Correct stated orders | 6/8 | 5/8 |
| Both directions correct within a scenario | 2/4 | 1/4 |
| Correct unknown on deletions | 4/4 | 0/4 |

Adding context fixed one stated order (awning) and lost two (relay and crate). The reversed banner case was wrong in both conditions. With the ordering sentence deleted the sentence-only input contained the named event and an empty text field. This is an easy control. With clock context present, all four deletions yielded event_first. Those passages describe the offset before repair and a displayed time at the event, but give no relation between the event and repair.

These are diagnostic replays on four known scenarios. The trial measures order classification, with no minute calculation, citation request, model training or automatic evidence selection. To reproduce, run python3 research/adaptive_rei/order_context_trial.py with the pinned model in Ollama. Individual paired responses and token counts are in the adjacent JSON file.
