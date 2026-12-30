# Which complete work orders fit in one change window?

[Compare priorities at 6 Odoo and 3 Grafana changes](https://bryanxu3.github.io/AccessRisk/waves.html#expanded/duties/6/3) · [Source paths](../combined/results.json) · [Results](results.json)

With company approval, both priorities resolve RCQ7's conflict. The choice is
whether to restore HB6XF's three missing rights this time. That order needs two
Grafana changes. Taking it leaves room for five people and uses five of the six
Odoo slots. Deferring it lets LY38P and PN9J4D share the remaining window, each
with a separate work order.

| Priority | Odoo used | Grafana used | Conflicts resolved | People | Gaps filled | Excess rights removed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Coverage | 6 | 3 | 1 | 6 | 0 | 17 |
| Duties | 5 | 3 | 1 | 5 | 3 | 12 |

The priorities pick different sets in **22 of 169** windows under `expanded`.
Under `fixed`, they agree in every window. These are alternative limits applied
to the same twelve synthetic employees.

## Assumptions

This retrospective calculation reuses the [same-account experiment](../combined/README.md).
It adds no new employees or application runs. It estimates neither elapsed time
nor effort. It grants no authority to make changes.

* Both scenarios assume all required Sales, dashboard and directory decisions
  are in place. All approvals are simulated. Under `fixed`, the missing company
  decision holds HB6XF's entire order. Under `expanded`, it is approved.
* Each bounded path stays intact and keeps its recorded order. Count each Odoo
  transaction and each Grafana source change against its own limit, even when
  visibility stays the same. Exclude initial reads, probes and the delayed
  diagnostic account. Orders consume capacity independently, with no shared
  changes, partial credit or assumed execution order between people.
* Each completed order resolves all its starting conflicts, fills its required
  gaps and removes its excess rights. Rights allowed but optional earn no
  removal credit. Directory preservation is a prerequisite throughout.

## How ties work

Compare totals from left to right, using the next measure only after a tie.
`coverage` maximizes conflicts resolved, people, gaps filled, then excess removed.
`duties` maximizes conflicts resolved, gaps filled, excess removed, then people.

The exact dynamic program starts with one empty set per pair of limits. For
each eligible employee, compare skipping the order with taking it and using
the previous table at the remaining limits. The two families are disjoint.
On a tie, add their counts, intersect their required members and union their
possible members. Spare capacity never breaks ties.

For example, [with fixed companies and limits of 3 and 4](https://bryanxu3.github.io/AccessRisk/waves.html#fixed/coverage/3/4),
five sets tie. Only RCQ7 occurs in all five. The displayed example uses three
Grafana changes and other winners use four.

## Reproduce offline

From the repository root, use Python 3.12 and the standard library. The last
command additionally uses the project's pytest development dependency.

~~~sh
d=research/quote_scope/waves
python3.12 -ISB "$d/run.py" --check
python3.12 -ISB "$d/run.py" --arm expanded --priority duties --erp 6 --boards 3
python3.12 -ISB "$d/run.py" --all
python3.12 -m pytest -q tests/test_quote_waves.py
~~~

Single-case options default to the values above. Both limits accept integers
from 0 through 12. `--all` returns one JSON array of 676 cases in scenario,
priority, Odoo limit and Grafana limit order. `count` includes every optimal
set. `required` is their intersection and `possible` their union. `example` is
the lexicographically first tuple of ASCII-sorted employee codes. `used_erp`
and `used_boards` describe that example.

`--check` reconciles both archived directions, recomputes every case and checks
the compact report, including its digest of the full array. `--build` regenerates
only this directory's `results.json`. The tests independently enumerate every
eligible subset and compare all fields across the 676 cases.

## Check the browser

The [interactive planner](https://bryanxu3.github.io/AccessRisk/waves.html#expanded/duties/6/3) independently enumerates
subsets of the recorded accounts. Its CSV keeps all twelve orders, including
held and deferred orders, and separates approved targets from this batch's
selection. The print view includes the cohort and the highlighted order.

With the repository's browser dependencies installed, compare the displayed
scores, ties, selected IDs and remaining gaps for all 676 cases.

~~~sh
python3.12 -B research/quote_scope/waves/browser.py --browser chromium
python3.12 -B research/quote_scope/waves/browser.py --browser webkit
~~~
