# Replaying the Odoo quotation role split

[Capture](native.py) · [Recorded evidence](observed.json) · [Synthetic roster](../term_review/roster.json) · [Shared Odoo launcher](../odoo_sales/native.py)

T12 needs to follow assigned quotations. The standard Sales group also shows unassigned work. In the recorded East company, adding a second group left all four drafts visible. Replacing Sales with the fixture's read-only group left just the assigned draft. Applying the same replacement to everyone also took the shared queue away from T13 and T14.

## Reproduce the capture

Run from the repository root on a non-root POSIX account. The recorded build used Odoo Community 18.0-20261229, Python 3.12 and PostgreSQL 17.12. Use a trusted, unpacked Odoo source distribution with its Python dependencies already installed. The [Sales setup guide](../odoo_sales/README.md#reproduce) identifies the archive and its checksum. Put the PostgreSQL server and client binaries on `PATH`, including `initdb`, `pg_ctl`, `createuser`, `createdb` and `postgres`. Set `ODOO_SOURCE` to the extracted source directory and `ODOO_PYTHON` to that environment's Python executable.

```sh
set -eu
result=$(mktemp)
trap 'rm -f "$result"' EXIT
"$ODOO_PYTHON" -IB research/role_split/native.py --source "$ODOO_SOURCE" > "$result"
cmp research/role_split/observed.json "$result"
```

The default command runs two independent Python processes in sequence, each with its own fresh cluster and empty database. It emits one JSON document only after both outputs agree byte for byte. The final `cmp` also compares that document with this checkout. Use `--once` for one isolated run without the repeat check. The pinned build can emit two docutils formatting diagnostics on stderr during Sales installation. The process exit code and the evidence comparison determine success.

The launcher installs Sales without demo records, disables HTTP listeners and starts PostgreSQL on a private Unix socket with TCP disabled. It accepts no existing database or service endpoint and removes its temporary cluster on exit. The `source` object records the Odoo and PostgreSQL versions and SHA-256 hashes of the two stock Sales security files. Fixture credentials are generated anew. The export omits them, database IDs, absolute paths and timing measurements.

## What changes in the database

The fixture maps T12, T13 and T14 to S32, S33 and S34 from the roster. It seeds six synthetic draft quotations per worker in the same ledger. Company A is East and B is South. Each panel contains the worker's draft, an unassigned draft and a colleague's draft in each company. Provisioning first permits both companies so the fixture can assign the South controls. Before any measurement, all three workers have only A, internal-user membership and the standard personal Sales role, with neither invoicing nor accounting read-only access.

The fixture owner creates a group named `Fixture quotation reader`, exported as `narrow`. A new `ir.model.access` row grants only read on `sale.order`. A new read rule applies only to that group and requires `user_id = user.id`. Existing ACLs, record rules and the global company filter remain in place. The `sales` label denotes `sales_team.group_sale_salesman`. The `groups` field reports membership in those two groups only. Workers retain their internal-user membership even when this array is empty.

The runner observes the starting configuration and ten changes. Each change uses one ORM write to group membership within an Odoo-managed transaction. The fixture owner flushes the change and checks membership before the transaction ends. At `rolled_back`, the owner explicitly cancels the pending replacement through the cursor and registry context managers. Every other change commits. A fresh cursor then verifies the persisted roles and all 18 draft assignments before ordinary workers authenticate again.

| Stage | T12 groups after the transaction | T12 readable row numbers | T13 and T14 |
| --- | --- | --- | --- |
| `base` | sales | 1, 2, 8, 14 | sales |
| `bulk` | narrow | 1 | narrow |
| `restored` | sales | 1, 2, 8, 14 | sales |
| `add` | sales and narrow | 1, 2, 8, 14 | sales |
| `finish_add` | narrow | 1 | sales |
| `reset` | sales | 1, 2, 8, 14 | sales |
| `drop` | neither | Model access denied | sales |
| `finish_drop` | narrow | 1 | sales |
| `reset_again` | sales | 1, 2, 8, 14 | sales |
| `rolled_back` | sales | 1, 2, 8, 14 | sales |
| `replace` | narrow | 1 | sales |

## How to read the evidence

Each of the 33 worker observations uses a fresh cookie-free client and authenticates as the ordinary worker through Odoo's in-process XML-RPC application. The active company is A throughout. Each run includes 33 bounded searches, 594 individual reads and 132 model ACL checks.

1. `inventory` gives each draft a stable panel number from 1 to 18. The ledger uses T12, T13 and T14 for the three named owners, `peer` for another synthetic salesperson and `pool` for an unassigned draft. Relative to T12, row 7 belongs to a peer. Relative to T13, the same row is their own.
2. `search_ids` records the inventory numbers returned by `sale.order.search` over the entire fixed set of draft IDs. A structured Odoo access denial is recorded as `search_status = model_denied`. A successful query, even one with no matches, has status `ok`.
3. `read_ids` records the rows whose individual `read([id], ['state'])` returned the correct ID and draft state. All 18 reads run even after a denied search. The [reader](../../src/accessrisk/odoo_sales.py) treats a structured access denial separately from a bad response. Invalid credentials, missing records, unexpected faults or malformed responses stop capture. The two operations share Odoo's authorization engine.
4. `search` and `read` summarize those rows in [six-label order](../odoo_sales/cases.py). A label indicates at least one matching row. Use the numbered lists to check every draft, including the three distinct East pool rows 2, 8 and 14.
5. `operations` contains only the modes for which the worker's `ir.model.access.check('sale.order', mode, False)` returned true. Sales alone and the combined groups returned read, write and create. Narrow alone returned read. No tested combination returned unlink. The experiment never attempts to change a draft as a worker. ACL checks alone do not establish that a particular edit, creation or deletion would succeed.

These are sequential observations after transaction boundaries. They do not measure concurrent requests, in-flight sessions, UI usability, other models, other installations or the safety of a live rollout. No external business system or real worker data participates.
