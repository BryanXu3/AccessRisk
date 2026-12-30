# What expires when two tickets share a permission?

[Review the queue](https://bryanxu3.github.io/AccessRisk/queue.html#T06) · [Review an employee](https://bryanxu3.github.io/AccessRisk/term.html#T01/1) · [Change the dates](https://bryanxu3.github.io/AccessRisk/settle.html#days/0/3/both/1/6/view) · [Inspect a readback](https://bryanxu3.github.io/AccessRisk/settle.html#probe/remove_team/0/0) · [中文入口](../../README.zh-CN.md)

An East sales operator covers South quotations until December 31 and checks the South dashboard until January 2. Both dates are exclusive. Closing the quotation ticket should remove two South reads. Removing the dashboard team at the same time interrupts a separate, approved duty. Waiting for both tickets retains the extra quotation reads for two days.

| Review date | Active tickets | Minimum work to review |
| --- | --- | --- |
| [Dec 30](https://bryanxu3.github.io/AccessRisk/term.html#T01/0) | W11, W12, W13 | Keep four quotation reads and two dashboards |
| [Dec 31](https://bryanxu3.github.io/AccessRisk/term.html#T01/1) | W11, W13 | Limit Odoo to East after checking other company dependencies |
| [Jan 2](https://bryanxu3.github.io/AccessRisk/term.html#T01/2) | W11 | Leave the South view team and check both systems again |

This question also arises in [Entra access packages](https://learn.microsoft.com/en-us/entra/id-governance/entitlement-management-access-package-resources), where a second current assignment can retain membership. Here the inputs are synthetic tickets. The two lab applications are Odoo Community Sales and Grafana OSS. See [Odoo access rights and record rules](https://www.odoo.com/documentation/18.0/developer/tutorials/restrict_data_access.html) and [Grafana permission inheritance](https://grafana.com/docs/learning-hub/plan-your-access-model/05-scope/02-folder-permissions-beat-dashboard-permissions/) for the underlying product concepts.

For a handover across departments, the [offline queue](desk/README.md) compares each current employee with the outstanding approvals. It keeps excess access while waiting visible, omits incomplete comparisons from the denominator and separates a new proposal from the approved next step.

## Reproduce without any services

Run from the repository root with Python 3.12. These checks use only the standard library, the stored observations and the [two calibrated access catalogs](../paired_review/README.md).

```sh
python3.12 -ISB research/term_review/run.py --check
python3.12 -ISB research/term_review/handoff_lab/run.py --check
python3.12 -ISB research/term_review/calendar_grid.py --check
python3.12 -ISB research/term_review/routes.py --check
python3.12 -ISB research/term_review/settling.py --check
python3.12 -ISB research/term_review/run.py --compare research/term_review/repeat.json
python3.12 -ISB research/term_review/run.py --case T01
```

For an editable exercise, copy [the four normalized CSV files and their control file](exports) into an empty, trusted folder. The command below creates a new local report. Open `web/term.html` directly from this checkout and select the report through **打开本机报告**. The hosted demo has no report input.

```sh
workdir=$(mktemp -d)
cp -R research/term_review/exports "$workdir/in"
python3.12 -ISB research/term_review/run.py --input "$workdir/in" --output "$workdir/review.json"
```

1. In the copy, extend W12 through January 2 by setting its exclusive end to `2027-01-02`. Use a new output filename. At December 31 no ticket changes, so that intermediate review disappears. At January 2 both South duties end together.
2. Restore W12. Remove W13 from the tickets file only. The control file still expects it, so the whole import fails. A truncated export must never look like a genuine expiry.
3. Compare [T03](https://bryanxu3.github.io/AccessRisk/term.html#T03/0) with [T07](https://bryanxu3.github.io/AccessRisk/term.html#T07/0). The first retires a redundant direct grant. In the second, a direct grant has replaced team membership since approval, so a previously approved team change is stale.

## Input contract and cost of integration

The [intake](../../src/accessrisk/term_intake.py) accepts either [one reconciled JSON roster](roster.json) or this directory. The CSVs are normalized extracts for a declared population. They are **not** native product exports. Someone who knows the business must map real tasks, principals, role semantics and approval authority before they can be used.

| File | Required evidence | Failure example |
| --- | --- | --- |
| [controls.json](exports/controls.json) | Batch, business date, inclusive horizon, job ceilings, task definitions, independent list of employee, account and ticket identities | Missing worker, wrong scope, unsupported task |
| [people.csv](exports/people.csv) | One employee, department, job, both account aliases, revision, confirmation date, explicit completeness | Swapped account, stale confirmation |
| [odoo.csv](exports/odoo.csv) | One sales role, financial role and allowed company set per ERP alias | Missing company or unknown role |
| [grafana.csv](exports/grafana.csv) | Four team flags plus one South direct view grant per board alias | Blank or implicit permission |
| [tickets.csv](exports/tickets.csv) | Unique ticket, owner, duty code, inclusive start, exclusive end, recorded approval | Wrong owner, inverted dates, unapproved task |

Use UTF-8, the exact headers and explicit 0 or 1 flags. Both the batch and the date on each row must match. Bindings use exact opaque IDs across separate namespaces. Never join by display name. Supply up to 100 people, 16 tickets per person, and a horizon at most 366 days beyond the starting date. Files and written reports are capped at 3 MiB each. Use fresh, private filenames. An existing output is never replaced. Local files, labels and account codes can identify people. Only use pseudonyms and keep them outside public assets.

The control list should come from an independently reconciled inventory. Copying it from a partial extract defeats the completeness check. The checker cannot prove truthful input, publisher identity or approval authenticity. Use a single job assignment period and a common business calendar. Historical tickets belonging to a previous job require separate reconciliation. An invalid join, unknown configuration or unapproved task rejects the batch. A structurally complete row marked unconfirmed, incomplete or carrying financial duties stays on hold. A person with no current ticket also goes to review. Expiry alone is insufficient evidence of departure.

## From task windows to a recommendation

[The planner](../../src/accessrisk/term_review.py) treats as-of and each task boundary as review dates. Each later date assumes that earlier proposals succeeded. A future point is a forecast, never an instruction to run a stored change.

1. Join by exact department and job. Check that each task is eligible and every required or optional permission is inside the job ceiling. A job ceiling never grants rights on its own.
2. For date d take the union of required rights on tickets where `start <= d < end`. Add only expressly allowed optional rights on those tickets to obtain the upper bound. Every required right needs a source. Extra rights must fit inside the upper bound.
3. Search the [bounded configuration graph](../../src/accessrisk/cross_review.py). Available changes are sales-role replacement, switching between East and East plus South, changing one dashboard team or removing the direct source. Finance stays out of scope. Without a quotation duty, company membership is fixed. No new direct source may be added.
4. Preserve each requirement already covered, never grow the out-of-scope set and never add a regional conflict. Reading peers' quotations and editing that region's dashboard is the study's explicit separation-of-duties rule. A valid endpoint must cover the task with no conflict.
5. Rank feasible endpoints by optional rights, then active sources, then route length. Break route ties by accumulated conflicts, excess and missing requirements. One modeled role replacement is one step. This objective can prefer several steps over leaving an unnecessary source.

[The independent route check](routes.py) derives grants and directed edges separately. A breadth-first search compares reachable endpoints and path costs across 9 task profiles and 192 nonfinancial configurations per profile. [The result](routes.json) contains 1,334 proposals, 10 unchanged and 384 blocked. All 4,640 recommended transitions preserved the required invariants and the remaining route recomputed from each intermediate state. The 192 board-only cases kept company membership unchanged. This is bounded model agreement, not evidence of production coverage.

### What happens to an old approval?

```sh
python3.12 -ISB research/term_review/run.py --input research/term_review/exports \
  --approved research/term_review/handoffs/approved.json \
  --handoff research/term_review/handoffs/T05.json
```

[The recheck](../../src/accessrisk/term_guard.py) compares the previous and fresh rosters with a separate, synthetic [handoff trail](handoffs). It requires the original assignment and account aliases, same-day confirmation, exact purpose, version, expected route, a contiguous sequence of completed steps and current state including grant sources. Each receipt's observed rights must agree with its configuration. A ready or partly complete plan exposes at most one next proposal with the person, account pair, date, system and expected state. A completed plan suggests no action. Missing evidence holds. A new approval, date or changed source can invalidate the plan.

| Replay | Disposition | Implication |
| --- | --- | --- |
| [T05](handoffs/T05.json) | partial | The first step was acknowledged. Review only the South team removal. |
| [T06](handoffs/T06.json) | stale | A new task requires the South dashboard. Seek fresh approval. |
| [T07](handoffs/T07.json) | stale | Effective access is unchanged but its source differs. Rebuild the route. |

The host has to retain the original approved policy and authenticate each inventory and receipt. Steps are checked against the supplied data. The CLI cannot lock either service, prevent concurrent changes or attest the real author of a record. The [paired handoff experiment](handoff_lab/README.md) reconstructs these three trails from real lab observations. Its 26 checkpoints are separate from the calendar’s 48. Replaying both old steps on matched controls caused one repeated company change, one missing dashboard and one retained direct grant. Pausing left two and three excess capabilities on the changed cases until separate synthetic approvals arrived.

## What the experiments measure

### Calendar control

[The calendar experiment](calendar_grid.py) pairs two South duties drawn from quotations, dashboard view or both. Seven days admit 28 nonempty windows per duty type. Taking 84 variants two at a time with replacement gives 3,570 unordered schedules, including identical intervals. East remains active. An independent bitmap marks the days when each South right is required.

| Rule | Schedules with gaps | Days with gaps | Schedules with excess | Days with excess |
| --- | ---: | ---: | ---: | ---: |
| Remove every right on expiry, then add today's starts | 1,372 | 2,646 | 0 | 0 |
| Keep past grants while any South ticket is active that day | 0 | 0 | 1,008 | 2,016 |
| Recompute from active duties, then find an expressible endpoint | 0 | 0 | 0 | 0 |

[Results](calendar.json) cover 24,990 employee-days. The second policy also retains grants when different duties meet on the same day without any overlap. The browser compares the effective sets for this small, expressible catalog. The Python run additionally checks the plan search. These are exhaustive test inputs under a specific model, not estimates of employee risk.

### Real processes, synthetic calendar

[The isolated replay](native.py) uses Odoo Community 18.0-20261229 with PostgreSQL 17.12 and Grafana OSS 12.4.8. It advances an application-side calendar through five dates without changing system time. Both application processes stay up. Only synthetic accounts, quotations and empty test dashboards are touched. There is no production connector.

The 14 people and 31 tickets produce 29 decision points. Fourteen points suggest changes, ten match, two are blocked and three are held. One incomplete worker has no lab account. The other 28 starting states plus 20 individual changes yield [48 paired observations](observed.json) across 13 accounts per system.

- Each checkpoint confirms the actual configuration and identity, runs an employee-scoped Odoo search and reads six quotation IDs individually. The 48 searches and 288 reads must agree. ERP HTTP calls use in-process dispatch.
- Grafana uses loopback HTTP. Confirm the grants, compare search with reads by dashboard UID and probe editing on empty test dashboards. For nine visibility changes, wait for two consecutive paired observations at the expected status before the next step. Expected open is a matching UID with HTTP 200. Expected refusal is HTTP 403 plus absence from search. Treat 404 as indeterminate.
- Sampling uses planned offsets of 0, 1, 5, 10, 20, 25, 28, 30, 32, 35, 40, 45, 55 and 65 seconds, stopping on confirmation. [The verifier](observations.py) rejects missing, premature, overly late or inconsistent evidence. A missed confirmation aborts the experiment.
- The saved run made 852 Grafana HTTP requests including setup. It took 318.64 seconds after extraction, of which 291.03 seconds were in the sampling loops. Workers in one stage can wait concurrently. This excludes installation, approval, data mapping, privacy review and other integration work.

[A second, fresh run](repeat.json) agreed at all 48 checkpoints. It made 855 Grafana requests and took 328.98 seconds, including 294.01 seconds in the sampling loops. Agreement concerns the same synthetic cases. The different sampling counts are a reason to recheck the actual state instead of waiting a fixed duration.

### Search versus opening a dashboard

[The separate control](settling.py) uses three fresh instances. Each round has two accounts per condition and runs without restarting during changes. Each account contributes a baseline, eleven scheduled samples and a final read. The final read is a separate request, not a guaranteed time interval.

| Change in South | Accounts | First search | First GET | Last scheduled and terminal match |
| --- | ---: | --- | --- | ---: |
| Add view team | 6 | Hidden | 404 | 6 |
| Leave view team | 6 | Listed | 403 | 6 |
| Add direct view | 6 | Hidden | 200 | 6 |
| Remove direct view | 6 | Listed | 403 | 6 |
| Retain team, remove direct | 6 | Listed | 200 | 6 |
| Leave absent | 6 | Hidden | 403 | 6 |

[Raw observations](settling.json) show 18 immediate search/read disagreements and 6 indeterminate responses. These measurements identify a difference in observed interfaces. They establish neither the internal cause nor a universal delay. They do not measure visibility of underlying data sources.

## Run the two process experiments

Follow the [isolated setup instructions](../paired_review/README.md#reproduce-on-disposable-instances) through archive extraction. Use matching trusted distributions, PostgreSQL tools on PATH, a non-root local account, and the indicated environment. No address, credentials or personal files can be supplied to the runner.

```sh
"$work/venv/bin/python" -IB research/term_review/native.py --source "$src" \
  --grafana "$work/grafana-12.4.8" > "$work/terms.json"
python3.12 -ISB research/term_review/run.py --compare "$work/terms.json"
"$work/venv/bin/python" -IB research/term_review/settling.py \
  --grafana "$work/grafana-12.4.8" > "$work/controls.json"
```

The comparison checks validated final observations and allows sampling times to vary. The control runner validates the new series before printing it. Preserve new measurements separately. Rebuilding the public views with `run.py --build` and `controls.py --build` reads only the bundled studies. Run [the desk test](verify_web.py) and [the controls test](verify_controls.py) with Playwright and Chromium or `--webkit`.

This lab covers two roles of dashboard interaction, six quotation reads, two companies and a fixed set of grant paths. Other Odoo applications can depend on the same sales group and company configuration. A real reviewer must check those dependencies and any parallel changes before acting.
