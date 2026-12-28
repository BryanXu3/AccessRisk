# Which scheduled grant should the reviewer keep?

C01 has two continuous grants and an intermittent backup. Restrict the review
to sources 1 and 2 and either can be withdrawn. Removing both loses three east
dashboard fields on Dec 16–17 and Dec 21–22. The two single withdrawals tie.
Source 1 appears first only because its ID is lower.

[Try protecting optional access](https://bryanxu3.github.io/AccessRisk/governance.html#joint/calendar~optional_trade~1.2.3~0~10) or [put conflicts first](https://bryanxu3.github.io/AccessRisk/governance.html#joint/calendar~conflict_trade~1.2~0~01). Each decision shows the earliest affected group and a feasible alternative when one exists.

## Replay from the repository root

```sh
python3.12 -ISB research/withdrawal_calendar/options/run.py --check
python3.12 -ISB research/withdrawal_calendar/options/run.py --example C01 --candidates 1 2
python3.12 -ISB research/withdrawal_calendar/options/run.py --example C05 --preserve-optional
python3.12 -ISB research/withdrawal_calendar/options/run.py --example C06 --conflicts-first
python3.12 -ISB research/withdrawal_calendar/options/run.py --example C05 --remove 1 2
```

Python 3.12 and its standard library suffice. The six examples use synthetic
employee-local source IDs. Omitting `--candidates` uses the case's focus.
An empty `--candidates` fixes every source. Use `--remove` alone with an
example to simulate exactly that set, including an empty set or an unsafe
choice. This returns the raw trial, with no policy switches or ranking.
`--check` compares [results.json](results.json) byte for byte. Only a
deliberate `--write` refreshes this study.

| Case and policy | Withdraw | Excess removed, item-days | Optional loss, item-days | Remaining conflict region-days |
| --- | --- | ---: | ---: | ---: |
| C05 default | 2 and 3 | 48 | 24 | 0 |
| C05 protect optional | 1 or 3, tied | 0 | 0 | 0 |
| C06 default | None | 0 | 0 | 4 |
| C06 conflicts first | 2 | 0 | 12 | 0 |
| C06 both switches | None | 0 | 0 | 4 |

C05 has a ten-day order lookup task. Source 2 supplies optional dashboard
access on days `[0,4)` and `[6,10)`. Source 3 bridges the break for lookup.
In C06 the future north payment submission grant overlaps payment approval
for four days. Protecting all optional coverage blocks its removal even when
conflicts rank first. A reviewer must resolve this policy tension separately.

## Decision contract

```python
from accessrisk.withdrawal_calendar import WithdrawalCalendar
from research.withdrawal_calendar.options.fixtures import examples

case = next(c for c in examples() if c["id"] == "C05")
review = WithdrawalCalendar().prepare(case)
decision = review.explain("C05", [1, 2, 3], preserve_optional=True)
assert review.recommend("C05", preserve_optional=True) == decision["recommended"]
```

In Python an omitted candidate pool includes every scheduled source in the
[review horizon](../README.md). A withdrawal cancels all listed windows of
one employee's assignment or group membership. Sources outside the pool stay
fixed. Offsets count days from 2026-12-13 with an exclusive end. One item is
an action, field and region on one day. No renewal is inferred.

1. Reject any **new** loss of required coverage. Report existing gaps under
   `prior`. When `preserve_optional` is on, forbid new optional losses too.
2. With `conflicts_first`, minimize remaining conflict region-days first.
   Then maximize excess item-days removed, minimize optional item-days lost
   and maximize the number of sources withdrawn.
3. Count every feasible set in `feasible_count` including the empty set.
   `optimal_count` includes all business ties, including the displayed winner.
   Only then select the lexicographically smallest sorted ID list. A tie in
   these totals can still affect different dates or fields.

For each retained candidate, `required` and `protected_optional` mean that
even removing it alone violates a hard condition. Required takes precedence.
With additive grants, withdrawing more cannot restore coverage. These rows
have no feasible alternative. The [search](../../../src/accessrisk/withdrawal_options.py)
enumerates subsets of at most 12 individually eligible IDs after this screen.

A `ranking` row tests adding that source to the recommendation. `against` gives
the tested list. `evidence` shows the first exact interval of additional
required loss, falling back to optional loss. It excludes losses already in
the recommended trial. A null witness would mean no such interval. The
independent check requires one for every retained candidate here.
`alternative` gives the best feasible set that withdraws the named source,
allowing any other candidate to change. Its `difference` names the first
priority where it falls behind, or `tie` for an equally ranked choice.

## What was checked

[The daily reference](reference.py) rebuilds rights from a flat role matrix
and operation fields. It enumerates every withdrawal before filtering, ranks
by remaining excess and retained optional coverage, and checks the dates and
fields of each explanation. It shares the declared task policy and the
calendar's field dictionary. The [fixtures](fixtures.py) combine four duty
and role layouts with five schedules per source, giving 500 six-day designs.
Full and overlapping schedules deliberately produce some identical rights.
All eight candidate pools and four policy combinations yield 16,000
decisions, 860 with a tie. The six examples add 160 decisions. These counts
describe the test design and cannot estimate prevalence.

A separate compatibility check rebuilds the fixed synthetic roster in a
temporary directory, verifies its digest and compares all shared trial
fields of 18,004 recommendations with the original day-zero implementation
across 4,501 eligible records. The two selectors share a ranking function.
This offline review never applies changes to a directory.
