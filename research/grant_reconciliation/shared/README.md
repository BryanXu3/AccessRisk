# Can a region change give a teammate extra access?

Two synthetic support agents A and B still look up orders. A should cover
east and north, B only south. A currently sees 12 cells and needs 12. Six
are in the wrong region. Both one-edit fixes for A expand B’s access. With
two edits, B can first leave the shared group and keep working through
personal grants. The group can then move to east without widening B’s scope.

## Reproduce from the repository root

These checks use Python 3.12 and the standard library. They read the saved
evidence without starting a database.

```sh
python3.12 -ISB research/grant_reconciliation/shared/run.py --check
python3.12 -ISB research/grant_reconciliation/shared/verify.py
python3.12 -ISB research/grant_reconciliation/shared/verify_live.py
python3.12 -ISB research/grant_reconciliation/shared/run.py --case joint
```

## Reading the evidence

The offline check compares the model with recorded PostgreSQL 17.12 statuses
from the [single-group grid](../database/results.json) (1,024 settings × 28
cells) and [ten acceptance cases](../../../web/grant-acceptance-data.js)
(10 checks × 28 cells).
The latter is read as JSON after stripping its wrapper. In the inherited case,
the reader could see 14 cells. Taking the union of cells observed separately
through the direct and team paths would give 10 and miss four south fields.
Only visibility is checked here. In particular, the earlier incorrect phone
mask can still be visible. The new scenario assumes correct masking.

