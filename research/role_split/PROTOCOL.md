# A narrower read role for one member of a shared sales group

## Question

The [transfer roster](../term_review/roster.json) supplies three workers in the same East sales group. The existing catalog cannot express the first request. Would changing all three memberships resolve it without changing anyone else's work? Can a valid end state conceal a bad intermediate state?

Only the **quotation read** portion of the current day is in scope. A ticket owner sets the business answer, independently of a sales group's name or observed behavior. These are synthetic duties. No changes are authorized for production.

| Worker | Active ticket | Own East drafts | Unassigned East drafts | Other drafts |
| --- | --- | --- | --- | --- |
| T12, customer representative | W121 | Required | Outside approval | Outside approval |
| T13, regional intake | W131 | Required | Required | Outside approval |
| T14, team intake | W141 and W142 | Required | Permitted, optional | Outside approval |

The dashboard requirements on W131 and W142 remain separate. No Grafana change is proposed. For this trial the business owner allows a read-only role for T12. The original roster covers read scopes, so it cannot prove that removing write access is safe. Assessors must separately confirm that the worker needs no other sales features before considering any real substitution.

## Controls

All three start with an internal account, the same sales membership, no finance role and the same company. The new group supplies a model read grant and a rule for the assigned salesperson only. Leave built-in group definitions and company rules alone. Odoo describes the [combination of group rules](https://www.odoo.com/documentation/18.0/developer/reference/backend/security.html#global-rules-versus-group-rules). We expect a second group to leave unassigned drafts readable when both sales rules apply.

At every committed boundary, authenticate each worker separately, query the complete panel and read every individual record. Compare by identity before reducing to six classes. Each synthetic account has an own, unassigned and peer example in each of two companies. The full panel has 18 records. The three observations of a shared row describe three different readers. Model ACL queries report available operations at the model level only. No write, creation or deletion of an order by a worker is a study endpoint.

| Route | Boundary sequence | Predeclared distinction |
| --- | --- | --- |
| Bulk | Sales for all → narrow for all → undo | T13 loses required work. T14 loses an optional permission. Both are outside the request. |
| Add first | Sales → both → narrow | Check whether the old excess survives the first commit. |
| Drop first | Sales → neither → narrow | Check for an interruption even if the end state matches. |
| Replace | Sales → narrow in one commit | T12 should keep their own quotation. Check both bystanders. |
| Roll back | Attempt replacement and roll it back | Initial access should remain. A rollback cannot close the request. |

Only T12 changes in the last four comparisons. The bulk trial is an intentionally broader comparator. Restore the original sales membership before each independent route. Do not include restoration after the bulk trial as a remedy for T12. Reject missing rows, inconsistent account labels, contradictory readbacks or unstable results. An authorization denial and a successful empty search must remain distinguishable.

## Scoring and limits

At a checkpoint report missing required reads, reads outside the permitted set, and changes to a bystander's membership or model grants. An optional read that disappears is a change but does not count as lost work. A successful outcome covers active work, removes the excess and stays inside the declared change scope. Count intermediate states separately from the end state. Check rollbacks from the most recently committed observation.

Compare two new databases using stable row labels. Treat replay as a repeatability check, never as more employees. Checkpoints are sequential after transactions. They cannot establish atomicity for concurrent readers, prove cache invalidation for third-party clients or establish the safety of deploying a new role in another installation. No time-to-compromise, production prevalence or risk rate will be inferred.
