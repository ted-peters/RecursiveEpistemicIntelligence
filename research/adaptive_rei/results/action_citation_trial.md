# Action evidence and clock answers

This trial uses 15 prior passages and six new authored controls. Seven have unknown repair order. Fourteen have a determinate order. Evidence coverage requires the returned citations to include a prelisted set of action phrases. This measures coverage of the annotated facts; it does not establish that the model inferred the relationship. The old mode supplies short quotes, and the experiment can select up to three full sentences. The coverage scores reflect that difference in format.

| Measure | Previous reader | Sentence citations |
|---|---:|---:|
| Exact minute or unknown, all passages | 7/21 | 7/21 |
| Complete annotated evidence, determinate passages | 0/14 | 12/14 |
| Complete evidence and correct order, determinate passages | 0/14 | 7/14 |
| Correct unknown, indeterminate passages | 5/7 | 0/7 |
| Exact minute or unknown, six new controls | 2/6 | 2/6 |

The model chose event_first in every new structured citation response. In the studio ladder example it selected both the handoff after repair and the subsequent use of the ladder at the event but reversed their order. In the parcel-before-repair example it chose the sentence stating explicitly that the weigh-in preceded the repair and returned 10:23. In the parcel-after-repair case it omitted the customer's arrival and changed a correct 10:16 to 10:23. Keep the sentence-citation experiment optional.

Run python3 action_citation_trial.py in research/adaptive_rei with the pinned Ollama model. The evidence keys and new passages were committed before inference. Unknown answers are scored separately and never earn affirmative evidence coverage.
