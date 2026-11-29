# Can the reader identify a report's immediate source?

Eight authored scenarios each contained a source, a relay repeating it, and four alternative targets: a copy of the source, a copy of the relay, a firsthand report and an unattributed report. Each target ran twice with reversed candidate order. A correct report requires the right parent or origin category both times. Only source attribution was scored.

| Method | Development reports correct in both orders /32 | Confirmation reports correct in both orders /16 |
|---|---:|---:|
| Direct Qwen | 8 | 6 |
| Qwen explaining the link before choosing a number | 4 | Not run |
| Classify origin first, then select the source text | 16 | 8 |
| Add guarded explicit-copy matching | 19 | 8 |

By individual presentation, direct Qwen scored 32/64 and 15/32, and the final reader scored 38/64 and 16/32. Sorting the second stage's options deliberately removes input order as a decision cue. In the four confirmation scenarios the final reader correctly identified all four firsthand reports and three of four unknown origins in both orders. It found only one of the eight named-parent links in both orders. This remains a major limitation. The confirmation set was self-authored and frozen before the two-stage test; it was already visible when the deterministic rules were added.

The deterministic path handles explicit attribution to a named record, attempts unique title matching, and can use a possessive title alongside a passage statement identifying its editor. Ambiguous or unrecognized cases fall through to the trial classifier. On the known May Court diagnostic, the eyewitness was classified as firsthand and the copied bulletin linked to the status board in both candidate orders. The second-stage Qwen classifier alone had called the copy firsthand in both. Eight targeted rule controls test title selection, abstention and negation. Three focused unit tests passed.

The deterministic path triggered on eight of 64 development presentations, zero of 32 confirmation presentations, and both May Court copy presentations. Final composite scoring reuses frozen model outputs on the fallback route. No end-to-end verdicts were scored or changed. All model calls used the pinned Qwen3 4B Instruct digest.

Run source_parent.py with the target report and repeated --statement arguments for the new diagnostic. The frozen stage experiments are reproducible with source_parent_trial.py and source_parent_comparison.py. Run source_copy_check.py to score the deterministic correction against saved outputs.
