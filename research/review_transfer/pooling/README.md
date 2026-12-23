# Does the model ranking survive a shared review queue?

[Post-hoc plan](PLAN.md) · [Aggregate results](results.json) · [Main study](../README.md)

**Yes, on these partitions.** In a shared 10% queue, boosting beat logistic
regression by 37–98 historical non-approvals in the matched control. When
neither manager nor resource appeared in training, it trailed by 15.5–81.
This reversal held on the five original splits and all five additional splits.

The main study gave each of 25 test cells a proportional share of the review
budget. Here both policies take **exactly the same held-out scores**. One
keeps the cell quotas. The other pools all scores for a given model, training
condition and seed, then applies one cutoff. Both review 1,638, 3,276 or
6,553 of 32,769 historical requests. No minimum for requests without peer
history is applied.

## One cutoff can change which cells receive the reviews

For seed 1213, each policy had 3,276 slots. A hit means one of the 1,897
historical non-approvals entered the queue. Pooled random review would find
189.65 on average.

| Training | Ranker | Hits with cell quotas | Hits pooled | Pooled cell review rates | Slot shift |
| --- | --- | ---: | ---: | ---: | ---: |
| Matched | Logistic | 1,092 | 1,097 | 7.15%–13.31% | 234 |
| Matched | Boosted | 1,141 | 1,156 | 7.30%–13.69% | 229 |
| Both excluded | Logistic | 535.75 | 530 | 8.05%–13.04% | 209 |
| Both excluded | Boosted | 474.42 | 449 | 3.77%–32.88% | 716 |

The review rates are the smallest and largest expected share reviewed in
any cell. Slot shift is half the sum of absolute differences between pooled
expected seats and cell quotas. It measures redistribution across cells.
It cannot identify individual requests displaced when scores tie.

With both histories missing, pooling improved logistic retrieval on four of
ten 10% splits and boosted retrieval on five. A stable model comparison can
coexist with substantial changes to who enters the queue.

## Paired differences on every split

Entries are **boosted minus logistic hits** at 10%. Positive values favor
boosting. The first five seeds repeat the original partitions. The last
five were fixed for this follow-up.

| Seed | Matched, cell | Matched, pooled | Both excluded, cell | Both excluded, pooled |
| --- | ---: | ---: | ---: | ---: |
| 1213 | +49 | +59 | −61.33 | −81 |
| 1214 | +53 | +37 | −35 | −31 |
| 1215 | +74 | +68 | −58.84 | −42 |
| 1216 | +65 | +51 | −21.08 | −23 |
| 1217 | +81 | +71 | −11.95 | −15.50 |
| 43101 | +100 | +89 | −70.49 | −63 |
| 43102 | +70.50 | +71 | −50.50 | −38 |
| 43103 | +74.50 | +77 | −20.60 | −44 |
| 43104 | +107 | +93 | −34.75 | −31.21 |
| 43105 | +73.67 | +98 | −50.30 | −67 |

At each of 5%, 10% and 20% capacity, both allocation rules showed the
reversal on **5/5 original and 5/5 additional** partitions. Even pairing
the winning ranker's least favorable tie order with its rival's most
favorable order left a positive lead in every comparison. The smallest
remaining lead across all budgets, seeds and conditions in the table
was eight hits with cell quotas and 15 with pooling.

## What the comparison can establish

Every score excludes its own test request from training. The pooled queue
combines predictions from 25 different fits with overlapping training sets.
A request in one cell can contribute training history to another fit. Raw
scores may have different baselines and calibration across cells. Pooling
is a sensitivity check on queue construction. It cannot establish the best
allocation for a live system.

The original results were known when this analysis was proposed. Five new
partitions were fixed before running it. They reuse all the original records.
They do not test transfer to new dates, people or organizations. The outcome
is retrieval of historical non-approvals. Neither policy determines whether
a request was unsafe or whether review would have helped.

## Try two policies on your own scores

From the repository root, run the [standalone comparator](queue_policy.py)
with Python 3.12+. Its three input columns are `cell,score,label`. Assign a
nonnegative integer to each batch, supply a held-out probability with higher
values ranked first, and use 1 for the outcome to retrieve and 0 otherwise.
Use one row per request from a single model and split. The script reads a
local CSV and prints only aggregate counts and rates.

```sh
python3 -B research/review_transfer/pooling/queue_policy.py scores.csv --budgets 5 10 20
```

A four-row invented example uses two review slots. One slot per batch retrieves
one positive. Pooling retrieves both by taking both slots from the second batch.

```python
from research.review_transfer.pooling.queue_policy import compare

rows = [(0, 0.90, 0), (0, 0.80, 0), (1, 0.99, 1), (1, 0.95, 1)]
queues = compare(rows, [50])["budgets"]["50"]
print(queues["cell"]["hits"], queues["pooled"]["hits"])  # 1.0 2.0
```

Both policies round scores to six decimal places, round the total capacity
down and average over ties at the boundary. Cell quotas use largest remainders,
with lower cell numbers first for equal remainders. `low` and `high` are
the attainable hit bounds from tie order alone.

## Verify and reproduce

```sh
python3 -B research/review_transfer/pooling/verify.py
.venv/bin/python -B -m pytest -q research/review_transfer/pooling
.venv/bin/python -B -m research.review_transfer.pooling.run --input "$ARFF" --workers 3 --check
```

The first command needs only the published aggregates and standard library.
It checks analytic random controls, capacity, feasible gains from moving
slots and agreement with the primary results. The tests enumerate priority
orders on small synthetic queues. For the final command, follow the
[environment and local input instructions](../README.md#check-the-evidence).
The replay compares sorting with NumPy partitioning and checks the original
6,000 cell estimates and bounds before comparing the new report byte for byte.
The model implementations are shared with the primary study.

In [results.json](results.json), each series follows `original_seeds` then
`additional_seeds`. Each entry of `cell_counts` holds 25 pairs of request and
non-approval counts. For example, the two hit series for boosted scoring when
both histories disappear are under
`splits.both.budgets["10"].methods.encoded.cell.hits` and
`splits.both.budgets["10"].methods.encoded.pooled.hits`.
