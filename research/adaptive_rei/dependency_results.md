# Resolving dependencies before deciding an event

When a source is discredited, a copy can only vote if its parent still supports the same direction. A separate usable observation remains eligible. The optional --source-dependencies reader extracts a graph from prose and then invokes the existing evaluator.

| Set | Direct Qwen | Dependency reader | Complete pairs, direct / reader |
|---|---:|---:|---:|
| Eight eyewitness/copy switches from PR 85 | 6/16 | 14/16 | 1/8 vs 6/8 |
| Four new targeted controls | 7/8 | 7/8 | 3/4 vs 3/4 |
| Broader archived PR 82 cases | 20/24 | 14/24 | 8/12 vs 4/12 |

The reader got all eight eyewitness versions and six copied versions correct on PR 85 (8,734 tokens; direct 2,265). The old annotated reader scored 8/16. With a disqualified original in the four targeted controls, REI correctly abstained three times; direct Qwen abstained four times. In the broader replay one graph was invalid and three inconclusive cases received definite answers versus two for direct Qwen.

The verbose extraction design returned only one usable graph on 24 passages. Removing free-form reasoning and requesting only source nodes yielded valid graphs on all 24 in the targeted run. Archived scores use the same extracted graphs with the final directional dependency check; they are retrospective. Errors persist in source identity and semantic direction. The four new pairs were self-authored; this is not a new blind claim of general superiority. Thirteen focused tests passed. Run dependency_trial.py and dependency_replay.py under research/adaptive_rei.
