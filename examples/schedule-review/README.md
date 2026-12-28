# Preview scheduled access withdrawals

Run the synthetic three-person example from the repository root with Python
3.12 on macOS or Linux. The CLI uses the standard library and writes the
report only to standard output. It has no IAM connector or apply command.

```sh
python3.12 -ISB scripts/review_schedule.py --check
python3.12 -ISB scripts/review_schedule.py examples/schedule-review/csv --as-of 2026-12-13
python3.12 -ISB scripts/review_schedule.py examples/schedule-review/csv --as-of 2026-12-13 --allow-optional-loss --conflicts-first
```

`--check` reproduces [report.json](report.json) exactly. P001 can withdraw
one of two continuous dashboard grants while source 3 stays fixed. P003's
source 2 also has a later assignment, so it stays fixed. Sources 3 and 4
are outside the review window. The six missing north dashboard item-days
already existed before the decision.

P008 reproduces the [D08 rotation](../../research/withdrawal_calendar/compact/order/README.md)
with 54 independently controlled sources. The default removes 60 excess
item-days with no optional loss and leaves 13 conflict region-days.
The third command removes 84 excess item-days and clears those conflicts
at a cost of 51 optional item-days. On Dec 26, four approval fields are
already missing. Source 16 must remain to preserve reconciliation.

## Print an offline review

Use a private, empty output directory for new reports. To display dates,
removed sources and remaining gaps, run the batch with `--html en` or
`--html zh`. The same flag works for a [single-source explanation](explanation/README.md).
The latter runs two searches for one person and keeps the same input digest.
Inspect the exit code before using the output. A budget stop is not proof
that a constraint is impossible.

```sh
python3.12 -ISB scripts/review_schedule.py examples/schedule-review/csv --as-of 2026-12-13 --html en > roster.html
python3.12 -ISB scripts/explain_schedule.py examples/schedule-review/csv --as-of 2026-12-13 --subject P008 --source 22 --html en > source.html
```

[Compare P008’s G22](https://bryanxu3.github.io/AccessRisk/schedule.html#P008-G22) with G16.
Replanning G22 adds no required gap. It would still sacrifice three protected
optional item-days. The four prior gaps remain visible in both reports.

## Prepare two tables

Make a stable local directory containing exactly [duties.csv](csv/duties.csv)
and [grants.csv](csv/grants.csv). Keep names, real staff numbers, directory
identifiers, logs and the lookup between aliases and identities elsewhere.
Use fresh aliases. The validator cannot tell whether a permitted number
matches a real identifier. The report retains aliases, dates and policy
evidence. Treat it as sensitive.

```csv
subject,status,duty,region,start,until_exclusive
P001,active,summary,east,2026-12-13,2026-12-20
```

```csv
subject,source,via,role,scope,start,until_exclusive,mode
P001,1,direct,board,east,2026-12-13,2026-12-20,candidate
P001,9,group,board,east,2026-12-13,2026-12-20,fixed
```

- Use P001–P999 and source IDs 1–99999 without leading zeros. IDs are local
  to one subject. A source controls one direct grant or one person's group
  membership. A withdrawal cancels all its listed windows for that person.
- Each subject needs at least one duty row and one consistent current
  status, `active`, `moved` or `left`. Pair `left` only with `ended`.
  Concurrent duties combine by union. Include all approved relief shifts.
- Use the bundled [duty, role and region codes](../../src/accessrisk/enterprise_fixture.py).
  Regions are `east`, `north`, `south`, `west`. Grant scope also accepts
  `all`. Verify the model's action, field and region meanings before mapping
  an external schedule. A known incomplete `legacy` role in scope blocks
  that person's recommendation. Unrecognized codes fail validation.
- Keep `via` (`direct` or `group`), role, scope and mode (`candidate` or
  `fixed`) identical across repeated windows of a source. Overlapping or
  duplicate windows count once.

Dates are calendar days in one agreed business timezone. The start is
inclusive and the end exclusive. Use real `YYYY-MM-DD` dates. Review begins
at `--as-of` and ends at the last duty end for each employee. `clipped`
counts intersecting rows that started earlier. A source entirely outside
the horizon appears in `excluded`. A candidate with coverage inside and
after the horizon becomes fixed and appears in `held_for_future`. Gaps in
the supplied duties represent days with no approved work. No renewal is
inferred. Review only complete schedules.

## Interpret the report

The [Python entry point](../../src/accessrisk/schedule_intake.py) returns the
same information as the CLI.

```python
from accessrisk.schedule_intake import build_report

report = build_report("examples/schedule-review/csv", as_of="2026-12-13")
for row in report["employees"]:
    if row["status"] == "exact":
        print(row["id"], row["recommended"]["remove"])
```

| Exit | Meaning |
| --- | --- |
| 0 | All employee decisions are exact, or the example check passed. |
| 2 | Invalid arguments, tables, batch budget or output size. No report. |
| 3 | A valid report contains at least one unavailable or limited decision. |

`prior` reports existing gaps. `recommended.impact` counts only new required
losses, which are forbidden. Dated evidence lists action, field and region
triples. `feasible_count` and `optimal_count` are decimal strings. An exact
trial can still leave conflicts or prior gaps. A `limit` or `unavailable`
entry has no recommendation. Inspect its `reason`. Other employees retain
their own decisions. Input errors contain a fixed code and, where relevant,
a table and one-based line number. The input digest identifies the bytes
read. It provides no proof of origin or completeness.

The default protects optional coverage. `--conflicts-first` prioritizes fewer
conflict region-days before excess reduction within those constraints.
`--order min_open` is the default for this intake. `--order source` uses
original ID order. Both use the [same exact objective](../../research/withdrawal_calendar/options/README.md)
and stop at the specified state budget without retrying.

## Limits

Use regular files in a regular directory under trusted parent directories.
Symlinks at the supplied directory or either table are rejected. Each file
allows 32 KiB of UTF-8 with an optional BOM, exact headers, one printable
ASCII row per line and 160 bytes per row. Allow up to 16 people, 128 duty
rows and 256 grant rows. Ends must fall at most 366 days after the anchor.
Per-person limits are 128 scheduled sources, 64 constant intervals and
`--max-states` from 1 to 8192, default 1024.

Before search, the batch sums `2 × min(max_states, 2^n) × (n + intervals)`
over eligible inputs with n candidates. Above 4,194,304 the whole batch
is refused. Split by employee or lower the state budget. This conservative
bound covers attempted transitions and interval evaluations. JSON reports are
limited to 1 MiB and HTML to 6 MiB.
