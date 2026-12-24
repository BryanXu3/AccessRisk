# What reaches the review queue when both histories disappear?

With **3,276 reviews for 32,769 requests**, logistic regression retrieved
**1,092 of 1,897** historical non-approvals in the size-matched control. When
neither the manager nor the resource appeared in training, it retrieved an
expected **535.75**. Coverage fell from **57.6% to 28.2%**. A boosted model
that beat logistic regression by 49 hits in the control trailed it by 61.33
under the double exclusion.

A hit means a historical non-approval entered a simulated review queue.
OpenML dates these records to 2010–2011. The data cannot tell us which requests violated policy, who should have
received access or whether reviewing a request would have changed the outcome.

[Analysis plan](PROTOCOL.md) · [Results](results.json) · [Cell counts](cells.jsonl) · [Exploratory rule](FLOOR_PLAN.md) · [Rule results](support_floor.json)

## Hold the requests, sample sizes and review capacity fixed

Hash managers into five buckets and resources into five more. Each of the
25 intersections serves as a test cell once. For the double exclusion, train
on the 16 cells outside its row **and** column. For each comparison, draw
exactly as many training requests from its eligible pool. Training sizes range
from 19,436 to 22,770 in the primary split. Rank within each cell. All methods
and conditions compete for exactly the same slots on the same test requests.

| Training restriction | Manager seen | Resource seen | Logistic hits | Boosted hits | Aligned hits |
| --- | ---: | ---: | ---: | ---: | ---: |
| Matched control | 30,606 | 25,782 | 1,092 | 1,141 | 1,141 |
| Exclude manager bucket | 0 | 26,381 | 619 | 617 | 585 |
| Exclude resource bucket | 31,032 | 0 | 1,054.67 | 1,129 | 1,131 |
| Exclude both | 0 | 0 | 535.75 | 474.42 | 461.17 |

The first two counts measure requests with matching training history, out of
32,769. Even the control excludes each test manager–resource pair. It answers
a different question from the [earlier row split](../../project-docs/APPROVAL_QUEUE.md).
In the double exclusion the two unseen identifiers contribute no active one-hot
indicators. The six remaining role fields can still match. All six jointly
matched training history for 14,186 requests, down from 29,093 in the control.

Removing just the manager bucket cost logistic regression 473 hits. Removing
just the resource bucket cost 37.33. Removing both cost 556.25, another 45.92
beyond the sum of those losses. Across five splits this extra loss ranged from
45.92 to 88.91. The sampled organizational context also changes, so these
contrasts cannot isolate the effect of an individual identifier.

The **logistic** model uses the original eight one-hot fields. The **boosted**
model learns from support counts and smoothed historical rates for individual
fields and combinations. Each training row gets these statistics from a
separate inner sample that excludes its cell. The **aligned** variant also
excludes the same kinds of history in the inner sample as at evaluation time.
Its control is identical to the ordinary boosted model by construction.

## The ranking reverses on every tested split

Each difference below is boosted minus logistic, measured in expected hits at
10% capacity. The final columns show what the boosted model did under the double
exclusion for requests with no matching department **and** role combination.

| Seed | Control difference | Both excluded difference | Requests without peers | Non-approvals there | Slots there | Hits there |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1213 | +49 | −61.33 | 9,042 | 517 | 387 | 34.67 |
| 1214 | +53 | −35.00 | 9,155 | 534 | 253 | 36.00 |
| 1215 | +74 | −58.84 | 9,171 | 495 | 393 | 33.50 |
| 1216 | +65 | −21.08 | 8,940 | 493 | 384 | 27.00 |
| 1217 | +81 | −11.95 | 9,225 | 495 | 344 | 41.00 |

The reversal also occurred in all five splits at 5% and 20% capacity.
Alignment beat ordinary boosting in two of the five 10% double exclusions
and trailed logistic regression in all five. Every split reuses the same
requests. The ranges describe sensitivity to the partition. They cannot
supply independent confidence intervals.

| Both excluded, seed 1213 | Hits at 5% | Hits at 10% | Hits at 20% | Precision at 10% | Coverage at 10% | Missed at 10% |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Random | 94.85 | 189.62 | 379.37 | 5.79% | 10.00% | 1,707.38 |
| Logistic | 356.27 | 535.75 | 797.00 | 16.35% | 28.24% | 1,361.25 |
| Boosted | 307.50 | 474.42 | 729.67 | 14.48% | 25.01% | 1,422.58 |
| Aligned | 302.20 | 461.17 | 715.00 | 14.08% | 24.31% | 1,435.83 |

Capacities are 1,638, 3,276 and 6,553. Precision divides hits by slots, coverage
by the 1,897 non-approvals. Fractions average over uniform tie breaking at the
cutoff. For example, logistic regression at 10% can retrieve 535 or 536 on
the primary split. Changing the split gives a wider range of 481 to 535.75
expected hits.

## Where did the boosted model lose ground?

