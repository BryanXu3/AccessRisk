# How much does a second signature depend on the business reference?

[Change two reference decisions](https://bryanxu3.github.io/AccessRisk/blind.html#sign/reference/2/0) · [Inspect the original proposals](README.md) · [Run the comparison](joint.py)

In the published simulation, reviewing later receipts stopped five approvals. Suppose two of those five proposals actually deserved a signature. The desks seeing the ticket export would then make three wrong approvals. The desks seeing the receipts would block two acceptable proposals. With one point for each correct approve-or-stop decision, the advantage falls from **five people to one**. If three of the five deserved approval, the advantage reverses.

This is a post-hoc sensitivity analysis. It asks how much the comparison depends on who judges the underlying work. The original [requirements study](../README.md) and [signing protocol](PROTOCOL.md) keep their published results. A new round uses six fresh submissions on the same fictional casebook.

## What stays fixed

A and B separately judge the duties of all 48 people, without seeing proposed changes. The ticket export had already stopped 23 cases before anyone could sign. Those people remain in the check of business agreement and outside the signing score, even if A or B would have allowed work to proceed.

For the remaining **25 people** the plan stays fixed. Twelve proposals contain steps and 13 confirm existing access. The [two recorded runs](../README.md#reproduce-the-observations) supply the starting rights and each intermediate state. The comparison never substitutes the plan that a planner might produce with additional receipts.

K/L form one pair and M/N another. Each pair contributes one decision per person under each evidence condition. The [assignment](assignment.json) determines which desk saw the ticket export (`snapshot`) and which saw the same proposal with available receipts (`supplemented`). Only nine people had later receipts. The other 16 had the same business facts in both conditions. **Both** desks seeing a condition must sign for that proposal to pass. A single return or hold stops it.

## Run a separate round

Use Python 3.12 from the repository root. The commands require only the standard library and the checked-in study files. To verify the illustration with the sealed simulation, run the read-only check.

```sh
python3.12 -ISB research/blind_review/signoff/joint.py --check
```

For new judgments, prepare two business-only forms and four separately ordered signing packets. Keep the location and assignment map with the organizer.

```sh
work="$(mktemp -d)"
python3.12 -ISB research/blind_review/run.py --prepare "$work/requirements"
python3.12 -ISB research/blind_review/signoff/run.py --prepare "$work/signing"
```

1. Give each of A and B only the corresponding `review-A.html` or `review-B.html` form. Collect the final JSON download. The `accessrisk.ballot.v1` envelope binds the seat and packet digest to 48 ordered answers. Retain that envelope.
2. Give each of K, L, M and N only their own Markdown packet. Collect an array of 25 objects in packet order. Each has exactly `ref`, `decision` and `reason`. A matching signing form's final download uses this same array. Follow the [signing instructions](GUIDE.md).
3. Keep the six seats separate until all final submissions are in. Use only the fictional evidence. Keep reasons and the files containing them private. Save the six files in the work directory under the names below, or substitute their actual file names in the same order.

```sh
python3.12 -ISB research/blind_review/signoff/joint.py \
  --compare "$work/A.json" "$work/B.json" "$work/K.json" \
            "$work/L.json" "$work/M.json" "$work/N.json" \
  --out "$work/joint.json"
```

The comparison reads the six supplied files and verifies the frozen design, scoring rules, measured trajectories, assignments and packet hashes. It does not read earlier requirements ballots, signature submissions or prior business scores. It rejects drafts, duplicate properties or files, wrong seats, missing or reordered answers and invalid reasons. Use regular files outside the published study and a fresh output file in a private directory outside the checkout. The command never overwrites a previous report.

## Read the result

The JSON schema is `accessrisk.joint-review.v1`. A local run has `source` set to `local`. The report omits free text and file paths. It still links decisions to fictional IDs, so keep it separate from the public study.

For each proposal the [business scorer](../../../src/accessrisk/business_panel.py) evaluates the entire measured export path twice, once under each reviewer's requirements. An assessable proposal earns **sign** if it resolves the work safely and **return** otherwise. A deferral or required separation of duties earns **hold**. Each person's `cases` entry gives these two `targets`, the four structured `votes`, both dual-signature outcomes in `approved`, the receipt count and whether the proposal contains steps (`changed`).

| List under `disagreements` | People checked | When an ID appears |
| --- | ---: | --- |
| `all_scope` | 48 | The disposition, required rights or optional rights differ. The comparison uses `same_choice` and ignores order and reasons. |
| `proposal_scope` | 25 | The same full disagreement occurs on a proposal that reached signing. |
| `target` | 25 | The two business judgments imply different answers among sign, return and hold. |
| `boundary` | 25 | Exactly one business judgment makes the proposal eligible to sign. |

For example, A might allow an optional right absent from every measured state while B omits it. Both could still find the proposal safe. A return and a hold also differ, yet both stop approval. The lists preserve those distinctions. The 23 IDs in `excluded` have no signing targets or votes.

The `reviewers.A` and `reviewers.B` sections both score **all 25** proposals, including disagreements. Within each condition, count the IDs in `unsafe_approved` against `unsafe` and those in `acceptable_blocked` against `acceptable`. Unsafe here includes missing authority as well as an unacceptable path. A zero denominator leaves a rate undefined. Binary `correct` is 25 minus the sizes of the two error lists. This score gives either error the same weight. A prevented signature earns no credit for repairing access.

## Two different sensitivity questions

**Which reference should apply to each person?** For reviewer `r`, let `d(i,r)` be 1 if the supplemented decision is correct and the export decision is wrong, −1 in the reverse situation and 0 if the two are equally correct or equally wrong. The sum is that reviewer's `gain`. To get `gain_bounds.min`, sum the smaller of A's and B's contribution for each person. For `gain_bounds.max`, sum the larger. Each choice applies to **both** conditions for that person.

Both endpoints are attainable because the choice for one person puts no constraint on any other. The interval can extend beyond both whole-reviewer totals. It describes the extreme totals, and intermediate integers can be skipped. No one is counted twice. A different label for somebody approved in both conditions can change absolute accuracy while contributing zero to the difference.

**What if both reviewers share a mistake?** Starting separately from A and B, `worst_gain[k]` is the smallest gain after flipping the binary eligibility of **at most** `k` distinct people. Each flip costs one unit and applies to both conditions. Flipping a +1 turns it into −1, flipping a −1 helps, and flipping a zero leaves it zero. If there are `w` positive contributions, the sharp lower bound is `gain − 2 × min(k, w)`. Each array covers budgets 0 through 25. This calculation permits labels outside the A/B choices and keeps the signing votes unchanged.

In the published simulation both reviewers agree on all 48 scopes. Their per-person choice interval is [+5, +5]. The separate shared-error calculation gives the following results.

| Maximum eligibility changes | 0 | 1 | 2 | 3 | 4 | 5 or more |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Worst gain in correct decisions | +5 | +3 | +1 | −1 | −3 | −5 |

The [interactive example](https://bryanxu3.github.io/AccessRisk/blind.html#sign/reference/2/0) lets `x` of the five stopped approvals become eligible and `y` of the 20 common approvals become unsafe. The two correct counts are `20 + x − y` and `25 − x − y`. Their difference is `5 − 2x`. The shared errors in `y` still matter to both desks. This shortcut depends on those archived votes. The [tests](../../../tests/test_joint_review.py) enumerate both kinds of relabeling on a separate example with gains, losses and ties.

These are exact counts under specified assumptions. They give no probability of reviewer error, confidence interval, monetary valuation or estimate of human performance. The archived judgments came from the same model family. A file cannot establish reviewer identity, independence or prior exposure to this public casebook. No permissions are changed.
