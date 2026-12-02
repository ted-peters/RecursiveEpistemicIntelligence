# Does a joint decision follow a reversal or deletion?

Four project-authored groups each use the same event, displayed minute, and offset in three independent requests. The final sentence puts the event before repair, puts repair before the event, or is deleted. The policy, cases, and keys were frozen before scoring. Each method uses the pinned Qwen3 4B Instruct build via Ollama 0.12.11. The three REI methods share a citation-reader pass for candidate minutes. The numbered reviewer asks about each order separately. The joint reviewer requests one order and a supporting line. Direct Qwen receives the exact-minute task without REI.

| Method | Known minutes | Unknowns | Complete groups | Total tokens |
|---|---:|---:|---:|---:|
| Direct Qwen | 4/8 | 0/4 | 0/4 | 1,299 |
| Citation reader | 4/8 | 0/4 | 0/4 | 4,469 |
| Two numbered checks | 0/8 | 4/4 | 0/4 | 7,887 |
| One joint decision | 0/8 | 4/4 | 0/4 | 5,951 |

All twelve joint responses chose undetermined and line zero, including the two awning passages with an explicit reversal. The four correct unknowns therefore provide no evidence that this reader distinguished ambiguous from determinate passages. None of the four methods solved a whole group. The joint method uses fewer tokens than separate numbered checks, with identical final answers. Keep it experimental. This is a small matched diagnostic, with four distinct scenarios and fixed model weights.

Run python3 research/adaptive_rei/joint_clock_trial.py from the repository root with the pinned local Ollama model. The adjacent JSON contains the responses, traces, and token counts.