The exhaustive A/B comparisons in [results.json](results.json) are **simulations**.
The [live replay](#two-reader-postgresql-1712-replay) covers a subset and
has its own evidence file. Each profile number indexes a recorded single-group grid
with equivalent effective flags. `required` and the profile-to-visible-cell map
allow a per-person comparison without retaining any row values. For example,
suppose the shared group G switches to east before B exits G. The following
states were also probed in that order in the two-reader replay. Profile
pairs list A first.

| Cell | Required | Start 506 / 498 | G east 505 / 499 | B exits 505 / 498 |
|---|---|---|---|---|
| A east.service | Yes | F | V | V |
| A south.service | No | V | F | F |
| A north.service | Yes | V | V | V |
| B east.service | No | F | V | F |
| B south.service | Yes | V | V | V |

V means one visible row, F means zero rows for a region known to contain a
fixture row, and D means permission denied (SQLSTATE `42501`).
If A exits G immediately, A’s north.service instead goes from V to D (profile 40).

## Scope and exhaustive comparison

The six required fields per region are `order_id`, `region`, `phone`, `state`,
`case_status` and `service`. The `control_only` column is never granted. Each of
three roles has 16 possible permissive row predicates over four regions and
two column templates (region plus phone, or all six). The shared role G starts
with south and six. A has a personal north pair, B a personal south six.
Both inherit G. Each person can leave G independently.

Within one committed state and one reader, combine the applicable permissive
row predicates by OR and the SELECT grants by union. A row and a column must
both be allowed. A false predicate on G contributes no rows but leaves its
column grants active. Readers have no other paths or bypass privileges.

One edit replaces one predicate, switches a template or changes one membership.
Only endpoints with exactly the target cells qualify. In a single-target
search, B’s cells are still checked for side effects but do not disqualify
an endpoint. A’s controls include A’s membership and personal role. G’s
controls include only its predicate and column template. The last comparison
charges separately for each changed region flag. These are policy edit counts.
The comparisons overlap and cannot be pooled into a frequency estimate.

| Editable controls and target | States | Exact | Min edits | Nearest | Shortest orders | Safe orders |
|---|---:|---:|---:|---:|---:|---:|
| G and A, target A | 2,048 | 59 | 1 | 2 | 2 | 0 |
| All, target both | 131,072 | 73 | 2 | 3 | 6 | 4 |
| G only, target both | 32 | 0 | — | 0 | 0 | 0 |
| A only, target both | 64 | 1 | 3 | 1 | 6 | 3 |
| G and A, target A, per-region cost | 2,048 | 59 | 2 | 2 | 4 | 2 |

Every shortest route edits each differing control once. The search enumerates
all endpoints (32³ × 2² in the joint comparison) and every permutation of
edits to the nearest exact endpoints. It does not explore longer detours.
`verify.py` independently builds short edit sequences by depth, computes
access with sets, and checks each step and all shortest orders. For the 73
joint endpoints, 32 have neither member in G, 27 only A, 9 only B and 5 both.
With both members, G must supply zero rows since the jobs are disjoint.

“Safe” requires **both** people to avoid losing a covered required cell or
gaining an out-of-scope cell at any adjacent commit. Prior gaps and prior
overexposure are shown separately. Counts in `required_lost` and
`extra_gained` follow A, B order. `missing` and `outside` are remaining
totals after each step.

- Both one-edit fixes for A alone expose 6 or 12 extra cells to B. Changing
  only G cannot satisfy both while A has no other east path.
- B can leave G first and retain south via personal grants. The same final
  state in reverse order exposes east to B in the interim. Another two-edit
  option sets G’s predicate to false and A’s predicate to east plus north.
- With G and B frozen, upgrading A’s columns before A exits prevents a
  temporary loss of four or eight required cells. Eight includes four east
  cells restored by an earlier edit.
- Per-region pricing introduces equally short safe alternatives in the
  single-target comparison. The one-edit result depends on the cost unit.

## Two-reader PostgreSQL 17.12 replay

Use trusted PostgreSQL 17 binaries on macOS or Linux and a non-root account
with no untrusted processes. [The live runner](live.py) reuses the
[private cluster](../database/cluster.py), [synthetic table](../../../scripts/verify_pg_grant_acceptance.py)
and [cell queries](../database/live.py). It creates one disposable cluster
using local trust inside a private Unix socket directory. It accepts no DSN
and opens no TCP listener.

From the repository root, reuse the [database study’s Python environment](../database/README.md#repeat-on-postgresql)
or create it with the first two commands. Check that `pg_config` belongs to
the trusted PostgreSQL 17 installation, or provide its bin directory directly.

```sh
python3.12 -m venv .venv-pg
.venv-pg/bin/python -m pip install -r research/grant_reconciliation/database/requirements.txt
.venv-pg/bin/python -IB research/grant_reconciliation/shared/live.py --postgres-bin "$(pg_config --bindir)" --check
```

The comparison includes the server patch version. Omit `--check` to print
the observations without overwriting the snapshot.

In [live_results.json](live_results.json), `separate` lists all six shortest joint orders
and six A-only orders. The owner resets the same fixture between branches.
Both ordinary, non-owner readers stay connected in read-only, read-committed
sessions. Each has its own personal role. G is the existing team membership
with inherited grants through the relief role. The capture validates session
identity, active row security, absence of table-wide SELECT and write access,
the team path and personal role. Each full sample records the three actual
policy predicates and role grants. For each reader it records effective grants,
team membership, 28 cell statuses and regions with matching masked phone values.
The server compares phone suffixes. The export contains no row values.
Identical samples share an index only after both readers have been queried.

- The 12 separate orders yielded 42 full checkpoints including baselines.
  Four joint orders avoided new exposure or work loss. Two temporarily
  exposed 6 or 12 extra cells to B. Three A-only orders temporarily lost 4 or 8.
- `transactions` replays G east and B exits in both orders, once committing
  and once rolling back each. Eight more full checkpoints cover before and
  after. Both commits matched their separate final states and both rollbacks
  restored the baseline. The 50 checks covered **2,800** field queries and
  **153** verified phone masks. Role and catalog queries are additional.
- Inside the four transactions, after each action the writer recorded its
  granted table locks. Each outside reader separately checked membership
  and probed `east.service`. All 16 membership checks retained the original
  effective group. The four field probes after only a membership change
  returned zero rows. The remaining 12 returned SQLSTATE `55P03` while the
  writer held `AccessExclusiveLock`. They count only as lock timeouts.
  They establish neither denial nor visibility. The other fields were not
  probed while the transaction was open.

The lock timeout is 100 ms and the statement timeout is 3 seconds. The
snapshot compares categorical results and patch version, with no timings.
The offline checker compares recorded grants and cell statuses to the
model, checks exposure and work loss step by step, and rejects ten altered
examples. One swaps a zero-row result and a lock timeout across orders,
leaving the totals unchanged. Live session properties and comparison tokens require a live
rerun. This measures synthetic probe access under fixed statement ordering.
It cannot establish real user reads, elapsed exposure, or behavior of other
roles, workloads, isolation levels or in-flight queries.
