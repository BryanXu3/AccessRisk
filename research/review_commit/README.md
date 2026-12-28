# Two reviewers, one remaining grant

In the delayed example, both reviewers check the same employee's grants. One removes a group membership and the other removes a direct grant. Each decision would preserve the employee’s required access on its own. Can both decisions safely commit?

[Replay the delayed gap](https://bryanxu3.github.io/AccessRisk/governance.html#joint/race~delayed~AB~revision_today) · [Recorded transactions](observations.json) · [Joint planning](../joint_withdrawal/) · [Source](postgres.py)

## A gap that starts six weeks later

S02375 needs three dashboard fields in the North for 60 days. A group membership and a direct grant each cover the full term. A third role supplies the same fields until day 45.

| Event | Reviewer A | Reviewer B |
| --- | --- | --- |
| Read | Removing membership 1 would lose zero required permissions. | Removing grant 2 would lose zero required permissions. |
| First commit | Membership 1 is removed. | The original preview still says zero. |
| If B uses the preview | | Both removals commit. The employee retains access for 45 days, then loses 3 fields for 15 days. |
| If B checks only today | | The roster changed. A fresh check sees the temporary role and accepts the removal. |
| If B checks the term | | The fresh check finds 45 uncovered permission-days and withholds the change. |

The test calls one operation on one field in one region for one day a **permission-day**. It counts only required access that the unmodified roster could cover on that day. Existing gaps are reported separately. Intervals include the start and exclude the end.

## Results on PostgreSQL 17.12

Two independent reviewer sessions read before either writes. The harness then releases the writes in a specified order. A third session reads the final grants and recomputes coverage. The six fixtures run in both commit orders for each method. Each row below uses **the same 12 schedules**, with 24 requested changes.

| Check and commit | Schedules with new gaps | Lost permission-days | Restarts | Changes withheld | Changes committed |
| --- | ---: | ---: | ---: | ---: | ---: |
| Preview outside transaction, serializable write | 8 | 1,110 | 0 | 0 | 24 |
| Read Committed | 8 | 1,110 | 0 | 0 | 24 |
| Repeatable Read | 8 | 1,110 | 0 | 0 | 24 |
| Serializable with full retry | 0 | 0 | 8 | 8 | 16 |
| Version check, day 0 only | 2 | 90 | 10 | 6 | 18 |
| Version check, full term | 0 | 0 | 10 | 8 | 16 |

The first comparison locates the decision boundary. Performing only the final write inside a serializable transaction leaves the preview outside that transaction. Each reviewer changes a different row. Both commits can stand even though the decisions together create a gap.

The serializable variant includes **the coverage query and the mutation** in one transaction. On SQLSTATE `40001` it runs the complete decision again. PostgreSQL documents the [isolation levels](https://www.postgresql.org/docs/17/transaction-iso.html) and the need to [retry the entire transaction](https://www.postgresql.org/docs/17/mvcc-serialization-failure-handling.html). A conflict can depend on the query plan, so the offline verifier allows a restart on a harmless pair. The stored counts describe this database build and run.

The version variant reads one employee revision and coverage in a single Read Committed statement. The transaction conditionally advances that revision before changing a route. A stale revision discards the preview and starts a new decision. This also forces two rechecks for S02000, even though both removals are safe. A revision works only if every change relevant to the check also advances it. Changes to shared roles, catalogs or job requirements would need equivalent coordination across the affected employees.

## Controls and scope

| Fixture | Requested sources | New loss if both commit | First affected day |
| --- | --- | ---: | ---: |
| S00022 · duplicate payment routes | 1 and 2 | 270 | 0 |
| S02375 · expiring backup | 1 and 2 | 45 | 45 |
| S00014 · existing identity gap | 2 and 3 | 60 | 0 |
| S00411 · order lookup | 1 and 2 | 180 | 0 |
| S02000 · retained dashboard | 2 and 3 | 0 | — |
| S00022 and S02375 · separate people | 1 and 2 respectively | 0 | — |

S00014 already lacks 120 permission-days. They are excluded from the 60 newly lost. The two harmless controls test the cost of withholding or restarting unrelated changes. The fixtures were selected to expose specific cases. There is no incident-rate estimate or performance comparison.

The database holds **synthetic entitlement records**. Two reviewer sessions share one restricted login. They can update the active flag and revision only. No database roles, live IAM grants or production records are revoked. The fixture permits exactly two in-flight requests, one per source, with a single retry. The experiment assumes fixed duties and pre-existing grants throughout the replay. It does not cover clock changes, process loss, delivered notifications or external identity providers.

## Reproduce

From the repository root with Python 3.12, check all 72 recorded trials without Docker.

```sh
python3.12 -I -S -B research/review_commit/run.py
.venv/bin/python -B -m pytest -q research/review_commit
```

The [offline verifier](model.py) regenerates the seven synthetic tables locally and checks their recorded digest and the 2026-12-13 review date. It compares the complete [inventory](../../web/governance-batch-data.js) against the regenerated export using SHA-256 before reading the five employees. Both replay modes stop if the snapshot is missing or differs, even when the input label and aggregate gap counts still match. This binds the ordered field dictionary, regions, assignments and task dates to the local fixture.

An independent flat role matrix supplies the daily coverage check. It rejects missing or duplicate schedules, contradictory commits, prior losses counted as new ones and outcomes inconsistent with that calculation. An offline match cannot prove where a saved trace came from. The live runner expands inherited roles and issues SQL against the same verified inventory.

For the optional native run, use the project's existing local Colima setup and the `accessrisk-v3-postgres` image described in the [database lab](../../project-docs/PG_GRANT_ACCEPTANCE.md). The [fixture](../../scripts/verify_pg_grant_acceptance.py) creates a private, network-disabled container with temporary storage and removes it after the run. No image is pulled. No server address is accepted.

```sh
unset DOCKER_CONTEXT
export DOCKER_HOST="unix://$HOME/.colima/default/docker.sock"
python3.12 -I -S -B research/review_commit/run.py --postgres
```

This checks the full recorded output, including the PostgreSQL build. Use `--postgres --write` only to deliberately refresh a reviewed fixture, then inspect the difference. The committed output omits raw process identifiers, SQL logs and local paths.
