# Frozen transfer test

Twenty authored passages per domain. Each passage has two complementary questions. Score a passage correct only when both answers match the key. Count yes/no answers on uncertain labels separately. The test author knew the reader designs. The model receives the passage and questions or structured target, without the key.

Use Qwen 3 4B Instruct at the digest pinned in blind_revision_trial.py, seed 42 and temperature zero. Contents readers get one inference unit per passage, using both questions together for direct Qwen and one shared finding for REI. Timing and receipt readers get one inference unit per question. Both systems get the same ceilings per inference unit: a first call capped at 256 generated tokens for contents or 768 for other domains, and an optional second call capped at 128. Direct checking always uses the second call. REI uses its frozen conditional check. Count actual prompt plus completion tokens across each mode, including the common first pass. Totals describe standalone mode costs; the runner reuses first-pass outputs.

Run python3 frozen_transfer_trial.py from research/adaptive_rei. Partial runs resume from completed passage rows. Each results file contains answers, token counts and calls in case order.
