# Does the reversal come from the features or the learner?

**Changing the features was enough to reproduce the reversal on all ten
10% splits.** With logistic regression throughout, cross-fitted historical
statistics beat one-hot categories by 35–77 hits in the matched control.
They trailed by 28.71–70.17 when both manager and resource history were
excluded. Switching from logistic regression to boosted trees on those
same statistics produced the reversal on just two splits.

The [previous comparison](../review_transfer/README.md) changed both inputs
and learner at once. This post-hoc analysis inserts a logistic model between
the two original models, then tests what happens when entity histories are
removed. The answer depends on which inputs each learner sees.

[Fixed analysis plan](PLAN.md) · [Summary](results.json) · [Cell counts](cells.jsonl)

## Hold one part of the comparison fixed

Each queue reviews 3,276 of the same 32,769 requests at 10% capacity. A hit
is one of 1,897 historical non-approvals retrieved. The table reports expected
hits for seed 1213, with uniform tie breaking and identical quotas per cell.
The matched control has the same training sample sizes as the double exclusion
and also holds out every test manager–resource pair.

| Training history | One-hot logistic | Statistics logistic | Statistics boosted | Change from features | Change from learner |
| --- | ---: | ---: | ---: | ---: | ---: |
| Matched control | 1,092 | 1,127 | 1,141 | +35 | +14 |
| Both excluded | 535.75 | 465.58 | 474.42 | −70.17 | +8.84 |

In the second row, the original 61.33-hit deficit combines a loss of 70.17
when changing features and a gain of 8.84 when changing learner. Boosting
actually beat the statistics logistic model with both histories missing on
eight of ten splits at 10%.

Both statistical models start from exactly the same 32 columns. Each of
16 keys contributes a support count and a smoothed departure from the
non-approval rate. These come from training rows only, with inner cross-fitting
for the training vectors. Logistic regression uses a standardizer fitted only
on those vectors. All logistic fits keep L2 regularization and C=1. Changing
the encoding also changes dimensionality, interactions, scaling and the
effective penalty. The two steps describe this particular comparison path.
They cannot uniquely assign causal responsibility to the features or learner.

## A history pattern that is rare during fitting

Six keys use manager or resource, alone or paired with department or role code.
Under double exclusion, all 12 associated statistics are zero on **every test
request**. In the cross-fitted training matrices that happened on just
**1.28%–1.34%** of vectors across the ten splits.

| Seed 1213 | Training vectors with all 12 zeros | Test requests with all 12 zeros |
| --- | ---: | ---: |
| Matched control | 9,977 / 524,304 | 286 / 32,769 |
| Both excluded | 7,036 / 524,304 | 32,769 / 32,769 |

The training denominator counts appearances in 25 overlapping fits. The test
denominator counts distinct requests. We tried two ways of removing the
statistics to distinguish current inputs from what the models learned.

| Seed 1213 at 10% | Matched hits | Both excluded hits |
| --- | ---: | ---: |
| One-hot logistic, refit on six role fields | 889.21 | 525.29 |
| Statistics logistic, zero 12 inputs only at scoring | 935.93 | 465.58 |
| Statistics logistic, refit on the other 20 inputs | 1,006 | 522.90 |
| Boosted, zero 12 inputs only at scoring | 950.19 | 474.42 |
| Boosted, refit on the other 20 inputs | 1,039.17 | 481.00 |

**Masking at scoring time** leaves every double-exclusion score unchanged,
as verified before ranking. In the matched control, masking still leaves
role statistics learned from the original histories. That explains why
masking alone cannot simulate a different training population.

**Refitting without those columns** improved the statistics logistic model
under double exclusion by 17.58–84.67 hits on all ten 10% splits, at a cost
of 93–133 hits in the matched control. Constant test inputs add a common
offset to a logistic model's score before the probability transformation.
They cannot change the within-cell ordering before rounding. Refitting,
however, can change the weights on the remaining inputs.

Boosting gained under double exclusion on only five of ten splits after
refitting. There is an important counterexample to a feature-only explanation.
With only the 20 role statistics, boosting beat logistic regression in the
matched control and trailed it under double exclusion on **all ten** 10%
splits. The relative performance of the two learners depends on the feature set.

## Sensitivity to capacity and partition

A reversal requires a strict lead for the first method in the matched control
and a strict loss with both histories excluded. Each entry shows the count
among five original partitions (1213–1217), then five further partitions
(43101–43105). The three capacities correspond to 1,638, 3,276 and 6,553 slots.

| First method versus second | 5% | 10% | 20% |
| --- | ---: | ---: | ---: |
| Boosted statistics versus one-hot logistic | 5 + 5 | 5 + 5 | 5 + 5 |
| Statistics logistic versus one-hot logistic | 5 + 5 | 5 + 5 | 5 + 4 |
| Boosted versus logistic, 32 statistics | 0 + 0 | 1 + 1 | 1 + 2 |
| Statistics logistic versus one-hot logistic, role fields only | 1 + 0 | 2 + 2 | 4 + 3 |
| Boosted versus logistic, 20 role statistics | 5 + 5 | 5 + 5 | 4 + 4 |

At 20%, the statistics logistic model lost two hits even in the matched
control on seed 43102. At 10%, the two full-statistics learner reversals
occurred on seeds 1215 and 43101. These counts use expected hits. The
[summary](results.json) includes actual tie bounds and each paired difference.

All ten partitions and earlier rankings were already known when this
diagnostic was designed. They reuse one historical dataset. These patterns
cannot establish significance, future performance, policy violations or
the benefit of interventions on real employees.

## Reproduce the checks

Run from the repository root. The first command uses only Python 3.12+ and
the aggregate ledgers. The tests use synthetic categories and published
counts. For model replay use the [locked environment and local OpenML input](../review_transfer/README.md#check-the-evidence).
Nothing downloads or exports application records.

```sh
python3 -B research/representation_check/verify.py
.venv/bin/python -B -m pytest -q research/representation_check
.venv/bin/python -B -m research.representation_check.run --input "$ARFF" --workers 3 --check
```

The [replay](run.py) checks all 13,500 cell estimates by sorting and by
partitioning. The [verifier](verify.py) rebuilds the summary, checks 2,250
cell estimates and bounds against the first five seeds' ledger and checks
180 aggregate estimates and bounds against the ten-seed cell-quota report.
Those controls cover random review and the two original rankers.

Series follow `original_seeds` then `additional_seeds`. For example,
`contrasts["10"].representation` contains the ordered pair of methods,
the first minus the second in each condition and the reversal flags.
The [plan](PLAN.md) defines every method. The ledger stores the expectation
numerator and denominator, then the lower and upper tie bounds, at 5%, 10%
and 20%. Each contrast is computed before rounding.
