# Comparing the first REI arithmetic successor with version 1

December 28, 2026 · Decision rule fixed before scoring the fresh set

The 48 questions used to evaluate version 1 are now development material. Use the reference expression or the expected decline as the label. The classifier’s own prediction must never supply a training label. New examples must change wording beyond the numbers. Preserve the 152 original lessons and use bounded rounds of training, with the current candidate’s mistakes determining the next round. Freeze the candidate before running the new comparison.

The independent test consists of 72 English requests. Twelve exercise the existing arithmetic grammar, 36 use other wording and 24 should receive no arithmetic suggestion. Compare the operation and operand order exactly, including appropriate declines. Report wrong nonempty suggestions and skipped solvable questions separately. Validate disjoint wording after removing numeric values, case and terminal punctuation. Every trial uses the same original, training procedure and test set. Rerunning a trial gives no new independent evidence.

## Decision

Only mark the candidate **eligible for review** when all these conditions hold.

- More correct readings or appropriate declines overall on the fresh test.
- No increase in wrong nonempty suggestions and no new wrong suggestion on any fresh item. A different wrong expression also counts as new.
- No decline in correct responses in any fresh group.
- No loss of a previously correct response on the 48 development questions.

Otherwise, report **hold** and show which conditions failed. Neither outcome changes version 1, installs weights, trains on private data or changes ordinary chat. No further tuning uses the fresh scores. A later training cycle that uses any of these questions for correction must reserve separate evaluation data.
