# When individually redundant grants cannot be withdrawn together

**813 of 880 employees with at least two individually removable sources would lose required access if those sources were withdrawn together.** For 810 the first gap starts immediately. Three only lose coverage later. The simulation uses the [fixed synthetic roster](../../project-docs/GOVERNANCE_BATCH.md) dated 2026-12-13. The generator deliberately creates duplicate paths. These counts cannot estimate an incident rate for real employees.

[Review S02375](https://bryanxu3.github.io/AccessRisk/governance.html#joint/S02375) · [Read-only model](../../src/accessrisk/joint_withdrawal.py) · [Results and five complete examples](results.json) · [Daily reference](oracle.py) · [Tests](../../tests/test_joint_withdrawal.py)

## Reproduce or inspect one employee

Run from the repository root with Python 3.12+. The replay and CLI use the standard library, bundled synthetic inputs and a temporary directory. They have no live IAM connector. Only an explicit `--write` replaces this study's results file.

```sh
python3.12 -I -S -B research/joint_withdrawal/run.py --check
python3.12 -I -S -B research/joint_withdrawal/run.py --employee S02375 --remove 1 2
python3.12 -I -S -B research/joint_withdrawal/run.py --employee S02000
python3.12 -I -S -B research/joint_withdrawal/run.py --employee S00411 --remove 2 --preserve-optional
python3.12 -I -S -B research/joint_withdrawal/run.py --employee S00059 --conflicts-first
.venv/bin/python -B -m pytest -q tests/test_joint_withdrawal.py
```

`--employee` selects one of the 5,000 synthetic employees. `requested` simulates all listed sources together. `recommended` searches only subsets of that selection, including the empty set. Omitting `--remove` uses all active sources. A direct assignment and one person's membership edge are separate sources. A group trial leaves the group, its roles and every other employee unchanged. Numeric IDs are local to the selected employee.

For **S02375**, either G1 or G2 can be removed alone. Together they leave only G3, an inherited route to the same three north-region dashboard fields. That route expires 45 days into a 60-day task. The CLI reports `from` 2027-01-27 and `until_exclusive` 2027-02-11, giving 3 fields × 15 days = **45 new required item-days lost**. The proposed subset contains only G1. G2 would work equally well.

The Python API accepts a trusted row from `build_batch()["people"]` or the original synthetic CSV reader. It computes permissions from duties and assignments without using login, activity, prioritization or precomputed impact labels.

```python
from accessrisk.governance_batch import build_batch
from accessrisk.joint_withdrawal import WithdrawalCatalog

catalog = WithdrawalCatalog()
row = next(p for p in build_batch()["people"] if p["id"] == "S02000")
review = catalog.prepare(row)
before = review.baseline()
trial = review.simulate("S02000", [1, 2, 3])
plan = review.recommend("S02000", [1, 2, 3], preserve_optional=True)
assert trial["lost_item_days"] == 180
assert plan["remove"] == [2, 3]
```

## What the comparison measures

An item is one distinct action, field and region for one employee. An item-day counts one day of that capability, regardless of how many paths provide it. A conflict region-day counts one region where the same person can both submit and approve payments for one day. These are counts of capabilities. No weights estimate severity, cost or actual use.

The cohort excludes 268 departures, then 125 people without active grants, then 106 with incomplete catalog metadata. The remaining 4,501 people have 7,376 active sources. Of these, 2,492 could individually disappear without creating a required gap anywhere in the known term. They belong to 1,404 employees, including the 880 with two or more candidates. The 552 people with prior gaps remain in the study. Among the 813 affected by a direct merge, 84 already had gaps.

| Strategy | Sources removed | People with new gaps | Required item-days lost | Excess item-days removed | Optional item-days lost | People still in conflict |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Keep all | 0 | 0 | 0 | 0 | 0 | 170 |
| Merge individually clear trials | 2,492 | 813 | 141,420 | 198,022 | 19,182 | 12 |
| Recheck in ascending ID order | 1,658 | 0 | 0 | 135,037 | 2,883 | 18 |
| Recheck by current marginal gain | 1,565 | 0 | 0 | 145,657 | 1,383 | 98 |
| Marginal gain with exposure tie break | 1,565 | 0 | 0 | 146,377 | 1,383 | 98 |
| Exact default | 1,565 | 0 | 0 | 146,377 | 1,383 | 98 |
| Exact, protect optional coverage | 1,563 | 0 | 0 | 142,126 | 0 | 99 |
| Exact, conflicts first | 1,645 | 0 | 0 | 146,377 | 3,063 | 18 |

The original roster contains 499,047 excess item-days, 106,926 covered optional item-days, 55,278 already missing required item-days and 1,797 conflict region-days. The direct merge violates the required-coverage constraint. Its larger reduction in excess access comes with lost task coverage.

**The default policy leaves conflicts for human review.** It admits only subsets with zero additional required loss. It then maximizes excess item-days removed, minimizes approved optional item-days lost, maximizes the number of source edges removed and finally picks the lexicographically smallest sorted source IDs. The last two rules favor simpler inventories and reproducibility. A tie gives no evidence that changing one membership is operationally preferable.

- `--preserve-optional` makes zero optional loss a hard constraint. This changes the default selection for 17 employees. For S00411, withdrawing G2 clears 180 excess item-days but loses 90 optional dashboard item-days. When G2 is the only candidate the strict mode leaves it in place.
- `--conflicts-first` minimizes residual conflict region-days before comparing excess access. Residual conflicts fall from 761 to 201 region-days, at a cost of another 1,680 optional item-days. For S00059, the independently permitted payment roles conflict in the north. Withdrawing G3 resolves that conflict but loses 21 optional item-days. Both switches can be combined, in which case optional coverage remains mandatory.

## Why the baseline matters

The ID-order rule rechecks the accumulated set and accepts every next source that preserves required coverage. Marginal greedy takes the best feasible one-source addition under the default ranking, stopping when none improves it. Compared with these two strategies the exact search clears more excess access for 39 and **one** employee respectively.

The one case is **S02000**. G1 provides just the dashboard. G2 and G3 each provide that dashboard plus the same 12 excess items. All single trials remove zero net excess. Starting with G1 forces retention of a broad role. Removing G2 and G3 together instead eliminates 12 × 60 = 720 excess item-days.

After seeing this case we tried breaking marginal ties by higher gross day-zero excess on that source before source ID. **This post-hoc greedy rule matched the exact selection for every employee in the fixed sample.** The data show the need to recheck combinations. They provide little support for a general advantage from exhaustive search.

A separately constructed counterexample in `hand_built_counterexample` shows the limit of that tie break. A 30-day reconciliation task has one maker path and two checker paths. Removing the maker immediately eliminates three excess fields. Removing one checker eliminates none. Greedy keeps a checker and clears 90 excess item-days. Removing both checkers instead clears 120, with the maker still covering reconciliation. This synthetic case contributes to none of the cohort counts.

## Calendar and verification

Each trial removes sources at day zero. All records start on or before this date, so a given item's required, permitted and available intervals each end once. Use the latest applicable deadline across simultaneous posts and the latest expiry across surviving paths. The horizon ends with the last known active task. Future starts are rejected. Expired paths cannot be selected.

For an item, let `r` and `p` be its last required and permitted deadlines, `b` its original coverage end and `a` its coverage end after removal. Missing deadlines are zero. Coverage is capped at the horizon. Intervals include the start and exclude the end. Discard intervals whose start is at or after their end.

| Quantity | Interval |
| --- | --- |
| Prior gap | `[b, r)` |
| New required loss | `[a, min(b, r))` |
| Approved optional loss | `[max(a, r), min(b, p))` |
| Excess removed | `[max(a, p), b)` |

For S00014 the four missing contact fields already contribute 120 item-days. Withdrawing G2 and G3 adds ten fields for six days, a separate 60 item-days. For S00022 withdrawing both the direct and group paths loses nine items for 30 days. In the five saved examples, `prior` and `impact` refer to zero-based `policy_atoms` indexes in the [batch snapshot](../../web/governance-batch-data.js). The CLI expands these to names and dates.

The [replay](run.py) regenerates the seven synthetic tables and checks every eligible single-source interval against the existing batch engine. The [independent reference](oracle.py) reads raw assignments, the [flat role matrix](../../scripts/study_governance_batch.py), frozen field projections and shared duty rules. It rebuilds rights day by day, decodes interval claims to atom sets, and ranks the remaining rights of all **16,908 subsets** including empty and individually harmful choices. It checks **525,876 subset-days** and **13,503 selections** across three policies, failing on disagreement. Separate tests cover 72 timing and scope combinations, tampered evidence, cross-employee IDs and incomplete records. The two implementations share synthetic inputs and policy definitions, so agreement cannot establish that those rules are correct for a real organization.

Withdrawal only removes paths. Further removals cannot restore lost coverage. This justifies eliminating individually infeasible sources before an exact search. The model stops above 12 individually feasible candidates per employee, with no silent fallback. The fixed sample has at most six active sources. The study assumes additive grants, complete recorded membership edges and unchanged tasks through their recorded ends. It does not model future renewals, deny rules, active sessions, unrecorded group dependencies, replacements or cross-employee staffing constraints. A proposal still requires review of the prior gaps, residual excess, actual group scope and conflicting duties.

## Local JavaScript model and parity check

The browser can load the existing [batch](../../web/governance-batch-data.js), [rules and study](../../web/joint-data.js) and [model](../../web/joint-model.js) on demand. The two new files use `globalThis`, which is `window` on the page. The model has no DOM, network or third-party dependencies. It calculates all subsets of the chosen employee's active sources on request. Only the five example reports are shipped as precomputed trials.

```js
const report = JointReview.inspect(GOVERNANCE_BATCH, JOINT_REVIEW, "S02375");
const combined = report.trials.find(t => t.remove.join(",") === "1,2");
const pick = JointReview.choose(report, [1, 2], {
  preserveOptional: true,
  conflictsFirst: false
});
console.log(combined.impact, pick.remove); // days [45, 60), then [1]
```

- `inspect(batch, data, employeeId)` returns the fields of a saved example. Other employees have `kind: "custom"`. Each entry of `sources` contains a local source number and its effective item indexes. The opening `conflicts` and each trial's `remaining_conflicts` contain `{start, end, region}`. Trial arrays `outside_removed` and `optional_lost` use the same `{start, end, items}` representation as `impact`. All item indexes refer to `batch.policy_atoms`.
- `choose(report, selectedIds, options)` returns a trial from that report. The selected IDs restrict the search. An empty selection preserves all sources. Both policy switches default to false. A selection from another employee cannot be identified by its numbers alone, so callers must reset the selection when switching reports.
- Failures throw an error with a Chinese message and a machine-readable `code`. The possible codes are `left`, `no_grant`, `unknown`, `not_found`, `snapshot_mismatch` and `invalid_selection`. Never treat a rejected trial as an empty impact.

Keep the original input objects intact. The model checks a compact fingerprint of the complete batch on first inspection, then rechecks the header, chosen row and rules/study asset on each call. An edit to a different employee after indexing is detected when that employee is inspected. Fingerprints are sensitive to serialization order. They detect accidental drift and provide no authentication. The verifier also compares the regenerated batch and study byte for byte. If catalog columns ever diverge from the policy index, generation stops until the representation supports that difference.

Run the parity check with Python 3.12+ and Node.js 18+ on the local path. No server, browser or package installation is needed.

```sh
python3.12 -I -S -B research/joint_withdrawal/verify_web.py --check
```

The JavaScript model recomputes sets between consecutive task and grant expiries. The [Node driver](verify_model.cjs) evaluates all 5,000 rows. The [Python verifier](verify_web.py) compares 499 exclusion reasons, all 16,908 trial results, 13,503 full-pool recommendations and the five examples. It expands the extra UI intervals to daily sets and checks 67,632 restricted selections by testing all four policy settings on each subset. Nineteen deliberate input faults must produce the specified error code. This tests the calculation layer independently of page interactions. To update reviewed inputs, first regenerate the underlying snapshots, then run the same command with `--write` to refresh the data file and the model's two version markers and repeat the full check.

## Scope relative to role selection

[AQUA](https://research.rug.nl/en/publications/aqua-an-efficient-solver-for-the-user-authorization-query-problem/) studies the user authorization query problem of selecting roles to satisfy a permission request under constraints. This exercise starts with assignments already in effect. A decision can remove a direct grant or an individual group membership. It measures the union of access retained throughout a task, preserving existing coverage and separating prior deficits. The [structural controls](../withdrawal_transfer/README.md) show where one greedy rule misses a better subset. The [calendar extension](../withdrawal_calendar/README.md) permits gaps between assignments. The [transaction study](../review_commit/README.md) tests when to recheck a preview.

To inspect an exported selection, run `python3.12 -ISB scripts/verify_joint_preview.py joint-preview-S02375.json` after exporting it from the employee view. The [verifier](../../scripts/verify_joint_preview.py) recomputes the selected plan against the bundled synthetic data. This consistency check cannot prove who exported or authorized a decision.
