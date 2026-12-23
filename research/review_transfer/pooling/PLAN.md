# Post-hoc sensitivity check for a shared review queue

Written on 23 December 2026 after the [main study](../README.md) and
[minimum-share analysis](../FLOOR_PLAN.md), before computing pooled queues
or any ranking on the additional seeds. Both earlier results are known.
This is a local follow-up, with no external registration or fresh dataset.

**Hypothesis.** With one 10% review queue, ordinary boosted scoring still
beats logistic regression in the size-matched control and trails it when
both manager and resource history are excluded. In the original study each
test cell had its own proportional quota. One global cutoff could shift
capacity across cells and change the ordering.

## Fixed comparisons

* Repeat the original seeds 1213–1217 and add the previously unused seeds
  43101, 43102, 43103, 43104 and 43105. Report each seed, keeping the two
  panels separate. The additional partitions reuse all 32,769 requests and
  1,897 historical non-approvals. They supply no independent replication.
* Use the [same plan](../PROTOCOL.md), pinned ARFF, four training conditions
  and four rankers. Keep the same fitting code, model settings and rounding.
  Regenerate the 25 held-out score vectors once per method, condition and seed.
  Apply both queue rules to those exact predictions. Check every original
  per-cell hit fraction and tie bound against the frozen ledger. Apply no
  support floor, score recalibration or model selection.
* For **cell quotas**, allocate the 5%, 10% and 20% budgets as before. For
  **pooled ranking**, sort the 32,769 held-out scores together within one
  method, condition and seed. Use one quota of 1,638, 3,276 or 6,553. Never
  mix seeds, conditions or methods. The 10% comparison is primary. Retain
  every other budget and every outcome, including ties and reversals that fail.
* Higher scores predict historical non-approval. At a cutoff with r remaining
  seats, t ties and d non-approvals in that tie, add r d / t expected hits,
  bounded by max(0, r − t + d) and min(r, d). Use exact fractions before
  reporting six decimals. Compute group allocations by the same tie rule
  without using labels.

## Interpretation fixed before running

For each panel, seed, budget and allocation rule, report boosted minus
logistic hits in the matched and double-exclusion conditions. Count a strict
reversal only when the former is positive and the latter negative. Count a
reversal as robust to every tie order only if the appropriate lower bound
exceeds the rival's upper bound in each condition. Report all seeds, without
a significance test or a confidence interval.

Also report the smallest and largest expected cell review rates for pooled
ranking and half the sum of absolute differences between its expected cell
seat counts and the original quotas. The latter is a distance between
allocations. With ties it need not count individual membership changes.

The pooled scores come from 25 different fits with overlapping training
sets. They can have different baselines and calibration. This exercise
checks how the reported comparison changes under one raw cutoff. It does
not establish that pooling is preferable or that the 25 fits are a
deployable scoring system. Historical non-approvals remain proxy labels.

The earlier files stay fixed. Their SHA-256 digests are

```text
171b2b744e43864a13ab68df78d194bb3a6cfc18833f06118c63c7384e5d5c08  results.json
d0585836d30af25441be267b95ed0f9a2e6355ec175973040b4a1a54215e0048  cells.jsonl
e882f6bce6b465695bd50aebe13314f6f896eb4c260be2e515f75e8fc77ce1dd  support_floor.json
```
