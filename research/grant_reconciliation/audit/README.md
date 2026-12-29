# Which cells should an auditor check first?

[Start with three checks](https://bryanxu3.github.io/AccessRisk/governance.html#acceptance/audit~497~3).
The role should see exactly six east order fields. The first three answers
fit the approved setting **497** and **15 other settings**. Switch to
[369](https://bryanxu3.github.io/AccessRisk/governance.html#acceptance/audit~369~3)
and advance once. The north case-status query is denied. On 497 it runs and
returns zero rows. In this fixture the denial implies that the east case
status is missing too. To observe that loss directly, check the east cell.

This is a budget for *inspecting saved results*. The [PostgreSQL 17.12
sweep](../database/README.md) already measured all 28 cells in each of
1,024 synthetic configurations. A replay supplies one status at a time.
It makes no new queries, reads no customer values and changes no privileges.

## The first six answers

Every check costs one cell. The goal is to rule out as many incorrect
configurations as possible **if all answers agree with 497**. An alternative
is any other setting that agrees on every checked cell. Once a result differs
from 497, the model has already ruled out the target.

| Budget | Next check in the paired plan | Target | Alternatives left | Region-major order | Same paired checks, visibility only |
| ---: | --- | --- | ---: | ---: | ---: |
| 0 | — | — | 1,023 | 1,023 | 1,023 |
| 1 | East · phone | Visible | 255 | 255 | 255 |
| 2 | South · order ID | Zero rows | 63 | 255 | 191 |
| 3 | West · state | Zero rows | 15 | 127 | 143 |
| 4 | North · case status | Zero rows | 3 | 63 | 107 |
| 5 | East · service | Visible | 1 | 31 | 53 |
| 6 | East · control | Denied | 0 | 15 | 26 |

The [region-major baseline](https://bryanxu3.github.io/AccessRisk/governance.html#acceptance/audit~497~6~row)
checks each region's seven fields in saved order. Its first six checks
are the six approved fields. It reaches a unique setting at check **22**.
By comparison, after five paired checks only **1009** still agrees with 497.
[Check its control column](https://bryanxu3.github.io/AccessRisk/governance.html#acceptance/audit~1009~6)
to see one additional visible east field.

## Why the bound holds

Each setting has four independent region switches and six optional column
grants. The region selector is always granted. A visible result (`V`) or a
successful query with no rows (`F`) confirms the column grant and reveals
the region switch. Denial (`D`) says nothing about the region. The first
four paired checks resolve eight switches. The final two resolve the
remaining column grants. At least one check per optional column is necessary,
since toggling an untested column alone would escape detection.

[The selector](run.py) intersects bit sets of compatible settings. It chooses
the cell with the fewest survivors under the target answer. Ties favor a
fresh check, then the east phone, then region-major order. A compatible
counterexample differs on the proposed check, preferring the fewest switch
changes and then the smallest setting number.

This scoring rule is greedy. [An independent search](verify.py) checks its
optimality here by starting with every setting and trying all 28 target-answer
intersections from each reachable set. Reaching the same set again cannot
improve the remaining choices. The search visits **962** distinct sets
through depth six, confirming the minimum at each budget in
[the report](results.json). Even an adaptive policy must follow a particular
sequence when all answers match. This bound therefore applies to that branch.
It does not optimize the diagnosis of an arbitrary wrong setting.

Merging zero rows with denial raises the minimum to **nine**. Toggle each
of the five required optional columns, the control grant and the three
out-of-scope regions separately from 497. Their nine visibility differences
occupy disjoint sets of cells. Each set needs a check. The six east
non-selector columns plus one selector per other region attain that bound.

## Reproduce or supply partial observations

Use Python 3.12 from the repository root. The CLI only needs the standard
library. It verifies the complete saved sweep before sampling.

```sh
python3.12 -ISB research/grant_reconciliation/audit/run.py --check
python3.12 -ISB research/grant_reconciliation/audit/run.py --case 369 --budget 4
python3.12 -ISB research/grant_reconciliation/audit/run.py --case 497 --budget 6 --order sparse
python3.12 -ISB research/grant_reconciliation/audit/run.py --observe east.phone=V south.order_id=F west.state=U
```

Use `--print` for the full report. For `--case`, choose `paired`, `row`
or `sparse` and a budget of 0–28. Both six-step plans continue in unused
region-major order for direct review. `replay.next_in_order` follows that
sequence. `next` independently recommends a check from the supplied
answers and is null when no further model discrimination is needed.

Supply each observed cell once for one synthetic snapshot. A timeout or
unknown (`U`) leaves every candidate intact. Replace that entry on retry.
The caller is responsible for binding observations to the same state.

| Model result | How to act |
| --- | --- |
| `ambiguous` | Inspect the witness and next discriminating cell. |
| `target_excluded` | Investigate the discrepancy. Only `direct_visibility_errors` lists observed losses or excesses. |
| `target_only` | Only 497 is compatible. Review `unchecked_or_unknown` before claiming field coverage. |
| `outside_grid` | No saved setting fits. Stop relying on the model and check the underlying observations. |

## What can still go wrong?

[Inject one extra south phone cell](https://bryanxu3.github.io/AccessRisk/governance.html#acceptance/audit~leak~6).
The paired six checks still fit 497. The stress test independently flips
each cell's visibility once, creating 28 artificial cases outside the grid.
**22 escape** the six checks. These counts give no deployment error rate.

Even all 28 statuses cannot verify a masked value. In the [separate E101
experiment](https://bryanxu3.github.io/AccessRisk/governance.html#acceptance/bad_mask),
`bad_mask` matches 497's entire status string but returns the wrong phone
suffix. The replay never infers value correctness, identity, grant paths
or coverage over time from these statuses.

[Which six checks expose the fewest values?](EXPOSURE.md)
Try the [one-return plan](https://bryanxu3.github.io/AccessRisk/governance.html#acceptance/audit~497~6~sparse).
It retains the same budget bounds. Its south phone probe could still
return a value under an incorrect grant.
