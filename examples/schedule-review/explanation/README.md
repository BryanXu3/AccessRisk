# Why keep or withdraw one source?

Run from the repository root with Python 3.12. Use the same [two local CSV
files](../README.md), anchor date and policy flags as the original preview.
The CLI reads the tables once and prints JSON by default. Add `--html en` or
`--html zh` to print a self-contained report of the same decision. Both modes
preserve the exit codes below. Neither mode applies changes. Use only aliases
and keep the evidence private. [Inspect six worked cases](https://bryanxu3.github.io/AccessRisk/schedule.html#P008-G16).

```sh
python3.12 -ISB scripts/explain_schedule.py examples/schedule-review/csv --as-of 2026-12-13 --subject P001 --source 2
python3.12 -ISB scripts/explain_schedule.py examples/schedule-review/csv --as-of 2026-12-13 --subject P008 --source 16
python3.12 -ISB scripts/explain_schedule.py --check
```

The [Python function](../../../src/accessrisk/schedule_explanation.py)
`explain(directory, subject, source, as_of=...)` takes a numeric source ID
local to that person. Each decision covers every window of that ID.
Optional coverage is protected by default. The CLI also accepts
`--allow-optional-loss`, `--conflicts-first`, `--order min_open|source`
and `--max-states` (1–8192, default 1024).

## Read the two comparisons

In `schedule-explanation/1`, `original` is the selected employee's review.
Its `prior` records required rights missing before any withdrawal.
`impact` counts only additional gaps. Each item is an action, field and
region triple. Dates include `from` and exclude `until_exclusive`.

1. `direct.trial` reverses just this choice in the recommended plan.
   `direct.marginal` isolates the fields lost or restored by that change.
2. `alternative.recommended` fixes the opposite decision and reoptimizes all
   remaining candidates. Both trials measure losses against the original
   inventory. Each `delta` equals trial metrics minus original recommendation
   metrics. A negative `outside_removed_item_days` means less excess removed.

| Synthetic choice | Direct reversal | Best response under the default policy |
| --- | --- | --- |
| P001 source 2 | Loses 12 required item-days on Dec 16–17 and 21–22 | Keep 1 and withdraw 2 for a tie. |
| P008 source 16 | Loses six required reconciliation fields in the north on Dec 26 | No substitute. Four approval fields were already missing. |
| P008 source 22 | Loses six required and three optional item-days | Keeping every other source restores required coverage. Three protected dashboard fields still disappear on Dec 18. |
| P008 source 31 | Loses six required item-days | A feasible swap withdraws one more source but removes 54 excess item-days instead of 60. |

## Evidence and limits

A forced withdrawal first runs alone. If it breaks protected coverage,
`alone` proves infeasibility because keeping every other source already
provides the largest possible union. Otherwise the solver omits the forced
source, preserves all interval boundaries and solves the remaining choices.
Its unavoidable losses are constant. A forced keep simply fixes the source.
The full plan is replayed on the original inventory in either case.

`alternative.difference` names the first change in the [objective](../../../research/withdrawal_calendar/options/README.md)
or `tie`. Source IDs only select a representative. Decimal strings
`feasible_count` and `optimal_count` count distinct source sets within each
search, including every tied optimum.

| Exit | Meaning |
| --- | --- |
| 0 | Exact `tie`, `worse`, or proven `infeasible`. Also a successful `--check`. |
| 2 | Refused input, report size or example check. No report. |
| 3 | `protected` (fixed or held for future work), `excluded`, `unavailable` or `limit`. No alternative is proposed. |

The complete pair is validated. Only the selected employee is solved, so the
multi-employee batch reservation does not apply. Each of at most two searches
has its own state cap. A `limit` gives the `stage` and leaves optimality
unresolved. When the second search stops, the direct trial remains
available. A failed direct reversal alone cannot establish infeasibility.
The JSON limit is 1 MiB. HTML is capped at 6 MiB.

`--check` compares ten synthetic summaries and digests of their complete
reports with [examples.json](examples.json). These checks detect drift.
They provide no signature or evidence that a supplied schedule is complete.
