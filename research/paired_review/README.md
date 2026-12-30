# A transfer across Odoo Sales and Grafana OSS

[Open the review](https://bryanxu3.github.io/AccessRisk/pair.html#E01/3) · [Inputs](fixture.json) · [Observed records](results.json) · [Planner](../../src/accessrisk/cross_review.py)

An East sales operator needs two types of quotation and the East dashboard. Removing South from Odoo stops the quotation reads. The South dashboard still opens through a team and a personal grant. Removing just one of those paths changes the configuration without changing what the worker can see.

For overlapping tickets and a date-by-date recheck without restarting Grafana, see the [expiry study](../term_review/README.md).

## Decisions on ten synthetic job assignments

| Case | Observation | Recommendation |
| --- | --- | --- |
| [E01](https://bryanxu3.github.io/AccessRisk/pair.html#E01/2) | Four quotations, the old dashboard and no new dashboard | Limit Odoo to East, remove South direct view and team membership, add East view |
| [E02](https://bryanxu3.github.io/AccessRisk/pair.html#E02/2) | A new reviewer must retain view and lose edit | Add view, remove edit, then expand the ERP role |
| E03 | Simultaneous peer reads and editing in East | Retain editing only |
| E04 | A time-limited assignment covers both companies | Add the second company and its view team. Review again at expiry |
| E05 | Personal sales also exposes unassigned quotations | No compliant role in the catalog |
| E06 | Both conflicting duties are required | Split the assignment |
| E07 | The Grafana binding is missing | Hold without touching either account |
| E08 | Access already fits | Leave unchanged |
| E09 | Both duties have ended | Remove invoicing before personal sales, then remove view |
| E10 | A team and a direct grant both supply South view | Retire the duplicate direct grant |

Nine mapped workers, 14 proposed steps, **23 paired checkpoints** including initial states. Six plans reach the specified target. Two workloads are blocked and one is already aligned. These are chosen examples. They do not estimate the frequency of excessive access.

### Why the order matters

The local policy separates reading a colleague’s quotation from editing its region’s dashboard. This separation is an explicit business rule. Neither application knows the other one's grants. For E02 we committed the same three changes twice on the same test identity, resetting between runs.

| Sequence | After step 1 | After step 2 | After step 3 |
| --- | --- | --- | --- |
| ERP first | Peer + edit | Peer + edit | Peer + view |
| View, remove edit, then ERP | Own and pool + edit | Own and pool + view | Peer + view |

Both end at the same grants. Two of the three intermediate or final checks in the ERP-first control show the forbidden combination. The suggested sequence has zero. The four control observations include the reset state and are separate from the 23 above. Keeping the dashboard readable requires overlapping view and edit briefly. Revoking edit first would interrupt a required task.

### What a check means

- Odoo Community 18 Sales, PostgreSQL 17.12. A separate user-scoped XML-RPC client lists assigned-company quotation canaries and reads each of six IDs. A setup identity independently verifies company, group, row ownership and draft state. The [Odoo experiment](../odoo_sales/README.md) supplies 18 calibrated configurations across 33 transitions. Its interpretation follows [Odoo record rules](https://www.odoo.com/documentation/18.0/developer/reference/backend/security.html).
- Grafana OSS 12.4.8, temporary SQLite store. Start a private loopback server. Provision organization Viewers, two folders, two empty dashboards and four teams. The five grant sources are East and South folder view teams, East and South dashboard edit teams, and direct South dashboard view. See [permission inheritance](https://grafana.com/docs/grafana/latest/administration/user-management/manage-dashboard-permissions/) and the [dashboard permissions API](https://grafana.com/docs/grafana/latest/developer-resources/api-reference/http-api/api-legacy/dashboard_permissions/). Each of 32 combinations has a separate calibration login.
- Recheck membership and direct grants. Read both known dashboard IDs as the employee. Editing means **open then save** a harmless version tag on the disposable fixture. An independent read must confirm a new version and tag or an unchanged version after denial. A dashboard that cannot be opened has no open-and-save path. No blind write is tested. HTTP 403 is the only accepted denial for the settled dashboard checks. A failed login, an unexpected response, a mismatched inventory or an inconsistent read aborts the run.
- On each of eight planned Grafana grant changes, sample the search listing and both direct GET statuses immediately. Restart the disposable Grafana process against the same database, recheck identity and grants, then measure the settled view and save results. This deliberately controls process state. **No restart is recommended for a real deployment.** The production equivalent would require an agreed propagation window, user-session checks and a hold on unresolved discrepancies.
- In the archived run **3 of 8** immediate listings differed from the later readable set. E01 step 3 still listed South while opening it returned 403. E04 step 2 returned 404 for South before a successful later read. Listing a title does not prove access to the dashboard. A 404 is inconclusive. These observations give no propagation time bound or root cause. The replay preserves raw immediate results separately from final-state assertions.

## Recompute or use another snapshot

Run from the repository root with Python 3.12. The offline flow uses only the standard library.

```sh
python3.12 -ISB research/paired_review/run.py --check
python3.12 -ISB research/paired_review/run.py --case E02
mkdir -p private
cp research/paired_review/fixture.json private/transfer-example.json
python3.12 -ISB research/paired_review/run.py --input private/transfer-example.json --case E08
```

Try removing the quotation task from E08's approved ticket, leaving only dashboard view. The proposal drops its sales group while the job ceiling stays the same. The private input path only prints a projection. It cannot update the published evidence or apply a change. Use pseudonyms, keep the file outside version control and review the result locally.

The fixture is the schema example. Supply one complete, reconciled assignment per person at a declared date. Bind a unique employee ID to unique ERP and dashboard IDs. Confirm the snapshot on that date. Match the department and job to exactly one approved task list and rights ceiling. The ticket must belong to that person, be approved and cover the date in the half-open interval [from, until). Combine only the tasks explicitly approved for that snapshot. The union of their requirements must fit the job ceiling. A missing ticket never implies a leaver. The explicit hand-back task `职责交回` can end both duties. The finance group stays fixed unless that task and the job policy allow removal. This input assumes a trusted authority has reconciled concurrent tickets and supplied the full grant inventory. It does not authenticate a ticket issuer, infer duties from job names, or schedule automatic expiry.

The planner searches a graph of **18 × 32 = 576 modeled pairs**. Each edge changes one sales role, one company scope, one permitted financial group or one dashboard source. No new direct grant or financial group is available. The two catalogs compose under an independence assumption. Only selected trajectories were exercised together.

1. Never drop a requirement already present, add a right outside the ceiling or introduce a new regional conflict. A conflict that disappears cannot return.
2. Require every task at the destination, enforce the ceiling and reject any remaining conflict.
3. Minimize nonrequired rights, then active sources (sales, finance, extra company, individual team and direct assignments), then change count. Break ties by accumulated conflict, excess and missing-task counts. Deterministic ordering resolves ties. One sales role replacement counts as one operation. The model assumes atomic replacement within that step.
4. For a new snapshot, obtain human approval, check unmodeled dependencies and verify effective rights again after each step. These results cover six quotation reads and two open/save pairs only. They say nothing about invoice processing, all company data, underlying Grafana data sources, SSO, group synchronization or simultaneous production changes.

## Reproduce on disposable instances

Use the [Odoo setup](../odoo_sales/README.md#reproduce) through installation of the Python dependencies. Keep its `work` and `src` variables and PostgreSQL tools on PATH. The recorded build used this [Grafana distribution](https://grafana.com/grafana/download/12.4.8) on Apple Silicon. Use the matching verified OSS archive for another platform. Binaries and data stores are not bundled.

```sh
curl -fsSL https://dl.grafana.com/grafana/release/12.4.8/grafana_12.4.8_31135008312_darwin_arm64.tar.gz -o "$work/gf.tgz"
echo "997a77c8dd158ce756eb2ab6f333d140008ad3e7866738fb900666b53b41372b  $work/gf.tgz" | shasum -a 256 -c - || exit 1
tar xzf "$work/gf.tgz" -C "$work"
"$work/venv/bin/python" -IB research/paired_review/native.py --source "$src" --grafana "$work/grafana-12.4.8" > "$work/pair.json"
python3.12 -ISB research/paired_review/run.py --compare "$work/pair.json"
```

Only use trusted source trees and executables. The native runner accepts no remote endpoint, tenant, credentials or custom employee input. It provisions and removes the test databases, restarts the disposable Grafana process on membership changes and writes empty synthetic dashboards. The offline checker validates identities, states, grant sets, observations and sequence against the bundled fixture. Reproduction compares settled outcomes, allowing timing and immediate search results to vary.

| Work in the archived run | Measurement |
| --- | ---: |
| PostgreSQL bootstrap and ERP module installation | 0.43 s + 14.09 s |
| Grafana startup, fixture setup and calibration | 0.72 s + 0.47 s + 1.47 s |
| Join inputs and search the plans | 1.58 ms |
| Readback for 23 paired checkpoints, excluding apply and restart | 3.54 s |
| ERP list and individual reads including the alternative order | 27 + 162 |
| Grafana HTTP requests including setup, calibration and controls | 862 |
| Whole native run after extraction | 31.19 s |

One local run on an already prepared machine. Downloads, dependency installation, mapping real roles, privacy review and business approval are excluded. ERP calls use in-process HTTP dispatch and Grafana uses loopback. Timing and request counts are descriptive, with no production latency or implementation-day estimate.
