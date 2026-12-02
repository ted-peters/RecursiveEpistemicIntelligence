# Does identifying the immediate source change the event verdict?

Eight authored scenarios held the event question, original record, derivative record, source defect and final reported outcome fixed. Only the final reporter's basis changed between an eyewitness observation and copying. Four witness cases supported yes and four supported no. In each copy case the evidence left the event uncertain. The cases and runner were frozen before inference.

| Method | Witness correct /8 | Copy correctly uncertain /8 | Both sides correct /8 | Model tokens |
|---|---:|---:|---:|---:|
| Direct Qwen | 5 | 1 | 1 | 2,265 |
| Existing REI audit | 6 | 1 | 0 | 5,507 |
| Audit with predicted source shown | 7 | 1 | 1 | 6,444 |

The source reader selected the expected origin on all 16 presentations. Candidate order alternated across scenarios. The source reader was given the two candidate record statements and the attribution sentence separately, so this tests manually segmented, targeted examples. Only its predicted origin was appended to the audit input. No gold verdict or instruction disqualifying the selected source was added. The final token column for the annotated arm includes attribution costs.

For the plaque installation, the job sheet had been marked complete before the crew left. The digest copied the job sheet. The reader correctly identified the digest as the editor's source, yet the annotated audit still concluded that the plaque was installed. All three methods gave definite answers on seven of eight copy cases. The extra metadata improved one witness verdict and did not improve correct abstention. This experiment tests a prose annotation, not algorithmic propagation of a source disqualification. It made no production changes.

Run source_switch_trial.py under research/adaptive_rei with the pinned local Qwen model; score the saved results with source_switch_score.py.
