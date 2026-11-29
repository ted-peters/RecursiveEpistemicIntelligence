# Reviewing what survives a source challenge

The optional review asks Qwen to set aside invalid reports and their copies, name the surviving evidence, and quote the passage. An initial definite verdict is retained only if the second judgment agrees and supplies a verbatim citation. An initial uncertain answer needs no second call. The milestone, specified in PR 81, requires more complete pairs and fewer definite answers on inconclusive passages than direct Qwen in a blind comparison.

| Fresh blind test | Correct /24 | Complete pairs /12 | Definite errors on inconclusive cases /8 | Model tokens |
|---|---:|---:|---:|---:|
| Direct Qwen | 20 | 8 | 2 | 2,863 |
| Previous REI audit | 17 | 5 | 6 | 7,393 |
| Reviewed REI | 16 | 5 | 6 | 14,058 |

The new check withdrew two verdicts on the fresh set. Both quotes failed exact matching. One withdrawal removed a correct yes and the other turned a wrong yes into an equally incorrect uncertain. None of the six false certainties on inconclusive passages was corrected.

On the earlier 24 questions the initial audit got 15 correct and four complete pairs, with five false certainties. Review got 13 correct and three complete pairs, with three false certainties. In the May Court copied-bulletin example, it correctly abstained, while retaining yes for the eyewitness version. On the copied version the two model reads disagreed; the second read still incorrectly described the copied entry as independent. The corrected verdict does not establish faithful source attribution.

The candidate was committed before using the separately authored test. All three arms processed the same 12 fresh paired scenarios using the pinned local Qwen3 4B Instruct digest. Each side of a pair ran independently. The previous arm is the same first read used by the reviewed arm; reported costs represent each method run alone. The candidate missed both milestone criteria and is left as an explicit experimental CLI option. Twelve focused tests passed.

From research/adaptive_rei run source_dispute_trial.py with link_audit_holdout.json (development) or source_dispute_holdout.json (blind), and pass the output JSON to source_dispute_score.py. Use --source-dispute-review to inspect an individual decision.
