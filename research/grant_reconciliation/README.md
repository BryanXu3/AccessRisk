# Could the employee still check order progress?

From the repository root, run these offline checks with Python 3.12. The
scripts read only local synthetic fixtures and write to standard output.
They open no database connection and issue no access changes.

```sh
python3.12 -ISB research/grant_reconciliation/run.py --check
python3.12 -ISB research/grant_reconciliation/run.py --case residual
python3.12 -ISB research/grant_reconciliation/enumerate_cells.py --check
```

## One continuing duty, ten recorded configurations

[The PostgreSQL experiment](../../project-docs/PG_GRANT_ACCEPTANCE.md)
tested E101's approval and subsequent withdrawal. Its original target was
zero access for `residual` and `revoked`. Here we ask a separate question at
**every** step. If the east `track` duty continues, can E101 read exactly
its six order fields with the expected phone mask?

The replay checks the documented digest of the [saved matrix](../../web/grant-acceptance-data.js)
and recomputes the approval. [Results](results.json) retain both verdicts.
The experiment labels direct membership as 1 and group membership as 2.
These aliases are local to this comparison. Each step identifies a single
configuration and cannot establish coverage over the 30-day assignment.

| Recorded state | Visible | Missing | Extra | Mask errors |
| --- | ---: | ---: | ---: | ---: |
| Direct only, `matched` | 6 | 0 | 0 | 0 |
| Both paths, `inherited` | 14 | 0 | 8 | 0 |
| Group only, `residual` | 6 | 4 | 4 | 0 |
| Neither path, `revoked` | 0 | 6 | 0 | 0 |
| Wrong suffix, `bad_mask` | 6 | 0 | 0 | 1 |

Two single-path observations share two cells. Their union contains ten.
With both paths active, four additional fields appear in the south. In
the next step, losing direct membership removes those four excess cells
**and** four required east cells. Across all 280 observations, 17 required
cells are missing (11 denied, 6 filtered), 31 are extra and one visible
phone projection has the wrong suffix. Only `matched` and `repaired` meet
the continuing duty.

The [two one-day schedules](fixtures/) illustrate a modeling error.
Both map the group to `orders/east`. The [schedule solver](../../src/accessrisk/schedule_explanation.py)
predicts no new loss with only the group retained, whether the group is
fixed or protected for a later window. Those subjects have no database
measurements. Fixing a source constrains the optimizer but cannot establish
its field coverage.

[Compare the continuing duty](https://bryanxu3.github.io/AccessRisk/governance.html#acceptance/working~residual) or [repeat the separate 1,024-setting database sweep](database/README.md). The sweep uses one group path and two long-lived PostgreSQL reader sessions.

## Try an independent synthetic observation

```sh
python3.12 -ISB - <<'PY'
import sys
sys.path[:0] = ["src", "."]
from accessrisk.grant_reconciliation import reconcile
from research.grant_reconciliation.enumerate_cells import assignment, observation

jobs = assignment(["west", "north"])
probe = observation(["west", "north"], bad={"north"})
print(reconcile(jobs, probe))
PY
```

[reconcile](../../src/accessrisk/grant_reconciliation.py) derives required cells
from `enterprise_iam.approved`. Supply independent `subject`, `point` and
`paths` on both inputs. Use E101 or P001–P999, a unique run/step token and
distinct active direct/group IDs (1–99999, null when absent). The assignment
lists concurrent `duties` with one `track` entry per selected region. The
observation includes `order_lookup`, `order_masked`, ordered regions and
columns, and the structured `probe` from `pg_grant_acceptance.decode`.
Missing bindings, malformed probes and duties requiring another projection
return `unverified`. A `match` covers only this projection at that point.
Optional dashboards, source authenticity and future coverage remain unchecked.
The digest detects snapshot drift and supplies no signature.

## When one role changes two people's access

[Compare the order of the changes](shared/README.md) for two readers with continuing assignments. The [interactive replay](https://bryanxu3.github.io/AccessRisk/governance.html#acceptance/team~group-first~1) lets you inspect both sessions after each commit. A separate probe runs inside the writer's transaction window. Its lock timeout cannot establish the effective grant.

## Independent finite check

[enumerate_cells.py](enumerate_cells.py) creates 1,024 synthetic probes from
16 regional row sets and 64 column sets with the region selector readable.
Visible phone masks are correct. Each probe is compared to 15 nonempty duty
sets using a separate Cartesian-product reference. Of 15,360 comparisons,
1,440 have equal cell counts, 15 match exactly and 1,425 have misplaced cells.
The script independently counts equal totals using `6 × duty regions =
visible regions × readable columns`. These are combinatorial counts with
zero database queries. They estimate no deployment error rate.
