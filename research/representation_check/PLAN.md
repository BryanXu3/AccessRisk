# Post-hoc diagnostic of the model ranking reversal

Written on 23 December 2026 after seeing the [review queue](../review_transfer/README.md)
and [pooling](../review_transfer/pooling/README.md) results, before scoring the
new variants. The historical decisions and all ten partitions have already
been studied. These comparisons are exploratory. No independent test set or
external registration is involved.

## What would distinguish the explanations?

The previous comparison replaced one-hot categories with cross-fitted statistics
**and** logistic regression with boosted trees. It cannot tell which change
went with the reversal. Introduce logistic regression on the same statistical
features as the trees, then compare adjacent steps on identical requests.

1. If the logistic model on statistics beats the one-hot logistic model in the
   matched control and trails it with both histories missing, the change in
   representation is sufficient to reproduce that sign pattern here.
2. If boosting beats logistic regression on the same statistics in the control
   and trails it with both histories missing, the change in learner is sufficient
   to reproduce the pattern on those statistics.
3. If removing all manager and resource statistics before fitting improves
   double-exclusion retrieval, the model may have learned to depend on histories
   unavailable at scoring time. Check whether this pattern holds for both
   learners. Separately, hide only the direct statistics at prediction time.

The first two statements can both hold or both fail. The two adjacent differences
sum to the original hit gap for a fixed split and budget. They are a descriptive
path through fitted models, not unique causal contributions. In particular the
first change alters scaling, regularization geometry and interactions. There is
no one-hot boosted model in this comparison.

## Fixed data, samples and rankers

Use [OpenML 4135 v1](https://www.openml.org/api/v1/json/data/4135) file 1681098
with SHA-256 `4f33c09f3612b5de1294ca664eec7fd1bb56a94b05d0352219794a37e4acc8cc`.
Use the original [input checks and 5 × 5 nested grids](../review_transfer/PROTOCOL.md).
There are 32,769 distinct requests, including 1,897 non-approvals (target 0).
Retain seeds 1213–1217 and 43101–43105, in that order. Report both groups.
Use only the size-matched control and simultaneous manager and resource exclusion.
Within a test cell the two training samples have equal sizes and the same
test requests. Even the control cannot see the held-out manager–resource pair.

Use the original inner **matched** sampling for all statistical features, in
both outer conditions. Build the training matrix by cross-fitting within the
outer training set. Build the test matrix from the complete outer training set.
For each of the original 16 keys, keep both the support count n and the smoothed
departure (d − n p)/(n + 20) from training prevalence p, with d historical
non-approvals. Unknown keys give two zeros. Use no test labels for fitting,
scaling, feature masks, quota selection or ranking. Report all nine methods.

| Key | Fixed intervention |
| --- | --- |
| `random` | Uniform selection in each cell |
| `joint` | Original logistic regression on eight one-hot categorical fields |
| `stats_lr` | Logistic regression on the original 32 statistics after standardization |
| `encoded` | Original histogram gradient boosting on those same raw statistics |
| `context_joint` | Refit one-hot logistic regression using the six role fields only |
| `context_lr` | Refit standardized logistic regression on 20 role statistics only |
| `context_boost` | Refit the same boosting model on those 20 statistics only |
| `masked_lr` | Keep the fitted full statistics logistic model, mask 12 test columns |
| `masked_boost` | Keep the fitted full boosting model, mask 12 test columns |

All logistic fits use the original L2 penalty, C=1, liblinear, intercept, no
class weights, tolerance 1e-8, at most 1,000 iterations and seed 1213. Fail on
non-convergence. For numerical statistics fit StandardScaler on the outer
training matrix only, with centering and population standard deviation.
One-hot inputs retain their original binary scale, with unseen values ignored.
Keep the original tree settings, with no search or early stopping.

The six entity keys are manager, resource and each one's intersections with
department and role code. Each gives two columns. The remaining ten keys use
only role fields. Fix this partition before looking at results. The test-only
mask sets the 12 columns to raw zero **before** any standardization. The role
statistics and the fitted model still reflect the original sample. Masking
does not reproduce retraining with both histories excluded. Under the actual
double exclusion all 12 columns must already be zero for every test row.
Check exact score equality with and without masking under that condition.

## Evaluation and checks

The primary measurement is expected hits in the 10% queue, with 3,276 slots.
Retain the 5% and 20% checks (1,638 and 6,553). Use the original proportional
cell quotas, six-decimal rounding and exact rational tie expectations and
bounds. Apply neither the support floor nor global pooling. For each adjacent
comparison report signed paired differences and count strict sign reversals
by budget. Equality counts as no reversal. Keep all outcomes, including losses.
Five runs per group reuse the same requests and do not provide independent
confidence intervals.

Also count how often the 12 entity columns are simultaneously zero among the
training vectors and the held-out requests. Training counts are occurrences
across 25 overlapping fits. Held-out counts cover each request exactly once
per seed. Compare the original rankers' cell fractions and tie bounds against
the [frozen ledger](../review_transfer/cells.jsonl) on seeds 1213–1217. For
all ten seeds also check their per-seed totals and bounds against the
[cell-quota series](../review_transfer/pooling/results.json). Publish aggregates
only. Historical decisions cannot establish violations or benefits from review.
