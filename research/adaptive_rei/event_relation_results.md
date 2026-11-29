# Distinguishing source validity from event direction

The experimental reader requests supports_claim, contradicts_claim or does_not_settle separately from the source's usability. It asks for the line that gives the record's contents and evaluates the extracted graph with PR 86's directional dependency checks. The ordinary dependency mode retains its original prompt and schema.

| Set | Direct Qwen | PR 86 reader | Relation experiment |
|---|---:|---:|---:|
| Archived broader questions | 20/24 | 14/24 | 15/24 |
| Earlier eyewitness/copy questions | 6/16 | 14/16 | 8/16 |
| New targeted controls | 7/8 | 5/8 | 4/8 |

On the broader set the new reader corrected the board-minutes case: the motion was defeated, so approval was false. Both REI modes completed four of twelve pairs and gave definite answers on three of eight inconclusive cases. Direct Qwen completed eight pairs and gave two such answers. Reported token cost rose from 10,555 to 13,704 for the REI comparison. The new reader lost six correct answers on the copy/eyewitness cases. On the new controls, it had one invalid extraction and zero definite errors on inconclusive cases; the latter statistic alone overstates usefulness because a missing verdict is scored separately.

This change failed to improve performance across the three suites and should remain experimental. The broader cases informed development; the four new pairs were self-authored and frozen before inference. All methods used pinned local Qwen3 4B Instruct. Archived controls were reused where specified in the runner. Fifteen focused unit tests passed.

From research/adaptive_rei, run event_relation_trial.py to regenerate the paired experiment and event_relation_score.py to score the saved output. The experimental CLI option is --source-event-relations.
