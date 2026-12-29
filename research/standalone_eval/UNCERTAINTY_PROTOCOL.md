# Learning from uncertainty in arithmetic

December 29, 2026. Review conditions specified before scoring the fresh set.

## Development

The four older tests (48 + 72 + 96 + 96) are now development material. Diagnose the 18 skipped solvable cases in the last set using its reference expressions. Distinguish a missing prediction (unknown language or insufficient confidence), a proposed expression that misreads the request, and a correct proposal that the adaptive checker blocked. These are observed failure modes on labelled examples. A decline on an unlabelled user request does not establish what the user meant. Never train from user messages, assistant responses, saved facts or self-assigned grades.

Generate bounded, traceable variations of the missed questions. Derive directions from references, and retain all 353 earlier training examples. Keep both the previous network and the previous verification procedure available. An expanded wording check may admit an expression only when the new network supplies the same operation and order. Preserve clarification and negation. Record the effect of training separately from the effect of changing the wording check. Freeze code and weights before scoring. Do not retune after seeing fresh outcomes.

## Evaluation and decision

Use 96 new independently authored questions. Reuse the previous six groups of 16 and direction balance. Reject overlap in normalized wording and operand values with training, new lessons or development questions. Score each first reply once, counting correct expressions and correct decisions to withhold arithmetic. Report skips, wrong proposals, and clarification requests. A follow-up selection is never model credit.

Mark the checked candidate **eligible for review** only if all five conditions hold.

- Strictly more correct responses on the new test than the previous adaptive check.
- No incorrect calculation offered on the new test.
- No fresh group below the previous adaptive check.
- No previously correct adaptive response lost on the 312 development questions.
- At least one of the 18 corrections in each of the three categories succeeds.

Otherwise hold. No outcome automatically replaces the default. Keep uncertainty diagnosis and lesson generation separate from first-reply evaluation. Replays of the same data provide reproducibility, not another independent test.
