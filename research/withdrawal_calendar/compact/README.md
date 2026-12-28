# Exact withdrawal choices beyond twelve eligible sources

Two schedules with 64 sources can behave very differently. D05 has 64 distinct
handoff windows. Many combinations produce identical coverage, so its largest
search layer has 32 states. In D04, 63 optional assignments cover independent
days. The default search stops before adding state 8,193. It issues no plan.

## Reproduce

Run from the repository root with Python 3.12 and its standard library.

```sh
python3.12 -ISB research/withdrawal_calendar/compact/run.py --check
python3.12 -ISB research/withdrawal_calendar/compact/run.py --example D05
python3.12 -ISB research/withdrawal_calendar/compact/run.py --example D03 --conflicts-first
python3.12 -ISB research/withdrawal_calendar/compact/run.py --example D02 --candidates 1 12 13 48
python3.12 -ISB research/withdrawal_calendar/compact/run.py --example D04 --preserve-optional
```

`--check` recomputes [results.json](results.json) byte for byte. Use `--write`
for a reviewed refresh. Running D04 without switches intentionally exits 2
with a JSON limit report. `--max-states` can reduce the budget. Omit
`--candidates` for all scheduled sources or supply it with no IDs to fix all
of them. JSON represents subset counts as decimal strings. In JavaScript
use `BigInt` for exact arithmetic.

```python
from accessrisk.compact_withdrawal import solve
from accessrisk.withdrawal_calendar import WithdrawalCalendar
from research.withdrawal_calendar.compact.fixtures import examples

case = next(row for row in examples() if row["id"] == "D05")
review = WithdrawalCalendar().prepare(case)
plan = solve(review, "D05")
assert plan["remove_count"] == 62 and plan["optimal_count"] == 528
assert plan["recommended"] == review.simulate("D05", plan["recommended"]["remove"])
```

## Five synthetic designs

These are deterministic stress cases, with each source representing a separately
controlled employee assignment. Times are half-open day offsets from 2026-12-13.
All rows below use the default policy.

| Case | Sources | Distinct signatures | Peak / final states | Kept IDs | Optimal subsets |
| --- | ---: | ---: | ---: | --- | ---: |
| D01 duplicate dashboard grants | 32 | 1 | 1 / 1 | 32 | 32 |
| D02 split east and north shifts | 48 | 4 | 3 / 2 | 12, 48 | 144 |
| D03 north payment roles | 64 | 2 | 2 / 2 | 32, 64 | 1,024 |
| D04 independent days | 64 | 64 | Limit exceeded | No result | — |
| D05 staggered handoffs | 64 | 64 | 32 / 1 | 32, 64 | 528 |

- D01 permits every nonempty kept set. Any single source suffices.
- D02 has four groups of 12. Keep at least one north source. East requires
  either a split source or both shorter shifts. With `z = 2^12 − 1`, there
  are `z × (z × 2^24 + z²)` feasible sets. Keeping one split and one north
  source removes 12 excess item-days. The six missing north item-days on
  `[12,14)` predate the decision.
- D03 needs at least one of 32 checkers. Keeping one of 32 makers preserves
  optional submission on `[2,6)`. Prioritizing conflicts removes all makers,
  clearing four conflict region-days at a cost of 12 optional item-days.
  Protecting optional access blocks that trade.
- D04 has one required lookup assignment and 63 one-day dashboard grants.
  Protecting optional coverage forces all 64 to stay and reduces the peak to
  one state. Without this condition, every different dashboard subset produces
  a different union. This exposes a limit of the representation.
- D05 combines prefixes `[0,k)` and suffixes `[j,33)` for endpoints 1 through
  32. An optimal pair needs `j ≤ k`, giving `32 × 33 / 2` choices. Conditioning
  on the latest kept prefix end `k` gives `2^(k−1) × (2^32 − 2^(32−k))`
  feasible sets for that end. Even though grouping equal signatures alone
  finds no duplicates, the search takes 2,174 branch attempts.

## Why counts survive merging

The [solver](../../../src/accessrisk/compact_withdrawal.py) assigns one bit
to each interval and action-field-region triple. It removes coverage supplied
by fixed sources from every signature. It protects required bits that were
already held, plus held optional bits when requested. A partial union can be
discarded as soon as a missing protected bit has no remaining supplier.

