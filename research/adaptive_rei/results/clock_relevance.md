# Does the missing fact affect the event minute?

The optional reviewer tests two timelines separately on local Qwen3 4B Instruct. It asks whether the passage contradicts each timeline, requiring a verbatim excerpt to exclude one. An exact answer requires one remaining timeline. The two-timeline procedure is hand-written. The fitted choice between it and the previous citation reader is persisted and reloaded. Qwen's weights are fixed.

| Correct answers | Previous citation reader | Two-timeline reviewer |
|---|---:|---:|
| Earlier known minutes | 5/8 | 0/8 |
| Earlier unknowns | 0/4 | 4/4 |
| Fresh known minutes | 4/8 | 1/8 |
| Fresh unknowns | 1/4 | 4/4 |

The selector required a gain in one category without losing correct answers in the other. It retained the citation reader on the earlier cases before the fresh evaluation. Its fresh score was therefore 5/12. The rejected candidate also scored 5/12 but gave up three correct exact answers to gain three correct unknowns. It used 3,647 additional tokens on top of 4,460 for the baseline. These are four project-authored scenario groups, each with three matched endings.

In the bell case the custodian explicitly finished the repair and then rang the bell. The reviewer called the repair-first timeline possible and the event-first timeline impossible, but the latter response failed the exact-quote check. Both timelines therefore survived and the reader returned unknown. On other passages it rejected both timelines. A useful follow-up would score timeline judgments and their quoted support separately.

From research/adaptive_rei, run python3 clock_relevance_trial.py fit followed by python3 clock_relevance_trial.py test with the pinned Ollama model. Each process writes its own traces. The saved reader can be run with python3 clock_relevance.py EVENT CUTOFF PASSAGE. The trial does not change the chat application.
