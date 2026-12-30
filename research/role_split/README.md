# One read-only job in a shared sales group

[Compare the three readers](https://bryanxu3.github.io/AccessRisk/split.html#bulk/1) · [Replace one membership](https://bryanxu3.github.io/AccessRisk/split.html#replace/1) · [Open the original request](https://bryanxu3.github.io/AccessRisk/queue.html#T12) · [中文](../../README.zh-CN.md#同一个销售组要给三个人一起换角色吗)

A customer representative only follows assigned quotations. Their current sales group also exposes three unassigned drafts. The stock catalog cannot satisfy [W121](../term_review/roster.json) exactly. A separate experiment creates a read-only group for the salesperson's own quotations, then observes the consequences for three members of the original group.

[![Three account-specific views of the same quotation panel in an isolated Odoo instance.](../../docs/images/role-split.png)](https://bryanxu3.github.io/AccessRisk/split.html#bulk/1)

## Which change fits the request?

[The business owner](panel.json) confirms that T12 can do this task with read-only access. T13 still picks up unassigned quotations. T14 may pick them up, but the job does not require it. The owner allows a change to T12 only.

| Membership change | T12 can read | Effect on the other readers |
| --- | --- | --- |
| Original sales group | Own draft and three waiting for assignment | T13 and T14 both read their own and the same three waiting drafts. |
| [Move everyone](https://bryanxu3.github.io/AccessRisk/split.html#bulk/1) | Own only | T13 loses required work. T14 loses an optional read. Neither change was in scope. |
| [Add the new group first](https://bryanxu3.github.io/AccessRisk/split.html#add/1) | All four until the second change | Neither colleague changes. |
| [Remove the old group first](https://bryanxu3.github.io/AccessRisk/split.html#drop/1) | Search denied, own draft unavailable until the second change | Neither colleague changes. |
| [Roll back](https://bryanxu3.github.io/AccessRisk/split.html#rollback/1) | Original four | All three retain the original access. The request remains open. |
| [Replace T12's membership in one commit](https://bryanxu3.github.io/AccessRisk/split.html#replace/1) | Own only | Both colleagues retain all four reads. |

All three single-subject routes that finish with the narrow group agree at the end. The intervening commits are what distinguish them. The experiment never changes a built-in group definition. It does not exercise concurrent readers.

**Read scope does not establish job viability.** The model-level ACL also loses write and create permissions. No worker performed business writes in this trial. A read-only confirmation is a separate input. Without it the planner cannot suggest this swap. The stock queue continues to flag T12 for manual role design.

## Reproduce with Python 3.12

Run from the repository root. The default verification uses the [saved evidence](observed.json), the standard library and no services. The [native instructions](NATIVE.md) repeat the experiment on two new Odoo Sales databases.

```sh
python3.12 -ISB research/role_split/run.py --check
work=$(mktemp -d)
python3.12 -ISB research/role_split/run.py --example "$work/panel"
python3.12 -ISB research/role_split/run.py --input "$work/panel/roster.json" \
  --scope "$work/panel/scope.json" --output "$work/review.json"
python3.12 -m json.tool "$work/review.json"
```

In the temporary scope file, change T12's `read_only_confirmed` to `false` and choose a new output file. The decision becomes `hold` with `confirm_other_duties`. Remove a colleague from just one input and the command refuses the batch. Changing an approved identity, date, revision, department, job, active ticket set or sales projection also invalidates the join.

- `--input` accepts an [existing roster or controlled CSV directory](../term_review/README.md) for a complete, separately reconciled East sales panel of 1–100 people. Everyone starts with the same sales membership, no finance membership and company A. Each must have an active obligation to read their own quotes. Other panels require separate calibration.
- `--scope` is an independent review of panel membership and business permission to consider changes. List all active tickets sorted by ID and list the projected sales rights in catalog order. `in_scope` permits a proposed change. `read_only_confirmed` attests that other duties tolerate the loss of non-read operations. Neither field authorizes provisioning.
- `--output` creates a new private JSON file. An infeasible panel emits issues and **no partial plan**. A valid proposal lists the retained and removed reads, expected positive and negative tests and model operations to recheck. Browser assets can be built only from the synthetic evidence.
- `review` requires human approval. `unchanged` means no proposal in this limited model. `hold` requires clarification, possibly widening the review scope. Malformed or contradictory inputs fail without writing a report. None of the commands changes a connected application.

## Independent checks

The [protocol](PROTOCOL.md) specifies the two colleagues' different duties. The [row verifier](audit.py) checks the fixture manifest and full returned ID lists before any aggregation. Across 11 observed boundaries, three ordinary users perform 33 searches, 594 individual reads (110 returned, 484 denied) and 132 model ACL checks **per run**. There are 18 distinct drafts. The three unassigned East drafts are a single permission class. Counts of drafts, permissions and people answer different questions.

The [planner](../../src/accessrisk/role_split.py) keeps bystanders fixed, covers required reads and disallows excess. Among feasible choices it minimizes optional reads, then number of memberships, then changed users. With fixed role definitions and no shared resource constraints this separates by employee. Role edits, team budgets or constraints between people would break that argument.

The [independent control](controls.py) compares each choice with all 64 joint assignments for three people. Each always needs their own read. Unassigned drafts are either required, optional or outside approval. Each person may be in or out of scope. For this grid only, every in-scope worker has the separate read-only confirmation.

| In the 216 combinations of jobs and change scopes | Panels meeting all constraints |
| --- | ---: |
| Move all three to the new role | 8 |
| Move every in-scope person, preserve everyone else | 64 |
| Choose by individual duties and scope | 125 |

On [13,824 candidate assignments](results.json) the planner and exhaustive reference agree. Of 125 feasible panels, 27 need no change and 98 merit a review. In the 91 others at least one excess lies outside the authorized change scope. The grid is a model check. It contains no new employee observations. These counts do not estimate production rates, certify a real directory export or cover dashboard permissions.

[Return to the review queue](../term_review/desk/README.md) · [Replay the original Odoo groups](../odoo_sales/README.md)