For a group of `m` identical signatures, keeping none gives one choice.
Keeping a nonempty subset gives `2^m − 1` choices with identical coverage.
Exactly `m` of those withdraw the most IDs. After each group, equal unions
have identical outcomes under every common continuation because grants add
by union. The algorithm sums **all** subset counts, tracks the number of
largest withdrawal sets separately, and keeps their lexicographically first
representative. Appending the same future IDs preserves this tie break.

Each final union is simulated once. The [existing policy](../options/README.md)
orders conflict region-days when enabled, removed excess, optional loss and
withdrawal count. The ID tie break is excluded from `optimal_count`. Python
returns exact integer counts, the full winning trial and prior gaps. The
original twelve-source explainer still provides per-source alternatives.

## Checks and limits

[The checks](oracle.py) compare all shared fields against exhaustive search
for 506 small schedules, 4,040 candidate pools and four policies. Another
60 scaled decisions check the five counting formulas, exhaustive choices
and daily field evidence together. Of 20 large policy cases, 18 exceed the
original eligible-source cap. The compact solver resolves 16 of those and
the two already supported cases. These counts characterize the fixtures.
They measure neither runtime nor prevalence.

The limits apply to a **prepared** calendar with at most 128 scheduled
sources including fixed sources, 128 candidate entries and 64 intervals.
A layer holds at most 8,192 distinct unions. `CompactLimit` exposes the
reason, limit and first observed overage. Groups run in order of their
smallest ID, so renumbering may change intermediate sizes. Peak includes
the initial state. Transitions count attempted branches including pruned
ones. Two adjacent layers can coexist in memory. Independent windows can
still require exponential space. This offline model assumes additive grants,
explicit schedules and one employee. It never applies directory changes.

## Settling complete intervals

[The second solver](../../../src/accessrisk/frontier_withdrawal.py) uses the same
inputs, policy and limits as the full-coverage comparison above. Import
`solve` and `CompactLimit` from `accessrisk.frontier_withdrawal`. Replay its
separate [snapshot](frontier.json) with the same CLI switches.

```sh
python3.12 -ISB research/withdrawal_calendar/compact/frontier.py --check
python3.12 -ISB research/withdrawal_calendar/compact/frontier.py --example D04
python3.12 -ISB research/withdrawal_calendar/compact/frontier.py --example D03 --conflicts-first
```

An interval closes when no remaining source can change any of its atoms.
At that point, all action pairs in the interval are known, including those
formed with fixed sources. The algorithm accounts for the duration of the
interval once per surviving branch and drops its coverage. It checks each
protected bit at its last possible supplier, before discarding the interval.
Entirely fixed intervals settle at initialization.

Prefixes with the same open coverage have the same possible continuations.
Their feasible counts add. Their closed costs and withdrawal counts are
additive, so a worse prefix can never overtake a better one under the same
continuation. Store the best prefix score, sum its ties and retain the first
sorted withdrawal list among those ties. Replaying the final list against
the original calendar checks its score and obtains complete evidence.

D04 now reaches the exact answer in 128 branch attempts with a peak of one
state. There are `2^63` feasible sets by default. Keeping all is the unique
winner because losing dashboard access removes no excess. Protecting optional
items leaves only that set feasible. The `interval_evaluations` counter
includes repeated evaluations of a span on separate branches. It is 126
and 63 respectively. All 20 policy cases for D01–D05 pass the formulas and
daily replay. All 18 previous exact results agree on the shared fields.

D06 adds 32 pairs of two-window assignments across two rounds of 32 days.
In round two each backup moves one position. Under the published IDs the
first 32 groups all have later backups, so no interval can close early.
After 13 groups there are 8,192 distinguishable unions. All four policies
stop on the next layer with exit code 2 and no proposal. Across six small
versions, 24 exhaustive checks also verify the cycle count. Two adjacent
sources in the cycle cover each shift, so valid withdrawals are independent
sets of a cycle. Their counts follow the Lucas recurrence starting at 2 and 1.

The separate `checks.cycle.interleaved_stats` entry records a sensitivity
check with different source numbering. No alternate ordering runs as a
fallback for a failed request. All operation counts describe these synthetic
schedules and the specified group order.

[Keep the original source IDs and change the search order](order/README.md) to see when the rotating backups fit the same budget and when reordering increases the peak.
