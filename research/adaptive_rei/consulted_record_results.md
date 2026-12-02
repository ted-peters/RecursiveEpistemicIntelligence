# Identifying which record a writer consulted

The source-parent diagnostic now recognizes affirmative attributions such as citing a title as the source of a figure, or obtaining a figure from one record while explicitly mentioning that another was never consulted. Candidate titles are matched against their introducing statements. The rule defers ambiguous titles, conditional statements and conflicting use/non-use clauses to the existing classifier. It remains limited to recognized English constructions.

Each suite contains four settings and four reports per setting. A report passes only if the correct source or category is returned in both candidate orders. Both versions ran on the same local Qwen digest and inputs through identify_typed.

| Measure | PR 83 | Updated |
|---|---:|---:|
| Previous confirmation set, exact copied-record links | 1/8 | 6/8 |
| Previous confirmation set, all reports | 8/16 | 13/16 |
| New cases, exact copied-record links | 1/8 | 7/8 |
| New cases, all reports | 8/16 | 14/16 |
| New cases, firsthand | 4/4 | 4/4 |
| New cases, unknown | 3/4 | 3/4 |
| New cases, model tokens across both orders | 2,672 | 1,810 |

The new cases were self-authored and cover the targeted attribution forms. These scores test the source reader only. Final event verdicts were not evaluated. Five focused unit tests passed.

Run consulted_record_trial.py with the root of the checkout to evaluate. The per-presentation records include the selected parent and the route used. The source_parent.py CLI exposes the updated reader.
