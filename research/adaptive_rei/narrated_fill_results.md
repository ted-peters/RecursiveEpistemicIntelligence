# Single narrated pours

A single measured transfer can establish exact capacity when the receiving container starts empty and ends full. If the starting contents are unknown, a retained pour provides a lower bound. Explicit room left makes that bound strict. The reader checks the named recipient and attaches the original passage to its decision.

| Same-input set | PR 78 | Candidate | Correct contradictions before → after |
|---|---:|---:|---:|
| Original measurement questions | 16/30 | 16/30 | 4/10 → 4/10 |
| Previous capacity holdout, now development data | 8/18 | 11/18 | 0/6 → 3/6 |
| Newly authored narrated pours | 5/12 | 5/12 | 0/4 → 0/4 |

An independent AI author wrote four new claims with supporting, contradicting and inconclusive passages without project files or examples. The implementation and key were committed before inference. Both arms used the pinned local Llama digest. The candidate used deterministic capacity reasoning on five previously seen capacity questions and zero new ones. On the new questions, both arms correctly abstained on three of four inconclusive passages. Examples requiring multiple transfers, source-container leftovers or unfamiliar units remained outside the implemented grammar. No tuning followed this test.

Reported model tokens fell from 1,995 to 1,450 on the 18 development passages; both arms used 1,318 on the new test. Twenty-seven focused tests passed. To reproduce, run narrated_fill_trial.py with the checkout root for each arm.
