# Does the greedy tie break transfer?

[Explore the study](https://bryanxu3.github.io/AccessRisk/governance.html#joint/study) · [Source study](../joint_withdrawal/README.md)

The exposure tie break matched the exact selection for **all 13,473 eligible employees** across three additional synthetic rosters. A systematic change in the assignment structure revealed a limit. In **17 of 1,190** qualifying role combinations, greedy eliminated less excess access under **every** numbering of the sources. Both methods preserved required coverage throughout both panels.

[Design fixed before this extension](PLAN.md) · [Results](results.json) · [Replay](run.py) · [Original study](../joint_withdrawal/README.md)

The original study tried the tie break after inspecting its data. Here we froze the old functions and the objective. Both methods require zero additional loss of required permissions throughout the task. They then prefer greater reduction in excess item-days, lower approved optional loss, more removed sources and finally smaller sorted IDs. Greedy evaluates one additional source at a time. Before using IDs to break a tie it prefers the source containing more excess items on day zero. An item-day is one action, field and region available to one employee for one day through any number of paths.

## Same templates, new seeds

Each seed generated 5,000 employees. As before, the comparison excludes departures, people without an active grant and cases with incomplete catalog metadata, in that order. Every eligible employee contributes, including those with no individually removable path.

| Seed | Eligible | Different selections | Excess item-days removed by either method | Distinct sets consulted by greedy / exact |
| --- | ---: | ---: | ---: | ---: |
| 20261214 | 4,525 | 0 | 145,242 | 13,272 / 13,744 |
| 20261215 | 4,496 | 0 | 138,849 | 13,257 / 13,780 |
| 20261216 | 4,452 | 0 | 140,718 | 13,141 / 13,614 |

These are three redraws of one synthetic staffing process. Repeated agreement says little about assignment patterns that the templates rarely generate.

## Systematic changes to overlap and expiry

For each of nine local duties, give one east-region employee two to four current sources, each covering at least one required action. A role may appear once directly and once through a group. Set each source to expire at the task deadline or halfway through it, rounding down to at least one day. Count each unordered combination of roles and expiries once. Of 2,374 combinations, 1,081 already lacked required coverage on some day and another 103 had fewer than two individually removable paths. For each remaining structure we enumerate every distinct source ordering, keeping identical role-expiry pairs interchangeable.

| Panel | Structures | Greedy worse under every numbering | Source orderings | Less excess removed | ID tie only |
| --- | ---: | ---: | ---: | ---: | ---: |
| All sources last the full term | 279 | 5 | 2,337 | 33 | 66 |
| At least one early expiry | 911 | 12 | 13,968 | 162 | 72 |
| Combined | 1,190 | 17 | 16,305 | 195 | 138 |
| After removing previously seen structures | 1,175 | 16 | 16,273 | 192 | 138 |

The last row is a sensitivity check within the combined panel. It excludes matching structures from the original roster and the previously constructed reconciliation counterexample. Matching uses exact roles and expiry offsets for a single active local duty, ignoring local region names and source IDs.

No structure was worse on excess reduction under only some numberings. Another 138 orderings led to different selections tied on excess reduction, optional loss and number of sources removed. This tie does not guarantee that the surviving roles are operationally interchangeable. No ordering produced different optional loss or different removal counts.

Across the 16,305 orderings, exact removed 1,875,168 excess item-days and greedy removed 1,862,430, a gap of 12,738. Both sacrificed 119,970 approved optional item-days. These totals give more weight to structures with more orderings and to longer duties. **The counts describe a finite construction. They do not estimate population frequencies.**

## Largest gap in the grid

In synthetic case `T02047`, a dashboard task lasts 60 days. All three sources provide the required dashboard. Two are order administrators and the third is a service role. Both role types also expose the same six order-lookup fields.

| Source | Role | End day, exclusive | Extra fields beyond shared lookup | Excess item-days eliminated in isolation |
| --- | --- | ---: | --- | ---: |
| G1 | Order administrator, direct | 30 | 6 export and customer fields | 0 |
| G2 | Order administrator, group | 60 | Same 6 fields | 180 |
| G3 | Service, direct | 60 | 4 masked contact fields | 240 |

Greedy removes G3 first because four contact fields disappear for all 60 days. It then drops G1 and must keep G2 to finish the task. Exact removes G1 and G2 together, keeping G3. The six administrator-only fields disappear for all 60 days, eliminating 360 excess item-days. The difference is **120 item-days**. Neither plan loses required or approved optional coverage. The full-term stratum also contains failures, so early expiry is sufficient in this example to change marginal gains but unnecessary for the phenomenon.

## What is verified

Run from the repository root. The full replay uses the Python 3.12+ standard library and the bundled synthetic fixtures. It reads the prior study without modifying it. Only `--write` updates this directory's results.

```sh
python3.12 -I -S -B research/withdrawal_transfer/run.py --check
.venv/bin/python -B -m pytest -q research/withdrawal_transfer
```

The [daily reference](../joint_withdrawal/oracle.py) uses a flat role matrix and frozen field projections. It checks 50,622 subsets on the new rosters and 30,248 subsets across all unordered structures, including filtered ones. The retained structures account for 16,480 of those calendar checks. Relabeling those calendars verifies all 249,828 numbered subsets. The replay also checks day-zero gross excess and independently reconstructs greedy extensions and exact rankings. The fast tests independently count possible multisets, check permutation coverage, instrument both methods on representative cases and reject altered decisions.

The comparison counts distinct sets a method would query if it reused results within one decision. It includes the unchanged state and the single-source screen, and excludes verification-only trials. With `n` sources and `m` individually feasible candidates, exact consults `n - m + 2^m` sets. Greedy consults the proposals along its path. Over the structural grid the counts are 134,904 for greedy and 165,996 for exact. The verification harness itself computes every subset. These counts give no direct measure of runtime savings.

The grid isolates overlap and validity dates under additive permissions. It shares the old task definitions, catalog and evaluation rules. It cannot validate business policy, estimate the cost of operational changes or establish either method's behavior under future starts, interacting employees or deny rules.
