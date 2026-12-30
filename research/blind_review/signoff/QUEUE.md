# Which proposals should get a full evidence check?

[Try nine slots](https://bryanxu3.github.io/AccessRisk/blind.html#sign/queue/9) · [Hide LF77’s notice](https://bryanxu3.github.io/AccessRisk/blind.html#sign/queue/9/LF77) · [Inspect the signing study](README.md)

Checking all **12 proposed permission changes** would still let three wrong approvals through. The proposals for SYR2EU, T6S9F8 and QQE5T all said to keep existing permissions. The two faulty changes were HB6XF and LF77. A queue that uses a different signal can reach both groups.

This is a **post-hoc calculation** on the [sealed comparison](comparison.json). The [original protocol](PROTOCOL.md) covers the simulated signing exercise. The queue rules were chosen after those results were known. No new votes were collected.

## Give nine of 25 people a full check

One slot gives both signers the complete evidence for **one original proposal**. Everyone else retains the ticket-export decision with two signatures required. The 23 people whose cases had already stopped before signing stay outside this cohort.

Both signers approved all five unsafe proposals on the export. With the complete evidence they stopped all five. The same 20 eligible proposals passed under both conditions. The calculation verifies those facts before using selection as a measure of interception. A stopped proposal may still need correction or escalation.

Each rule fills its priority group first. If slots remain, the rest come from the other group. Ties are drawn uniformly without replacement. The queue can see whether the proposal changes permissions and whether a receipt index signals any additional material. It cannot see the receipt contents, the reference decision or any votes.

| Rule | Priority group with an intact index | Fewest wrong approvals left | Mean left | Most left | Chance of stopping all five |
| --- | --- | ---: | ---: | ---: | ---: |
| `notice` | 9 with a notice | 0 | 0 | 0 | 1 |
| `change` | 12 permission changes | 3 | 7/2 | 5 | 0 |
| `keep` | 13 confirmations | 2 | 38/13 | 5 | 0 |
| `random` | No priority, draw from all 25 | 0 | 16/5 | 5 | 3/1265 |

All five unsafe proposals happen to be among the nine with receipts. The other four are acceptable. With eight slots and an intact index, one of those nine people misses out. Only four of the nine possible omissions leave every unsafe proposal covered. The chance of catching all five is **4/9**.

## Lose just one notice

Hide LF77’s notice while keeping nine slots. Eight people still have notices, including the four other unsafe proposals. The last slot is drawn from 17 people. LF77 gets a full check with probability **1/17**. Otherwise one wrong approval remains, so the mean remaining count is **16/17**. Hiding the notice for ZUJ7, an eligible proposal, leaves all five unsafe ones in the first eight. The other three rules ignore the index.

This assumes the signers can retrieve the complete file independently for any selected person, even if the routing notice was missing. A [separate omission experiment](https://bryanxu3.github.io/AccessRisk/blind.html#LF77/missing/XKF2M) examines what happens when a source document is missing. Building and maintaining the receipt index has a separate cost that this budget does not measure.

## Reproduce the calculation

Run from the repository root. The three commands use only Python 3.12 and the checked-in study files.

```sh
python3.12 -ISB research/blind_review/signoff/queue_study.py --slots 9
python3.12 -ISB research/blind_review/signoff/queue_study.py --slots 9 --missed LF77
python3.12 -ISB research/blind_review/signoff/queue_study.py --check
```

[The calculator](queue_study.py) calls [`run.verified()`](run.py) to rebuild and verify the archived comparison. After assigning any guaranteed slots, suppose the tier being sampled has `n` proposals, `w` unsafe ones and `k` slots. There are `C(n, k)` equally likely selections. Exactly `j` unsafe proposals in this tier are caught in `C(w, j) × C(n − w, k − j)` of them. Subtract those catches and any guaranteed ones from five to obtain the number left. Each person in the sampled tier has selection probability `k/n`.

The JSON reports `total` people, `slots` allocated, `first` people with priority, `first_slots` used there and `draws` distinct possible selection sets. The six entries in `pmf` give probabilities of **0 through 5 wrong approvals remaining**, in order. The first entry is `all`. The bounds `low` and `high` include only attainable counts. The mean and probabilities, including each affected person’s `selected` probability, use exact fractions.

The grid covers 26 budgets from zero through 25, ten index states (intact or any one of nine notices hidden) and four rules. `--check` verifies probability totals, the mean against individual selection probabilities and the endpoints. The [independent test](../../../tests/test_queue_study.py) counts subsets by including or skipping each person, retaining those with the greatest priority coverage at each budget. It checks every output field for all 1,040 policy settings.

These probabilities describe only the draw among these 25 synthetic proposals. The calculation holds the archived decisions fixed as the queue changes. The simulated reviewers share a model family, and the reference can contain shared errors. These results cannot estimate employee error rates, processing time, labor savings or performance in another organization.
