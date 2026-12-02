# Shared event-time trial

A passage counts as correct when both cutoff answers match. The shared reader makes one Qwen call per passage, extracts a minute on the local 24-hour clock and compares it with the cutoff in code. Unknown is a separate result. Invalid output counts as a miss. Run the experimental CLI with `python3 shared_event_time.py --help`.

| Reader | Earlier passages (20) | Fresh passages (12) | Total prompt and output tokens |
|---|---:|---:|---:|
| Direct Qwen, questions separate | 11 | 7 | 5,535 |
| Checked Qwen, questions separate | 6 | 7 | 12,210 |
| Previous REI, questions separate | 6 | 3 | 25,086 |
| Previous checked REI, questions separate | 6 | 3 | 25,480 |
| Direct Qwen, questions together | 7 | 5 | 3,455 |
| Shared event time | 14 | 9 | 5,291 |

The new controls and reader were committed before inference. All eight fresh passages with a known event minute yielded the correct time. Of four fresh uncertain cases, one produced a valid unknown, one produced an unsupported noon timestamp, and two failed schema-value validation. The earlier ferry case yielded 12:08 and the correct pair. One earlier fast clock was left uncorrected.

This standalone experiment assumes a single day and an exact supported minute or unknown. Interval-only evidence can settle a cutoff question without specifying an exact minute. That capability and cross-midnight arithmetic are outside this trial. The earlier cases informed the design. The fresh cases were authored with knowledge of the approach. No non-timing reader changed.
