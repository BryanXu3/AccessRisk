# Which changes can the next reviewer pick up?

Open the [review queue](https://bryanxu3.github.io/AccessRisk/queue.html#T06) and search for W63. A newly approved reporting duty needs the South dashboard. The old sheet would take it away. The current proposal can be sent for review but does not inherit the old approval.

[![Reviewing T06. The left column filters employees by department, job and status. The selected record compares current access with active tickets and proposes one change.](../../../docs/images/queue.png)](https://bryanxu3.github.io/AccessRisk/queue.html#T06)

## Reconcile the numbers

The sample covers 14 synthetic employees on the first day of the [expiry study](../README.md). Eight need no change. Six have work outstanding. Thirteen have sufficiently complete inputs to compare the modeled capabilities. One is held out of the totals. Count an excess grant once per **employee and capability**, even if two paths confer it.

| Employee | Today's decision | Excess | What a reviewer should do |
| --- | --- | ---: | --- |
| [T06](https://bryanxu3.github.io/AccessRisk/queue.html#T06) | Reapprove | 2 | Keep the dashboard for W63. Review closure of two South reads. |
| [T07](https://bryanxu3.github.io/AccessRisk/queue.html#T07) | Reapprove | 3 | The direct grant has replaced a team. Verify the new source before proposing removal. |
| [T05](https://bryanxu3.github.io/AccessRisk/queue.html#T05) | Resume review | 1 | The company change is acknowledged. Check only the next step. |
| [T03](https://bryanxu3.github.io/AccessRisk/queue.html#T03) | New proposal | 0 | Retiring a redundant direct grant can simplify the configuration without changing access. |
| [T12](https://bryanxu3.github.io/AccessRisk/queue.html#T12) | Manual | 1 | The role grants an extra quotation category. A smaller role is unavailable. |
| [T10](https://bryanxu3.github.io/AccessRisk/queue.html#T10) | Hold | Unknown | Recover the missing ticket evidence before comparing capabilities. |

Five of the seven excess pairs belong to the two people awaiting reapproval. A pending recommendation does not remove access. The [separate measured comparison](../handoff_lab/README.md) tests the effects of blindly executing the old sheet on matched accounts.

T12 remains a manual review in this catalog. The separate [role design study](../../role_split/README.md) replays three people on a clean Odoo database with an experimental group, including the two colleagues outside the request. The private report contains no link to that public example.

## Create a local report

Use Python 3.12 from the repository root. Only the standard library and this checkout are needed. No server, package installation or credentials are required.

```sh
root=research/term_review
work=$(mktemp -d)
python3.12 -ISB "$root/desk/run.py" --check
python3.12 -ISB "$root/desk/run.py" --input "$root/exports" \
  --approved "$root/handoffs/approved.json" --handoffs "$root/handoffs" \
  --output "$work/review.html"
```

Open the generated file locally. Change the output suffix to `.json` to inspect the same queue as data. Each output must use a new path outside the checkout or inside its ignored `private/` directory. Never publish a generated report. It contains every included account, job, ticket reference and permission, even if you filter the screen or print a single entry.

* `--input` is the complete current [roster or normalized CSV batch](../README.md). The department and job determine eligible tasks and a ceiling. Approved active tickets determine required and explicitly permitted capabilities. Two inventories supply the current configuration. A login date alone does not confer or revoke a grant.
* Supply `--approved` and `--handoffs` together for unfinished changes. The former is an **independent earlier roster of pending people**, all with an original proposal. It can be a subset of the current population. The latter is a directory of `ID.json` handoff documents. When both are omitted no old approval is assumed. The code cannot establish whether an upstream owner omitted an outstanding change from the original register.
* A duplicate account, missing pending employee in the new roster, unknown handoff file, malformed JSON or invalid common policy fails the batch. A missing or inconsistent individual receipt for a listed employee can hold that person separately. Only `resume` exposes `next`. A completed change is `closed`. A proposal requiring new approval has no approved next step.
* `current − allowed` counts excess. `required − current` counts missing. A held row has null comparison fields. `summary.known` gives the denominator. Zero measured differences with no assessed people is not a clean review. A future boundary is a reminder to obtain a new snapshot.

### Remove one receipt from a copy

```sh
root=research/term_review
work=$(mktemp -d)
python3.12 -ISB "$root/handoff_lab/run.py" --export "$work/practice"
mv "$work/practice/T05.json" "$work/saved.json"
python3.12 -ISB "$root/desk/run.py" --input "$work/practice/revisit" \
  --approved "$work/practice/approved" --handoffs "$work/practice" \
  --output "$work/missing.html"
```

T05 is now held. T06 and T07 still require reapproval. The two remaining assessed people have five excess pairs between them.

## Confidence and limits

[The classifier](../../../src/accessrisk/term_queue.py) validates both inventories before scoping the [receipt check](../../../src/accessrisk/term_guard.py) to one employee. The generated private view omits the original case titles, links, URL identifiers and browser storage. It embeds a projection as inert data. Only its bundled script and styles are used. The file cannot authenticate its own producer or conceal the report from someone who has the file.

```sh
work=$(mktemp -d)
python3.12 -ISB research/term_review/desk/controls.py --check
python3.12 -ISB research/term_review/desk/controls.py --output "$work/group.html"
```

The [capacity check](controls.py) repeats ten hand-specified cases under distinct identifiers, then changes all three input orders independently. It checks all 100 decisions, the next actions and exact differing permissions. It covers ready, partially executed and complete plans, including a missing receipt and a task missing its required view. This is a deterministic check at the supported batch limit. It does not estimate a population rate or certify any production grants. All recommendations depend on a trustworthy, complete snapshot, valid approvals and the two calibrated system catalogs.