In the primary double exclusion, requests without department × role history
had a 5.72% non-approval rate, close to the 5.82% among the other 23,727
requests. Boosting reviewed just **4.28%** of the former and **12.18%** of
the latter. Compared with logistic regression, it found 5.01 more historical
non-approvals among supported requests and 66.33 fewer among the others.
Random review would have found 51.67 in that second group, above the boosted
model's 34.67. The shortfall combines slot allocation and ranking quality.

### An exploratory minimum for requests without peer history

After seeing the primary results, we kept the scores fixed and required at
least the group's proportional share of slots in **each** double-exclusion
cell, rounded up. A cell already meeting the minimum keeps its queue. Otherwise
replace the lowest-ranked supported requests with the next requests from the
group. For ties we average over all possible group counts at the boundary.
The 25 minima sum to 918 seats in the primary 10% comparison.

| Model | Slots without peers | Hits without peers | Total hits | Total change by seed, 1213 through 1217 |
| --- | ---: | ---: | ---: | --- |
| Random | 903.97 → 959.51 | 51.67 → 54.88 | 189.62 → 189.59 | −0.03, +0.04, −0.31, −0.19, −0.27 |
| Logistic | 805 → 940 | 101 → 111 | 535.75 → 537.14 | +1.39, +14.13, +6.83, +7.42, +4.54 |
| Boosted | 387 → 923 | 34.67 → 77 | 474.42 → 459.17 | −15.26, −0.93, +12.58, −13.08, −18.41 |
| Aligned | 883 → 1,017 | 77 → 87.80 | 461.17 → 462.70 | +1.53, +8.20, +4.50, −4.85, +4.84 |

The arrows use seed 1213. The boosted queue gained 42.33 hits in the group
and lost 57.59 elsewhere. Logistic regression gained total hits on all five
10% splits but only two at 5% and four at 20%. The rule guarantees a share
of reviews. Its effect on total retrieval depends on the model and budget.
The same data motivated and evaluated the rule. Estimating fairness or the
benefit of additional review would require separate outcome evidence.

## Check the evidence

Run from the repository root. The first command needs only Python 3.12+ and
the published aggregates. The synthetic tests include all priority orders for
five small tie patterns and a check that changing a row's label cannot change
its own training features.

```sh
python3 -B research/review_transfer/verify.py
uv sync --locked --python 3.12
.venv/bin/python -B -m pytest -q research/review_transfer
```

The [cell ledger](cells.jsonl) contains one aggregate JSON object per seed and
cell. For each method the three hit records follow the 5%, 10%, 20% order.
Each holds the expectation numerator, denominator, lower tie bound and upper
tie bound. Group seats and hits use numerator–denominator pairs. The verifier
rebuilds the primary tables, checks capacities and blocked histories, and
checks the follow-up's minimum allocations and accounting. Aggregate checks
cannot establish how the models were fitted.

To replay the fits, obtain [OpenML 4135 v1](https://www.openml.org/api/v1/json/data/4135)
[file 1681098](https://openml.org/data/v1/download/1681098/Amazon_employee_access.arff)
under the provider's terms. Set `ARFF` to its local path. The scripts check
the pinned digest and row counts and never download data. They publish no
input records, identifiers, fitted models or per-request predictions.

```sh
.venv/bin/python -B -m research.review_transfer.study --input "$ARFF" --workers 3 --check
.venv/bin/python -B -m research.review_transfer.audit_input --input "$ARFF"
.venv/bin/python -B -m research.review_transfer.support_floor --input "$ARFF" --check
```

The first and third checks require byte-for-byte agreement. The reference run
used Python 3.12.14, NumPy 2.5.5 and scikit-learn 1.9.1 with one numerical
thread per fit. The independent [audit](audit_input.py) rebuilds the 500 outer
training samples and 2,000 history counts. It uses the
[separate sparse design and sorting code](../../scripts/verify_approval_oracle.py)
for all 1,500 logistic results, sharing liblinear and NumPy's generator.
The two boosted fits use the same implementation on replay. The follow-up
also reconstructs all 1,500 unconstrained double-exclusion hit counts from
group rankings before applying the floor.

There are no reliable request timestamps or unique employee keys for a
prospective or person-isolated evaluation. Historical decisions may encode
past biases. The earlier analysis was known when the local protocol was
written. Neither analysis was externally preregistered.

## Related work and an alternative queue

[WILDS](https://proceedings.mlr.press/v139/koh21a.html) studies changes between
training and deployment distributions. Here the controlled change is which
manager and resource histories remain visible. The labels and population
come from one historical access dataset, so an additional partition cannot
test a future organization.

The [pooled-cutoff check](pooling/) uses the same predictions under a second
allocation rule. It keeps the original five partitions and adds five more.
At 10% capacity with one global cutoff, the boosted model's advantage ranges
from +37 to +98 expected hits in the control. With both groups held out its
difference ranges from −81 to −15.5. The sign also survives all possible
orderings of ties at the boundary. Pooling itself does not consistently help.

[Compare queue policies on a local CSV](pooling/README.md#try-two-policies-on-your-own-scores) · [Separate feature and learner effects](../representation_check/) · [中文研究说明](../../project-docs/APPROVAL_QUEUE.md)
