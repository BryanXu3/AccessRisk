# Which sequence protects colleagues while access changes?

A trusted reviewer provides a small graph of measured or proposed states.
The planner can recommend **only** an explicitly supplied sequence with
complete evidence, no new discrepancy at any step and an exact approved
endpoint. It neither queries a database nor generates changes.

## Try it locally

Run from the repository root with Python 3.12. Only the standard library is needed.

```sh
python3.12 -ISB research/grant_reconciliation/shared/planner/run.py --check
python3.12 -ISB research/grant_reconciliation/shared/planner/test_planner.py
python3.12 -ISB research/grant_reconciliation/shared/planner/run.py --case one_goal
python3.12 -ISB research/grant_reconciliation/shared/planner/run.py --case shorter_unknown
python3.12 -ISB research/grant_reconciliation/shared/planner/run.py --graph detour | python3.12 -ISB research/grant_reconciliation/shared/planner/planner.py
```

[planner.py](planner.py) stands alone. Call `review(data, budget=8192)` or
send a UTF-8 JSON object of at most 512 KiB to standard input. The CLI
returns JSON and exits 0 for a verified route, 1 for no recommendation or
2 for invalid input. The Python function raises `Invalid` on invalid input.
An unknown shorter alternative can coexist with a verified route. Check
`minimum_proved` before claiming a global minimum.

A minimal request with one known gap and one measured target is below.

```json
{
  "schema": "transition-review/1",
  "scope": ["P001.A001.R001"],
  "required": ["P001.A001.R001"],
  "start": "S000",
  "goals": ["S001"],
  "states": {
    "S000": {"readable": [], "unreadable": ["P001.A001.R001"], "unknown": {}},
    "S001": {"readable": ["P001.A001.R001"], "unreadable": [], "unknown": {}}
  },
  "edges": [{"id": "E001", "from": "S000", "to": "S001"}]
}
```

- Each item combines a person, action and resource, with a fixed letter and
  three ASCII digits per identifier. Use local aliases only. Keep the mapping
  outside this tool. The planner cannot verify anonymization or measurements.
- Fix a scope of 1–128 items, 1–96 states and at most 256 directed edges.
  Every state must explicitly partition the entire scope. Supply
  `"unknown": {"P001.A001.R001": "timeout"}` for an inconclusive read and
  omit that item from both known lists. Other reason codes are `missing`
  and `conflict`. Silence is invalid. Duplicate IDs and extra keys are invalid.
- Required items are constant throughout. All other scoped reads are
  disallowed. Supply at least one legal goal. The start may already qualify.
  Keep separate states when equal read sets conceal different control settings
  or prerequisites. Arrivals at the same state must support identical outgoing
  actions. Include reverse actions explicitly if permitted.
- Each edge represents one unit-cost change between checkpoints. The caller
  owns action feasibility, evidence quality, timing and scope. This model
  gives no guarantees for unobserved events inside an edge, lock behavior,
  changing duties, mixed workloads or missing people.

## Decision and evidence

For required set R and readable set V, a discrepancy is an element of their
symmetric difference D. A step preserves every covered required item and
adds no excess read exactly when the next D is a subset of the previous D.
This permits existing gaps to persist temporarily. It forbids dropping a
newly restored capability or reintroducing an old excess read. The endpoint
must be listed and have D empty. A permitted rollback is subject to the
same checks. The planner minimizes action count, breaking ties by the
lexicographic sequence of anonymous edge IDs. A tie gives no preference
based on duration, likelihood of success or severity.

`initial` shows known gaps, excess and uncertainty. Each trace records
remaining known gaps and excess, plus known changes from the previous
checkpoint. Empty change lists across incomplete evidence give no assurance.
`first_conflict` identifies one item known correct at an earlier state
and incorrect later. When evidence is incomplete, the exact step of the
change may be unknown.

