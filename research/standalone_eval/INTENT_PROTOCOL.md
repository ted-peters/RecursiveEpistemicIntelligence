# Intent and operand order

December 28, 2026 · Fixed before scoring

## Question

Can a network trained with contrasting requests recognize arithmetic intent and order more reliably? How many wrong suggestions does an independent wording check prevent, and how many correct suggestions does it block?

Version 1 is the original network. The previous network is the unpromoted candidate from the first improvement round. The new network starts from that candidate, keeps all prior examples and adds labelled contrasts and wording variations. The checked result must either match the new network's expression exactly or decline. Never let a rule supply a missing prediction or silently reverse a calculation. Training uses only built-in lessons. The check must be independent of test labels, operand magnitudes and past chat.

## Evaluation

Both earlier tests (48 + 72) are now development data. Freeze the training procedure, weights and verification code before scoring the new 96 questions. Use independently authored questions with unique wording after normalizing capitalization, final punctuation, spaces and numeric values. All 192 operands must be distinct and new. Each of six groups has 16 questions. Subtraction and division each have eight in each direction. Other arithmetic has eight additions and eight multiplications. Negations, comparisons and unclear or unrelated requests require a decline. Keep the accepted format of short phrases with two nonnegative integers. No test labels or prompts enter training or prediction.

Compare all four readings on each request. Score exact operations in the specified order and correct declines. Use text order for addition and multiplication. Report nonempty wrong suggestions, missed calculations and declines separately. Compare the unchecked candidate with its checked version to measure both prevented errors and lost correct responses. A replay is the same test.

## Decision

Only mark the checked candidate **eligible for review** if every condition holds.

- More correct responses overall than each of the two earlier networks on the fresh set.
- Zero wrong nonempty suggestions on that set.
- No fresh group scores lower than either earlier network.
- No loss on any of the 120 development items answered correctly by either earlier network.

Otherwise record **hold**. Both outcomes leave the original in use. No automatic promotion, repeated tuning on this set or changes to ordinary chat. A future cycle needs new questions. Scores on this small, deliberately balanced test cannot establish reliability on unrestricted English.
