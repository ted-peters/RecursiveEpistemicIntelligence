# Adaptive verification and clarification

December 29, 2026. Criteria fixed before measuring the fresh set.

Keep the 353-lesson intent network and original strict check unchanged. Study the 216 earlier questions (48 + 72 + 96) as development data. In particular, measure recovery of the 12 correct suggestions that strict checking blocked in the previous 96. Never use the size of the numbers to decide their roles. An automatic answer must equal the raw proposal and pass a separate complete wording check. Clarification alternatives are uncomputed. A user selection counts as explicit input, never as a prediction.

Freeze the adaptive checker before scoring. Use 96 independently written requests with the same group sizes and direction balance as the prior round. Check disjoint normalized wording and 192 distinct, new operands against all prior questions and training examples. No training or tuning on these fresh results. Report raw, strict and adaptive results. Correctness means an exact expression in reference order or withholding arithmetic when no calculation should be made. Report skipped solvable questions, wrong suggestions and questions that prompt clarification separately. Do not count user-assisted answers in the first-pass score.

Eligibility for review requires all five conditions.

- A strictly higher fresh correct count than strict checking.
- Zero wrong suggestions on the fresh set.
- No fresh group below strict checking.
- No loss of a previously correct strict answer on the 216 development questions.
- At least one of the 12 blocked correct calculations recovered.

Otherwise hold. Never change the default automatically. Separately test each clarification choice, cancellation, invalid replies, unrelated intervening turns, altered history, reset, privacy and unchanged ordinary chat. Compare both HTTP interfaces and exclude repeated requests from the independent score.
