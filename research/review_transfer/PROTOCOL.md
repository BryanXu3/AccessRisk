# A fixed review queue when two kinds of history disappear

Written on 23 December 2026 before computing this extension's rankings. The
[previous results](../../project-docs/APPROVAL_QUEUE.md), including the large
drop on manager holdout, were already known. This is a local analysis plan for a
reused dataset. There is no external registration or untouched confirmation set.

## Question and primary comparison

With a budget of 10% of requests, how many historical non-approvals enter the
queue when **both** the manager and the resource have no training history?
Compare the original one-hot logistic regression under that condition with its
size-matched control. The two single-axis exclusions separate the effects of
removing different histories. Test whether matching the *training of a second
ranker* to these exclusions improves its performance over ordinary cross-fitting
on the same training rows. Keep all methods, budgets and seeds, including losses.

Use [OpenML 4135 v1](https://www.openml.org/api/v1/json/data/4135), file 1681098,
SHA-256 `4f33c09f3612b5de1294ca664eec7fd1bb56a94b05d0352219794a37e4acc8cc`.
Require the original dense ARFF, 32,769 distinct input vectors, 1,897 targets of
0 (non-approval), 30,872 of 1 and the one-to-one role code/title mapping. Use the
[original protocol](../../project-docs/APPROVAL_PROTOCOL.md) and its input checks.
No employee key, reliable request dates, policy ground truth, review costs or
outcomes are available. These scores order a simulated review queue. They cannot
establish violations, future performance or the benefit of changing access.

## Identical test cases and training sizes

Use seed 1213 first and repeat with 1214, 1215, 1216 and 1217. Hash managers
and resources independently as in the original protocol. Take SHA-256 of ASCII
`seed|manager|key` or `seed|resource|key` as a big-endian integer modulo 5.
The two bucket numbers give each request one of 25 test cells, in manager-major
order. Every request is tested once per seed. For test cell (i, j), let N be the
number of requests outside **both** bucket i and bucket j.

| Condition | Eligible training rows, before taking N |
| --- | --- |
| matched | All except the test cell |
| manager | Manager bucket differs from i |
| resource | Resource bucket differs from j |
| both | Manager bucket differs from i **and** resource bucket differs from j |

Use the first N eligible rows of a shared random permutation of all row positions
(NumPy PCG64, entropy `[seed, cell]`, zero-based). Restore file order before
fitting. The last condition takes every eligible row. Check the actual keys for
overlap on blocked axes and report how many test requests have matching histories.
Even the matched sample cannot contain the test manager–resource pair. The
matched sample is **not** the earlier independent row split. Blocking also changes
which other people and roles contribute history. Contrasts describe training
sets, not causal effects of individual fields.

## Rankers

All parameters are fixed. Run on CPU, one numerical thread per fit. Use no test
labels for features, model selection, quota assignment or breaking ties.

* **random** gives every request the same score.
* **joint** repeats the original logistic regression with manager, resource, two
  rollups, department, family description, family and role code. Fit a one-hot
  vocabulary on training rows, ignore unseen categories, use L2, C=1, an
  intercept, no class weights, liblinear, tolerance 1e-8, 1,000 iterations at
  most and seed 1213. Stop on non-convergence.
* **encoded** uses training-only, cross-fitted statistics with histogram gradient
  boosting. For each key supply support n and the smoothed departure from the
  training non-approval rate p, (d − n p)/(n + 20), where d counts non-approvals.
  Unseen keys produce two zeros. Use the eight single fields above, the seven
  pairs department × role, rollup 2 × role, rollup 2 × department, manager ×
  department, manager × role, resource × department, resource × role, and the
  joint profile of all six fields other than manager and resource. Codes are
  nominal and never fed to the trees as quantities.
* **aligned** changes only the rows used to estimate the cross-fitted statistics.
  It simulates the designated deployment exclusions while training the ranker.
  For matched it coincides with encoded by construction.

For each outer training set, form another 5 × 5 grid within that set using seed
+ 10,000. In each inner test cell estimate the statistics for **encoded** using
the inner matched sample and for **aligned** using that condition's inner sample
from the table. Again match sample sizes within each inner cell. The shared
permutation now uses `[seed + 10000, outer cell, inner cell]` on the ordered
outer training rows. Every training request receives its features from rows
other than itself. For the outer test cell both rankers use statistics from the
entire outer training set. Fit scikit-learn HistGradientBoostingClassifier with
log loss, 60 iterations, learning rate 0.08, 15 leaves, at least 50 rows per leaf,
L2 regularization 1, 63 histogram bins, no early stopping and seed 1213.

## Measurement

Allocate 5%, 10% and 20% within each grid. Floor the total, then distribute the
remainder after flooring each cell by descending fractional part, breaking ties
by cell number. Use the same slots in every condition. Rank within cells by
descending non-approval score rounded to six decimals. For r remaining slots
in a boundary tie of t rows with d non-approvals add r d / t expected hits,
bounded by max(0, r − (t − d)) and min(r, d). Sum exact fractions across cells.
Report expected hits, queue precision (hits / slots), coverage (hits / 1,897)
and misses (1,897 − hits). Separate tie bounds from split sensitivity. The
five repetitions reuse the same requests and do not supply confidence intervals.

For the main seed and budget, also break down the both condition by whether
department × role has training support. Apply the same fractional inclusion
probability to each tied request across both strata. Do not reallocate slots.
Report the paired differences across seeds and inspect the difference between
the two single-axis losses and the combined loss. No ranking is chosen based
on these diagnostics. Release aggregate data only.
