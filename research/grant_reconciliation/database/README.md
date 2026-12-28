# Same number of cells, different work

A support role needs six order fields in the east. [Setting 547](https://bryanxu3.github.io/AccessRisk/governance.html#acceptance/grid~547~1) exposes six cells. They span two regions and only three fields. Four required fields are missing, four cells are out of scope. [Setting 497](https://bryanxu3.github.io/AccessRisk/governance.html#acceptance/grid~497~1) meets this duty exactly.

These configurations describe one synthetic group path, independent of the [direct and inherited grants](../README.md). A match is local to the measured state.

## Read the saved results

From the repository root on Python 3.12, use only the standard library.

```sh
python3.12 -ISB research/grant_reconciliation/database/run.py --case 547 east
python3.12 -ISB research/grant_reconciliation/database/run.py --case 497 east
python3.12 -ISB research/grant_reconciliation/database/run.py --check
```

Each entry of [results.json](results.json) holds the 28 last observed cell states in region-major order. `V` means visible, `F` means the query returned no rows and `D` means permission denied. For setting 547, the two readable regions share the same three `V` positions. The other regions show `F` for these three fields. The remaining four fields give `D` for all four regions.

The replay verifies the status grid, recomputes the comparisons and checks the saved bytes. The compact grid retains one agreed result. It cannot independently recheck the login, phone suffix, underlying grants or agreement between connections. Those tests run during capture.

## Repeat on PostgreSQL

Use trusted PostgreSQL 17 binaries on macOS or Linux and a non-root account. The stored version is **17.12**. Use an isolated environment for the optional driver.

```sh
python3.12 -m venv .venv-pg
.venv-pg/bin/python -m pip install -r research/grant_reconciliation/database/requirements.txt
.venv-pg/bin/python -IB research/grant_reconciliation/database/run.py --postgres-bin "$(pg_config --bindir)" --check
```

[The runner](live.py) uses two temporary clusters in sequence. Neither accepts a DSN or listens on TCP. Each uses local trust inside a private Unix socket directory. Run under an account with no untrusted processes. The first repeats the ten historical settings and compares every result with the [existing evidence](../../../web/grant-acceptance-data.js). The second runs the independent sweep below. `--check` includes the server patch version. Use `--print` instead to inspect a different 17.x version without replacing any files.

1. A fixture owner grants one inherited group, seven readable columns and a permissive [row policy](https://www.postgresql.org/docs/17/ddl-rowsecurity.html). A row exists in each of four regions. The reader always retains the region selector. Each of the other six [column privileges](https://www.postgresql.org/docs/17/sql-grant.html) and four region flags is optional.
2. Two distinct `ga_reader` connections stay open. One issues plain SELECTs with automatic preparation disabled. The other explicitly [prepares](https://www.postgresql.org/docs/17/sql-prepare.html) the same 28 statements once, before the first policy change. There are no query parameters. The harness checks all 28 statements remain registered.
3. Visit 1,024 settings in reflected Gray code order starting at 1023. Adjacent settings differ in exactly one bit. The owner commits that one change before either session reads. The low four bits select east, south, west and north. Higher bits select `order_id`, `phone`, `state`, `case_status`, `service` and `control_only`, in that order.
4. Check login, effective paths, table privilege and column privileges. Issue one query per region and column. Verify the phone suffix inside the query. Reject unexpected SQL states, extra rows, any difference between the readers, or disagreement with the fixture expectation.

| Per reader | Count |
| --- | ---: |
| Settings and separate metadata checks | 1,024 |
| Visible cells | 8,192 |
| Filtered cells | 8,192 |
| Denied cells | 12,288 |
| Cell queries | 28,672 |

All observations agreed across the two readers. The counts exclude setup, the original ten settings and the final inventory of prepared statements. Statement reuse does not imply plan reuse.

## What the comparison measures

[The reconciliation](run.py) reuses each observation for the 15 nonempty sets of work regions. Of 15,360 comparisons, 1,440 have the expected number of visible cells. Only 15 of those match exactly. The remaining 1,425 would be missed by a count alone. [A separate finite check](../enumerate_cells.py) derives the counts without a database.

These are related comparisons on a deliberately exhaustive grid. They give no estimate of how often real roles are misconfigured. The policy stays still during each read. The sweep covers one inherited path, static data, correct masks and a single lookup projection. It tests neither conflicting concurrent changes nor a time window of entitlement.

[cluster.py](cluster.py) adapts [RowProbeKit's fixture](https://github.com/BryanXu3/RowProbeKit/blob/main/research/trigger_sets/visibility/postgres/cluster.py), copyright 2026 BryanXu3, under the same [MIT license](../../../LICENSE).
