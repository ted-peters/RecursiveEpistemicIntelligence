# A learned rule for withholding clock answers

A small supervised learner searched the 21 previously graded citation-reader outputs for words associated with wrong definite answers. A word had to fix ambiguous cases from at least two scenario groups without losing any correct exact minutes in training. It selected “by” and “neither.” The saved policy applies only to definite answers with two distinct candidate times. It adds no model calls. Qwen's weights stay fixed.

| Cases | Citation reader | Reader with learned rule |
|---|---:|---:|
| Training, known minute | 7/14 | 7/14 |
| Training, unknown minute | 0/7 | 4/7 |
| Fresh, known minute | 5/8 | 4/8 |
| Fresh, unknown minute | 0/4 | 0/4 |

Four new scenarios each had three endings. The event occurred before repair, after repair, or with no evidence of the order. Reference times follow from the displayed minute and signed offset. These are small, project-authored controls, with shared wording within each group. The passages were frozen before fitting the policy. Both underlying reader outputs were obtained from local Qwen. The separate action-order comparator scored 0/8 and 4/4 respectively. In the kiln example “neither person recorded the repair minute” was compatible with an explicit statement of which event came first. The learned policy withdrew the correct 15:02 answer.

The trial requires improvement in at least one category with no loss in either. **Rejected.** The experimental policy is saved for reproduction only. The chat app does not load it.

From research/adaptive_rei, run the following commands. Fitting uses the archived training data. The replay loads the saved policy in a separate process. Add --live to the trial command to emit new Qwen traces when the pinned Ollama model is available.

```sh
python3 learned_clock.py fit /tmp/rei-clock-policy.json
cmp /tmp/rei-clock-policy.json results/learned_clock_policy.json
python3 learned_clock_trial.py
```
