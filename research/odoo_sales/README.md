# What does a sales user actually see in Odoo?

[Compare two company contexts](https://bryanxu3.github.io/AccessRisk/odoo.html#C05/primary/B.pool) · [Inspect a withdrawal](https://bryanxu3.github.io/AccessRisk/odoo.html#C09/invoice/A.peer) · [Raw measurements](results.json) · [Reader](../../src/accessrisk/odoo_sales.py)

A support worker moves from South (B) to East (A). They need their own draft quotation and an unassigned quotation in A. Opening the default A view gives exactly those two records. Enabling both companies already granted to the account reveals **two more in B**. Withdrawing B and repeating the same reads leaves just the two approved A records. Changing a view alone would leave the other company available.

The experiment runs unmodified **Odoo Community 18 Sales** on a fresh PostgreSQL cluster. Odoo supplies authentication, group membership, access controls and record filtering. We supply fictional workers, draft quotations and task boundaries. This tests a fit between those tasks and configured access. It establishes neither a product defect nor a production error rate.

## Read the experiment

Each of eight subjects has six designated quotations, three per company. Within each company, one belongs to the subject, one has no salesperson and one belongs to a colleague. Each subject has a separate panel. The [job contract](cases.py) fixes the required and maximum sets to the same list for these examples. Other quotation IDs never enter the subject's query. Do not infer the user's total sales portfolio from these six records.

1. A fixture owner creates the panels and checks existence, draft status, assignment, companies and selected effective groups. The owner never makes an access decision for a worker.
2. The ordinary worker authenticates through Odoo XML-RPC. The [adapter](../../src/accessrisk/odoo_sales.py) submits only bounded `sale.order.search` calls, first in A, then in all companies already assigned to that worker. It returns control labels, without downloading names, amounts or contacts.
3. The same worker calls `read([id], ['state'])` separately on each quotation with all approved company contexts enabled. A returned ID must match and state must be draft. An Odoo 18 XML-RPC AccessError (fault 4) is a denial. Authentication errors, bad IDs, unavailable transports and unexpected payloads stop capture. Empty search results alone never close a review.
4. A discrepancy is a readable quotation outside the job or an unreadable required quotation. We compare three predictions against the *same* per-record reads. The reference shares Odoo's rule engine with search. This is a cross-check between API operations, not an independent implementation of Odoo.

| Observation | Accounts missed / falsely flagged | Discrepancies found / missed / falsely flagged | Agreements with 48 reads |
| --- | --- | --- | ---: |
| Interpret “own” literally, include allowed companies | C01 / C02, C06 | 10 / 2 / 5 | 41 |
| Search with only A active | C05 / C06 | 7 / 5 / 2 | 41 |
| Search with all assigned companies active | none / none | 12 / 0 / 0 | 48 |

Six accounts differ from the contract. Eight controls are readable outside scope, four required reads are absent. C07 lacks model access. C08 has the right sales role but lacks company B. A wrong prediction can miss one discrepancy and invent another for the same person. Each person counts once in the account comparison. Repeating the same workload 20 times adds timing samples, not subjects.

## Why can a removal increase visibility?

In [C09](https://bryanxu3.github.io/AccessRisk/odoo.html#C09), a separate worker has both personal sales and invoicing. Both allow model reads. Personal sales also applies a record rule for self or unassigned. Removing this group leaves model access through invoicing. The personal filter no longer applies. Company A still constrains all reads. This explains why the peer's quotation becomes readable. The third setting restores personal sales and removes invoicing for a job with no billing duties.

Compare the Odoo [model ACLs](https://github.com/odoo/odoo/blob/18.0/addons/sale/security/ir.model.access.csv) and [record rules](https://github.com/odoo/odoo/blob/18.0/addons/sale/security/ir_rules.xml) with the [rule composition](https://www.odoo.com/documentation/18.0/developer/reference/backend/security.html) and [active companies](https://www.odoo.com/documentation/18.0/developer/howtos/company.html) guides. The source branch can move. The archive and exact rule-file hashes are pinned below and in the results.

We measured **18 settings** on the C09 panel. Sales has three levels (none, personal, all), accounting has three group choices (none, invoicing, read-only), and company scope has two choices (A, AB). We committed and retested both endpoints of 12 adjacent sales reductions, 12 accounting removals and 9 removals of B. These are complete group configurations with base internal-user membership and Odoo's implied groups. They are not a trace of GUI clicks.

- Of 33 directed changes, 20 narrowed reads and 9 preserved them. The remaining 4 expanded reads when personal sales was removed while a finance group remained, for both company scopes.
- [Order analysis](order.py) composes these measured edges. From 17 nonterminal settings there are 60 paths to a base user in A with neither role. Of these, 42 never increase the readable set at any step. Of the 18 that do, 8 expose a quotation outside the initial set. The other 10 restore something once visible. These paths are calculations, not 60 additional ERP sessions.
- For a full departure from both duties, removing invoicing first gives 2 → 2 → 0. Removing sales first gives 2 → 3 → 0. If invoicing must stay and personal sales must go, there is no non-expanding route to that target under these operations. Ask the process owner to revise the target. We did not test invoice processing, write access or separation of duties in the accounting module.

## Measured work and cost

The [runner](native.py) posts XML-RPC requests through the in-process WSGI application. No external server, ERP plugin or Odoo source patch is used. The adapter needs an authenticated caller, the user's permitted company IDs, the active selection, a validated control inventory and the task contract. Budget separately for maintaining these inputs and a change approval process.

| Phase | Measured work on one macOS arm64 host |
| --- | --- |
| New cluster and DB from installed binaries | 0.50 s |
| Install Sales and dependencies in the empty DB | 16.46 s |
| Provision 9 measured accounts, peer, 2 companies and 54 quotations | 1.51 s |
| Authenticate 9 accounts | 1.00 s |
| All-company listing, 8 workers per warm batch | 8 RPC calls, median 22.55 ms, p95 23.82 ms |
| State verification, 8 workers per warm batch | 48 RPC calls, median 177.52 ms, p95 184.70 ms |
| Reconfigure and verify both endpoints of 33 changes | 10.72 s |

The two warm batches alternate order over 20 rounds. Their timers include XML serialization, Odoo dispatch and response checks. P95 takes the 19th sorted sample. Installation timings are one captured run. The file records separate timers, not a complete cold-start stopwatch. Network transit, SSO, dependency downloads, compilation, mapping labor and production load are excluded. A review doing both full listing and state checks sends 56 object calls before retries. The optional primary-only baseline adds 8. Against a remote service, measure transport separately.

## Reproduce

Run from the repository root. The portable checks use Python 3.12 and no server.

```sh
python3.12 -ISB research/odoo_sales/audit.py --check
python3.12 -ISB research/odoo_sales/audit.py --case C05
python3.12 -ISB research/odoo_sales/audit.py --case C09
python3.12 -ISB research/odoo_sales/order.py
python3.12 -ISB research/odoo_sales/order.py --keep-invoicing
python3.12 -ISB research/odoo_sales/order.py --all
```

For a new ERP run, use a non-root POSIX account with PostgreSQL 17.12 client and server binaries (including initdb and pg_ctl) on PATH. The host used Python 3.12.14, uv and the [dated source distribution](https://nightly.odoo.com/18.0/nightly/src/odoo_18.0.20261229.tar.gz). If the nightly rotates, use the matching trusted archive. A different build is a new experiment. We used a binary psycopg2 wheel and omitted the unused LDAP connector. The release itself is not redistributed.

```sh
work=$(mktemp -d)
curl -fsSL https://nightly.odoo.com/18.0/nightly/src/odoo_18.0.20261229.tar.gz -o "$work/erp.tgz"
echo "aef48e6a33aba55e9bc58b3787e98b7e1cdeede340ccd214f616aa7097d2ba55  $work/erp.tgz" | shasum -a 256 -c - || exit 1
tar -xzf "$work/erp.tgz" -C "$work"
src="$work/odoo-18.0.post20261229"
uv venv --python 3.12 "$work/venv"
sed -e '/^python-ldap/d' -e 's/^psycopg2==/psycopg2-binary==/' "$src/requirements.txt" > "$work/requirements.txt"
uv pip install --python "$work/venv/bin/python" -r "$work/requirements.txt"
"$work/venv/bin/python" -IB research/odoo_sales/native.py --source "$src" > "$work/observed.json"
python3.12 -ISB research/odoo_sales/audit.py --compare "$work/observed.json"
```

The native runner creates an isolated database on a private Unix socket. Only the fixture owner changes synthetic role assignments. The program stops the cluster on exit and accepts no remote endpoint. The comparison checks the cases, timelines and transitions while printing the new source versions and timings separately. The tested build emits two docutils formatting diagnostics during module installation. Installation and subsequent native reads completed successfully.

## Use the local worksheet

Create new CSV files with exclusive creation. The six labels per case and job contracts stay fixed. Only fill the final two columns with `yes`, `no`, `unknown` or blank. A negative should be backed by the appropriate native evidence. These files are exercises for the supplied panels. They do not authenticate the person filling in the sheet.

```sh
mkdir -p private/odoo
python3.12 -ISB research/odoo_sales/sheet.py blank private/odoo/empty.csv
python3.12 -ISB research/odoo_sales/sheet.py sample private/odoo/observed.csv
python3.12 -ISB research/odoo_sales/sheet.py check private/odoo/observed.csv
```

Exit 0 means a complete match, 1 means a known task mismatch, 2 rejects malformed inputs and 3 requires review for missing or contradictory evidence. The supplied sample intentionally exits 1. The empty template exits 3. Preserve the raw evidence and recheck after an authorized change. A local sheet never triggers provisioning.
