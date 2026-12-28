# Change the search order while preserving assignment IDs

[Two-week roster](https://bryanxu3.github.io/AccessRisk/governance.html#joint/calendar~scale~D08~00) · [Rotating backup](https://bryanxu3.github.io/AccessRisk/governance.html#joint/calendar~scale~D06~00) · [Both orders stop](https://bryanxu3.github.io/AccessRisk/governance.html#joint/calendar~scale~D07~00)

D06 has two rounds of 32 dashboard shifts and rotating backups. In source
order the [interval solver](../README.md#settling-complete-intervals) stops
at the 8,192-state limit. The optional `min_open` order reaches an exact
result with a peak of **four states** on the same IDs. Of 23,725,150,497,407
feasible withdrawal sets, two tie for first place. Removing IDs 1–32 wins
the display tie over removing 33–64.

## Replay

Run from the repository root with the Python 3.12 standard library.

```sh
python3.12 -ISB research/withdrawal_calendar/compact/order/run.py --check
python3.12 -ISB research/withdrawal_calendar/compact/order/run.py --example D06
python3.12 -ISB research/withdrawal_calendar/compact/order/run.py --example D08 --conflicts-first
python3.12 -ISB research/withdrawal_calendar/compact/order/run.py --example D08 --candidates 3 16 17 --preserve-optional
```

This study CLI defaults to `--order min_open`. Adding `--order source` to D06
reproduces the original stop. `--max-states` can lower the cap. A limit report
exits 2 without a plan or retry. Omitting `--candidates` considers all
scheduled IDs. An empty list fixes every assignment.

The Python API retains the original source order by default. To opt in,
use the same prepared calendar and employee ID.

```python
from accessrisk.frontier_withdrawal import solve
from accessrisk.withdrawal_calendar import WithdrawalCalendar
from research.withdrawal_calendar.compact.fixtures import staggered

review = WithdrawalCalendar().prepare(staggered())
plan = solve(review, "D06", order="min_open", max_states=4)
assert plan["recommended"]["remove"] == list(range(1, 33))
```

## Ordering rule

The [solver](../../../../src/accessrisk/frontier_withdrawal.py) groups equal
coverage signatures after accounting for fixed sources. At each step it
prioritizes groups that alone supply some protected atom. At least one
member of each such group must remain. Within that priority it minimizes
how many intervals will still be touched by both processed and pending
groups. The numeric interval-and-atom signature breaks ordering ties.

Only the order of **whole groups** changes. Each feasible branch, its
multiplicity, the additive score and the final sorted ID comparison follow
the existing rules. `stats.group_order` lists each group's smallest original
ID. With G groups, `order_checks` counts G(G+1)/2 candidate evaluations.
`peak_open` counts intervals split across processed and pending groups.
`peak_states` counts distinct live coverage unions after merging.

## Measured bounds

Eight synthetic schedules under four policies yield 32 comparisons. Each
successful run repeats at its observed peak and, when possible, one state
below it. Ordering is budget-independent, so these thresholds give the
following numbers of exact decisions. They are fixture counts only.

| States per layer | Source order | Minimum open intervals |
| ---: | ---: | ---: |
| 1 | 12 | 12 |
| 4 | 16 | 22 |
| 8 | 16 | 24 |
| 32 | 20 | 28 |
| 8,192 | 22 | 28 |

D06 takes 2,080 ordering checks, 500 branch attempts and 378 interval
evaluations. These counters measure different operations. No wall-clock
speedup is inferred. D07 has one required group and 15 independent excess
grants sharing one interval. No order can close it before the last group.
Both modes stop on the attempted 8,193rd state.

The heuristic can also **increase** search width. In the [three-source
test](../../../../tests/test_withdrawal_order.py), lookup, admin and dashboard
all span the same six days. Processing the dashboard before admin delays
detection of missing lookup. The peak rises from two states to four.

## D08 shift coverage

One simulated employee rotates through five east days and two north relief
days twice. The 54 assignments cover payment verification and order lookup.
On Dec 26 the north checker has expired. Four approval items are already
missing. Removing source 16 would also lose six reconciliation fields.

| Policy | Excess removed, item-days | Optional loss, item-days | Conflict region-days left | Source / min_open peak |
| --- | ---: | ---: | ---: | --- |
| Default | 84 | 12 | 13 | Limit / 8 |
| Conflicts first | 84 | 51 | 0 | Limit / 8 |
| Protect optional, either ranking | 60 | 0 | 13 | 1,024 / 4 |

The default permits `2^13 × 6^10 × 3^4` sets. Thirteen maker assignments
are optional. Each east day permits six valid subsets of lookup, admin
and dashboard. Each north day permits three of lookup and admin. Protecting
optional access leaves `5^10 × 2^4` sets. This workload adds 1,485 order
checks per ordered run.

[Checks](checks.py) cover daily costs, counting formulas and exhaustive
comparison on 16,160 existing decisions plus 60 decisions on 15 scaled
schedules. Reversing input rows and exhausting sparse label permutations,
candidate subsets and policies gives 3,296 further comparisons. The
[snapshot](results.json) stores both statuses and a single shared choice
when available. Subset counts use decimal strings for lossless interchange.
`--check` compares bytes. Only `--write` refreshes this study.

## When does the new order cost more?

The eight designs above isolate specific structures. [Two mixed panels](mixed.py)
test whether a smaller peak persists as the roles and intervals change. Both
use the same generator and different seeds. They share the policy and task
catalog. Neither panel estimates company-wide performance.

```sh
python3.12 -ISB research/withdrawal_calendar/compact/order/mixed.py --check
python3.12 -ISB research/withdrawal_calendar/compact/order/mixed.py --example higher
python3.12 -ISB research/withdrawal_calendar/compact/order/mixed.py --example lower --seed 11773
```

For each seed, 520 synthetic schedules mix 3–9 source IDs over 3–11 days.
Each source grants one role in one region for up to three windows. Run all
IDs and a sampled pool under four policy combinations. Pools can coincide
and observations on the same schedule are dependent. Some tasks start with
unmet requirements. Each of the 8,320 decisions agrees with exhaustive search
on the chosen removal, feasible count, ties, prior gaps and objective values.
The fixed-coverage search is checked alongside both interval orders.

| Seed | Smaller peak with min_open | Same | Larger | Only source fits at 8 | Only min_open fits at 8 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 99057 | 1,570 | 2,254 | 336 | 42 | 296 |
| 11773 | 1,528 | 2,240 | 392 | 82 | 348 |

In T52 from the first panel the peak falls from 64 to 4. A different case
in the same panel increases it from 8 to 64. [The saved results](mixed.json)
include the reproducible extremes and a budget sweep derived from observed
peak widths. An order is fixed before the search, so lowering the cap below
its peak stops that run. This count measures retained states per layer.
Sorting work, payload size, interpreter overhead and wall time are separate
costs. Use the original numbering as a second attempt when a different order
stops. If both stop, escalate the review without issuing a recommendation.