| Result | Interpretation |
|---|---|
| `verified` | `plan` is a shortest fully evidenced safe route. If a shorter route may qualify, `needs_evidence` shows it and `minimum_proved` is false. |
| `unknown` | No fully evidenced safe route exists. A completion could qualify. The diagnostic path is for follow-up measurement only. |
| `infeasible` | No path qualifies even under favorable completions in this graph. Reasons distinguish unreachable goals, goal mismatches and intermediate conflicts. |
| `budget` | Search stopped. All recommendation and comparison paths are withheld. |

`endpoint_only` is a comparison that ignores intermediate harm and uncertainty
while still requiring a fully observed exact endpoint. `harmful_tie`, when
present, is another shortest comparison with a definite adjacent violation.
It is omitted if the first comparison already has such a violation.

### Why unknown evidence needs history

Each node has a lower bound L of definite discrepancies and an upper bound U
of L plus every unknown item. Along a proposed path keep the intersection C
of all U sets so far. If L ever exceeds C, no assignment can preserve safety.
Conversely, when every L fits, choosing D equal to C at intermediate states
and empty at the terminal works if the terminal L is empty. This is an
existence check over independently variable unknowns. It does not impute
access in the report. Removing a repeated-state loop can only relax prefix
constraints, so a shortest witness needs no repeated state.

The planner uses breadth-first search with a node for verified paths, a
node and prior-harm flag for the comparison, and a node and C for possible
paths. The first two searches are linear in nodes and edges after adjacency
sorting. With m scoped items the last can require up to 2^m labels per node.
Each queued label and each scanned edge consumes one shared work unit.
The default is 8,192 and the maximum 50,000. Validation and trace rendering
have separate finite input bounds. Counts are deterministic, without timing
claims. The implementation performs exact label deduplication only.

## Recorded and constructed comparisons

[fixtures.py](fixtures.py) reads only the synthetic [model](../results.json) and
[recorded observations](../live_results.json) from the
[two-reader study](../README.md).
The planner itself has no project dependency. The adapter maps the two
readers in order to P001 and P002, lookup to A001 and the 28 region-major
fields to R001–R028. In this fixture each region contains a known row and
the captured visible phone probes verified the mask. V counts as readable,
D and F as unreadable for this particular lookup. A zero-row query outside
this controlled setting may need to be marked unknown. The 16 targeted
transaction probes provide no complete matrix and are excluded.

- The 15 full snapshots and 22 distinct observed transitions reproduce
  precisely the 12 saved state sequences. With all four legal endpoints,
  both searches first choose the safe two-step path via S001. An equally
  short alternative via S004 gives P002 six extra reads temporarily.
- Restricting the target to S005 is a **constructed review constraint**.
  The endpoint-only comparison picks S000 → S004 → S005,
  [changing the group first](https://bryanxu3.github.io/AccessRisk/governance.html#acceptance/team~group-first~1).
  P002 can temporarily read six extra fields. The safe path goes through
  S000 → S006 → S005, [letting P002 leave first](https://bryanxu3.github.io/AccessRisk/governance.html#acceptance/team~leave-first~1).
  P002 retains the required reads through personal grants. Both sequences
  take two steps and reach the same state. No additional database queries
  were executed.
- In the synthetic cyclic `detour`, the two-step shortcut adds one extra
  read and loses one required read. Three steps preserve coverage. Under
  `shorter_unknown`, the shortcut is inconclusive. Under `contradiction`,
  a single timeout between a known required read and a later known loss
  cannot make the sequence harmless.
- The synthetic `branching` graph has eleven split-and-rejoin choices.
  It exceeds the default budget. With a 50,000-unit cap, 18,509 units
  suffice to conclude `unknown`. More search cannot supply missing evidence.

[oracle.py](oracle.py) enumerates simple paths and binary completions directly
using ordinary sets. It checks every directed topology without self-loops
on three nodes with one item, a fixed four-node cyclic graph with two items
and a five-node detour with one item. All ternary readings are enumerated.
One-item tests include both required and disallowed duties. The two-item
suite fixes one of each. [results.json](results.json) records 10,503 graph
instances, 29,808 candidate paths and 212,608 path completions.
These counts describe controlled test coverage. They estimate no real-world
incidence or effectiveness.
