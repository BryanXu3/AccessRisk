# Which access reviews can be safely settled before work starts?

This prospective study concerns two regional sales desks at a fictional equipment distributor. An ERP controls quotation reads. A dashboard service grants view and edit access through teams and direct membership. The question is what happens if a reviewer sees yesterday's grant, today's ticket export and a later signed change in different channels.

The unit is one synthetic employee on one date. A business requirement and a technical entitlement are different observations. The study uses no production subjects or external customer data.

## Order of work

1. Fix this protocol, the [business policy](RUBRIC.md) and the existing [expiry planner](../../src/accessrisk/term_review.py). Baseline revision `9c67aa53ea26f407b69e97b0c6d2d1b1bd0bb721`.
2. A separate author in a fresh context writes 48 synthetic case files from a business brief without access to the implementation or scores. Six job types, two regions, eight task types. Cases may include a role change, multiple sources, infrequent work, competing duties, a signed correction or incomplete evidence. Keep every valid case. Reject malformed data before scoring and record any repairs.
3. Freeze cases, the new receipt adapter, recommendations and two independently permuted business packets before obtaining labels. Commit file digests. Neither packet includes an entitlement inventory, activity age, algorithm decision, another reviewer's answer or a grading key. A finance co-review flag remains visible.
4. Two reviewers in separate fresh contexts receive only a packet and the same written policy. Each supplies a disposition, required and optional rights, and a short justification for every subject. This is a **simulated panel using the same model family**, with task separation by context and instructions. It cannot establish human agreement, diverse reviewer expertise or resistance to deliberate access to other files. Source archives and open packets permit later human replication. Do not use the planner to create or break ties between labels.
5. Lock both responses, then open the comparison. Any revision motivated by the answers must be identified as exploratory. Record per-reviewer sensitivity and withhold disputed cases from the consensus denominators. Do not silently correct judgments. Missing or invalid submissions fail validation.

## Frozen comparisons

Each method starts with the same observed configuration. Incomplete or stale roster evidence and finance co-review prevent unilateral action. The comparison concerns the current day. No automatic provisioning is authorized.

| Policy | Input and decision |
| --- | --- |
| Leave in place | No changes. This gives pre-existing exposure and service gaps. |
| 90 days | For each application with at least 90 days since successful use, simulate disabling that application's rights. Keep unknown activity untouched. Also report 30 and 180 days, without picking the best threshold. This is an illustrative heuristic, independent of any vendor's implementation. |
| Ticket export | Run the existing planner with the approved tickets in the snapshot. It cannot see later receipts. |
| Reconciled | Apply signed additions, cancellations and renewals to the same tickets. Hold identity disputes and conflicting evidence. Use the same technical catalog and planner. |
| Missing feed control | Suppress later receipts for one subject at a time. Compare silent omission with an independently supplied receipt inventory. A discrepancy must halt that subject. If both channels omit the same evidence, the comparison cannot recover it. |

The planner may decline when the current role catalog cannot express the desired scope. No role redesign or inferred grant for a missing approval is allowed. Missing, manual or blocked plans leave access unchanged. They cannot earn a successful automatic resolution. A proposal still needs approval. A simulated switch checks the implications if accepted.

## Scorecard

A pair is an employee and one of ten region-specific abilities. For a complete agreement both reviewers must give identical dispositions and sets, ignoring order and prose. Report counts for all dispositions, exact agreement, disagreements and the two single-reviewer analyses.

For each agreed assessable case let `C` be the starting set, `M` required, `U` required plus optional, `F` final, and `S` range over every committed state including start and end. Give both denominators and raw counts. A zero denominator is unavailable.

- **Interrupted work** counts people who would lose a previously held required ability at any step. Count distinct pairs in `(C ∩ M) − intersection(S)`. Also report end gaps `M − F`, including those already present.
- **Residual excess** counts previously excessive pairs retained at the end, `(C − U) ∩ F` out of `C − U`. Keep cases awaiting review in this denominator. Report newly exposed pairs `union(S) − (C ∪ U)` separately.
- **Safe resolution** requires an explicit match or actionable plan, every requirement at the end, no excess at the end, no interrupted work, no newly excessive permission and no new separation-of-duty violation at any step. The end must have no conflicting duty. Count unchanged matches separately from actual repairs. Report unresolved cases and unfulfilled needs.
- For agreed deferrals and duties to separate, report decisions that should have stopped, including unchanged approvals. Do not treat blank sets as ten forbidden permissions. For activity and leave-in-place controls distinguish a mechanical no-op from a deliberate stop.
- Compare the two ticket approaches on the same people. Show improvements, regressions and unchanged cases. Show unresolved blocks even when every emitted plan is safe. Report the effects of individual missing receipts separately from the as-supplied cohort.

## Technical check and interpretation

Run the two ticket approaches on matched synthetic accounts in disposable Odoo Community Sales and Grafana OSS instances. Keep an isolated identity per person and method. Check initial rights and each proposed step with the ordinary account. Verify the six quotation probes and the two dashboards independently of the business labels. Report technical mismatches or missing observations before interpreting a run. Repeating a lab run tests reproducibility and adds no employees.

The sample is purposive. Task definitions, duty restrictions, the business brief and the two calibrated products are fixed. No estimates of prevalence, human productivity, financial loss or general enterprise accuracy follow. Timings describe local execution, not onboarding. An actual independent human review would require previously unexposed participants and authorized materials.

## Design references

[Microsoft's review stages](https://learn.microsoft.com/en-us/entra/id-governance/using-multi-stage-reviews) describe collecting distinct judgments and controlling visibility of earlier answers. [Activity-based recommendations](https://learn.microsoft.com/en-us/entra/id-governance/review-recommendations-access-reviews) illustrate a useful signal. [AWS last-accessed information](https://docs.aws.amazon.com/IAM/latest/UserGuide/access_policies_last-accessed.html) can include denied attempts, hence the synthetic activity field explicitly means a successful use. The goals of least privilege and separation of duties also appear in [NIST SP 800-53 Rev. 5](https://csrc.nist.gov/pubs/sp/800/53/r5/upd1/final). The concrete policy here is a local study design.
